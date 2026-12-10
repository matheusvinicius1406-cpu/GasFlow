"""Testes das correções de segurança do GasFlow AI.

Cobrem os três desvios encontrados na auditoria de 2026-12-04:

* intent de escrita não pode executar ferramenta sem confirmação humana;
* `/ai/test` não pode chamar provedor com a IA desligada;
* resposta da OpenRouter não pode trocar `:free` por variante paga.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.application.ai.engine import AIEngine
from app.domain.ai.intent import Confidence, Intent, IntentType
from app.domain.ai.tools import (
    ToolDefinition,
    ToolPermission,
    ToolRegistry,
    ToolResult,
    ToolType,
)
from app.infrastructure.ai.mock_provider import MockLLMProvider
from app.infrastructure.ai.openrouter_provider import OpenRouterProvider
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


class _CountingHandler:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, _arguments):
        self.calls += 1
        return ToolResult(success=True, data={"ok": True})


def _engine_with_write_tool() -> tuple[AIEngine, _CountingHandler]:
    handler = _CountingHandler()
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="create_order",
            description="Criar pedido",
            tool_type=ToolType.WRITE,
            permission=ToolPermission.OPERATOR,
            requires_confirmation=True,
            input_schema={
                "type": "object",
                "properties": {"client_codigo": {"type": "string"}},
                "required": ["client_codigo"],
            },
            handler=handler,
        )
    )
    return AIEngine(llm_provider=MockLLMProvider(), tool_registry=registry), handler


def test_write_intent_requests_confirmation_without_executing(monkeypatch):
    engine, handler = _engine_with_write_tool()
    intent = Intent(
        type=IntentType.ORDER_CREATE,
        confidence=Confidence.HIGH,
        entities={"client_codigo": "000001"},
        tool_name="create_order",
        requires_confirmation=True,
    )
    monkeypatch.setattr(engine, "_classify_intent", lambda *a, **k: intent)

    result = engine.chat("crie um pedido para o cliente 000001", permission_level="ADMIN")

    assert handler.calls == 0
    assert result["requires_confirmation"] is True
    assert "create_order" not in (result.get("tool_used") or "")


def test_read_intent_still_executes():
    handler = _CountingHandler()
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="get_customer",
            description="Buscar cliente",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {}},
            handler=handler,
        )
    )
    engine = AIEngine(llm_provider=MockLLMProvider(), tool_registry=registry)
    intent = Intent(
        type=IntentType.CUSTOMER_LOOKUP,
        confidence=Confidence.HIGH,
        tool_name="get_customer",
        requires_confirmation=False,
    )
    engine._classify_intent = lambda *a, **k: intent  # type: ignore[method-assign]

    result = engine.chat("busque o cliente", permission_level="OPERATOR")

    assert handler.calls == 1
    assert result["tool_used"] == "get_customer"


def test_openrouter_rejects_paid_variant_of_free_model():
    assert OpenRouterProvider._same_model(
        "baidu/ernie-5.5-flash-preview:free",
        "baidu/ernie-5.5-flash-preview:free",
    )
    assert not OpenRouterProvider._same_model(
        "baidu/ernie-5.5-flash-preview:paid",
        "baidu/ernie-5.5-flash-preview:free",
    )
    assert not OpenRouterProvider._same_model(
        "baidu/ernie-5.5-flash-preview",
        "baidu/ernie-5.5-flash-preview:free",
    )


def test_chat_kill_switch_applies_to_versioned_route(client, admin_headers):
    """Desktop/Mobile usam /api/v1/ai/chat: o toggle precisa valer ali também."""
    client.patch("/ai/settings", headers=admin_headers, json={"enabled": False})
    try:
        response = client.post(
            "/api/v1/ai/chat",
            headers=admin_headers,
            json={"message": "ping", "module": "mobile.assistant"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["error"] == "AI_DISABLED"
        assert body["message"]
    finally:
        client.patch("/ai/settings", headers=admin_headers, json={"enabled": True})


def test_ai_test_does_not_call_provider_when_disabled(client, admin_headers, monkeypatch):
    called = {"value": False}

    class _ExplodingProvider:
        model_name = "should-not-run"

        def generate(self, *args, **kwargs):  # pragma: no cover - deve falhar antes
            called["value"] = True
            raise AssertionError("provider chamado com IA desligada")

    client.patch("/ai/settings", headers=admin_headers, json={"enabled": False})
    monkeypatch.setattr("app.presentation.api.ai.get_llm_provider", lambda: _ExplodingProvider())
    try:
        response = client.post("/ai/test", headers=admin_headers, json={"prompt": "ping"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["provider"] == "none"
        assert "desativada" in body["error"].lower()
        assert called["value"] is False
    finally:
        client.patch("/ai/settings", headers=admin_headers, json={"enabled": True})
