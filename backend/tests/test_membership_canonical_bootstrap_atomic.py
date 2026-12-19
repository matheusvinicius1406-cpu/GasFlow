"""Membership canônica (empresa única), bootstrap órfão e create_user atômico.

Regras provadas aqui:
- exatamente uma membership, na empresa (`COMPANY_TENANT_ID`), resolve
  login/validate/refresh deterministicamente;
- 2+ memberships (tenants distintos) recusam login, validate e refresh
  com audit `AMBIGUOUS_MEMBERSHIP` — nunca escolhe um contexto;
- única membership legada fora da empresa resolve ao seu único tenant
  (determinístico, sem privilégio de plataforma);
- bootstrap recupera o admin órfão de identidade exata
  (`admin-001`/`admin`) uma única vez, com audit, sem promover comum;
- `create_user` é atômico: falha na membership = rollback total,
  sem usuário órfão; duplicado/papel inválido/tenant inexistente
  não escrevem nada;
- `create_tenant` não gera membership automática do criador (não
  envenena o login dele com ambiguidade).

Banco SQLite em memória isolado por teste; nenhum banco real.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.pool import StaticPool

from app.application.security.auth_service import AuthService
from app.core.config import settings
from app.domain.security.models import COMPANY_TENANT_ID, hash_password
from app.infrastructure.database.base import Base
from app.infrastructure.repositories import auth_model  # noqa: F401  (registra tabelas)
from app.infrastructure.repositories.auth_model import (
    AuthAuditModel,
    AuthMembershipModel,
    AuthRoleModel,
    AuthUserModel,
)
from app.infrastructure.repositories.auth_repository import (
    SQLAlchemyMembershipRepository,
)

PW = "SenhaForte1!"


@pytest.fixture()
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


@pytest.fixture()
def auth(db) -> AuthService:
    return AuthService(db=db)


def _audit_results(db, user_id: str) -> list[str]:
    return [
        row.result
        for row in db.query(AuthAuditModel)
        .filter(AuthAuditModel.actor_id == user_id)
        .order_by(AuthAuditModel.timestamp, AuthAuditModel.id)
        .all()
    ]


def _memberships(db, user_id: str):
    return (
        db.query(AuthMembershipModel)
        .filter(AuthMembershipModel.user_id == user_id)
        .order_by(AuthMembershipModel.tenant_id)
        .all()
    )


def _add_membership(db, auth: AuthService, user_id: str, tenant_id: str, role: str = "OPERATOR"):
    role_row = db.query(AuthRoleModel).filter(AuthRoleModel.name == role).one()
    SQLAlchemyMembershipRepository(db).create(user_id, tenant_id, role_row.id)


def _create_canonical_user(auth: AuthService, username: str = "operador") -> str:
    created = auth.create_user(
        username,
        f"{username}@gasflow.local",
        PW,
        role_name="OPERATOR",
        tenant_id=COMPANY_TENANT_ID,
    )
    assert created["success"] is True, created
    return created["user_id"]


# ── Resolução canônica ───────────────────────────────────────────────


def test_membership_unica_na_empresa_resolve_login_validate_refresh(auth):
    _create_canonical_user(auth)
    result = auth.login("operador", PW)
    assert result["success"] is True
    assert result["tenant_id"] == COMPANY_TENANT_ID
    assert auth.validate_token(result["token"]) is not None
    refreshed = auth.refresh_session(result["refresh_token"])
    assert refreshed is not None
    assert refreshed["tenant_id"] == COMPANY_TENANT_ID


def test_multiplas_memberships_recusam_login_com_audit(db, auth):
    user_id = _create_canonical_user(auth)
    assert auth.create_tenant("outra-empresa", "Outra", "admin-001")["success"] is True
    _add_membership(db, auth, user_id, "outra-empresa", role="ADMIN")

    result = auth.login("operador", PW)
    assert result["success"] is False
    assert "ambiguous" in result["error"]
    assert "token" not in result
    assert "AMBIGUOUS_MEMBERSHIP" in _audit_results(db, user_id)


def test_multiplas_memberships_matam_validate_e_refresh(db, auth):
    user_id = _create_canonical_user(auth)
    result = auth.login("operador", PW)
    assert result["success"] is True
    assert auth.validate_token(result["token"]) is not None

    # Segunda membership aparece depois do login: a sessão viva não
    # contorna a regra — validate e refresh recusam (auditados).
    assert auth.create_tenant("outra-empresa", "Outra", "admin-001")["success"] is True
    _add_membership(db, auth, user_id, "outra-empresa")

    assert auth.validate_token(result["token"]) is None
    assert auth.refresh_session(result["refresh_token"]) is None
    assert _audit_results(db, user_id).count("AMBIGUOUS_MEMBERSHIP") >= 2
    assert auth.get_user_context(user_id, COMPANY_TENANT_ID) is None


def test_membership_unica_fora_da_empresa_resolve_sem_plataforma(db, auth):
    # Legado determinístico: uma só membership, um só contexto possível.
    # Resolve para esse tenant, mas ADMIN fora da empresa NÃO é
    # platform-admin (privilégio continua preso ao contexto canônico).
    assert auth.create_tenant("outra-empresa", "Outra", "admin-001")["success"] is True
    created = auth.create_user(
        "externo",
        "externo@gasflow.local",
        PW,
        role_name="ADMIN",
        tenant_id="outra-empresa",
    )
    assert created["success"] is True

    result = auth.login("externo", PW)
    assert result["success"] is True
    assert result["tenant_id"] == "outra-empresa"
    ctx = auth.validate_token(result["token"])
    assert ctx is not None
    assert ctx.is_platform_admin is False
    # Contexto explícito divergente da única membership não resolve.
    assert auth.get_user_context(created["user_id"], COMPANY_TENANT_ID) is None
    assert auth.get_user_context(created["user_id"], "outra-empresa") is not None


def test_create_tenant_nao_gera_membership_do_criador(db, auth):
    login = auth.login("admin", settings.admin_password)
    assert login["success"] is True
    assert auth.create_tenant("legado-x", "Legado X", "admin-001")["success"] is True
    # Criador continua com uma única membership (a da empresa) e a
    # sessão dele segue válida — criar tenant não o torna ambíguo.
    assert [m.tenant_id for m in _memberships(db, "admin-001")] == [COMPANY_TENANT_ID]
    assert auth.validate_token(login["token"]) is not None


def test_driver_ambiguo_nao_recebe_sessao_qr(db, auth):
    created = auth.create_user(
        "entregador",
        "entregador@gasflow.local",
        PW,
        role_name="DRIVER",
        tenant_id=COMPANY_TENANT_ID,
    )
    assert created["success"] is True
    user = db.query(AuthUserModel).filter(AuthUserModel.id == created["user_id"]).one()
    user.driver_id = "000123"
    db.commit()
    assert auth.create_tenant("outra-empresa", "Outra", "admin-001")["success"] is True
    _add_membership(db, auth, created["user_id"], "outra-empresa", role="DRIVER")

    assert auth.issue_session_for_driver(created["user_id"], COMPANY_TENANT_ID) is None
    assert "AMBIGUOUS_MEMBERSHIP" in _audit_results(db, created["user_id"])


# ── Bootstrap ────────────────────────────────────────────────────────


def test_bootstrap_recria_membership_do_admin_orfao_idempotente(db, auth):
    # Admin existe, membership some (órfão): o próximo boot recria.
    db.query(AuthMembershipModel).filter(
        AuthMembershipModel.user_id == "admin-001"
    ).delete()
    db.commit()
    assert _memberships(db, "admin-001") == []

    AuthService(db=db)
    memberships = _memberships(db, "admin-001")
    assert len(memberships) == 1
    assert memberships[0].tenant_id == COMPANY_TENANT_ID
    admin_role = db.query(AuthRoleModel).filter(AuthRoleModel.name == "ADMIN").one()
    assert memberships[0].role_id == admin_role.id
    assert _audit_results(db, "admin-001").count("BOOTSTRAP_RECOVERY") == 1

    # Boot seguinte: no-op — sem duplicar membership nem audit.
    AuthService(db=db)
    assert len(_memberships(db, "admin-001")) == 1
    assert _audit_results(db, "admin-001").count("BOOTSTRAP_RECOVERY") == 1

    recovered = AuthService(db=db)
    assert recovered.login("admin", settings.admin_password)["success"] is True


def test_bootstrap_nao_promove_usuario_comum_orfao(db, auth):
    user_id = _create_canonical_user(auth, "comum")
    db.query(AuthMembershipModel).filter(
        AuthMembershipModel.user_id == user_id
    ).delete()
    db.commit()

    AuthService(db=db)
    assert _memberships(db, user_id) == []
    assert "BOOTSTRAP_RECOVERY" not in _audit_results(db, user_id)


def test_bootstrap_nao_recupera_admin_com_identidade_divergente(db):
    # Username `admin` mas id de usuário comum: nunca promovido.
    db.add(
        AuthUserModel(
            id="usuario-comum-1",
            username="admin",
            email="admin@exemplo.local",
            display_name="Admin comum",
            password_hash=hash_password(PW),
            status="ACTIVE",
        )
    )
    db.commit()

    AuthService(db=db)
    assert _memberships(db, "usuario-comum-1") == []
    assert "BOOTSTRAP_REFUSED" in _audit_results(db, "admin-001")


def test_bootstrap_nao_adiciona_membership_se_admin_ja_tem_outra(db, auth):
    # Admin só com membership em outro tenant: adicionar a da empresa
    # criaria ambiguidade — o boot recusa e audita, sem mexer.
    assert auth.create_tenant("outra-empresa", "Outra", "admin-001")["success"] is True
    db.query(AuthMembershipModel).filter(
        AuthMembershipModel.user_id == "admin-001",
        AuthMembershipModel.tenant_id == COMPANY_TENANT_ID,
    ).delete()
    db.commit()
    _add_membership(db, auth, "admin-001", "outra-empresa", role="ADMIN")

    AuthService(db=db)
    assert [m.tenant_id for m in _memberships(db, "admin-001")] == ["outra-empresa"]
    assert "BOOTSTRAP_REFUSED" in _audit_results(db, "admin-001")


# ── create_user atômico ──────────────────────────────────────────────


def test_create_user_falha_na_membership_rollback_total(db, auth, monkeypatch):
    def boom(self, *args, **kwargs):
        raise RuntimeError("membership insert failed")

    monkeypatch.setattr(SQLAlchemyMembershipRepository, "create", boom)
    with pytest.raises(RuntimeError):
        auth.create_user(
            "atomico",
            "atomico@gasflow.local",
            PW,
            role_name="OPERATOR",
            tenant_id=COMPANY_TENANT_ID,
        )
    monkeypatch.undo()

    # Rollback total: nem usuário, nem membership, nem audit de criação.
    assert db.query(AuthUserModel).filter(AuthUserModel.username == "atomico").first() is None
    created_audits = (
        db.query(AuthAuditModel)
        .filter(AuthAuditModel.action == "USER_CREATED", AuthAuditModel.tenant_id == COMPANY_TENANT_ID)
        .all()
    )
    assert all(row.actor_id != "atomico" for row in created_audits)

    # E o username continua livre para uma criação válida.
    retry = auth.create_user(
        "atomico",
        "atomico@gasflow.local",
        PW,
        role_name="OPERATOR",
        tenant_id=COMPANY_TENANT_ID,
    )
    assert retry["success"] is True
    assert len(_memberships(db, retry["user_id"])) == 1


def test_create_user_duplicado_nao_duplica_membership(db, auth):
    user_id = _create_canonical_user(auth, "duplicado")
    again = auth.create_user(
        "duplicado",
        "outro@gasflow.local",
        PW,
        role_name="ADMIN",
        tenant_id=COMPANY_TENANT_ID,
    )
    assert again["success"] is False
    assert "already exists" in again["error"]
    assert len(_memberships(db, user_id)) == 1


def test_create_user_papel_invalido_e_tenant_inexistente_nao_escrevem(db, auth):
    bad_role = auth.create_user(
        "sem-papel",
        "sem-papel@gasflow.local",
        PW,
        role_name="INEXISTENTE",
        tenant_id=COMPANY_TENANT_ID,
    )
    assert bad_role["success"] is False
    bad_tenant = auth.create_user(
        "sem-tenant",
        "sem-tenant@gasflow.local",
        PW,
        role_name="OPERATOR",
        tenant_id="tenant-que-nao-existe",
    )
    assert bad_tenant["success"] is False
    for username in ("sem-papel", "sem-tenant"):
        assert (
            db.query(AuthUserModel).filter(AuthUserModel.username == username).first()
            is None
        )


def test_create_user_service_nao_e_atribuivel(db, auth):
    db.add(
        AuthRoleModel(
            id="role-service-legado",
            name="SERVICE",
            system_role="SERVICE",
            permissions=[],
        )
    )
    db.commit()
    result = auth.create_user(
        "servico",
        "servico@gasflow.local",
        PW,
        role_name="SERVICE",
        tenant_id=COMPANY_TENANT_ID,
    )
    assert result["success"] is False
    assert db.query(AuthUserModel).filter(AuthUserModel.username == "servico").first() is None


def test_create_user_grava_role_id_espelho(db, auth):
    user_id = _create_canonical_user(auth, "espelho")
    user = db.query(AuthUserModel).filter(AuthUserModel.id == user_id).one()
    membership = _memberships(db, user_id)[0]
    assert user.role_id == membership.role_id
