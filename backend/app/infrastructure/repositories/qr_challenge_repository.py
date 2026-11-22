from datetime import datetime, timedelta
"""
Auth QR Challenge Persistence Repository — SQLAlchemy implementation.

Replaces in-memory challenge storage with database persistence.
Handles QR Code binding challenges: creation, validation, consumption, expiration.
"""

from typing import Optional, List, Dict, Tuple
from sqlalchemy.orm import Session

from app.infrastructure.repositories.auth_model import AuthQrChallengeModel


class SQLAlchemyQrChallengeRepository:
    """Repository for QR Code binding challenges."""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        code_hash: str,
        tenant_id: str,
        user_id: str,  # admin criador
        driver_id: Optional[str] = None,  # entregador alvo (pode ser None inicialmente)
    ) -> AuthQrChallengeModel:
        model = AuthQrChallengeModel(
            code_hash=code_hash,
            tenant_id=tenant_id,
            user_id=user_id,
            driver_id=driver_id,
            status="PENDING",
            expires_at=datetime.utcnow() + timedelta(minutes=2),
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def get_by_code_hash(self, code_hash: str) -> Optional[AuthQrChallengeModel]:
        return self.db.query(AuthQrChallengeModel).filter(AuthQrChallengeModel.code_hash == code_hash).first()

    def get_active_for_tenant(self, tenant_id: str) -> List[AuthQrChallengeModel]:
        return (
            self.db.query(AuthQrChallengeModel)
            .filter(
                AuthQrChallengeModel.tenant_id == tenant_id,
                AuthQrChallengeModel.status == "PENDING",
                AuthQrChallengeModel.expires_at > datetime.utcnow(),
            )
            .all()
        )

    def consume(self, code_hash: str, tenant_id: str) -> Tuple[Optional[AuthQrChallengeModel], bool]:
        """Consome atomicamente um desafio.

        Usa UPDATE ... WHERE status='PENDING' AND tenant_id=... para garantir
        que apenas uma requisição consiga marcar o desafio como CONSUMED.
        Devolve ``(desafio, sucesso)``. ``sucesso=False`` quando:
        - desafio já consumido
        - desafio expirado
        - desafio não pertence ao tenant correto
        - desafio já foi consumido por outra requisição
        """
        from sqlalchemy import update, and_

        now = datetime.utcnow()
        stmt = (
            update(AuthQrChallengeModel)
            .where(
                and_(
                    AuthQrChallengeModel.code_hash == code_hash,
                    AuthQrChallengeModel.tenant_id == tenant_id,
                    AuthQrChallengeModel.status == "PENDING",
                    AuthQrChallengeModel.expires_at > now,
                )
            )
            .values(status="CONSUMED", consumed_at=now)
            .returning(AuthQrChallengeModel)
        )
        result = self.db.execute(stmt)
        challenge = result.scalar_one_or_none()
        self.db.commit()

        if challenge is None:
            # Verificar se o desafio existe mas não era elegível
            existing = self.get_by_code_hash(code_hash)
            if existing:
                if existing.tenant_id != tenant_id:
                    return existing, False  # Cross-tenant
                if existing.is_expired():
                    return existing, False  # Expirado
                if existing.status != "PENDING":
                    return existing, False  # Já consumido
            return None, False  # Não existe

        return challenge, True

    def revoke(self, code_hash: str) -> bool:
        """Revoga (cancela) um desafio."""
        challenge = self.get_by_code_hash(code_hash)
        if not challenge:
            return False
        challenge.status = "CANCELLED"
        challenge.consumed_at = datetime.utcnow()
        self.db.commit()
        return True

    def list_for_driver(self, driver_id: str) -> List[AuthQrChallengeModel]:
        return (
            self.db.query(AuthQrChallengeModel)
            .filter(AuthQrChallengeModel.driver_id == driver_id)
            .order_by(AuthQrChallengeModel.created_at.desc())
            .all()
        )
