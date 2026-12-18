"""Modelo e repositório da retenção de conversas do WhatsApp.

Arquivar antes de remover é o que torna a limpeza **reversível** e auditável:
a mensagem sai de `whatsapp_messages` e passa a viver em
`whatsapp_message_archive`, com o lote que a removeu. Nada é destruído.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import Column, DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import Session

from app.infrastructure.database.base import Base
from app.infrastructure.repositories.whatsapp_model import (
    WhatsAppConversationModel,
    WhatsAppMessageModel,
)


class WhatsAppMessageArchiveModel(Base):
    """Cópia íntegra de mensagens removidas da tabela operacional."""

    __tablename__ = "whatsapp_message_archive"

    id: Any = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Any = Column(String(100), nullable=False, default="default")
    conversation_id: Any = Column(Integer, nullable=False)
    message_id: Any = Column(Integer, nullable=False)
    provider_message_id: Any = Column(String(200), nullable=True)
    direction: Any = Column(String(10), nullable=False)
    sender: Any = Column(String(20), nullable=False)
    content: Any = Column(Text, nullable=True)
    message_type: Any = Column(String(20), nullable=True)
    status: Any = Column(String(20), nullable=True)
    message_created_at: Any = Column(DateTime, nullable=True)
    archived_at: Any = Column(DateTime, nullable=False, default=datetime.utcnow)
    batch_id: Any = Column(String(36), nullable=False)
    reason: Any = Column(String(200), nullable=False, default="")

    __table_args__ = (
        Index("ix_wa_archive_tenant", "tenant_id"),
        Index("ix_wa_archive_conversation", "conversation_id"),
        Index("ix_wa_archive_batch", "batch_id"),
    )


class WhatsAppRetentionRepository:
    """Leitura de candidatos + arquivamento/restauração por lote."""

    MAX_BATCH = 500

    def __init__(self, db: Session, tenant_id: str) -> None:
        self.db = db
        self.tenant_id = tenant_id

    # ── leitura ──────────────────────────────────────────────
    def conversations(self) -> List[Dict[str, Any]]:
        rows = (
            self.db.query(WhatsAppConversationModel).filter(WhatsAppConversationModel.tenant_id == self.tenant_id).all()
        )
        count_rows = (
            self.db.query(WhatsAppMessageModel.conversation_id, func.count(WhatsAppMessageModel.id))
            .join(
                WhatsAppConversationModel,
                WhatsAppConversationModel.id == WhatsAppMessageModel.conversation_id,
            )
            .filter(WhatsAppConversationModel.tenant_id == self.tenant_id)
            .group_by(WhatsAppMessageModel.conversation_id)
            .all()
        )
        counts: Dict[int, int] = {int(conversation_id): int(total) for conversation_id, total in count_rows}
        return [
            {
                "id": row.id,
                "status": row.status,
                "phone_number": row.phone_number,
                "client_codigo": row.client_codigo,
                "draft_json": row.draft_json,
                "last_message": row.last_message,
                "last_message_at": row.last_message_at,
                "message_count": int(counts.get(row.id, 0)),
                "purged_at": getattr(row, "retention_purged_at", None),
            }
            for row in rows
        ]

    # ── escrita ──────────────────────────────────────────────
    def purge(
        self,
        conversation_ids: Sequence[int],
        *,
        batch_id: Optional[str],
        reason: str,
    ) -> Dict[str, Any]:
        """Arquiva e remove as mensagens das conversas indicadas."""
        batch_id = batch_id or str(uuid.uuid4())
        ids = [int(i) for i in conversation_ids][: self.MAX_BATCH]
        if not ids:
            return {"batch_id": batch_id, "conversations": 0, "archived": 0, "deleted": 0}
        convs = (
            self.db.query(WhatsAppConversationModel)
            .filter(
                WhatsAppConversationModel.tenant_id == self.tenant_id,
                WhatsAppConversationModel.id.in_(ids),
            )
            .all()
        )
        archived = 0
        deleted = 0
        try:
            for conv in convs:
                messages = (
                    self.db.query(WhatsAppMessageModel).filter(WhatsAppMessageModel.conversation_id == conv.id).all()
                )
                for message in messages:
                    self.db.add(
                        WhatsAppMessageArchiveModel(
                            tenant_id=self.tenant_id,
                            conversation_id=conv.id,
                            message_id=message.id,
                            provider_message_id=message.provider_message_id,
                            direction=message.direction,
                            sender=message.sender,
                            content=message.content,
                            message_type=message.message_type,
                            status=message.status,
                            message_created_at=message.created_at,
                            batch_id=batch_id,
                            reason=reason[:200],
                        )
                    )
                    archived += 1
                if messages:
                    deleted += (
                        self.db.query(WhatsAppMessageModel)
                        .filter(WhatsAppMessageModel.conversation_id == conv.id)
                        .delete(synchronize_session=False)
                    )
                # A conversa permanece como registro de relacionamento; só o
                # conteúdo é descartado, e a marca permite idempotência.
                conv.last_message = None
                conv.retention_purged_at = datetime.utcnow()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return {
            "batch_id": batch_id,
            "conversations": len(convs),
            "archived": archived,
            "deleted": deleted,
        }

    def restore(self, batch_id: str) -> Dict[str, Any]:
        """Devolve as mensagens arquivadas ao banco operacional."""
        rows = (
            self.db.query(WhatsAppMessageArchiveModel)
            .filter(
                WhatsAppMessageArchiveModel.tenant_id == self.tenant_id,
                WhatsAppMessageArchiveModel.batch_id == batch_id,
            )
            .all()
        )
        restored = 0
        try:
            for row in rows:
                exists = (
                    self.db.query(WhatsAppMessageModel.id).filter(WhatsAppMessageModel.id == row.message_id).first()
                )
                if exists:
                    continue
                self.db.add(
                    WhatsAppMessageModel(
                        id=row.message_id,
                        conversation_id=row.conversation_id,
                        provider_message_id=row.provider_message_id,
                        direction=row.direction,
                        sender=row.sender,
                        content=row.content,
                        message_type=row.message_type,
                        status=row.status,
                        created_at=row.message_created_at,
                    )
                )
                restored += 1
            self.db.query(WhatsAppMessageArchiveModel).filter(
                WhatsAppMessageArchiveModel.tenant_id == self.tenant_id,
                WhatsAppMessageArchiveModel.batch_id == batch_id,
            ).delete(synchronize_session=False)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return {"batch_id": batch_id, "restored": restored}

    def batches(self, limit: int = 20) -> List[Dict[str, Any]]:
        rows = (
            self.db.query(
                WhatsAppMessageArchiveModel.batch_id,
                func.count(WhatsAppMessageArchiveModel.id),
                func.min(WhatsAppMessageArchiveModel.archived_at),
                func.max(WhatsAppMessageArchiveModel.archived_at),
            )
            .filter(WhatsAppMessageArchiveModel.tenant_id == self.tenant_id)
            .group_by(WhatsAppMessageArchiveModel.batch_id)
            .order_by(func.max(WhatsAppMessageArchiveModel.archived_at).desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "batch_id": batch_id,
                "messages": int(count),
                "first_archived_at": first.isoformat() if first else None,
                "last_archived_at": last.isoformat() if last else None,
            }
            for batch_id, count, first, last in rows
        ]
