from __future__ import annotations



def test_generic_agent_invoke_manager():
    from app.application.ai.orchestrator import AIOrchestrator
    from app.application.ai.tool_registry import AIToolRegistry
    from app.application.ai.tool_executor import AIToolExecutor
    from app.application.ai.action_service import AIActionApprovalService
    from app.infrastructure.database.connection import SessionLocal
    from app.domain.ai.provider import LLMProvider as P, LLMResponse as R
    from app.application.ai.tool_runtime import ToolIdentity

    class LLM(P):
        @property
        def model_name(self):
            return "free-test"

        def health_check(self):
            return True

        def generate(self, messages, temperature=0.3, max_tokens=2048):
            return R(content='{"action":"reply","reply":"Indicadores consultados."}')

        def generate_structured(self, messages, schema, temperature=0.1, max_tokens=1024):
            return self.generate(messages)

    registry = AIToolRegistry()
    actions = AIActionApprovalService(SessionLocal, registry=registry)
    executor = AIToolExecutor(registry=registry, session_factory=SessionLocal, actions=actions)
    orch = AIOrchestrator(LLM(), registry=registry, executor=executor, session_factory=SessionLocal)

    identity = ToolIdentity(user_id="u1", tenant_id="t1", role="MANAGER", permissions=frozenset({"ai.use", "finance.read", "inventory.read", "order.read"}))
    result = orch.handle(identity, "mostre indicadores do dia", conversation_id="c1", agent_name="manager")
    assert result.agent == "manager"
    assert result.status in ("answered", "menu")
    assert result.message
