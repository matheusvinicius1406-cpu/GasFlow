"""Política de retenção/expurgo do GasFlow AI.

Purga sessões e logs antigos por tenant. Nunca remove dados do tenant ativo
recente; opera apenas sobre registros anteriores ao cutoff.
"""

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.infrastructure.ai.models import AIAgentSessionModel, AIAuditLogModel, AIToolExecutionModel


class AIRetentionService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def purge_sessions(self, *, older_than_days: int = 30, tenant_id: Optional[str] = None) -> Dict[str, Any]:
        cutoff = datetime.utcnow() - timedelta(days=older_than_days)
        query = self.db.query(AIAgentSessionModel).filter(AIAgentSessionModel.updated_at < cutoff)
        if tenant_id:
            query = query.filter(AIAgentSessionModel.tenant_id == tenant_id)
        count = query.delete(synchronize_session=False)
        self.db.commit()
        return {"purged_sessions": count, "cutoff": cutoff.isoformat()}

    def purge_audit_logs(self, *, older_than_days: int = 90, tenant_id: Optional[str] = None) -> Dict[str, Any]:
        cutoff = datetime.utcnow() - timedelta(days=older_than_days)
        q1 = self.db.query(AIAuditLogModel).filter(AIAuditLogModel.created_at < cutoff)
        q2 = self.db.query(AIToolExecutionModel).filter(AIToolExecutionModel.created_at < cutoff)
        if tenant_id:
            q1 = q1.filter(AIAuditLogModel.tenant_id == tenant_id)
            q2 = q2.filter(AIToolExecutionModel.tenant_id == tenant_id)
        c1 = q1.delete(synchronize_session=False)
        c2 = q2.delete(synchronize_session=False)
        self.db.commit()
        return {"purged_audit_logs": c1, "purged_tool_executions": c2, "cutoff": cutoff.isoformat()}
