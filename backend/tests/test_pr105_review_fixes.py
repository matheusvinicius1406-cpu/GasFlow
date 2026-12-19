"""Regressões da revisão independente do PR #105 (Onda B).

- B2: `relay_driver_token` chega ao cliente (login, refresh e QR consume
  não descartam mais o campo emitido pelo AuthService).
- B3: logout do entregador legado revoga de fato (o contexto carrega o
  token apresentado, não o hash guardado); `to_dict()`/sessões listadas
  não expõem token/hash.
- M1: login prefere a membership da empresa, ordem determinística.
- M3: credencial do relay só para DRIVER no tenant canônico.
- M5: papel inválido/SERVICE no banco = recusa limpa + audit, não 500.
- Segredo do relay com menos de 32 chars desliga a emissão (fail-closed).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.application.security.auth_service import AuthService
from app.application.security.relay_driver_token import mint_driver_relay_token
from app.core.config import settings
from app.domain.security.models import (
    COMPANY_TENANT_ID,
    Role,
    SystemRole,
    TenantMembership,
    User,
    hash_password,
)

RELAY_SECRET = "test-relay-secret-0123456789abcdef"  # >= 32 chars


@pytest.fixture()
def auth() -> AuthService:
    return AuthService(db=None)


@pytest.fixture()
def relay_secret(monkeypatch):
    monkeypatch.setenv("GASFLOW_RELAY_DRIVER_SIGNING_SECRET", RELAY_SECRET)


def _make_user(auth, username, role_name, tenant_id=COMPANY_TENANT_ID, driver_id=None):
    created = auth.create_user(
        username, f"{username}@gasflow.local", "SenhaForte1!",
        role_name=role_name, tenant_id=tenant_id,
    )
    assert created["success"] is True, created
    user = auth._users[created["user_id"]]
    user.driver_id = driver_id
    return user


# ── B2/M3: relay_driver_token no login ────────────────────────────────


def test_login_entregador_recebe_relay_driver_token(auth, relay_secret):
    from app.presentation.api.core.auth import LoginResponse

    _make_user(auth, "drv-login", "DRIVER", driver_id="000001")
    result = auth.login("drv-login", "SenhaForte1!")
    assert result["success"] is True
    assert result["relay_driver_token"].startswith("v1.")
    # O modelo de resposta não pode descartar o campo (era o B2):
    assert LoginResponse(**result).relay_driver_token == result["relay_driver_token"]


def test_relay_token_so_para_driver_da_empresa(auth, relay_secret):
    # OPERATOR com driver_id preenchido não ganha credencial de localização:
    _make_user(auth, "op-com-driver", "OPERATOR", driver_id="000002")
    result = auth.login("op-com-driver", "SenhaForte1!")
    assert result["success"] is True
    assert "relay_driver_token" not in result

    # DRIVER de outro tenant legado também não (relay exige canônico):
    assert auth.create_tenant("empresa-legada", "Empresa Legada")["success"] is True
    _make_user(auth, "drv-outro-tenant", "DRIVER", tenant_id="empresa-legada", driver_id="000003")
    result = auth.login("drv-outro-tenant", "SenhaForte1!")
    assert result["success"] is True
    assert "relay_driver_token" not in result


def test_segredo_curto_nao_emite_relay_token(auth, monkeypatch):
    monkeypatch.setenv("GASFLOW_RELAY_DRIVER_SIGNING_SECRET", "curto")
    _make_user(auth, "drv-segredo-curto", "DRIVER", driver_id="000004")
    result = auth.login("drv-segredo-curto", "SenhaForte1!")
    assert result["success"] is True
    assert "relay_driver_token" not in result
    assert mint_driver_relay_token("000004", secret="curto") is None
    assert mint_driver_relay_token("000004", secret=RELAY_SECRET) is not None


def test_refresh_entregador_renova_relay_token(relay_secret):
    """Refresh (DB) emite relay_driver_token novo para o entregador."""
    from sqlalchemy.orm import Session

    from app.infrastructure.database.init_db import engine
    from app.presentation.api.core.auth import RefreshResponse

    suffix = uuid.uuid4().hex[:8]
    db = Session(bind=engine)
    try:
        service = AuthService(db=db)
        created = service.create_user(
            f"drv_refresh_{suffix}", f"drv{suffix}@gasflow.local", "SenhaForte1!",
            role_name="DRIVER", tenant_id=COMPANY_TENANT_ID,
        )
        assert created["success"] is True, created
        service._get_user_repo().update(created["user_id"], driver_id=f"DRV-{suffix}")

        login = service.login(f"drv_refresh_{suffix}", "SenhaForte1!")
        assert login["success"] is True, login
        assert login["relay_driver_token"].startswith("v1.")

        refreshed = service.refresh_session(login["refresh_token"])
        assert refreshed is not None
        assert refreshed["relay_driver_token"].startswith("v1.")
        assert RefreshResponse(**refreshed).relay_driver_token == refreshed["relay_driver_token"]
    finally:
        db.close()


def test_qr_consume_entrega_relay_token(relay_secret):
    """QR consume (HTTP) inclui relay_driver_token na resposta."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.auth_repository import (
        SQLAlchemyMembershipRepository,
        SQLAlchemyRoleRepository,
        SQLAlchemyUserRepository,
    )
    from app.infrastructure.repositories.delivery_model import DeliveryDriverModel
    from app.main import app

    codigo = f"PR105-{uuid.uuid4().hex[:6]}"
    db = Session(bind=engine)
    try:
        AuthService(db=db)
        db.add(DeliveryDriverModel(
            tenant_id=COMPANY_TENANT_ID, codigo=codigo,
            nome="Entregador PR105", telefone="11999999999", ativo=True,
        ))
        db.commit()
        user_id = f"pr105-user-{codigo}"
        users = SQLAlchemyUserRepository(db)
        users.create(user_id=user_id, username=f"pr105_{codigo}".lower().replace("-", "_"),
                     password_hash="")
        users.update(user_id, driver_id=codigo, status="ACTIVE")
        role = SQLAlchemyRoleRepository(db).get_by_name("DRIVER")
        SQLAlchemyMembershipRepository(db).create(user_id, COMPANY_TENANT_ID, role.id)
    finally:
        db.close()

    with TestClient(app) as client:
        login = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        gen = client.post("/auth/challenge/generate", json={"driver_id": codigo}, headers=headers)
        assert gen.status_code == 200, gen.text
        consume = client.post("/auth/challenge/consume", json={
            "qr_payload": gen.json()["qr_payload"],
            "device_name": "Galaxy PR105",
            "app_installation_id": f"pr105-{codigo}",
        })
        assert consume.status_code == 200, consume.text
        assert consume.json()["relay_driver_token"].startswith("v1.")


# ── B3: logout legado revoga; token/hash não vaza ─────────────────────


def test_logout_entregador_legado_revoga_sessao():
    from sqlalchemy.orm import Session

    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDriverSessionRepository,
    )
    from app.presentation.api.logistics.driver_api import (
        _authenticate_driver,
        handle_driver_logout,
    )

    presented = uuid.uuid4().hex + uuid.uuid4().hex
    driver_id = f"drv-{uuid.uuid4().hex[:8]}"
    db = Session(bind=engine)
    try:
        repo = SQLAlchemyDriverSessionRepository(db)
        record = repo.create_session(
            token=presented, driver_id=driver_id, tenant_id=COMPANY_TENANT_ID,
            expires_at=datetime.utcnow() + timedelta(hours=12),
        )
        # to_dict não expõe o valor guardado (hash):
        assert "token" not in record.to_dict()

        ctx = _authenticate_driver(f"Bearer {presented}")
        assert ctx["driver_id"] == driver_id
        # O contexto carrega o token APRESENTADO (é ele que revoga):
        assert ctx["token"] == presented

        result = asyncio.run(handle_driver_logout(ctx))
        assert result == {"success": True}
        assert repo.get_session(presented) is None
    finally:
        db.close()


def test_get_active_sessions_redige_token(auth):
    result = auth.login("admin", settings.admin_password)
    assert result["success"] is True
    sessions = auth.get_active_sessions("admin-001")
    assert sessions
    assert all(s.token == "" for s in sessions)
    # Redigir a listagem não pode matar a sessão viva:
    assert auth.validate_token(result["token"]) is not None


# ── M1: preferência pela empresa, ordem determinística ────────────────


def test_login_membership_ambigua_e_recusada_sem_escolha(auth):
    """2+ memberships = fail-closed com audit, nunca escolhe contexto."""
    assert auth.create_tenant("empresa-legada", "Empresa Legada")["success"] is True
    user = _make_user(auth, "multi-tenant", "OPERATOR", tenant_id="empresa-legada")
    operator_role = next(r for r in auth._roles.values() if r.system_role is SystemRole.OPERATOR)
    # Membership da empresa entra DEPOIS na lista — ainda assim é ambíguo:
    auth._memberships.append(TenantMembership(
        user_id=user.id, tenant_id=COMPANY_TENANT_ID, role_id=operator_role.id,
    ))
    result = auth.login("multi-tenant", "SenhaForte1!")
    assert result["success"] is False
    assert "token" not in result
    assert any(record.result == "AMBIGUOUS_MEMBERSHIP" for record in auth._audit_log)


def test_login_sem_empresa_multiplas_legadas_e_recusado(auth):
    assert auth.create_tenant("tenant-z", "Tenant Z")["success"] is True
    assert auth.create_tenant("tenant-a", "Tenant A")["success"] is True
    user = _make_user(auth, "so-legadas", "OPERATOR", tenant_id="tenant-z")
    operator_role = next(r for r in auth._roles.values() if r.system_role is SystemRole.OPERATOR)
    auth._memberships.append(TenantMembership(
        user_id=user.id, tenant_id="tenant-a", role_id=operator_role.id,
    ))
    result = auth.login("so-legadas", "SenhaForte1!")
    assert result["success"] is False
    assert "token" not in result
    assert any(record.result == "AMBIGUOUS_MEMBERSHIP" for record in auth._audit_log)


# ── M5: papel inválido / SERVICE = recusa limpa + audit ───────────────


def _inject_user_with_role(auth, username, system_role):
    role = Role(name=str(system_role), system_role=system_role, permissions=[])
    auth._roles[role.id] = role
    user = User(
        id=str(uuid.uuid4()), username=username,
        email=f"{username}@gasflow.local", display_name=username,
        password_hash=hash_password("SenhaForte1!"),
    )
    auth._users[user.id] = user
    auth._users_by_username[username] = user.id
    auth._memberships.append(TenantMembership(
        user_id=user.id, tenant_id=COMPANY_TENANT_ID, role_id=role.id,
    ))
    return user


@pytest.mark.parametrize("system_role", ["PAPEL_QUE_NAO_EXISTE", SystemRole.SERVICE])
def test_login_papel_invalido_ou_service_recusado_com_audit(auth, system_role):
    _inject_user_with_role(auth, "papel-ruim", system_role)
    result = auth.login("papel-ruim", "SenhaForte1!")
    assert result["success"] is False
    assert "token" not in result
    assert any(
        record.result == "INVALID_ROLE" for record in auth._audit_log
    ), "recusa por papel inválido precisa de audit"


def test_validate_papel_service_recusado(auth):
    user = _make_user(auth, "vira-service", "OPERATOR")
    result = auth.login("vira-service", "SenhaForte1!")
    assert result["success"] is True
    assert auth.validate_token(result["token"]) is not None
    # Papel vira SERVICE depois do login: a sessão deixa de autorizar.
    service_role = Role(name="SERVICE", system_role=SystemRole.SERVICE, permissions=[])
    auth._roles[service_role.id] = service_role
    for membership in auth._memberships:
        if membership.user_id == user.id:
            membership.role_id = service_role.id
    assert auth.validate_token(result["token"]) is None
    assert any(record.result == "INVALID_ROLE" for record in auth._audit_log)


def test_db_role_invalido_nao_levanta(auth):
    model = SimpleNamespace(
        id="role-x", name="X", system_role="NAO_EXISTE",
        permissions=[], created_at=None,
    )
    assert auth._db_role_to_domain(model) is None
