"""ApprovalManager — confirmação humana reutilizando a trilha existente.

Operações de risco >= 2 (ex.: criar pedido) nunca são executadas pelo modelo:
viram proposta em ai_actions e só executam depois de aprovação humana
registrada. Este módulo apenas encapsula o AIActionApprovalService.
"""

from typing import Dict, List, Optional

from app.application.ai.action_service import AIActionApprovalService, ActionView
from app.application.ai.tool_runtime import ToolIdentity


class ApprovalManager:
    def __init__(self, actions: AIActionApprovalService) -> None:
        self._actions = actions

    def get(self, action_id: str, tenant_id: str) -> ActionView:
        return self._actions.get(action_id, tenant_id)

    def approve(self, action_id: str, *, approver: ToolIdentity) -> ActionView:
        return self._actions.approve(action_id, approver=approver)

    def reject(self, action_id: str, *, rejecter: ToolIdentity, reason: str = "") -> ActionView:
        return self._actions.reject(action_id, rejecter=rejecter, reason=reason)

    def list_pending(self, *, tenant_id: str, user_id: Optional[str] = None) -> List[ActionView]:
        return self._actions.list(tenant_id=tenant_id, user_id=user_id, status="PENDING_APPROVAL")

    @staticmethod
    def describe(action: ActionView) -> Dict[str, object]:
        return {
            "approval_id": action.id,
            "tool_name": action.tool_name,
            "status": action.status,
            "risk_level": action.risk_level,
        }
