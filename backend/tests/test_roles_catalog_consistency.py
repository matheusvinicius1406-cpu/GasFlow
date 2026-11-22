"""Consistência do catálogo de roles × enum `SystemRole` (P0 / Cenário B).

Contrato fixado aqui
--------------------
`SystemRole.SERVICE` é identidade interna de máquina-para-máquina:

- **não** é persistida em `auth_roles` (invariante escrita no próprio enum);
- **não** aparece em `ROLE_MATRIX` (catálogo = fonte da verdade do seed);
- **não** é atribuível a usuários pelos endpoints administrativos;
- **não** recebe permissões por `PATCH /admin/roles/{id}/permissions`;
- como `TenantContext`, nasce com `permissions=set()` e nunca é
  `is_platform_admin`.

Origem do defeito: `084e0e7` adicionou o membro ao enum, mas os loops de
persistência padrão de `AuthService` iteram o enum cru — uma 8ª role (`SERVICE`)
passou a ser gravada, divergindo do catálogo (7) e violando a invariante.

Nada aqui enfraquece autorização: os testes só falham se SERVICE voltar a ser
persistida/atribuída (mais cobertura, não menos). Os cenários legados criam a
linha `SERVICE`/`SYSTEM` e a removem no mesmo teste — o banco compartilhado da
sessão volta ao estado anterior.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.domain.security.models import ROLE_PERMISSIONS, SystemRole, TenantContext
from app.infrastructure.database.base import Base
from app.main import app
from app.presentation.dependencies import is_platform_admin

SERVICE = SystemRole.SERVICE.value


def _assignable() -> set:
    """Roles que podem existir em `auth_roles` (enum − SERVICE)."""
    return {sr.value for sr in SystemRole if sr is not SystemRole.SERVICE}


# ── 1. Enum × catálogo ──────────────────────────────────


def test_service_is_member_but_not_in_role_matrix():
    """O enum tem SERVICE; o catálogo persistido não — e isso é o contrato."""
    from app.infrastructure.database.rbac_seed import ROLE_MATRIX

    assert SERVICE in {sr.value for sr in SystemRole}, "enum perdeu o membro SERVICE"
    assert SERVICE not in ROLE_MATRIX, "SERVICE não pode ser role de usuário"
    assert SystemRole.SERVICE not in ROLE_PERMISSIONS, "SERVICE não pode ter permissões"


def test_assignable_roles_match_role_matrix_exactly():
    from app.infrastructure.database.rbac_seed import ROLE_MATRIX

    assignable = _assignable()
    assert assignable == set(ROLE_MATRIX), (
        f"enum atribuível × ROLE_MATRIX divergem: "
        f"só no enum={assignable - set(ROLE_MATRIX)} "
        f"só na matriz={set(ROLE_MATRIX) - assignable}"
    )
    # Cada role da matriz é um membro do enum (nomes não podem divergir).
    assert set(ROLE_MATRIX) <= {sr.value for sr in SystemRole}


def test_service_context_has_no_permissions_and_is_not_platform_admin():
    """Identidade de serviço: permissões vazias e fora do escopo de plataforma."""
    ctx = TenantContext(
        user_id="service:whatsapp:acc-x",
        tenant_id="default",  # mesmo no tenant de bootstrap
        role=SystemRole.SERVICE,
        permissions=set(),
        session_id="service",
        whatsapp_account_id="acc-x",
    )
    assert ctx.has_permission("admin.*") is False
    assert ctx.has_permission("customer.read") is False
    assert is_platform_admin(ctx) is False, (
        "SERVICE no tenant default herdaria administração da plataforma"
    )


# ── 2. Persistência ─────────────────────────────────────


def test_auth_service_defaults_exclude_service_role():
    """Persistência padrão (in-memory) grava só as roles atribuíveis."""
    from app.application.security.auth_service import AuthService

    service = AuthService()
    names = {r.name for r in service.get_roles()}
    assert "SERVICE" not in names, "AuthService persistiu SERVICE como role"
    assert names == _assignable(), (
        f"roles in-memory divergem: "
        f"faltam={_assignable() - names} sobram={names - _assignable()}"
    )


def test_db_persistence_excludes_service_role(tmp_path):
    """Mesma prova no caminho de banco (`_persist_defaults_to_db`)."""
    import app.infrastructure.repositories.auth_model  # noqa: F401
    import app.infrastructure.repositories.rbac_model  # noqa: F401
    from app.application.security.auth_service import AuthService

    engine = create_engine(f"sqlite:///{(tmp_path / 'roles.db').as_posix()}")
    try:
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine)
        session = Session()
        try:
            AuthService(session)
            names = {r[0] for r in session.execute(text("SELECT name FROM auth_roles")).fetchall()}
        finally:
            session.close()

        assert SERVICE not in names, f"SERVICE gravada em auth_roles: {sorted(names)}"
        assert names == _assignable(), (
            f"roles persistidas divergem do catálogo: "
            f"faltam={_assignable() - names} sobram={names - _assignable()}"
        )
    finally:
        engine.dispose()


# ── 3. Endpoints administrativos ────────────────────────


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post(
        "/auth/login", json={"username": "admin", "password": "test_password_123"}
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture
def legacy_service_role():
    """Linha `SERVICE` como numa instalação legada (bug anterior) — criada e
    removida no mesmo teste."""
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.auth_model import AuthRoleModel

    db = SessionLocal()
    role = AuthRoleModel(
        id=str(uuid.uuid4()),
        name=SERVICE,
        system_role=SERVICE,
        permissions=[],
    )
    db.add(role)
    db.commit()
    role_id = role.id
    db.close()
    try:
        yield role_id
    finally:
        db = SessionLocal()
        db.query(AuthRoleModel).filter(AuthRoleModel.id == role_id).delete()
        db.commit()
        db.close()


def test_cannot_assign_service_role_by_name(client, admin_headers, legacy_service_role):
    """`POST /admin/users` com `role="SERVICE"` → 400 (linha legada não vira papel)."""
    res = client.post(
        "/admin/users",
        json={
            "username": "svc-victim",
            "email": "svc-victim@gasflow.local",
            "password": "test_password_123",
            "role": SERVICE,
        },
        headers=admin_headers,
    )
    assert res.status_code == 400, res.text
    assert "SERVICE" in res.json()["detail"]


def test_cannot_assign_service_role_by_id(client, admin_headers, legacy_service_role):
    """O mesmo vale pelo atalho `role_id` em `/admin/users`."""
    res = client.post(
        "/admin/users",
        json={
            "username": "svc-victim-2",
            "email": "svc-victim-2@gasflow.local",
            "password": "test_password_123",
            "role_id": legacy_service_role,
        },
        headers=admin_headers,
    )
    assert res.status_code == 400, res.text
    assert "SERVICE" in res.json()["detail"]


def test_auth_endpoint_cannot_assign_service_role(
    client, admin_headers, legacy_service_role
):
    """`POST /auth/users` ( AuthService.create_user ) também recusa SERVICE.

    Regressão do defeito real: com a linha legada presente, o caminho antigo
    aceitava a atribuição (200) porque só checava SYSTEM.
    """
    res = client.post(
        "/auth/users",
        json={
            "username": "svc-victim-3",
            "email": "svc-victim-3@gasflow.local",
            "password": "test_password_123",
            "role": SERVICE,
        },
        headers=admin_headers,
    )
    assert res.status_code == 400, res.text
    assert "SERVICE" in res.json()["detail"]

    # E o usuário não foi criado.
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.auth_model import AuthUserModel

    db = SessionLocal()
    try:
        assert db.query(AuthUserModel).filter(AuthUserModel.username == "svc-victim-3").first() is None
    finally:
        db.close()


def test_cannot_grant_permissions_to_service_role(
    client, admin_headers, legacy_service_role
):
    """PATCH de permissões em SERVICE → 400 (nunca carrega permissões)."""
    res = client.patch(
        f"/admin/roles/{legacy_service_role}/permissions",
        json={"permissions": ["customer.read"]},
        headers=admin_headers,
    )
    assert res.status_code == 400, res.text
    assert "SERVICE" in res.json()["detail"]

    # Nada foi gravado.
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.auth_model import AuthRoleModel

    db = SessionLocal()
    try:
        role = (
            db.query(AuthRoleModel).filter(AuthRoleModel.id == legacy_service_role).first()
        )
        assert list(role.permissions or []) == []
    finally:
        db.close()


def test_assigning_unknown_role_still_rejected(client, admin_headers):
    """Regressão: role inexistente segue 400 nos dois caminhos (fail-closed)."""
    res_admin = client.post(
        "/admin/users",
        json={
            "username": "ghost-role-user",
            "email": "ghost@gasflow.local",
            "password": "test_password_123",
            "role": "NAO_EXISTE",
        },
        headers=admin_headers,
    )
    assert res_admin.status_code == 400
    assert res_admin.json()["detail"] == "Role not found"

    res_auth = client.post(
        "/auth/users",
        json={
            "username": "ghost-role-user-2",
            "email": "ghost2@gasflow.local",
            "password": "test_password_123",
            "role": "NAO_EXISTE",
        },
        headers=admin_headers,
    )
    assert res_auth.status_code == 400
    assert res_auth.json()["detail"] == "Role 'NAO_EXISTE' not found"


def test_system_role_still_rejected(client, admin_headers):
    """Regressão SEC-01: SYSTEM continua recusado em `/admin/users`."""
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.auth_model import AuthRoleModel

    db = SessionLocal()
    role = AuthRoleModel(
        id=str(uuid.uuid4()), name="SYSTEM_LEGACY", system_role="SYSTEM", permissions=[]
    )
    db.add(role)
    db.commit()
    role_id = role.id
    db.close()
    try:
        res = client.post(
            "/admin/users",
            json={
                "username": "system-victim",
                "email": "system-victim@gasflow.local",
                "password": "test_password_123",
                "role_id": role_id,
            },
            headers=admin_headers,
        )
        assert res.status_code == 400
        assert "SYSTEM" in res.json()["detail"]
    finally:
        db = SessionLocal()
        db.query(AuthRoleModel).filter(AuthRoleModel.id == role_id).delete()
        db.commit()
        db.close()
