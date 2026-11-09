"""Modelo SQLAlchemy de `service_credentials` (identidades internas).

Espelha `whatsapp_accounts` de propósito: mesma disciplina de credencial
(SHA-256 no banco, prefixo para auditoria, status ACTIVE/REVOKED com
`revoked_at`) e a mesma regra — o servidor deriva tenant e escopo da linha,
nunca do corpo da requisição.

Diferença essencial: aqui a chave identifica o SERVIÇO inteiro (print, relay)
e não uma sessão do gateway, e a coluna `scopes` registra, por credencial,
quais operações ela alcança.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.security.service_credential import KEY_PREFIX_LEN
from app.infrastructure.database.base import Base


class ServiceCredentialModel(Base):
    __tablename__ = "service_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    #: Identidade única (`print`, `relay`) — auditada em todo acesso.
    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    #: Escopos explícitos separados por vírgula (ver `parse_scopes`).
    scopes: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    # Somente o SHA-256; a chave em claro nunca é persistida.
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    key_prefix: Mapped[Optional[str]] = mapped_column(String(KEY_PREFIX_LEN), nullable=True)
    #: Janela de transição: hash da chave substituída e quando ela deixa de
    #: valer. Só o hash é persistido; a chave em claro nunca volta ao banco.
    previous_key_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    previous_key_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("ix_service_cred_tenant_status", "tenant_id", "status"),)
