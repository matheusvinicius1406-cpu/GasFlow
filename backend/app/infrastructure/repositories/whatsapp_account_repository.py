"""Repositório das contas WhatsApp — resolução autoritativa conta → tenant.

Este repositório é a única porta pela qual o backend descobre a qual empresa
pertence uma sessão do gateway. Toda a autenticação de serviço (X-GasFlow-Key)
passa por `resolve_credential`, e é por isso que a resolução é centralizada
aqui: se houver um segundo caminho que derive tenant sem credencial, o
isolamento deixa de valer.
"""

from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.domain.whatsapp.account import (
    WhatsAppAccount,
    WhatsAppAccountStatus,
    generate_service_key,
    hash_service_key,
    key_prefix,
    verify_service_key,
)
from app.infrastructure.repositories.whatsapp_model import WhatsAppAccountModel


class SQLAlchemyWhatsAppAccountRepository:
    """Acesso a `whatsapp_accounts`.

    Não usa `TenantMixin` de propósito: a busca por credencial precisa localizar
    a conta **antes** de existir tenant no contexto — é justamente essa busca
    que descobre o tenant. As consultas escopadas por tenant têm o `tenant_id`
    explícito no nome do método.
    """

    def __init__(self, db: Session):
        self.db = db

    # ── Conversão ─────────────────────────────────────────

    def _to_entity(self, model: WhatsAppAccountModel) -> WhatsAppAccount:
        return WhatsAppAccount(
            account_id=model.account_id,
            tenant_id=model.tenant_id,
            label=model.label or "",
            status=WhatsAppAccountStatus(model.status)
            if model.status in {s.value for s in WhatsAppAccountStatus}
            else WhatsAppAccountStatus.REVOKED,
            phone_number=model.phone_number,
            key_hash=model.key_hash,
            key_prefix=model.key_prefix or "",
            persisted_id=model.id,
            created_at=model.created_at,
            updated_at=model.updated_at,
            revoked_at=model.revoked_at,
        )

    # ── Leitura ───────────────────────────────────────────

    def find_by_account_id(self, account_id: str) -> Optional[WhatsAppAccount]:
        if not account_id:
            return None
        model = self.db.query(WhatsAppAccountModel).filter(WhatsAppAccountModel.account_id == account_id).first()
        return self._to_entity(model) if model else None

    def list_by_tenant(self, tenant_id: str, include_revoked: bool = False) -> List[WhatsAppAccount]:
        query = self.db.query(WhatsAppAccountModel).filter(WhatsAppAccountModel.tenant_id == tenant_id)
        if not include_revoked:
            query = query.filter(WhatsAppAccountModel.status == WhatsAppAccountStatus.ACTIVE.value)
        return [self._to_entity(m) for m in query.order_by(WhatsAppAccountModel.account_id).all()]

    def account_ids_for_tenant(self, tenant_id: str) -> List[str]:
        """IDs de conta que pertencem ao tenant — usado para filtrar o proxy."""
        return [a.account_id for a in self.list_by_tenant(tenant_id, include_revoked=True)]

    # ── Autenticação ──────────────────────────────────────

    def resolve_credential(
        self, account_id: str, presented_key: Optional[str]
    ) -> Tuple[Optional[WhatsAppAccount], str]:
        """Resolve (conta, tenant) a partir de uma credencial apresentada.

        Devolve `(conta, motivo)`. `conta is None` significa recusa, e `motivo`
        é estável o bastante para métrica/log — nunca contém a chave nem o
        hash. A ordem das checagens importa:

        1. conta inexistente → recusa;
        2. conta revogada → recusa (rotação/revogação têm efeito imediato);
        3. credencial inválida → recusa.
        """
        account = self.find_by_account_id(account_id)
        if account is None:
            return None, "account_not_found"
        if not account.is_active:
            return None, "account_revoked"
        if not verify_service_key(presented_key, account.key_hash):
            return None, "invalid_credential"
        return account, "ok"

    # ── Escrita ───────────────────────────────────────────

    def register(
        self,
        account_id: str,
        tenant_id: str,
        label: str = "",
        phone_number: Optional[str] = None,
        service_key: Optional[str] = None,
    ) -> Tuple[WhatsAppAccount, str]:
        """Cria a conta e devolve `(conta, chave_em_claro)`.

        A chave em claro é devolvida **uma única vez** — só existe aqui e no
        ambiente do gateway. Se `service_key` for informada (ex.: migração do
        deploy single-tenant), é usada em vez de gerar uma nova.
        """
        if not account_id or not tenant_id:
            raise ValueError("account_id e tenant_id são obrigatórios")

        existing = self.find_by_account_id(account_id)
        if existing is not None:
            raise ValueError(f"conta WhatsApp '{account_id}' já existe")

        key = service_key or generate_service_key()
        model = WhatsAppAccountModel(
            account_id=account_id,
            tenant_id=tenant_id,
            label=label or None,
            status=WhatsAppAccountStatus.ACTIVE.value,
            phone_number=phone_number,
            key_hash=hash_service_key(key),
            key_prefix=key_prefix(key),
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model), key

    def rotate_key(self, account_id: str, new_key: Optional[str] = None) -> Tuple[WhatsAppAccount, str]:
        """Troca a credencial da conta. A chave anterior deixa de valer na hora."""
        model = self.db.query(WhatsAppAccountModel).filter(WhatsAppAccountModel.account_id == account_id).first()
        if model is None:
            raise ValueError(f"conta WhatsApp '{account_id}' não existe")
        key = new_key or generate_service_key()
        model.key_hash = hash_service_key(key)
        model.key_prefix = key_prefix(key)
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model), key

    def revoke(self, account_id: str) -> WhatsAppAccount:
        """Revoga a conta. Chamadas seguintes são recusadas antes de checar a chave."""
        model = self.db.query(WhatsAppAccountModel).filter(WhatsAppAccountModel.account_id == account_id).first()
        if model is None:
            raise ValueError(f"conta WhatsApp '{account_id}' não existe")
        model.status = WhatsAppAccountStatus.REVOKED.value
        model.revoked_at = datetime.utcnow()
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model)

    def update_phone(self, account_id: str, phone_number: Optional[str]) -> None:
        """Registra o número pareado (informativo; não autoriza nada)."""
        model = self.db.query(WhatsAppAccountModel).filter(WhatsAppAccountModel.account_id == account_id).first()
        if model is None:
            return
        model.phone_number = phone_number
        model.updated_at = datetime.utcnow()
        self.db.commit()


def get_account_repository(db: Session) -> SQLAlchemyWhatsAppAccountRepository:
    return SQLAlchemyWhatsAppAccountRepository(db)
