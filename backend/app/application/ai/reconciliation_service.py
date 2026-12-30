"""Reconciliação de ações de IA presas em EXECUTING.

Nunca reexecuta automaticamente uma ação presa: apenas a marca como FAILED com
código de reconciliação para revisão humana, preservando idempotência.
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.infrastructure.ai.models import AIActionModel


class AIReconciliationService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def reconcile_stale_executing(
        self,
        *,
        older_than_minutes: int = 30,
        tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        cutoff = datetime.utcnow() - timedelta(minutes=older_than_minutes)
        query = self.db.query(AIActionModel).filter(
            AIActionModel.status == "EXECUTING",
            AIActionModel.created_at < cutoff,
        )
        if tenant_id:
            query = query.filter(AIActionModel.tenant_id == tenant_id)

        stale = query.all()
        reconciled: List[str] = []
        for action in stale:
            action.status = "FAILED"
            action.error_code = "RECONCILIATION_TIMEOUT"
            action.result_summary = "Ação presa em EXECUTING além do limite; reconciliada automaticamente."
            action.executed_at = datetime.utcnow()
            reconciled.append(action.id)

        if reconciled:
            self.db.commit()
        return {
            "reconciled_count": len(reconciled),
            "reconciled_ids": reconciled,
            "cutoff": cutoff.isoformat(),
        }

    def list_stuck(self, *, older_than_minutes: int = 30, tenant_id: Optional[str] = None) -> List[Dict[str, Any]]:
        cutoff = datetime.utcnow() - timedelta(minutes=older_than_minutes)
        query = self.db.query(AIActionModel).filter(
            AIActionModel.status == "EXECUTING",
            AIActionModel.created_at < cutoff,
        )
        if tenant_id:
            query = query.filter(AIActionModel.tenant_id == tenant_id)
        return [
            {"id": a.id, "tool_name": a.tool_name, "tenant_id": a.tenant_id, "created_at": a.created_at.isoformat() if a.created_at else None}
            for a in query.all()
        ]
