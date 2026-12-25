"""Testes do diagnóstico administrativo e erros padronizados da IA (Onda 4).

Cobrem:
1. Catálogo central de erros (mensagens/categorias/HTTP) sem fallback pago;
2. Métricas do circuit breaker por provedor (HTTP, latência, último sucesso,
   cooldown, modelo);
3. Diagnóstico plano do orquestrador (provider/modelo/política/motivo/HTTP/
   quota/último sucesso/cooldown) sem segredos;
4. Endpoint /ai/providers com política, resumo e motivo humano;
5. POST /ai/test devolvendo mensagens padronizadas + error_code.
"""

from __future__ import annotations

from typing import List

import pytest
from fastapi.testclient import TestClient

from app.application.ai import provider_factory
from app.application.ai.cost_guard import CostGuard
from app.application.ai.multi_provider import (
    MultiProviderOrchestrator,
    ProviderCandidate,
)
from app.application.ai.provider_health import ProviderHealthTracker
from app.application.ai.provider_router import ProviderRouter
from app.domain.ai.error_codes import (
    describe_ai_error,
    describe_block_reason,
    http_status_from_code,
)
from app.domain.ai.provider import LLMMessage, LLMProvider, LLMResponse, LLMRole, LLMUsage
from app.domain.ai.provider_policy import BillingClass, ProviderKind, ProviderProfile
from app.main import app


# ── 1. Catálogo de erros ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "code, category, fragment",
    [
        ("AI_NOT_CONFIGURED", "not_configured", "sem chave"),
        ("AI_AUTH_FAILED", "auth", "recusada"),
        ("AI_RATE_LIMITED", "rate_limit", "Limite gratuito"),
        ("AI_PROVIDER_UNAVAILABLE", "unavailable", "indisponível"),
        ("AI_MODEL_PRICE_UNVERIFIED", "ineligible", "sem gratuidade comprovada"),
        ("AI_NO_FREE_PROVIDER", "ineligible", "provedor gratuito elegível"),
        ("AI_TIMEOUT", "timeout", "demorou demais"),
        ("AI_INVALID_RESPONSE", "invalid_response", "inválida"),
        ("AI_PAYMENT_REQUIRED", "ineligible", "pagamento"),
    ],
)
def test_error_catalog_normalizes_required_codes(code: str, category: str, fragment: str):
    info = describe_ai_error(code)
    assert info.code == code
    assert info.category == category
    assert fragment.lower() in info.message.lower()


def test_error_catalog_http_status_mapping_and_prefixes():
    assert http_status_from_code("AI_AUTH_FAILED") == 401
    assert http_status_from_code("AI_PAYMENT_REQUIRED") == 402
    assert http_status_from_code("AI_RATE_LIMITED") == 429
    assert http_status_from_code("AI_HTTP_ERROR:404") == 404
    assert http_status_from_code("AI_TIMEOUT") is None
    assert describe_ai_error("AI_HTTP_ERROR:500").category == "http_error"
    assert describe_ai_error("LLM_UNAVAILABLE:timeout").category == "unavailable"
    assert describe_ai_error(None).code == "AI_UNKNOWN_ERROR"


def test_block_reason_catalog_has_human_message():
    assert "desabilitado" in (describe_block_reason("PROVIDER_DISABLED") or "").lower()
    assert "cooldown" in (describe_block_reason("PROVIDER_CIRCUIT_OPEN") or "").lower()
    assert describe_block_reason(None) is None


# ── 2. Métricas do tracker de saúde ───────────────────────────────────


def test_health_tracker_records_diagnostic_metrics_and_cooldown():
    health = ProviderHealthTracker(failure_threshold=2, cooldown_seconds=60)
    health.record_failure(
        "groq",
        "AI_RATE_LIMITED",
        http_status=429,
        latency_ms=123.45,
        model="llama-free",
    )
    first = health.snapshot()[0]
    assert first["provider"] == "groq"
    assert first["open"] is False
    assert first["last_error"] == "AI_RATE_LIMITED"
    assert first["last_http_status"] == 429
    assert first["last_latency_ms"] == 123.5
    assert first["last_model"] == "llama-free"
    assert first["consecutive_failures"] == 1
    assert first["last_attempt_at"]
    assert first["last_success_at"] is None

    health.record_failure("groq", "AI_TIMEOUT", latency_ms=500, model="llama-free")
    opened = health.snapshot()[0]
    assert opened["open"] is True
    assert opened["cooldown_remaining_seconds"] > 0
    assert opened["last_http_status"] is None
    assert opened["total_failures"] == 2

    health.record_success("groq", http_status=200, latency_ms=42, model="llama-free")
    ok = health.snapshot()[0]
    assert ok["open"] is False
    assert ok["consecutive_failures"] == 0
    assert ok["last_error"] is None
    assert ok["last_success_at"]
    assert ok["last_http_status"] == 200
    assert ok["last_latency_ms"] == 42.0
    assert ok["total_successes"] == 1


# ── 3. Orquestrador / diagnóstico plano ───────────────────────────────


def _profile() -> ProviderProfile:
    return ProviderProfile(
        kind=ProviderKind.GROQ,
        billing_class=BillingClass.CAPPED_FREE,
        enabled=True,
        free_only=True,
        billing_verified=True,
        models=("llama-free",),
        daily_limit=10,
        priority=1,
        advanced_priority=1,
    )


class _FakeQuota:
    def reserve(self, **kwargs):
        return object()

    def release(self, reservation):
        return None

    def record(self, reservation, **kwargs):
        return None


class _ScriptedProvider(LLMProvider):
    def __init__(self, responses: List[LLMResponse], model: str = "llama-free"):
        self._responses = list(responses)
        self._model = model

    @property
    def model_name(self) -> str:
        return self._model

    def health_check(self) -> bool:
        return True

    def generate(self, messages, temperature=0.3, max_tokens=2048) -> LLMResponse:
        return self._responses.pop(0)

    def generate_structured(self, messages, schema, temperature=0.1, max_tokens=1024) -> LLMResponse:
        return self.generate(messages, temperature, max_tokens)


def _orchestrator(provider: LLMProvider, health: ProviderHealthTracker):
    profile = _profile()
    guard = CostGuard([profile], count_usage=lambda _p: 3, health=health)
    router = ProviderRouter([profile], cost_guard=guard)
    return MultiProviderOrchestrator(
        candidates=[ProviderCandidate(profile=profile, provider=provider)],
        cost_guard=guard,
        router=router,
        quota=_FakeQuota(),
        health=health,
    )


def test_orchestrator_status_exposes_flat_diagnostics_without_secrets():
    health = ProviderHealthTracker(failure_threshold=3, cooldown_seconds=60)
    provider = _ScriptedProvider(
        [
            LLMResponse(
                content="",
                error="AI_AUTH_FAILED",
                http_status=401,
            ),
            LLMResponse(
                content="ok",
                usage=LLMUsage(model="llama-free"),
                http_status=200,
            ),
        ]
    )
    orchestrator = _orchestrator(provider, health)

    failed = orchestrator.generate([LLMMessage(role=LLMRole.USER, content="oi")])
    assert failed.error == "AI_AUTH_FAILED"
    row = orchestrator.provider_status()[0]
    assert row["provider"] == "groq"
    assert row["model"] == "llama-free"
    assert row["last_model"] == "llama-free"
    assert row["last_error"] == "AI_AUTH_FAILED"
    assert row["last_http_status"] == 401
    assert row["daily_limit"] == 10
    assert row["daily_used"] == 3
    assert row["daily_remaining"] == 7
    assert row["last_success_at"] is None
    assert row["consecutive_failures"] == 1
    assert row["cooldown_remaining_seconds"] >= 0
    assert row["circuit_open"] is False
    assert row["block_reason"] is None

    ok = orchestrator.generate([LLMMessage(role=LLMRole.USER, content="oi")])
    assert ok.error is None
    row = orchestrator.provider_status()[0]
    assert row["last_http_status"] == 200
    assert row["last_success_at"]
    assert row["consecutive_failures"] == 0
    assert row["last_latency_ms"] is not None
    serialized = str(row).lower()
    assert "api_key" not in serialized
    assert "bearer " not in serialized


def test_cost_guard_snapshot_reports_quota_usage_and_remaining():
    profile = _profile()
    guard = CostGuard([profile], count_usage=lambda _p: 4)
    row = guard.snapshot()[0]
    assert row["daily_limit"] == 10
    assert row["daily_used"] == 4
    assert row["daily_remaining"] == 6
    assert row["eligible"] is True


def test_fail_closed_when_provider_has_no_eligible_route():
    """Provedor inelegível nunca é chamado (custo zero preservado)."""
    profile = ProviderProfile(
        kind=ProviderKind.OPENROUTER,
        billing_class=BillingClass.PAID,
        enabled=True,
        free_only=True,
        billing_verified=True,
        models=("paid/model",),
    )
    provider = _ScriptedProvider([LLMResponse(content="não deveria")])
    health = ProviderHealthTracker()
    guard = CostGuard([profile], count_usage=lambda _p: 0, health=health)
    orchestrator = MultiProviderOrchestrator(
        candidates=[ProviderCandidate(profile=profile, provider=provider)],
        cost_guard=guard,
        router=ProviderRouter([profile], cost_guard=guard),
        quota=_FakeQuota(),
        health=health,
    )
    result = orchestrator.generate([LLMMessage(role=LLMRole.USER, content="oi")])
    assert result.error == "AI_NO_FREE_PROVIDER"
    assert provider._responses == [LLMResponse(content="não deveria")]


# ── 4/5. Endpoints ────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture(autouse=True)
def _reset_factory_state():
    provider_factory._cached_multi_provider.cache_clear()
    yield
    provider_factory._cached_multi_provider.cache_clear()


def test_providers_endpoint_returns_policy_summary_and_diagnostic_fields(client, admin_headers):
    assert client.get("/ai/providers").status_code == 401
    res = client.get("/ai/providers", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["zero_cost_only"] is True
    assert body["allow_paid_models"] is False
    assert body["generated_at"]
    assert body["policy"]["zero_cost_only"] is True
    assert body["policy"]["privacy_guard"] is True
    assert body["policy"]["active_provider_mode"] == body["active_provider_mode"]
    summary = body["summary"]
    assert summary["total"] == len(body["providers"]) == 7
    assert summary["eligible"] + summary["blocked"] == summary["total"]
    for row in body["providers"]:
        for key in (
            "provider",
            "model",
            "models",
            "billing_class",
            "priority",
            "eligible",
            "block_reason",
            "reason",
            "reason_message",
            "last_error",
            "last_error_message",
            "last_http_status",
            "last_latency_ms",
            "last_success_at",
            "cooldown_remaining_seconds",
            "circuit_open",
            "daily_limit",
            "daily_used",
            "daily_remaining",
        ):
            assert key in row, f"campo ausente no diagnóstico: {key}"
    text = str(body).lower()
    assert "api_key" not in text
    assert "bearer " not in text


class _ErrorProvider(LLMProvider):
    def __init__(self, code: str, http_status=None):
        self.code = code
        self.http_status = http_status

    @property
    def model_name(self) -> str:
        return "free-test-model"

    def health_check(self) -> bool:
        return True

    def generate(self, messages, temperature=0.3, max_tokens=2048) -> LLMResponse:
        return LLMResponse(content="", error=self.code, http_status=self.http_status)

    def generate_structured(self, messages, schema, temperature=0.1, max_tokens=1024) -> LLMResponse:
        return self.generate(messages, temperature, max_tokens)


@pytest.mark.parametrize(
    "code, expected_fragment, error_code",
    [
        ("AI_NOT_CONFIGURED", "sem chave configurada", "AI_NOT_CONFIGURED"),
        ("AI_AUTH_FAILED", "Credencial do provedor recusada", "AI_AUTH_FAILED"),
        ("AI_RATE_LIMITED", "Limite gratuito", "AI_RATE_LIMITED"),
        ("AI_PROVIDER_UNAVAILABLE", "indisponível", "AI_PROVIDER_UNAVAILABLE"),
        ("AI_MODEL_PRICE_UNVERIFIED", "sem gratuidade comprovada", "AI_MODEL_PRICE_UNVERIFIED"),
        ("AI_NO_FREE_PROVIDER", "provedor gratuito elegível", "AI_NO_FREE_PROVIDER"),
        ("AI_TIMEOUT", "demorou demais", "AI_TIMEOUT"),
        ("AI_INVALID_RESPONSE", "resposta inválida", "AI_INVALID_RESPONSE"),
    ],
)
def test_ai_test_endpoint_returns_standardized_error(
    client, admin_headers, monkeypatch, code, expected_fragment, error_code
):
    monkeypatch.setattr(
        "app.presentation.api.ai.get_llm_provider",
        lambda: _ErrorProvider(code),
    )
    res = client.post("/ai/test", headers=admin_headers, json={"prompt": "ping"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["response"] == ""
    assert body["error_code"] == error_code
    assert expected_fragment.lower() in body["error"].lower()
    # Nunca devolve o código técnico cru na mensagem exibida.
    assert body["error"] != error_code


def test_ai_test_disabled_has_standardized_error_code(client, admin_headers):
    client.patch("/ai/settings", headers=admin_headers, json={"enabled": False})
    try:
        res = client.post("/ai/test", headers=admin_headers, json={"prompt": "ping"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["error_code"] == "AI_DISABLED"
        assert "desativada" in body["error"].lower()
    finally:
        client.patch("/ai/settings", headers=admin_headers, json={"enabled": True})
