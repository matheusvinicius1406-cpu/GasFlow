"""Testes do provider factory + endpoints de IA (sem Ollama).

Cobre:
1. Valor legado AI_PROVIDER=ollama degrada para NullProvider (Ollama removido)
2. IA desligada retorna NullProvider (toggle admin)
3. PATCH /ai/settings grava audit com before/after
4. POST /ai/test retorna provider usado + grava audit
5. Endpoint /ai/status respeita o toggle admin
6. RBAC: ai.configure exigido em /ai/settings (operador levou 403)
7. Painel /ai/providers lista os sete provedores sem segredos

Nenhum teste faz chamada real de inferência.
"""

from __future__ import annotations

import time
from typing import Any, List
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.application.ai import provider_factory
from app.infrastructure.ai.null_provider import NullProvider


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
    """Isola o orquestrador multi cacheado entre testes."""
    provider_factory._cached_multi_provider.cache_clear()
    yield
    provider_factory._cached_multi_provider.cache_clear()


def test_factory_legacy_ollama_value_returns_null(monkeypatch):
    """Ollama foi removido: valor legado em AI_PROVIDER degrada em NullProvider."""
    monkeypatch.setattr(provider_factory, "_ai_enabled", lambda: True)
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "ollama")

    provider = provider_factory.get_llm_provider()

    assert isinstance(provider, NullProvider)


def test_factory_has_no_ollama_health_probe():
    """Não existe mais health check/pull de Ollama no factory."""
    assert not hasattr(provider_factory, "is_ollama_healthy")
    assert not hasattr(provider_factory, "reset_health_cache")


# ═══════════════════════════════════════════════════════════
# 2. IA desligada → NullProvider
# ═══════════════════════════════════════════════════════════


def test_factory_returns_null_when_ai_disabled(monkeypatch):
    monkeypatch.setattr(provider_factory, "_ai_enabled", lambda: False)

    provider = provider_factory.get_llm_provider()

    assert isinstance(provider, NullProvider)
    assert provider.health_check() is False


# ═══════════════════════════════════════════════════════════
# 5-9. Endpoints (TestClient — caminho de produção)
# ═══════════════════════════════════════════════════════════


def _db():
    from sqlalchemy.orm import Session

    from app.infrastructure.database.init_db import engine

    return Session(bind=engine)


def _last_ai_audit(db, action: str):
    from app.infrastructure.repositories.auth_model import AuthAuditModel

    return (
        db.query(AuthAuditModel)
        .filter(AuthAuditModel.action == action)
        .order_by(AuthAuditModel.timestamp.desc())
        .first()
    )


def test_status_respects_admin_toggle(client, admin_headers):
    db = _db()
    try:
        # Desliga a IA pelo toggle do admin
        res = client.patch("/ai/settings", headers=admin_headers, json={"enabled": False})
        assert res.status_code == 200, res.text
        assert res.json()["enabled"] is False

        res = client.get("/ai/status", headers=admin_headers)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["state"] == "disabled"
        assert "Ollama" not in body["message"] and "qwen" not in body["message"]
    finally:
        client.patch("/ai/settings", headers=admin_headers, json={"enabled": True})
        db.close()


def test_settings_patch_audits_before_after(client, admin_headers):
    db = _db()
    try:
        res = client.patch("/ai/settings", headers=admin_headers, json={"enabled": False})
        assert res.status_code == 200, res.text
        entry = _last_ai_audit(db, "ai.settings.changed")
        assert entry is not None
        assert (entry.before_json or {}).get("enabled") is True
        assert (entry.after_json or {}).get("enabled") is False
    finally:
        client.patch("/ai/settings", headers=admin_headers, json={"enabled": True})
        db.close()


def test_test_endpoint_returns_provider_used(client, admin_headers, monkeypatch):
    db = _db()
    try:
        # IA ligada, mas sem provedor disponível → resposta controlada, sem rede.
        client.patch("/ai/settings", headers=admin_headers, json={"enabled": True})
        monkeypatch.setattr("app.presentation.api.ai.get_llm_provider", lambda: NullProvider())
        res = client.post("/ai/test", headers=admin_headers, json={"prompt": "Olá, responda OK"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["provider"] == "none"
        assert body["error"] == "IA temporariamente indisponível."

        entry = _last_ai_audit(db, "ai.test.prompt")
        assert entry is not None
        details = entry.details or {}
        assert details.get("provider") == "none"
        assert "prompt" not in _json_keys(entry.details)  # nunca conteúdo
        assert details.get("prompt_hash")
    finally:
        db.close()


def _json_keys(d: Any) -> List[str]:
    return list(d.keys()) if isinstance(d, dict) else []


def test_test_endpoint_uses_local_provider_with_mock(client, admin_headers, monkeypatch):
    """Com AI_PROVIDER=mock explícito, o provider ativo é o mock."""
    db = _db()
    try:
        client.patch("/ai/settings", headers=admin_headers, json={"enabled": True})
        monkeypatch.setattr(provider_factory.settings, "ai_provider", "mock")
        res = client.post("/ai/test", headers=admin_headers, json={"prompt": "Olá, responda OK"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["provider"] == "local"
        assert body["error"] is None
        assert body["response"]
    finally:
        db.close()


def test_ai_configure_permission_required(client, admin_headers):
    """RBAC: sem token → 401; permissão ai.configure é exigida no backend."""
    res = client.get("/ai/settings")
    assert res.status_code == 401

    # OPERATOR (ai.use apenas) não pode ler nem mudar config completa
    username = f"op_ai_{int(time.time())}"
    created = client.post(
        "/auth/users",
        headers=admin_headers,
        json={
            "username": username,
            "email": f"{username}@gasflow.test",
            "password": "Operator#123",
            "display_name": "Operador IA",
            "role": "OPERATOR",
        },
    )
    if created.status_code not in (200, 201):
        pytest.skip(f"criação de operador indisponível: {created.status_code} {created.text[:120]}")
    op_login = client.post("/auth/login", json={"username": username, "password": "Operator#123"})
    if op_login.status_code != 200:
        pytest.skip("login de operador indisponível")
    op_headers = {"Authorization": f"Bearer {op_login.json()['token']}"}

    assert client.get("/ai/settings", headers=op_headers).status_code == 403
    assert client.patch("/ai/settings", headers=op_headers, json={"enabled": False}).status_code == 403
    # ai.use permite status e teste
    assert client.get("/ai/status", headers=op_headers).status_code == 200
    assert client.post("/ai/test", headers=op_headers, json={"prompt": "ping"}).status_code == 200


# ═══════════════════════════════════════════════════════════
#  Fase 2 — catálogo de ferramentas, contexto e ações
# ═══════════════════════════════════════════════════════════


def test_tools_catalog_exposes_risk_and_roles(client, admin_headers):
    res = client.get("/ai/tools", headers=admin_headers)
    assert res.status_code == 200, res.text
    tools = {t["name"]: t for t in res.json()}
    assert "search_customers" in tools
    assert "prepare_order" in tools
    assert tools["search_customers"]["risk_level"] == 0
    assert tools["prepare_order"]["risk_level"] == 1
    assert tools["search_customers"]["allowed_roles"]
    # Sem base de conhecimento real, a ferramenta não é anunciada.
    assert "search_knowledge_base" not in tools


def test_tool_execute_unknown_is_refused(client, admin_headers):
    res = client.post(
        "/ai/tools/drop_all_tables/execute",
        headers=admin_headers,
        json={"arguments": {}},
    )
    assert res.status_code == 403
    assert "TOOL_NOT_FOUND" in res.text


def test_tool_execute_real_query_returns_controlled_result(client, admin_headers):
    res = client.post(
        "/ai/tools/search_orders/execute",
        headers=admin_headers,
        json={"arguments": {"limit": 5}},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["tool"] == "search_orders"
    assert body["success"] is True
    assert body["risk_level"] == 0


def test_context_rejects_unsupported_module(client, admin_headers):
    res = client.post(
        "/ai/context",
        headers=admin_headers,
        json={"module": "root_shell"},
    )
    assert res.status_code == 403


def test_actions_list_requires_ai_use(client, admin_headers):
    assert client.get("/ai/actions").status_code == 401
    res = client.get("/ai/actions", headers=admin_headers)
    assert res.status_code == 200, res.text
    assert isinstance(res.json(), list)


def test_providers_panel_lists_seven_without_secrets(client, admin_headers):
    res = client.get("/ai/providers", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    names = {p["provider"] for p in body["providers"]}
    assert names == {
        "openrouter",
        "gemini",
        "cloudflare",
        "sambanova",
        "groq",
        "zai",
        "cohere",
    }
    assert body["zero_cost_only"] is True
    text = str(body).lower()
    assert "api_key" not in text
    assert "bearer " not in text
