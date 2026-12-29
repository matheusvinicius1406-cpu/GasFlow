"""ExecutionAudit — registra cada turno do orquestrador sem conteúdo sensível.

Grava metadados em auth_audit (tabela já existente) e mantém as últimas
entradas em memória. Nunca grava texto de mensagem, endereço ou telefone.
"""

import logging
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

logger = logging.getLogger("gasflow.ai.orchestrator.audit")


class ExecutionAudit:
    def __init__(self, session_factory: Optional[Callable[[], Session]] = None, max_memory: int = 200) -> None:
        self._session_factory = session_factory
        self._memory: List[Dict[str, Any]] = []
        self._max_memory = max_memory

    def record(
        self,
        *,
        identity,
        agent: str,
        intent: str,
        status: str,
        tools_used: List[str],
        error: Optional[str] = None,
        latency_ms: float = 0.0,
        llm_model: Optional[str] = None,
        injection_flags: Optional[List[str]] = None,
        flags: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        entry = {
            "id": str(uuid.uuid4()),
            "tenant_id": identity.tenant_id,
            "user_id": identity.user_id,
            "agent": agent,
            "intent": intent,
            "status": status,
            "tools_used": list(tools_used),
            "error": error,
            "latency_ms": round(latency_ms, 2),
            "llm_model": llm_model,
            "injection_flags": list(injection_flags or []),
            "flags": list(flags or []),
            "timestamp": datetime.utcnow().isoformat(),
        }
        self._memory.append(entry)
        if len(self._memory) > self._max_memory:
            self._memory = self._memory[-self._max_memory :]
        self._persist(entry, identity)
        return entry

    def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        return self._memory[-limit:]

    def _persist(self, entry: Dict[str, Any], identity) -> None:
        if self._session_factory is None:
            return
        try:
            from app.infrastructure.repositories.auth_model import AuthAuditModel

            db = self._session_factory()
            try:
                db.add(
                    AuthAuditModel(
                        id=entry["id"],
                        actor_id=identity.user_id,
                        actor_type="USER",
                        tenant_id=identity.tenant_id,
                        action="ai.orchestrator.turn",
                        resource="ai",
                        resource_id=entry["agent"],
                        result="SUCCESS" if not entry["error"] else "FAILURE",
                        timestamp=datetime.utcnow(),
                        ip_address="",
                        user_agent="",
                        platform="backend",
                        details={
                            "intent": entry["intent"],
                            "status": entry["status"],
                            "tools_used": entry["tools_used"],
                            "error": entry["error"],
                            "latency_ms": entry["latency_ms"],
                            "llm_model": entry["llm_model"],
                            "injection_flags": entry["injection_flags"],
                            "flags": entry["flags"],
                        },
                    )
                )
                db.commit()
            finally:
                db.close()
        except Exception:  # auditoria nunca derruba o turno
            logger.warning("ai.orchestrator.audit_failed", exc_info=True)
