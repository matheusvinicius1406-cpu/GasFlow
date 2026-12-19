"""QR Code Challenge Service — vinculação de dispositivo do Driver App (D2).

Fluxo:

1. Um administrador autenticado gera um desafio para um entregador do próprio
   tenant (``POST /auth/challenge/generate``). O segredo é devolvido **uma única
   vez**, embutido no payload do QR Code.
2. O app do entregador lê o QR e chama ``POST /auth/challenge/consume``. O
   backend valida o segredo, consome o desafio de forma atômica e emite a
   sessão do usuário vinculado àquele entregador — sem senha.

Invariantes de segurança:

* o segredo nunca é persistido nem logado — apenas ``SHA-256`` (hex);
* o tenant do desafio é imutável; o cliente nunca o informa;
* consumo é atômico no banco (``UPDATE ... WHERE status='PENDING'``), então
  duas leituras concorrentes do mesmo QR não geram duas sessões;
* o desafio expira em 120 s e é de uso único;
* a sessão só é emitida se o usuário continuar ACTIVE, com membership no
  tenant exato e role ``DRIVER`` (revalidado no momento do consumo).
"""

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

from app.domain.security.models import RateLimiter
from app.infrastructure.repositories.auth_model import (
    AuthMembershipModel,
    AuthQrChallengeModel,
    AuthRoleModel,
    AuthUserModel,
)
from app.infrastructure.repositories.auth_repository import SQLAlchemyTenantRepository
from app.infrastructure.repositories.delivery_model import DeliveryDriverModel
from app.infrastructure.repositories.qr_challenge_repository import (
    SQLAlchemyQrChallengeRepository,
)

logger = logging.getLogger("gasflow.security.qr")

# Resposta única do endpoint público de consumo: nunca revela se o desafio
# existe, se o segredo está errado ou se expirou (evita oráculo).
_GENERIC_ERROR = "Invalid or expired challenge"


class QrChallengeError(ValueError):
    """Erro de negócio do fluxo QR.

    A mensagem é segura para devolver ao cliente autenticado que a originou
    (administrador gerando o desafio). O caminho público de consumo **não**
    repassa estas mensagens: lá a resposta é sempre genérica.
    """


class QrChallengeService:
    """Geração, consulta e consumo de desafios de vinculação QR Code."""

    PAYLOAD_PREFIX = "GASFLOW_DRIVER_PAIR_V1"
    TTL_SECONDS = 120
    MAX_CHALLENGES_PER_WINDOW = 5
    WINDOW_SECONDS = 60
    MAX_CONSUME_PER_IP = 10
    CONSUME_WINDOW_SECONDS = 60

    # Rate limit em memória, por processo. Defesa em profundidade: a barreira
    # real é o segredo de 256 bits + consumo atômico.
    _consume_limiter = RateLimiter()

    def __init__(self, db: Session, auth_service: Any = None):
        self.db = db
        self.repo = SQLAlchemyQrChallengeRepository(db)
        # Injetado pelo endpoint (``get_auth_service``) para reaproveitar a
        # sessão/singleton do processo; testes podem passar um duplo.
        self._auth_service = auth_service

    # ── geração (admin) ─────────────────────────────────────

    def generate_challenge(
        self,
        admin_user_id: str,
        tenant_id: str,
        driver_id: str,
    ) -> Tuple[str, AuthQrChallengeModel]:
        """Cria um desafio PENDING e devolve ``(segredo, modelo)``.

        O segredo só existe nesta resposta: o banco guarda apenas o hash.
        Levanta :class:`QrChallengeError` com mensagem específica (o chamador é
        um administrador autorizado do tenant).
        """
        tenant_id = (tenant_id or "").strip()
        driver_id = (driver_id or "").strip()
        if not tenant_id or not driver_id:
            raise QrChallengeError("Tenant and driver are required")

        if not self._admin_can_manage(admin_user_id, tenant_id):
            raise QrChallengeError("Administrator not authorized for this tenant")

        if not self.db.query(AuthUserModel.id).filter(AuthUserModel.id == admin_user_id).first():
            raise QrChallengeError("Administrator not found")

        tenant = SQLAlchemyTenantRepository(self.db).get_by_tenant_id(tenant_id)
        if not tenant:
            raise QrChallengeError("Tenant not found")

        driver = (
            self.db.query(DeliveryDriverModel)
            .filter(
                DeliveryDriverModel.tenant_id == tenant_id,
                DeliveryDriverModel.codigo == driver_id,
            )
            .first()
        )
        if not driver:
            raise QrChallengeError("Driver not found")
        if driver.ativo is False:
            raise QrChallengeError("Driver is inactive")

        # Só faz sentido emitir QR para quem tem conta de acesso vinculada.
        if not self._resolve_driver_user(driver_id, tenant_id):
            raise QrChallengeError("Driver has no active user account in this tenant")

        recent = self.repo.count_recent_for_driver(
            tenant_id=tenant_id,
            driver_id=driver_id,
            window_seconds=self.WINDOW_SECONDS,
        )
        if recent >= self.MAX_CHALLENGES_PER_WINDOW:
            raise QrChallengeError("Too many challenges for this driver. Try again later.")

        secret = secrets.token_hex(32)  # 256 bits de entropia
        challenge = self.repo.create(
            code_hash=self._hash_code(secret),
            tenant_id=tenant_id,
            user_id=admin_user_id,
            driver_id=driver_id,
            expires_at=datetime.utcnow() + timedelta(seconds=self.TTL_SECONDS),
        )
        logger.info(
            "qr.challenge.created challenge_id=%s tenant=%s driver=%s admin=%s",
            challenge.challenge_id,
            tenant_id,
            driver_id,
            admin_user_id,
        )
        return secret, challenge

    # ── leitura (admin) ─────────────────────────────────────

    def get_challenge_by_id(self, challenge_id: str) -> Optional[AuthQrChallengeModel]:
        if not challenge_id:
            return None
        challenge = self.repo.get_by_challenge_id(challenge_id)
        if challenge is None:
            return None
        # Expiração preguiçosa: reflete o estado real mesmo sem cron.
        if challenge.status == "PENDING" and challenge.is_expired():
            challenge.status = "EXPIRED"
            self.db.commit()
        return challenge

    def revoke_challenge(self, challenge_id: str, tenant_id: str) -> bool:
        """Revoga um desafio PENDING do tenant. Consumido/expirado não muda."""
        if not challenge_id or not tenant_id:
            return False
        return self.repo.revoke(challenge_id, tenant_id)

    # ── consumo (público, com rate limit) ───────────────────

    def consume_challenge(
        self,
        qr_payload: str,
        device_name: str = "",
        app_installation_id: str = "",
        ip_address: str = "",
        user_agent: str = "",
    ) -> Dict[str, Any]:
        """Valida e consome o desafio, emitindo a sessão do entregador.

        Retorno sempre genérico em caso de falha — o endpoint é público e não
        pode virar oráculo de existência/estado de desafios.
        """
        origin_key = hashlib.sha256((ip_address or "unknown").encode("utf-8")).hexdigest()[:16]
        if not self._consume_limiter.check(
            f"qr:consume:ip:{origin_key}", self.MAX_CONSUME_PER_IP, self.CONSUME_WINDOW_SECONDS
        ):
            return {"success": False, "error": "Too many attempts. Try again later."}

        challenge, rejection = self._load_pending_challenge(qr_payload, ip_address, user_agent)
        if rejection is not None:
            return rejection
        assert challenge is not None  # estreita o tipo para o mypy
        challenge_id = challenge.challenge_id

        consumed, ok = self.repo.consume_atomic(
            challenge_id=challenge_id,
            device_name=device_name,
            app_installation_id=app_installation_id,
        )
        if not ok or consumed is None:
            return {"success": False, "error": _GENERIC_ERROR}

        user = self._resolve_driver_user(consumed.driver_id, consumed.tenant_id)
        if user is None:
            # Entregador perdeu a conta/role entre a geração e o consumo:
            # devolve o desafio ao estado PENDING para o admin reemitir.
            self.repo.release_claim(challenge_id)
            return {"success": False, "error": _GENERIC_ERROR}

        from app.application.security.auth_service import AuthService

        auth_service = self._auth_service or AuthService(self.db)

        try:
            result = auth_service.issue_session_for_driver(
                user.id,
                consumed.tenant_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        except Exception:
            logger.exception("qr.challenge.session_error challenge_id=%s", challenge_id)
            self.repo.release_claim(challenge_id)
            return {"success": False, "error": "Session could not be issued"}

        if not result:
            self.repo.release_claim(challenge_id)
            return {"success": False, "error": _GENERIC_ERROR}

        self.repo.attach_session(challenge_id, result["session_id"])
        logger.info(
            "qr.challenge.consumed challenge_id=%s tenant=%s driver=%s session=%s",
            challenge_id,
            consumed.tenant_id,
            consumed.driver_id,
            result["session_id"],
        )
        return {
            "success": True,
            "access_token": result["access_token"],
            "refresh_token": result["refresh_token"],
            "token_type": result["token_type"],
            "expires_in": result["expires_in"],
            "user": result["user"],
            "tenant_id": result["tenant_id"],
            "role": result["role"],
            "expires_at": result["expires_at"],
            "relay_driver_token": result.get("relay_driver_token"),
        }

    # ── helpers ─────────────────────────────────────────────

    def _load_pending_challenge(
        self, qr_payload: str, ip_address: str, user_agent: str
    ) -> Tuple[Optional[AuthQrChallengeModel], Optional[Dict[str, Any]]]:
        """Parse do payload + validação do segredo e do estado do desafio.

        Devolve ``(challenge, None)`` quando o desafio pode ser consumido ou
        ``(None, resposta)`` em qualquer falha. Extraído de
        ``consume_challenge`` para manter a complexidade ciclomática do
        caminho público dentro do limite do lint (C901).
        """
        parsed = self._parse_payload(qr_payload)
        if parsed is None:
            return None, {"success": False, "error": _GENERIC_ERROR}
        challenge_id, secret = parsed

        challenge = self.repo.get_by_challenge_id(challenge_id)
        if challenge is None:
            return None, {"success": False, "error": _GENERIC_ERROR}

        expected = self._hash_code(secret)
        if not hmac.compare_digest(expected, challenge.code_hash or ""):
            self._audit(
                challenge.user_id,
                challenge.tenant_id,
                "AUTH_FAILURE",
                result="QR_BAD_SECRET",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"challenge_id": challenge_id},
            )
            return None, {"success": False, "error": _GENERIC_ERROR}

        if challenge.status != "PENDING" or challenge.is_expired():
            # Não consome nem revela o estado exato. A transição para EXPIRED
            # é higiene de estado — o cliente recebe a mesma resposta genérica.
            if challenge.status == "PENDING":
                challenge.status = "EXPIRED"
                self.db.commit()
            return None, {"success": False, "error": _GENERIC_ERROR}

        return challenge, None

    def _parse_payload(self, payload: str) -> Optional[Tuple[str, str]]:
        """``GASFLOW_DRIVER_PAIR_V1:<challenge_id>:<64 hex>`` — estrito."""
        if not payload or len(payload) > 200:
            return None
        parts = payload.split(":")
        if len(parts) != 3:
            return None
        prefix, challenge_id, secret = parts
        if prefix != self.PAYLOAD_PREFIX:
            return None
        if not challenge_id or len(challenge_id) > 64:
            return None
        if len(secret) != 64 or any(c not in "0123456789abcdef" for c in secret):
            return None
        return challenge_id, secret

    def _hash_code(self, code: str) -> str:
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    def _admin_can_manage(self, user_id: str, tenant_id: str) -> bool:
        """ADMIN do tenant ou SYSTEM de plataforma (mesma regra do endpoint)."""
        if not user_id:
            return False
        user = self.db.query(AuthUserModel).filter(AuthUserModel.id == user_id).first()
        if not user or user.status != "ACTIVE":
            return False

        membership = (
            self.db.query(AuthMembershipModel)
            .filter(
                AuthMembershipModel.user_id == user_id,
                AuthMembershipModel.tenant_id == tenant_id,
            )
            .first()
        )
        role_id = membership.role_id if membership else getattr(user, "role_id", None)
        if not role_id:
            return False
        role = self.db.query(AuthRoleModel).filter(AuthRoleModel.id == role_id).first()
        if not role:
            return False
        return role.system_role in ("ADMIN", "SYSTEM")

    def _resolve_driver_user(self, driver_id: str, tenant_id: str) -> Optional[AuthUserModel]:
        """Usuário ACTIVE com ``driver_id`` vinculado e membership no tenant."""
        if not driver_id or not tenant_id:
            return None
        user = (
            self.db.query(AuthUserModel)
            .join(AuthMembershipModel, AuthMembershipModel.user_id == AuthUserModel.id)
            .filter(
                AuthUserModel.driver_id == driver_id,
                AuthUserModel.status == "ACTIVE",
                AuthMembershipModel.tenant_id == tenant_id,
            )
            .first()
        )
        if not user:
            return None
        membership = (
            self.db.query(AuthMembershipModel)
            .filter(
                AuthMembershipModel.user_id == user.id,
                AuthMembershipModel.tenant_id == tenant_id,
            )
            .first()
        )
        if not membership:
            return None
        role = self.db.query(AuthRoleModel).filter(AuthRoleModel.id == membership.role_id).first()
        if not role or role.system_role != "DRIVER":
            return None
        return user

    def _audit(
        self,
        actor_id: str,
        tenant_id: str,
        action: str,
        *,
        result: str,
        ip_address: str = "",
        user_agent: str = "",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository

        try:
            SQLAlchemyAuditRepository(self.db).create(
                actor_id=actor_id or "",
                tenant_id=tenant_id or "",
                action=action,
                result=result,
                resource="auth_qr_challenge",
                ip_address=ip_address,
                user_agent=user_agent,
                details=details or {},
                platform="mobile",
            )
        except Exception:  # auditoria nunca derruba o fluxo principal
            logger.exception("qr.challenge.audit_failed")
