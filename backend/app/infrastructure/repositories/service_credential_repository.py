"""Repositório de `service_credentials` — resolução autoritativa chave → serviço/tenant.

É a única porta pela qual o backend descobre (a) qual serviço interno está
chamando, (b) a qual empresa ele pertence e (c) quais operações ele alcança.
Toda autenticação de serviço que NÃO é o gateway WhatsApp passa por
`resolve_credential`.

Nenhum método aqui aceita `tenant_id` vindo do chamador: o tenant é lido da
linha registrada. `register`/`rotate_key`/`revoke` são operações de
administração (boot/teste), nunca expostas ao próprio serviço.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from app.domain.security.service_credential import (
    ServiceCredential,
    ServiceCredentialStatus,
    ensure_known_scopes,
    format_scopes,
    generate_service_key,
    hash_service_key,
    key_prefix,
    parse_scopes,
    verify_service_key,
)
from app.infrastructure.repositories.service_credential_model import ServiceCredentialModel


class SQLAlchemyServiceCredentialRepository:
    def __init__(self, db: Session):
        self.db = db

    # ── Conversão ─────────────────────────────────────────

    def _to_entity(self, model: ServiceCredentialModel) -> ServiceCredential:
        return ServiceCredential(
            name=model.name,
            tenant_id=model.tenant_id,
            scopes=parse_scopes(model.scopes),
            status=ServiceCredentialStatus(model.status)
            if model.status in {s.value for s in ServiceCredentialStatus}
            else ServiceCredentialStatus.REVOKED,
            key_hash=model.key_hash,
            key_prefix=model.key_prefix or "",
            persisted_id=model.id,
            created_at=model.created_at,
            updated_at=model.updated_at,
            revoked_at=model.revoked_at,
            previous_key_expires_at=model.previous_key_expires_at,
        )

    # ── Leitura ───────────────────────────────────────────

    def find_by_name(self, name: str) -> Optional[ServiceCredential]:
        if not name:
            return None
        model = self.db.query(ServiceCredentialModel).filter(ServiceCredentialModel.name == name).first()
        return self._to_entity(model) if model else None

    def list_by_tenant(self, tenant_id: str, include_revoked: bool = False) -> List[ServiceCredential]:
        query = self.db.query(ServiceCredentialModel).filter(ServiceCredentialModel.tenant_id == tenant_id)
        if not include_revoked:
            query = query.filter(ServiceCredentialModel.status == ServiceCredentialStatus.ACTIVE.value)
        return [self._to_entity(m) for m in query.order_by(ServiceCredentialModel.name).all()]

    # ── Autenticação ──────────────────────────────────────

    def resolve_credential(self, presented_key: Optional[str]) -> Tuple[Optional[ServiceCredential], str]:
        """Resolve a identidade a partir do segredo apresentado.

        A chave é o identificador: ela tem 256 bits de entropia e é única no
        banco (índice em `key_hash`), então o chamador não precisa declarar
        QUAL serviço é — e não pode declarar um que não seja o dele.

        Devolve `(credencial, motivo)`; `None` significa recusa e o motivo é
        estável para log/métrica, sem chave nem hash.
        """
        if not presented_key:
            return None, "missing_credential"
        presented_hash = hash_service_key(presented_key)
        model = (
            self.db.query(ServiceCredentialModel)
            .filter(ServiceCredentialModel.key_hash == presented_hash)
            .first()
        )
        matched_previous = False
        if model is None:
            # Janela de transição: a chave anterior continua válida somente
            # até `previous_key_expires_at`. Vencida, o filtro não a encontra
            # e a recusa é a mesma de uma chave desconhecida.
            model = (
                self.db.query(ServiceCredentialModel)
                .filter(
                    ServiceCredentialModel.previous_key_hash == presented_hash,
                    ServiceCredentialModel.previous_key_expires_at.isnot(None),
                    ServiceCredentialModel.previous_key_expires_at > datetime.utcnow(),
                )
                .first()
            )
            matched_previous = model is not None
        if model is None:
            return None, "credential_not_found"
        credential = self._to_entity(model)
        # Defesa em profundidade: confirma em tempo constante mesmo que a
        # consulta por hash tenha achado (evita depender só do índice).
        expected_hash = (
            model.previous_key_hash if matched_previous else credential.key_hash
        )
        if not verify_service_key(presented_key, expected_hash):
            return None, "invalid_credential"
        if not credential.is_active:
            return None, "credential_revoked"
        return credential, "ok"

    # ── Administração ─────────────────────────────────────

    def register(
        self,
        name: str,
        tenant_id: str,
        scopes: Sequence[str],
        service_key: Optional[str] = None,
    ) -> Tuple[ServiceCredential, str]:
        """Cria a credencial e devolve `(credencial, chave_em_claro)`.

        A chave em claro é devolvida **uma única vez** (boot/teste/rotação).
        Escopo desconhecido é recusado: cadastro não pode criar privilégio.
        """
        if not name or not tenant_id:
            raise ValueError("name e tenant_id são obrigatórios")
        known = ensure_known_scopes(scopes)
        if self.find_by_name(name) is not None:
            raise ValueError(f"credencial de serviço '{name}' já existe")

        key = service_key or generate_service_key()
        model = ServiceCredentialModel(
            name=name,
            tenant_id=tenant_id,
            scopes=format_scopes(known),
            status=ServiceCredentialStatus.ACTIVE.value,
            key_hash=hash_service_key(key),
            key_prefix=key_prefix(key),
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model), key

    def rotate_key(
        self,
        name: str,
        new_key: Optional[str] = None,
        grace_minutes: int = 0,
    ) -> Tuple[ServiceCredential, str]:
        """Troca o segredo. Sem `grace_minutes`, a chave anterior cai na hora.

        Com janela de transição, o hash ANTERIOR fica registrado por tempo
        limitado (`previous_key_expires_at`) para o componente autorizado
        receber a chave nova sem 401. Passado o prazo, o hash anterior deixa
        de autenticar — a credencial não fica com dois segredos ativos
        indefinidamente.
        """
        model = self.db.query(ServiceCredentialModel).filter(ServiceCredentialModel.name == name).first()
        if model is None:
            raise ValueError(f"credencial de serviço '{name}' não existe")
        if grace_minutes < 0:
            raise ValueError("grace_minutes não pode ser negativo")
        key = new_key or generate_service_key()
        now = datetime.utcnow()
        if grace_minutes > 0:
            model.previous_key_hash = model.key_hash
            model.previous_key_expires_at = now + timedelta(minutes=grace_minutes)
        else:
            model.previous_key_hash = None
            model.previous_key_expires_at = None
        model.key_hash = hash_service_key(key)
        model.key_prefix = key_prefix(key)
        model.updated_at = now
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model), key

    def revoke(self, name: str) -> ServiceCredential:
        """Revoga: chamadas seguintes são recusadas antes de comparar a chave."""
        model = self.db.query(ServiceCredentialModel).filter(ServiceCredentialModel.name == name).first()
        if model is None:
            raise ValueError(f"credencial de serviço '{name}' não existe")
        now = datetime.utcnow()
        model.status = ServiceCredentialStatus.REVOKED.value
        model.revoked_at = now
        model.updated_at = now
        # Revogação encerra a janela de transição: a chave anterior também cai.
        model.previous_key_hash = None
        model.previous_key_expires_at = None
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model)


def get_service_credential_repository(db: Session) -> SQLAlchemyServiceCredentialRepository:
    return SQLAlchemyServiceCredentialRepository(db)
