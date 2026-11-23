"""QR Challenge — vinculação de dispositivo do Driver App (D2).

Cobre as invariantes que sustentam o fluxo:

* geração administrativa escopada por tenant e por entregador;
* segredo de 256 bits nunca persistido (somente SHA-256);
* consumo de uso único e atômico;
* expiração de 120 s;
* emissão de sessão DRIVER sem senha, revalidando usuário/role;
* isolamento entre tenants e revogação.
"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.pool import StaticPool

from app.application.qr.challenge_service import QrChallengeError, QrChallengeService
from app.application.security.auth_service import AuthService
from app.domain.security.models import SystemRole
from app.infrastructure.database.base import Base
from app.infrastructure.repositories.auth_model import AuthQrChallengeModel, AuthUserModel
from app.infrastructure.repositories.auth_repository import (
    SQLAlchemyMembershipRepository,
    SQLAlchemyRoleRepository,
    SQLAlchemyUserRepository,
)
from app.infrastructure.repositories.delivery_model import DeliveryDriverModel
from app.infrastructure.repositories.qr_challenge_repository import (
    SQLAlchemyQrChallengeRepository,
)

ADMIN_ID = "admin-001"  # semeado por AuthService._persist_defaults_to_db
PASSWORD = "test_password_123"


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = DBSession(bind=engine)
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def auth(db):
    # Construtor semeia tenant/roles/admin no banco de teste.
    return AuthService(db=db)


@pytest.fixture
def service(db, auth):
    # Espelha a injeção de produção (endpoint passa `get_auth_service`).
    return QrChallengeService(db, auth_service=auth)


@pytest.fixture(autouse=True)
def _reset_qr_limiter():
    """O rate limit de consumo é por processo: isola cada teste."""
    QrChallengeService._consume_limiter._buckets.clear()
    yield
    QrChallengeService._consume_limiter._buckets.clear()


def _role_id(db, name: str) -> str:
    role = SQLAlchemyRoleRepository(db).get_by_name(name)
    assert role is not None, f"role {name} não semeada"
    return role.id


def _make_driver(
    db,
    codigo: str = "DRV-001",
    tenant_id: str = "default",
    role_name: str = "DRIVER",
    username: str | None = None,
    active: bool = True,
    with_user: bool = True,
) -> str:
    """Cria entregador + conta de acesso vinculada (``auth_users.driver_id``)."""
    db.add(
        DeliveryDriverModel(
            tenant_id=tenant_id,
            codigo=codigo,
            nome=f"Entregador {codigo}",
            telefone="11999999999",
            ativo=active,
        )
    )
    db.commit()

    if not with_user:
        return codigo

    user_id = f"user-{codigo}"
    username = username or f"driver_{codigo}".lower().replace("-", "_")
    users = SQLAlchemyUserRepository(db)
    users.create(user_id=user_id, username=username, email=f"{username}@x.local", password_hash="")
    users.update(user_id, driver_id=codigo, status="ACTIVE" if active else "DISABLED")
    SQLAlchemyMembershipRepository(db).create(user_id, tenant_id, _role_id(db, role_name))
    return codigo


# ═══════════════════════════════════════════════════════════
# Geração
# ═══════════════════════════════════════════════════════════


class TestGenerate:
    def test_returns_secret_and_persists_only_hash(self, db, service):
        driver = _make_driver(db)

        secret, challenge = service.generate_challenge(ADMIN_ID, "default", driver)

        assert len(secret) == 64  # 32 bytes hex
        assert secret not in (challenge.code_hash or "")
        assert challenge.code_hash != secret
        assert challenge.tenant_id == "default"
        assert challenge.driver_id == driver
        assert challenge.user_id == ADMIN_ID
        assert challenge.status == "PENDING"

        delta = challenge.expires_at - datetime.utcnow()
        assert timedelta(seconds=100) < delta <= timedelta(seconds=120)

        # Nada além do hash chegou ao banco.
        stored = db.query(AuthQrChallengeModel).one()
        assert stored.code_hash == service._hash_code(secret)

    def test_unknown_driver_is_rejected(self, db, service):
        with pytest.raises(QrChallengeError, match="Driver not found"):
            service.generate_challenge(ADMIN_ID, "default", "NAO-EXISTE")

    def test_inactive_driver_is_rejected(self, db, service):
        driver = _make_driver(db, active=False)
        with pytest.raises(QrChallengeError, match="inactive"):
            service.generate_challenge(ADMIN_ID, "default", driver)

    def test_driver_without_user_account_is_rejected(self, db, service):
        driver = _make_driver(db, with_user=False)
        with pytest.raises(QrChallengeError, match="no active user account"):
            service.generate_challenge(ADMIN_ID, "default", driver)

    def test_driver_without_driver_role_is_rejected(self, db, service):
        # Usuário vinculado ao entregador, mas com role OPERATOR.
        driver = _make_driver(db, role_name="OPERATOR")
        with pytest.raises(QrChallengeError, match="no active user account"):
            service.generate_challenge(ADMIN_ID, "default", driver)

    def test_cross_tenant_driver_is_not_found(self, db, auth, service):
        auth.create_tenant("acme", "Acme", ADMIN_ID)
        driver = _make_driver(db, codigo="ACME-1", tenant_id="acme")

        # admin-001 gerando para o tenant acme funciona (é membro).
        service.generate_challenge(ADMIN_ID, "acme", driver)

        # Já no tenant default, o mesmo código não existe.
        with pytest.raises(QrChallengeError, match="Driver not found"):
            service.generate_challenge(ADMIN_ID, "default", driver)

    def test_non_admin_cannot_generate(self, db, service):
        _make_driver(db, codigo="DRV-002")
        users = SQLAlchemyUserRepository(db)
        users.create(user_id="op-1", username="operador", password_hash="")
        SQLAlchemyMembershipRepository(db).create("op-1", "default", _role_id(db, "OPERATOR"))

        with pytest.raises(QrChallengeError, match="not authorized"):
            service.generate_challenge("op-1", "default", "DRV-002")

    def test_anti_flood_limits_challenges_per_driver(self, db, service):
        driver = _make_driver(db)
        for _ in range(service.MAX_CHALLENGES_PER_WINDOW):
            service.generate_challenge(ADMIN_ID, "default", driver)

        with pytest.raises(QrChallengeError, match="Too many challenges"):
            service.generate_challenge(ADMIN_ID, "default", driver)


# ═══════════════════════════════════════════════════════════
# Consumo
# ═══════════════════════════════════════════════════════════


class TestConsume:
    def test_consume_issues_driver_session(self, db, auth, service):
        driver = _make_driver(db)
        secret, challenge = service.generate_challenge(ADMIN_ID, "default", driver)
        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"

        result = service.consume_challenge(
            payload,
            device_name="Galaxy S10",
            app_installation_id="install-1",
            ip_address="127.0.0.1",
        )

        assert result["success"] is True
        assert result["role"] == SystemRole.DRIVER.value
        assert result["user"]["driver_id"] == driver
        assert result["tenant_id"] == "default"
        assert result["access_token"] and result["refresh_token"]

        ctx = auth.validate_token(result["access_token"])
        assert ctx is not None
        assert ctx.user_id == f"user-{driver}"
        assert ctx.role == SystemRole.DRIVER
        assert ctx.driver_id == driver
        assert ctx.tenant_id == "default"

        db.expire_all()
        stored = db.query(AuthQrChallengeModel).filter_by(challenge_id=challenge.challenge_id).one()
        assert stored.status == "CONSUMED"
        assert stored.consumed_at is not None
        assert stored.consumed_by_session_id == ctx.session_id
        assert stored.device_name == "Galaxy S10"
        assert stored.app_installation_id == "install-1"

    def test_consume_is_single_use(self, db, service):
        driver = _make_driver(db)
        secret, challenge = service.generate_challenge(ADMIN_ID, "default", driver)
        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"

        assert service.consume_challenge(payload)["success"] is True
        second = service.consume_challenge(payload)
        assert second["success"] is False
        assert second["error"] == "Invalid or expired challenge"

    def test_wrong_secret_does_not_consume(self, db, service):
        driver = _make_driver(db)
        _, challenge = service.generate_challenge(ADMIN_ID, "default", driver)
        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{'0' * 64}"

        assert service.consume_challenge(payload)["success"] is False

        db.expire_all()
        stored = db.query(AuthQrChallengeModel).filter_by(challenge_id=challenge.challenge_id).one()
        assert stored.status == "PENDING"

    def test_malformed_payload_is_generic(self, db, service):
        for payload in ("", "lixo", "GASFLOW_DRIVER_PAIR_V1:abc", "OUTRO:abc:" + "a" * 64):
            result = service.consume_challenge(payload)
            assert result["success"] is False
            assert result["error"] == "Invalid or expired challenge"

    def test_rate_limit_blocks_excess_attempts_per_ip(self, db, service):
        for _ in range(service.MAX_CONSUME_PER_IP):
            assert service.consume_challenge("lixo", ip_address="10.0.0.9")["success"] is False

        blocked = service.consume_challenge("lixo", ip_address="10.0.0.9")
        assert blocked["success"] is False
        assert blocked["error"] == "Too many attempts. Try again later."

        # Outro IP não é afetado pelo balde do primeiro.
        other = service.consume_challenge("lixo", ip_address="10.0.0.10")
        assert other["error"] == "Invalid or expired challenge"

    def test_expired_challenge_is_not_consumed(self, db, service):
        driver = _make_driver(db)
        secret = "a" * 64
        repo = SQLAlchemyQrChallengeRepository(db)
        challenge = repo.create(
            code_hash=service._hash_code(secret),
            tenant_id="default",
            user_id=ADMIN_ID,
            driver_id=driver,
            expires_at=datetime.utcnow() - timedelta(seconds=1),
        )
        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"

        assert service.consume_challenge(payload)["success"] is False

        db.expire_all()
        stored = db.query(AuthQrChallengeModel).filter_by(challenge_id=challenge.challenge_id).one()
        assert stored.status in ("EXPIRED", "PENDING")  # nunca CONSUMED
        assert stored.consumed_by_session_id is None

    def test_concurrent_claim_only_one_wins(self, db, service):
        driver = _make_driver(db)
        _, challenge = service.generate_challenge(ADMIN_ID, "default", driver)
        repo = SQLAlchemyQrChallengeRepository(db)

        first, ok1 = repo.consume_atomic(challenge.challenge_id)
        second, ok2 = repo.consume_atomic(challenge.challenge_id)

        assert ok1 is True and first is not None
        assert ok2 is False
        assert second.status == "CONSUMED"

    def test_disabled_user_after_generation_releases_claim(self, db, service):
        driver = _make_driver(db)
        secret, challenge = service.generate_challenge(ADMIN_ID, "default", driver)

        # Conta desativada entre a geração e a leitura do QR.
        SQLAlchemyUserRepository(db).update(f"user-{driver}", status="DISABLED")

        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"
        result = service.consume_challenge(payload)
        assert result["success"] is False

        db.expire_all()
        stored = db.query(AuthQrChallengeModel).filter_by(challenge_id=challenge.challenge_id).one()
        assert stored.status == "PENDING"
        assert stored.consumed_by_session_id is None

    def test_session_uses_challenge_tenant_not_user_choice(self, db, auth, service):
        auth.create_tenant("acme", "Acme", ADMIN_ID)
        driver = _make_driver(db, codigo="ACME-2", tenant_id="acme")
        secret, challenge = service.generate_challenge(ADMIN_ID, "acme", driver)
        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"

        result = service.consume_challenge(payload)
        assert result["success"] is True
        assert result["tenant_id"] == "acme"

        ctx = auth.validate_token(result["access_token"])
        assert ctx.tenant_id == "acme"


# ═══════════════════════════════════════════════════════════
# Status e revogação
# ═══════════════════════════════════════════════════════════


class TestStatusAndRevoke:
    def test_status_marks_expired_lazily(self, db, service):
        driver = _make_driver(db)
        repo = SQLAlchemyQrChallengeRepository(db)
        challenge = repo.create(
            code_hash=service._hash_code("b" * 64),
            tenant_id="default",
            user_id=ADMIN_ID,
            driver_id=driver,
            expires_at=datetime.utcnow() - timedelta(seconds=5),
        )

        fetched = service.get_challenge_by_id(challenge.challenge_id)
        assert fetched.status == "EXPIRED"

    def test_revoke_pending_then_consume_fails(self, db, service):
        driver = _make_driver(db)
        secret, challenge = service.generate_challenge(ADMIN_ID, "default", driver)

        assert service.revoke_challenge(challenge.challenge_id, "default") is True
        assert service.get_challenge_by_id(challenge.challenge_id).status == "REVOKED"

        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"
        assert service.consume_challenge(payload)["success"] is False

    def test_revoke_is_tenant_scoped(self, db, auth, service):
        auth.create_tenant("acme", "Acme", ADMIN_ID)
        driver = _make_driver(db, codigo="ACME-3", tenant_id="acme")
        _, challenge = service.generate_challenge(ADMIN_ID, "acme", driver)

        # Admin do tenant default não revoga desafio do acme.
        assert service.revoke_challenge(challenge.challenge_id, "default") is False
        assert service.get_challenge_by_id(challenge.challenge_id).status == "PENDING"

    def test_revoke_consumed_is_noop(self, db, service):
        driver = _make_driver(db)
        secret, challenge = service.generate_challenge(ADMIN_ID, "default", driver)
        payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"
        assert service.consume_challenge(payload)["success"] is True

        assert service.revoke_challenge(challenge.challenge_id, "default") is False
        assert service.get_challenge_by_id(challenge.challenge_id).status == "CONSUMED"


# ═══════════════════════════════════════════════════════════
# Sessão sem senha (AuthService.issue_session_for_driver)
# ═══════════════════════════════════════════════════════════


class TestIssueSessionForDriver:
    def test_rejects_user_without_driver_binding(self, db, auth):
        users = SQLAlchemyUserRepository(db)
        users.create(user_id="u-sem-driver", username="sem_driver", password_hash="")
        SQLAlchemyMembershipRepository(db).create("u-sem-driver", "default", _role_id(db, "DRIVER"))

        assert auth.issue_session_for_driver("u-sem-driver", "default") is None

    def test_rejects_non_driver_role(self, db, auth):
        driver = _make_driver(db, role_name="OPERATOR")
        assert auth.issue_session_for_driver(f"user-{driver}", "default") is None

    def test_rejects_wrong_tenant(self, db, auth):
        auth.create_tenant("acme", "Acme", ADMIN_ID)
        driver = _make_driver(db, codigo="DRV-003", tenant_id="default")
        assert auth.issue_session_for_driver(f"user-{driver}", "acme") is None

    def test_accepts_valid_driver(self, db, auth):
        driver = _make_driver(db, codigo="DRV-004")
        result = auth.issue_session_for_driver(f"user-{driver}", "default")

        assert result is not None
        assert result["role"] == SystemRole.DRIVER.value
        assert result["user"]["driver_id"] == driver
        ctx = auth.validate_token(result["access_token"])
        assert ctx is not None and ctx.driver_id == driver
