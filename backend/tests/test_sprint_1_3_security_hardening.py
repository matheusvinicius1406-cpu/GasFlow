"""Sprint 1.3 — headers em respostas curtas, credencial de /metrics e segredo JWT.

Regressões cobertas:
- `SecurityHeadersMiddleware` precisa ser o mais externo da pilha para que
  respostas geradas por CORS (preflight) e rate limit (429/503) recebam os
  headers de segurança.
- `/metrics` aceita credencial dedicada (`METRICS_KEY`) com precedência sobre
  a chave de serviço compartilhada; sem `METRICS_KEY`, o comportamento antigo
  continua valendo.
- `resolve_jwt_secret` recusa segredo de ambiente com menos de 32 bytes em
  produção (o docstring já prometia isso; o código não cumpria).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.application.security.jwt_crypto import resolve_jwt_secret
from app.core import rate_limit
from app.core.security_headers import SecurityHeadersMiddleware
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_security_headers_middleware_is_outermost():
    # Compara por nome: outro teste pode recarregar o módulo de rate limit,
    # trocando a identidade da classe sem alterar a pilha do app.
    names = [getattr(m.cls, "__name__", str(m.cls)) for m in app.user_middleware]
    assert "SecurityHeadersMiddleware" in names
    headers_idx = names.index("SecurityHeadersMiddleware")
    for inner_name in ("RateLimitMiddleware", "CORSMiddleware", "MetricsMiddleware", "LoggingMiddleware"):
        if inner_name in names:
            assert headers_idx < names.index(inner_name), (
                "SecurityHeadersMiddleware precisa ser mais externo que "
                f"{inner_name}: {names}"
            )
    assert not any(
        name in {"RateLimitMiddleware"} for name in names[:headers_idx]
    ), f"SecurityHeadersMiddleware precisa vir antes do rate limit: {names}"


def test_rate_limit_429_carries_security_headers(client, monkeypatch):
    class _DenyAll:
        available = True

        def check(self, key, max_requests, window_seconds):
            return False, {"Retry-After": "60"}

    monkeypatch.setattr(rate_limit, "_limiter", _DenyAll())
    res = client.get("/health")
    assert res.status_code == 429
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in res.headers


def test_metrics_dedicated_key_has_precedence(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "metrics_public", False)
    monkeypatch.setattr(settings, "whatsapp_service_key", "chave-servico-compartilhada")
    monkeypatch.setattr(settings, "metrics_key", "chave-dedicada-metricas")

    assert client.get("/metrics", headers={"X-GasFlow-Key": "chave-servico-compartilhada"}).status_code == 401
    assert client.get("/metrics", headers={"X-GasFlow-Key": "chave-dedicada-metricas"}).status_code == 200
    assert (
        client.get("/metrics", headers={"Authorization": "Bearer chave-dedicada-metricas"}).status_code
        == 200
    )


def test_jwt_secret_rejects_short_env_secret_in_production(monkeypatch):
    monkeypatch.setenv("GASFLOW_TEST_JWT_SECRET", "curto")
    with pytest.raises(RuntimeError):
        resolve_jwt_secret(
            env_var="GASFLOW_TEST_JWT_SECRET",
            file_env_var="GASFLOW_TEST_JWT_SECRET_FILE",
            settings_values=(),
            default_file_name="gasflow_test_secret.key",
            environment="production",
        )


def test_jwt_secret_accepts_32_byte_env_secret_in_production(monkeypatch):
    value = "s" * 32
    monkeypatch.setenv("GASFLOW_TEST_JWT_SECRET", value)
    assert (
        resolve_jwt_secret(
            env_var="GASFLOW_TEST_JWT_SECRET",
            file_env_var="GASFLOW_TEST_JWT_SECRET_FILE",
            settings_values=(),
            default_file_name="gasflow_test_secret.key",
            environment="production",
        )
        == value
    )


def test_jwt_secret_short_env_secret_still_allowed_outside_production(monkeypatch):
    monkeypatch.setenv("GASFLOW_TEST_JWT_SECRET", "curto")
    assert (
        resolve_jwt_secret(
            env_var="GASFLOW_TEST_JWT_SECRET",
            file_env_var="GASFLOW_TEST_JWT_SECRET_FILE",
            settings_values=(),
            default_file_name="gasflow_test_secret.key",
            environment="development",
        )
        == "curto"
    )
