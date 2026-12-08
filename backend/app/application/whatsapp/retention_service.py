"""Serviço de retenção de conversas do WhatsApp.

Duas operações, ambas auditáveis:

- ``preview``: classifica sem escrever nada (é o padrão da UI e do job);
- ``apply``: arquiva e remove APENAS as conversas classificadas como
  DISPOSABLE, exigindo confirmação explícita. Toda remoção é precedida de
  cópia em ``whatsapp_message_archive`` e pode ser desfeita por ``restore``.

O banco SQLite do gateway (``app.db``) NÃO é tocado aqui. A limpeza opera nas
tabelas do PostgreSQL, que é o histórico consultável; o snapshot SQLite vive
no backup e é produzido de forma consistente (VACUUM INTO), nunca por cópia
de arquivo em uso.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.domain.whatsapp.retention import (
    DISPOSABLE,
    KEEP,
    PROTECTED,
    RetentionPolicy,
    classify,
)
from app.infrastructure.repositories.whatsapp_retention_repository import (
    WhatsAppRetentionRepository,
)

logger = logging.getLogger("gasflow.whatsapp.retention")

CONFIRMATION_TOKEN = "PRUNE"


def _mask(phone: Optional[str]) -> str:
    if not phone:
        return "—"
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) <= 4:
        return "****"
    return f"****{digits[-4:]}"


class WhatsAppRetentionService:
    def __init__(
        self,
        db: Session,
        tenant_id: str,
        policy: Optional[RetentionPolicy] = None,
    ) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.policy = policy or RetentionPolicy()
        self.repo = WhatsAppRetentionRepository(db, tenant_id)

    # ── leitura ──────────────────────────────────────────────
    def preview(self) -> Dict[str, Any]:
        counts = {PROTECTED: 0, DISPOSABLE: 0, KEEP: 0}
        disposable: List[Dict[str, Any]] = []
        protected: List[Dict[str, Any]] = []
        messages_disposable = 0
        now = datetime.utcnow()

        for conv in self.repo.conversations():
            # Já limpa: não entra em nenhuma contagem de trabalho.
            if conv.get("purged_at") and not conv.get("message_count"):
                continue
            decision = classify(
                status=conv["status"],
                last_message_at=conv["last_message_at"],
                last_message=conv["last_message"],
                has_client=bool(conv["client_codigo"]),
                draft_json=conv["draft_json"],
                policy=self.policy,
                now=now,
            )
            counts[decision.classification] += 1
            item = {
                "conversation_id": conv["id"],
                "phone_masked": _mask(conv["phone_number"]),
                "status": conv["status"],
                "messages": conv["message_count"],
                "last_message_at": conv["last_message_at"].isoformat() if conv["last_message_at"] else None,
                "reason": decision.reason,
            }
            if decision.classification == DISPOSABLE:
                disposable.append(item)
                messages_disposable += conv["message_count"]
            elif decision.classification == PROTECTED:
                protected.append(item)

        return {
            "policy": {
                "days": self.policy.days,
                "cutoff": self.policy.cutoff.isoformat(timespec="seconds"),
                "mode": "dry-run (nada é apagado sem confirmação)",
            },
            "counts": {
                "protected": counts[PROTECTED],
                "disposable": counts[DISPOSABLE],
                "keep": counts[KEEP],
                "total": sum(counts.values()),
                "messages_disposable": messages_disposable,
            },
            "disposable": disposable,
            "protected_sample": protected[:20],
            "generated_at": now.isoformat(timespec="seconds"),
        }

    def batches(self, limit: int = 20) -> List[Dict[str, Any]]:
        return self.repo.batches(limit=limit)

    # ── escrita ──────────────────────────────────────────────
    def apply(
        self,
        *,
        confirm: str,
        actor_id: str,
        reason: str = "retenção automática de conversas encerradas",
        conversation_ids: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        if confirm != CONFIRMATION_TOKEN:
            raise ValueError(f"confirmação obrigatória: envie confirm='{CONFIRMATION_TOKEN}'")

        preview = self.preview()
        ids = conversation_ids or [item["conversation_id"] for item in preview["disposable"]]
        allowed = {item["conversation_id"] for item in preview["disposable"]}
        rejected = [i for i in ids if i not in allowed]
        # Defesa em profundidade: mesmo que o cliente mande outro id, só o
        # que a política classificou como DISPOSABLE é tocado.
        ids = [i for i in ids if i in allowed]
        if not ids:
            return {
                "status": "nothing_to_do",
                "rejected_ids": rejected,
                "archived": 0,
                "deleted": 0,
            }

        result = self.repo.purge(ids, batch_id=None, reason=reason)
        result["status"] = "applied"
        result["rejected_ids"] = rejected
        result["actor_id"] = actor_id
        result["policy_days"] = self.policy.days
        self._audit(actor_id=actor_id, result=result)
        logger.info(
            "whatsapp retention: tenant=%s batch=%s conversas=%d mensagens=%d",
            self.tenant_id,
            result["batch_id"],
            result["conversations"],
            result["deleted"],
        )
        return result

    def restore(self, *, batch_id: str, actor_id: str) -> Dict[str, Any]:
        result = self.repo.restore(batch_id)
        result["status"] = "restored"
        result["actor_id"] = actor_id
        self._audit(actor_id=actor_id, result=result, action="WHATSAPP_RETENTION_RESTORED")
        return result

    def _audit(self, *, actor_id: str, result: Dict[str, Any], action: str = "WHATSAPP_RETENTION_APPLIED") -> None:
        """Registra a operação destrutiva no log de auditoria do admin."""
        try:
            from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository

            SQLAlchemyAuditRepository(self.db).create(
                actor_id=actor_id,
                tenant_id=self.tenant_id,
                action=action,
                result="SUCCESS",
                resource="whatsapp_conversation",
                resource_id=str(result.get("batch_id", "")),
                details={
                    "conversations": result.get("conversations"),
                    "archived": result.get("archived", result.get("restored", 0)),
                    "deleted": result.get("deleted", 0),
                    "policy_days": result.get("policy_days"),
                },
                before_json={"policy_days": self.policy.days},
                after_json={"status": result.get("status")},
                platform="api",
            )
        except Exception:  # auditoria nunca derruba a operação já aplicada
            logger.warning("whatsapp retention: falha ao registrar auditoria", exc_info=True)
