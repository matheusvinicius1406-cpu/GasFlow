from __future__ import annotations

import pytest

AGENTS = [
    "supervisor", "sales", "support", "orders", "inventory", "finance",
    "logistics", "drivers", "manager", "procurement", "voice",
]


class LLM:
    def __init__(self):
        self.model_name = "free-test"

    def health_check(self):
        return True

    def generate(self, messages, temperature=0.3, max_tokens=2048):
        from app.domain.ai.provider import LLMResponse

        return LLMResponse(content='{"action":"reply","reply":"ok"}')

    def generate_structured(self, messages, schema, temperature=0.1, max_tokens=1024):
        return self.generate(messages)


@pytest.mark.parametrize("agent_name", AGENTS)
def test_agent_invocable(agent_name):
    from app.application.ai.orchestrator import AIOrchestrator
    from app.application.ai.tool_registry import AIToolRegistry
    from app.application.ai.tool_executor import AIToolExecutor
    from app.application.ai.action_service import AIActionApprovalService
    from app.infrastructure.database.connection import SessionLocal
    from app.application.ai.tool_runtime import ToolIdentity

    registry = AIToolRegistry()
    actions = AIActionApprovalService(SessionLocal, registry=registry)
    executor = AIToolExecutor(registry=registry, session_factory=SessionLocal, actions=actions)
    orch = AIOrchestrator(LLM(), registry=registry, executor=executor, session_factory=SessionLocal)

    identity = ToolIdentity(user_id="u1", tenant_id="t1", role="ADMIN", permissions=frozenset({"admin.*", "ai.use", "finance.read", "inventory.read", "order.read", "customer.read", "product.read"}))
    result = orch.handle(identity, "olá, preciso de ajuda", conversation_id=f"c-{agent_name}", agent_name=agent_name)
    assert result.agent == agent_name
    assert result.message
    assert result.status in ("answered", "menu", "error", "awaiting_customer_info", "awaiting_product")


def test_supervisor_routes_to_sales():
    from app.application.ai.orchestrator import AIOrchestrator
    from app.application.ai.tool_registry import AIToolRegistry
    from app.application.ai.tool_executor import AIToolExecutor
    from app.application.ai.action_service import AIActionApprovalService
    from app.infrastructure.database.connection import SessionLocal
    from app.application.ai.tool_runtime import ToolIdentity

    registry = AIToolRegistry()
    actions = AIActionApprovalService(SessionLocal, registry=registry)
    executor = AIToolExecutor(registry=registry, session_factory=SessionLocal, actions=actions)
    orch = AIOrchestrator(LLM(), registry=registry, executor=executor, session_factory=SessionLocal)

    identity = ToolIdentity(user_id="u1", tenant_id="t1", role="OPERATOR", permissions=frozenset({"ai.use", "customer.read", "order.read", "product.read", "inventory.read"}))
    result = orch.handle(identity, "Quero 2 P13", conversation_id="c-sales-route", customer_codigo="000001")
    assert result.agent == "sales"
    assert result.intent == "sales.quote"
