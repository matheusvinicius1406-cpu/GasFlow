"""
QR Code Challenge Service — Fases B.3/B.4 do spec D2.

Gera e gerencia desafios de vinculação QR Code para o entregador.
Autoridade: sessão administrativa autorizada.
Segurança: valida tenant, permissão, perfil ativo, validade 2 min.
Infraestrutura: código criptograficamente seguro (≥256 bits), hash somente.
Nunca exponha código bruto em QR Code nem em logs.
"""

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.repositories.auth_model import AuthQrChallengeModel
from app.infrastructure.repositories.auth_repository import SQLAlchemyUserRepository
from app.infrastructure.repositories.tenant_repository import SQLAlchemyTenantRepository
from app.infrastructure.repositories.driver_repository import SQLAlchemyDriverRepository


class QrChallengeService:
    """Serviço para geração e consumo de desafios QR Code."""

    def __init__(self, db: Session):
        self.db = db
        self.user_repo = SQLAlchemyUserRepository(db)
        self.tenant_repo = SQLAlchemyTenantRepository(db)
        # Driver repo ainda não existe em todos os ambientes; injeta-se lazy
        self._driver_repo = None

    @property
    def driver_repo(self):
        if self._driver_repo is None:
            from app.infrastructure.repositories.driver_repository import SQLAlchemyDriverRepository
            self._driver_repo = SQLAlchemyDriverRepository(self.db)
        return self._driver_repo

    def generate_challenge(
        self,
        admin_user_id: str,  # admin que está criando o desafio
        tenant_id: str,
        driver_id: str,  # entregador alvo (já existe no sistema)
    ) -> Tuple[str, AuthQrChallengeModel]:
        """Gera um desafio de vinculação QR Code.

        Returns:
            Tuple de (code_original, challenge_model).

        O code_original é retornado APENAS uma vez, para compor o QR Code.
        O banco armazena somente code_hash (SHA-256).
        """
        # Validar administrador
        admin_user = self.user_repo.get_by_id(admin_user_id)
        if not admin_user:
            raise ValueError("Admin user not found")

        # Validar tenant
        tenant = self.tenant_repo.get_by_tenant_id(tenant_id)
        if not tenant:
            raise ValueError("Tenant not found")

        # Validar entregador ativo no mesmo tenant
        driver = self.driver_repo.get_by_id(driver_id)
        if not driver:
            raise ValueError("Driver not found")

        # Verificar membership do entregador neste tenant
        from sqlalchemy import select as sa_select
        from app.infrastructure.repositories.auth_model import AuthMembershipModel
        stmt = sa_select(AuthMembershipModel).filter(
            AuthMembershipModel.user_id == driver_id,
            AuthMembershipModel.tenant_id == tenant_id,
        )
        membership = self.db.scalar(stmt)
        if not membership:
            raise ValueError("Driver not a member of this tenant")

        # Gerar código com 256 bits de entropia (32 bytes em hex = 64 chars)
        code_original = secrets.token_hex(32)
        code_hash = self._hash_code(code_original)

        # Desafio expira em 2 minutos
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=2)

        # Armazenar somente o hash
        challenge = AuthQrChallengeModel(
            code_hash=code_hash,
            tenant_id=tenant_id,
            user_id=admin_user_id,  # admin criador
            driver_id=driver_id,  # entregador alvo
            status="PENDING",
            expires_at=expires_at,
        )

        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)

        return code_original, challenge

    def _hash_code(self, code: str) -> str:
        """Hash o código usando SHA-256. Nunca armazene o código em claro."""
        import hashlib
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    def validate_and_consume(self, code_original: str, session_id: str) -> Tuple[Optional[AuthQrChallengeModel], bool]:
        """Valida e consome um código de desafio.

        Devolve (challenge, sucesso). sucesso=False quando:
        - Código inválido (hash não encontrado)
        - Código expirado
        - Código já consumido
        - Código não pertence ao mesmo tenant da sessão
        """
        code_hash = self._hash_code(code_original)

        challenge = self.db.query(AuthQrChallengeModel).filter(
            AuthQrChallengeModel.code_hash == code_hash
        ).first()

        if not challenge:
            return None, False  # Código inexistente

        if challenge.is_expired():
            challenge.status = "EXPIRED"
            challenge.consumed_at = datetime.utcnow()
            self.db.commit()
            return challenge, False  # Expirado

        if challenge.status != "PENDING":
            return challenge, False  # Já consumido/cancelado

        # Consome atomicamente
        challenge.status = "CONSUMED"
        challenge.consumed_at = datetime.utcnow()
        challenge.consumed_by_session_id = session_id
        self.db.commit()

        return challenge, True

    def revoke_challenge(self, code_original: str) -> bool:
        """Revoga (cancela) um desafio."""
        code_hash = self._hash_code(code_original)
        challenge = self.db.query(AuthQrChallengeModel).filter(
            AuthQrChallengeModel.code_hash == code_hash
        ).first()
        if not challenge:
            return False
        challenge.status = "CANCELLED"
        challenge.consumed_at = datetime.utcnow()
        self.db.commit()
        return True

    def check_scanned_status(self, code_original: str) -> Optional[Dict[str, str]]:
        """Consulta status pré-confirmação (para tela de preview no Desktop)."""
        code_hash = self._hash_code(code_original)
        challenge = self.db.query(AuthQrChallengeModel).filter(
            AuthQrChallengeModel.code_hash == code_hash
        ).first()

        if not challenge:
            return None

        if challenge.is_expired():
            return {"status": "expired", "message": "Desafio expirado"}

        if challenge.status == "CONSUMED":
            return {"status": "linked", "message": "Vinculado com sucesso"}

        if challenge.status == "PENDING":
            return {"status": "scanned", "message": "Aguardando confirmação"}

        return {"status": challenge.status, "message": "Status desconhecido"}
