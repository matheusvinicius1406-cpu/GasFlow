"""ToolExecutor do orquestrador — execução só por ferramentas autorizadas.

Não abre sessão SQLAlchemy, não conhece repositório e não executa código do
modelo. Delega ao AIToolExecutor existente depois de aplicar a allowlist do
agente (PolicyGate).
"""

from typing import Any, Dict, Optional

from app.application.ai.orchestrator.policy_gate import PolicyGate
from app.application.ai.tool_executor import AIToolExecutor, ToolExecutionResult
from app.application.ai.tool_runtime import ToolIdentity


class AgentToolExecutor:
    def __init__(
        self,
        executor: AIToolExecutor,
        policy_gate: Optional[PolicyGate] = None,
    ) -> None:
        self._executor = executor
        self._gate = policy_gate or PolicyGate()

    def execute(
        self,
        identity: ToolIdentity,
        agent,
        name: str,
        arguments: Optional[Dict[str, Any]] = None,
        *,
        conversation_id: Optional[str] = None,
        approval_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> ToolExecutionResult:
        violation = self._gate.check_tool(agent, identity, name, self._executor.registry)
        if violation is not None:
            return ToolExecutionResult(
                success=False,
                tool=name,
                status="denied",
                risk_level=0,
                error=violation.code,
                message=violation.message,
            )
        return self._executor.execute(
            identity,
            name,
            arguments or {},
            conversation_id=conversation_id,
            approval_id=approval_id,
            idempotency_key=idempotency_key,
        )
