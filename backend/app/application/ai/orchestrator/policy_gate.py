"""PolicyGate — verifica regras antes de qualquer ferramenta ou chamada LLM.

Defesa em profundidade: o AIToolExecutor continua sendo a única porta de
execução. Aqui ficam as regras do agente (allowlist) e a política de custo zero.
"""

from typing import Optional

from app.core.config import settings
from app.domain.ai.tool_policy import has_permission


class PolicyViolation(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        self.message = message or code
        super().__init__(f"{code}: {self.message}")


class PolicyGate:
    """Checagens do orquestrador: custo zero, permissão e allowlist do agente."""

    def check_runtime(self) -> Optional[PolicyViolation]:
        if not bool(getattr(settings, "ai_zero_cost_only", False)):
            return PolicyViolation(
                "AI_ZERO_COST_REQUIRED",
                "AI_ZERO_COST_ONLY precisa estar ativo para o agente executar.",
            )
        if bool(getattr(settings, "ai_allow_paid_models", False)):
            return PolicyViolation(
                "AI_PAID_MODEL_FORBIDDEN",
                "Modelos pagos estão bloqueados para os agentes.",
            )
        return None

    def check_tool(self, agent, identity, tool_name: str, registry) -> Optional[PolicyViolation]:
        if tool_name not in agent.allowed_tools:
            return PolicyViolation(
                "AI_TOOL_NOT_ALLOWED",
                f"ferramenta {tool_name} não está autorizada para o agente {agent.name}",
            )
        if not has_permission(set(identity.permissions), identity.role, "ai.use"):
            return PolicyViolation("AI_PERMISSION_DENIED", "permissão ai.use ausente")
        try:
            spec = registry.get(tool_name)
        except Exception as exc:  # ferramenta fora do registro
            code = getattr(exc, "code", "TOOL_NOT_FOUND")
            return PolicyViolation(code, "ferramenta não registrada")
        if spec.permission and not has_permission(set(identity.permissions), identity.role, spec.permission):
            return PolicyViolation("AI_PERMISSION_DENIED", f"permissão {spec.permission} ausente")
        if identity.role.upper() not in {r.upper() for r in spec.allowed_roles}:
            return PolicyViolation("AI_ROLE_NOT_ALLOWED", f"papel {identity.role} não autorizado")
        return None
