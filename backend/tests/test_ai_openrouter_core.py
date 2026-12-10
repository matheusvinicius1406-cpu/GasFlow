"""Testes do núcleo OpenRouter do GasFlow AI (Fase 1).

Tudo hermético: nenhum teste fala com a OpenRouter de verdade. O transporte,
os metadados de preço e o banco de cotas são injetados.

Cobrem as regras que sustentam o orçamento US$ 0 e a política de privacidade:
allowlist, preço zero comprovado, recusa de modelo pago, seleção automática,
redação de PII, cotas por usuário/global, circuit breaker e validação da
resposta (modelo/custo).
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.ai.model_catalog import ModelCatalog, ModelPriceError, reset_model_catalog_cache
from app.application.ai.model_router import ModelRouter, RoutingContext, classify_task
from app.application.ai.privacy_guard import AIPrivacyGuard, PrivacyBlockedError
from app.application.ai.quota_service import (
    AIQuotaExceeded,
    AIQuotaService,
    QuotaLimits,
    reset_runtime_state,
)
from app.domain.ai.model_policy import ModelNotAllowedError, TaskKind
from app.domain.ai.provider import LLMMessage, LLMRole
from app.infrastructure.ai.models import AIUsageEventModel  # noqa: F401 — registra a tabela no metadata
from app.infrastructure.ai.openrouter_client import OpenRouterChatResult, OpenRouterError
from app.infrastructure.ai.openrouter_provider import OpenRouterProvider

ERNIE = "baidu/ernie-5.5-flash-preview:free"
NEMOTRON = "nvidia/nemotron-3.5-super-vl:free"


# ── Fixtures ────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_ai_runtime():
    reset_runtime_state()
    reset_model_catalog_cache()
    yield
    reset_runtime_state()
    reset_model_catalog_cache()


@pytest.fixture()
def session_factory():
    from app.infrastructure.database.base import Base

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    yield factory
    engine.dispose()


def _free_metadata() -> list:
    return [
        {"id": ERNIE, "pricing": {"prompt": "0", "completion": "0"}},
        {"id": NEMOTRON, "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "openai/gpt-4o", "pricing": {"prompt": "0.0025", "completion": "0.01"}},
    ]


def _catalog(metadata=None, *, model_ids=(ERNIE, NEMOTRON)):
    return ModelCatalog(
        lambda: metadata if metadata is not None else _free_metadata(),
        base_url="test-" + "-".join(model_ids),
        model_ids=model_ids,
        ttl_seconds=60,
    )


class _FakeClient:
    api_key = "test-key"

    def __init__(self, *, model=ERNIE, content="olá", cost=None, error=None):
        self.model = model
        self.content = content
        self.cost = cost
        self.error = error
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return OpenRouterChatResult(
            content=self.content,
            model=self.model,
            input_tokens=11,
            output_tokens=7,
            cost=self.cost,
        )


def _provider(client, catalog, quota, *, privacy=None):
    return OpenRouterProvider(
        client=client,
        router=ModelRouter(primary=ERNIE, advanced=NEMOTRON),
        catalog=catalog,
        quota=quota,
        privacy=privacy,
        max_output_tokens=500,
    )


def _quota(session_factory, **overrides):
    defaults = dict(
        global_daily=10,
        user_daily=5,
        rpm=100,
        max_concurrent=4,
        failure_threshold=3,
        cooldown_seconds=60,
    )
    defaults.update(overrides)
    return AIQuotaService(session_factory=session_factory, limits=QuotaLimits(**defaults))


# ── Catálogo / preço ────────────────────────────────────────


def test_catalog_accepts_only_zero_priced_allowlisted_model():
    catalog = _catalog()
    assert catalog.is_validated_free(ERNIE)
    assert catalog.is_validated_free(NEMOTRON)


def test_catalog_rejects_paid_model():
    catalog = _catalog(model_ids=(ERNIE, "openai/gpt-4o"))
    with pytest.raises(ModelPriceError) as exc:
        catalog.validated("openai/gpt-4o")
    assert exc.value.code == "AI_MODEL_NOT_ALLOWED"


def test_catalog_blocks_allowlisted_model_whose_metadata_says_paid():
    paid = [{"id": ERNIE, "pricing": {"prompt": "0.001", "completion": "0"}}]
    catalog = _catalog(paid, model_ids=(ERNIE,))
    with pytest.raises(ModelPriceError) as exc:
        catalog.validated(ERNIE)
    assert exc.value.code == "AI_MODEL_PRICE_UNVERIFIED"


def test_catalog_blocks_when_pricing_is_missing_or_metadata_unavailable():
    missing = [{"id": ERNIE, "pricing": {}}]
    catalog = _catalog(missing, model_ids=(ERNIE,))
    with pytest.raises(ModelPriceError):
        catalog.validated(ERNIE)

    failing = ModelCatalog(lambda: (_ for _ in ()).throw(RuntimeError("offline")), model_ids=(ERNIE,))
    with pytest.raises(ModelPriceError) as exc:
        failing.validated(ERNIE)
    assert exc.value.code == "AI_MODEL_PRICE_UNVERIFIED"


def test_catalog_reports_only_validated_free_models():
    catalog = _catalog()
    assert catalog.ensure_loaded()
    snapshot = catalog.snapshot()
    assert set(snapshot["validated_models"]) == {ERNIE, NEMOTRON}
    assert snapshot["validated_models"][ERNIE]["prompt"] == "0"


# ── Roteador ────────────────────────────────────────────────


def test_router_sends_regular_conversation_to_fast_model():
    decision = ModelRouter(primary=ERNIE, advanced=NEMOTRON).decide("quem é o cliente 018?")
    assert decision.model_id == ERNIE
    assert decision.task_kind == TaskKind.CRM


def test_router_sends_analysis_to_advanced_model():
    decision = ModelRouter(primary=ERNIE, advanced=NEMOTRON).decide(
        "analise a queda de vendas e compare com a semana passada"
    )
    assert decision.model_id == NEMOTRON
    assert decision.tier.value == "advanced"


def test_router_sends_images_to_vision_model():
    decision = ModelRouter(primary=ERNIE, advanced=NEMOTRON).decide(
        "o que tem nesta foto?", context=RoutingContext(has_images=True)
    )
    assert decision.model_id == NEMOTRON
    assert decision.task_kind == TaskKind.VISION


def test_router_refuses_model_outside_allowlist():
    router = ModelRouter(primary="openai/gpt-4o", advanced=NEMOTRON)
    with pytest.raises(ModelNotAllowedError):
        router.decide("oi")


def test_classify_task_defaults_to_conversation():
    assert classify_task("bom dia") == TaskKind.CONVERSATION


# ── Privacidade ─────────────────────────────────────────────


def test_privacy_guard_redacts_direct_identifiers():
    guard = AIPrivacyGuard()
    text = "Cliente: João da Silva, CPF 123.456.789-09, tel (11) 98765-4321, Rua das Flores 120"
    result = guard.sanitize(text)
    assert not result.blocked
    assert "123.456.789-09" not in result.text
    assert "98765-4321" not in result.text
    assert "[CPF]" in result.text
    assert "[TELEFONE]" in result.text
    kinds = set(result.finding_kinds())
    assert {"cpf", "telefone", "endereco"} <= kinds


def test_privacy_guard_blocks_when_redaction_is_disabled():
    guard = AIPrivacyGuard(allow_redaction=False)
    result = guard.sanitize("CPF 123.456.789-09")
    assert result.blocked


def test_privacy_guard_blocks_messages_for_unknown_model():
    guard = AIPrivacyGuard()
    with pytest.raises(PrivacyBlockedError):
        guard.guard_messages([("user", "oi")], "openai/gpt-4o")


def test_privacy_guard_returns_sanitized_pairs():
    guard = AIPrivacyGuard()
    messages, findings = guard.guard_messages([("user", "meu email é a@b.com")], ERNIE)
    assert messages[0][1] == "meu email é [EMAIL]"
    assert findings[0].kind == "email"


# ── Cotas ───────────────────────────────────────────────────


def test_quota_enforces_user_daily_limit(session_factory):
    quota = _quota(session_factory, user_daily=1)
    reservation = quota.reserve(user_id="u1", tenant_id="t1")
    quota.record(reservation, requested_model=ERNIE, status="success")
    quota.release(reservation)

    with pytest.raises(AIQuotaExceeded) as exc:
        quota.reserve(user_id="u1", tenant_id="t1")
    assert exc.value.code == "AI_USER_QUOTA_EXCEEDED"


def test_quota_enforces_global_daily_limit(session_factory):
    quota = _quota(session_factory, user_daily=10, global_daily=1)
    reservation = quota.reserve(user_id="u1", tenant_id="t1")
    quota.record(reservation, requested_model=ERNIE)
    quota.release(reservation)

    with pytest.raises(AIQuotaExceeded) as exc:
        quota.reserve(user_id="u2", tenant_id="t1")
    assert exc.value.code == "AI_QUOTA_EXCEEDED"


def test_quota_counts_failed_attempts(session_factory):
    quota = _quota(session_factory, user_daily=1)
    reservation = quota.reserve(user_id="u1", tenant_id="t1")
    quota.record(reservation, requested_model=ERNIE, status="error", error_code="AI_TIMEOUT")
    quota.release(reservation)

    with pytest.raises(AIQuotaExceeded):
        quota.reserve(user_id="u1", tenant_id="t1")


def test_quota_snapshot_reports_totals_and_limits(session_factory):
    quota = _quota(session_factory)
    reservation = quota.reserve(user_id="u1", tenant_id="t1")
    quota.record(reservation, requested_model=ERNIE, input_tokens=10, output_tokens=4)
    quota.release(reservation)

    snapshot = quota.snapshot(tenant_id="t1")
    assert snapshot["total_attempts"] == 1
    assert snapshot["succeeded"] == 1
    assert snapshot["input_tokens"] == 10
    assert snapshot["per_model"][ERNIE] == 1
    assert snapshot["limits"]["global_daily"] == 10


def test_quota_limits_concurrent_requests(session_factory):
    quota = _quota(session_factory, max_concurrent=2)
    first = quota.reserve(user_id="u1", tenant_id="t1")
    second = quota.reserve(user_id="u2", tenant_id="t1")

    with pytest.raises(AIQuotaExceeded) as exc:
        quota.reserve(user_id="u3", tenant_id="t1")
    assert exc.value.code == "AI_BUSY"

    quota.release(first)
    quota.release(second)
    third = quota.reserve(user_id="u3", tenant_id="t1")
    quota.release(third)


def test_circuit_breaker_opens_after_consecutive_failures(session_factory):
    quota = _quota(session_factory, failure_threshold=2)
    for _ in range(2):
        reservation = quota.reserve(user_id="u1", tenant_id="t1")
        quota.record(reservation, requested_model=ERNIE, status="error", error_code="AI_TIMEOUT")
        quota.release(reservation)

    with pytest.raises(AIQuotaExceeded) as exc:
        quota.reserve(user_id="u1", tenant_id="t1")
    assert exc.value.code == "AI_CIRCUIT_OPEN"


# ── Provider ────────────────────────────────────────────────


def test_provider_returns_content_and_records_usage(session_factory):
    quota = _quota(session_factory)
    client = _FakeClient()
    provider = _provider(client, _catalog(), quota)

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="bom dia")])

    assert response.error is None
    assert response.content == "olá"
    assert response.usage.input_tokens == 11
    assert client.calls[0]["model"] == ERNIE
    assert client.calls[0]["max_tokens"] <= 500
    assert quota.snapshot(tenant_id="default")["succeeded"] == 1


def test_provider_sanitizes_pii_before_calling_provider(session_factory):
    client = _FakeClient()
    provider = _provider(client, _catalog(), _quota(session_factory))

    provider.generate([LLMMessage(role=LLMRole.USER, content="CPF 123.456.789-09, cliente: João da Silva")])

    sent = client.calls[0]["messages"][0]["content"]
    assert "123.456.789-09" not in sent
    assert "[CPF]" in sent


def test_provider_blocks_when_privacy_refuses(session_factory):
    client = _FakeClient()
    provider = _provider(
        client,
        _catalog(),
        _quota(session_factory),
        privacy=AIPrivacyGuard(allow_redaction=False),
    )

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="CPF 123.456.789-09")])

    assert response.error == "AI_PRIVACY_BLOCKED"
    assert client.calls == []


def test_fast_tier_caps_reasoning_tokens(session_factory):
    # Nemotron Lightning gasta o `max_tokens` inteiro em `reasoning` e devolve
    # `content` vazio (AI_EMPTY_RESPONSE) se não houver teto de raciocínio.
    client = _FakeClient()
    provider = OpenRouterProvider(
        client=client,
        router=ModelRouter(primary=ERNIE, advanced=NEMOTRON),
        catalog=_catalog(),
        quota=_quota(session_factory),
        max_output_tokens=500,
        reasoning_max_tokens=128,
    )

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="bom dia")])

    assert response.error is None
    assert client.calls[0]["reasoning_max_tokens"] == 128


def test_reasoning_cap_is_absent_when_disabled(session_factory):
    client = _FakeClient()
    provider = _provider(client, _catalog(), _quota(session_factory))

    provider.generate([LLMMessage(role=LLMRole.USER, content="bom dia")])

    assert client.calls[0]["reasoning_max_tokens"] is None


def test_provider_blocks_before_call_when_price_is_unverified(session_factory):
    client = _FakeClient()
    catalog = ModelCatalog(lambda: (_ for _ in ()).throw(RuntimeError("offline")), model_ids=(ERNIE, NEMOTRON))
    provider = _provider(client, catalog, _quota(session_factory))

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="oi")])

    assert response.error == "AI_MODEL_PRICE_UNVERIFIED"
    assert client.calls == []


def test_provider_falls_back_when_primary_left_the_catalog(session_factory):
    # Produção real: o modelo principal configurado saiu do catálogo free da
    # OpenRouter. A IA não pode ficar indisponível se outro modelo da allowlist
    # continua com preço zero comprovado.
    catalog = _catalog([{"id": NEMOTRON, "pricing": {"prompt": "0", "completion": "0"}}])
    client = _FakeClient(model=NEMOTRON)
    provider = _provider(client, catalog, _quota(session_factory))

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="bom dia")])

    assert response.error is None
    assert response.content == "olá"
    assert client.calls[0]["model"] == NEMOTRON
    assert provider._last_model == NEMOTRON


def test_provider_still_fails_closed_when_no_model_is_validated(session_factory):
    catalog = _catalog([{"id": "openai/gpt-4o", "pricing": {"prompt": "0.0025", "completion": "0.01"}}])
    client = _FakeClient()
    provider = _provider(client, catalog, _quota(session_factory))

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="bom dia")])

    assert response.error == "AI_MODEL_PRICE_UNVERIFIED"
    assert client.calls == []


def test_provider_maps_rate_limit_error(session_factory):
    client = _FakeClient(error=OpenRouterError("AI_RATE_LIMITED", status_code=429))
    provider = _provider(client, _catalog(), _quota(session_factory))

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="oi")])

    assert response.error == "AI_RATE_LIMITED"
    assert _quota(session_factory).snapshot()["failed"] >= 1


def test_provider_rejects_model_mismatch(session_factory):
    client = _FakeClient(model="openai/gpt-4o")
    provider = _provider(client, _catalog(), _quota(session_factory))

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="oi")])

    assert response.error == "AI_MODEL_MISMATCH"


def test_provider_rejects_any_positive_cost(session_factory):
    client = _FakeClient(cost=0.002)
    provider = _provider(client, _catalog(), _quota(session_factory))

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="oi")])

    assert response.error == "AI_PAID_USAGE_DETECTED"


def test_provider_routes_analysis_to_advanced_model(session_factory):
    client = _FakeClient(model=NEMOTRON)
    provider = _provider(client, _catalog(), _quota(session_factory))

    response = provider.generate([LLMMessage(role=LLMRole.USER, content="analise a carteira e compare os períodos")])

    assert response.error is None
    assert client.calls[0]["model"] == NEMOTRON


def test_provider_without_api_key_fails_closed(session_factory):
    client = _FakeClient()
    client.api_key = ""
    provider = _provider(client, _catalog(), _quota(session_factory))

    assert provider.generate([LLMMessage(role=LLMRole.USER, content="oi")]).error == "AI_NOT_CONFIGURED"
    assert provider.health_check() is False


# ── Factory ─────────────────────────────────────────────────


def test_factory_selects_openrouter_only_with_zero_cost_locks(monkeypatch):
    from app.application.ai import provider_factory
    from app.infrastructure.ai.null_provider import NullProvider

    monkeypatch.setattr(provider_factory.settings, "ai_provider", "openrouter")
    monkeypatch.setattr(provider_factory.settings, "openrouter_api_key", "k")
    monkeypatch.setattr(provider_factory.settings, "ai_zero_cost_only", True)
    monkeypatch.setattr(provider_factory.settings, "ai_allow_paid_models", False)
    monkeypatch.setattr(provider_factory, "_ai_enabled", lambda: True)

    assert isinstance(provider_factory.build_openrouter_provider(), OpenRouterProvider)

    monkeypatch.setattr(provider_factory.settings, "ai_allow_paid_models", True)
    assert isinstance(provider_factory.build_openrouter_provider(), NullProvider)
