"""Auth QR Challenge Persistence Repository — SQLAlchemy implementation.

Persiste os desafios de vinculação QR Code do Driver App.

Invariantes:

* o segredo original **nunca** é gravado — apenas ``code_hash`` (SHA-256);
* o consumo é atômico no banco (``UPDATE ... WHERE status='PENDING'``), de modo
  que duas requisições concorrentes não consigam consumir o mesmo desafio;
* toda consulta de escrita é escopada por ``tenant_id`` quando o chamador é
  administrativo, impedindo vazamento entre tenants.
"""

from datetime import datetime, timedelta
from typing import List, Optional, Tuple, cast

from sqlalchemy import update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.infrastructure.repositories.auth_model import AuthQrChallengeModel


class SQLAlchemyQrChallengeRepository:
    """Repository for QR Code binding challenges."""

    def __init__(self, db: Session):
        self.db = db

    # ── leitura ──────────────────────────────────────────────

    def get_by_challenge_id(self, challenge_id: str) -> Optional[AuthQrChallengeModel]:
        return (
            self.db.query(AuthQrChallengeModel)
            .filter(AuthQrChallengeModel.challenge_id == challenge_id)
            .first()
        )

    def get_by_code_hash(self, code_hash: str) -> Optional[AuthQrChallengeModel]:
        return (
            self.db.query(AuthQrChallengeModel)
            .filter(AuthQrChallengeModel.code_hash == code_hash)
            .first()
        )

    def get_active_for_tenant(self, tenant_id: str, now: Optional[datetime] = None) -> List[AuthQrChallengeModel]:
        reference = now or datetime.utcnow()
        return (
            self.db.query(AuthQrChallengeModel)
            .filter(
                AuthQrChallengeModel.tenant_id == tenant_id,
                AuthQrChallengeModel.status == "PENDING",
                AuthQrChallengeModel.expires_at > reference,
            )
            .order_by(AuthQrChallengeModel.created_at.desc())
            .all()
        )

    def count_recent_for_driver(
        self,
        tenant_id: str,
        driver_id: str,
        window_seconds: int = 60,
        now: Optional[datetime] = None,
    ) -> int:
        """Quantos desafios foram criados para o entregador na janela recente.

        Usado pelo serviço para conter geração excessiva (anti-flood).
        """
        reference = now or datetime.utcnow()
        since = reference - timedelta(seconds=window_seconds)
        return (
            self.db.query(AuthQrChallengeModel)
            .filter(
                AuthQrChallengeModel.tenant_id == tenant_id,
                AuthQrChallengeModel.driver_id == driver_id,
                AuthQrChallengeModel.created_at >= since,
            )
            .count()
        )

    # ── escrita ──────────────────────────────────────────────

    def create(
        self,
        code_hash: str,
        tenant_id: str,
        user_id: str,
        driver_id: str,
        expires_at: Optional[datetime] = None,
        challenge_id: Optional[str] = None,
    ) -> AuthQrChallengeModel:
        model = AuthQrChallengeModel(
            code_hash=code_hash,
            tenant_id=tenant_id,
            user_id=user_id,
            driver_id=driver_id,
            status="PENDING",
            expires_at=expires_at or (datetime.utcnow() + timedelta(minutes=2)),
        )
        if challenge_id:
            model.challenge_id = challenge_id
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def consume_atomic(
        self,
        challenge_id: str,
        device_name: str = "",
        app_installation_id: str = "",
    ) -> Tuple[Optional[AuthQrChallengeModel], bool]:
        """Marca o desafio como CONSUMED de forma atômica.

        O ``UPDATE`` condicional é a única barreira necessária: só a transação
        que encontrar ``status='PENDING'`` e ``expires_at > now`` altera a linha.
        As demais recebem ``rowcount == 0``.

        Devolve ``(desafio, sucesso)``. Em falha o desafio é devolvido (quando
        existe) para que o chamador possa distinguir expirado / consumido /
        revogado sem revelar nada ao cliente.
        """
        now = datetime.utcnow()
        stmt = (
            update(AuthQrChallengeModel)
            .where(
                AuthQrChallengeModel.challenge_id == challenge_id,
                AuthQrChallengeModel.status == "PENDING",
                AuthQrChallengeModel.expires_at > now,
            )
            .values(
                status="CONSUMED",
                consumed_at=now,
                device_name=device_name or None,
                app_installation_id=app_installation_id or None,
            )
            .execution_options(synchronize_session=False)
        )
        result = self.db.execute(stmt)
        self.db.commit()

        if cast(CursorResult, result).rowcount == 1:
            return self.get_by_challenge_id(challenge_id), True

        existing = self.get_by_challenge_id(challenge_id)
        if existing is not None and existing.is_expired(now) and existing.status == "PENDING":
            # Expiração preguiçosa: registra o estado final sem consumir.
            existing.status = "EXPIRED"
            self.db.commit()
        return existing, False

    def attach_session(self, challenge_id: str, session_id: str) -> None:
        """Vincula a sessão emitida ao desafio já consumido."""
        self.db.execute(
            update(AuthQrChallengeModel)
            .where(AuthQrChallengeModel.challenge_id == challenge_id)
            .values(consumed_by_session_id=session_id)
            .execution_options(synchronize_session=False)
        )
        self.db.commit()

    def release_claim(self, challenge_id: str) -> None:
        """Devolve o desafio para PENDING quando a emissão de sessão falhou.

        Sem isso, uma falha transitória ao criar a sessão deixaria o QR
        queimado sem entregador autenticado.
        """
        self.db.execute(
            update(AuthQrChallengeModel)
            .where(
                AuthQrChallengeModel.challenge_id == challenge_id,
                AuthQrChallengeModel.status == "CONSUMED",
                AuthQrChallengeModel.consumed_by_session_id.is_(None),
            )
            .values(status="PENDING", consumed_at=None, device_name=None, app_installation_id=None)
            .execution_options(synchronize_session=False)
        )
        self.db.commit()

    def revoke(self, challenge_id: str, tenant_id: str) -> bool:
        """Cancela um desafio pendente do tenant. Não toca em desafio consumido."""
        now = datetime.utcnow()
        result = self.db.execute(
            update(AuthQrChallengeModel)
            .where(
                AuthQrChallengeModel.challenge_id == challenge_id,
                AuthQrChallengeModel.tenant_id == tenant_id,
                AuthQrChallengeModel.status == "PENDING",
            )
            .values(status="REVOKED", revoked_at=now)
            .execution_options(synchronize_session=False)
        )
        self.db.commit()
        return cast(CursorResult, result).rowcount == 1

    def list_for_driver(self, driver_id: str) -> List[AuthQrChallengeModel]:
        return (
            self.db.query(AuthQrChallengeModel)
            .filter(AuthQrChallengeModel.driver_id == driver_id)
            .order_by(AuthQrChallengeModel.created_at.desc())
            .all()
        )
