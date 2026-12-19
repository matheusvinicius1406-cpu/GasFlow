"""Contexto empresarial canônico — fail-closed (empresa única, não SaaS).

Cobre: login sem membership recusado (antes caía em `default` como
OPERATOR e herdava escopo de plataforma), validate/refresh sem membership,
platform-admin só por papel explícito (ADMIN da empresa / SYSTEM), e
repositório sem tenant explícito levantando na construção.

Modo em memória do AuthService (sem DB): a prova do caminho DB está em
test_session_token_hashing.py e no SEC-01C atualizado.
"""

from __future__ import annotations

import uuid

import pytest

from app.application.security.auth_service import AuthService
from app.core.config import settings
from app.domain.security.models import (
    COMPANY_TENANT_ID,
    SystemRole,
    TenantContext,
    User,
    hash_password,
)
from app.infrastructure.repositories.tenant_mixin import TenantMixin
from app.presentation.dependencies import is_platform_admin


@pytest.fixture()
def auth() -> AuthService:
    return AuthService(db=None)


def _add_user_without_membership(auth: AuthService, username: str, password: str) -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=username,
        email=f"{username}@gasflow.local",
        display_name=username,
        password_hash=hash_password(password),
    )
    auth._users[user.id] = user
    auth._users_by_username[username] = user.id
    return user


def test_bootstrap_admin_login_no_contexto_canonico(auth):
    result = auth.login("admin", settings.admin_password)
    assert result["success"] is True
    assert result["tenant_id"] == COMPANY_TENANT_ID
    ctx = auth.validate_token(result["token"])
    assert ctx is not None
    assert ctx.role == SystemRole.ADMIN
    assert ctx.is_platform_admin is True
    assert is_platform_admin(ctx) is True


def test_login_sem_membership_recusado_com_erro_claro(auth):
    _add_user_without_membership(auth, "sem-membership", "SenhaForte1!")
    result = auth.login("sem-membership", "SenhaForte1!")
    assert result["success"] is False
    assert "membership" in result["error"]
    assert "token" not in result


def test_validate_sem_membership_recusa_sessao_viva(auth):
    created = auth.create_user(
        "operador-x", "opx@gasflow.local", "SenhaForte1!",
        role_name="OPERATOR", tenant_id=COMPANY_TENANT_ID,
    )
    assert created["success"] is True
    result = auth.login("operador-x", "SenhaForte1!")
    assert result["success"] is True
    assert auth.validate_token(result["token"]) is not None
    # Membership removida depois do login: a sessão deixa de autorizar.
    auth._memberships = [m for m in auth._memberships if m.user_id != created["user_id"]]
    assert auth.validate_token(result["token"]) is None


def test_logout_revoga_sessao(auth):
    result = auth.login("admin", settings.admin_password)
    assert auth.validate_token(result["token"]) is not None
    assert auth.logout(result["token"]) is True
    assert auth.validate_token(result["token"]) is None


def test_create_user_sem_tenant_falha_alto(auth):
    with pytest.raises(ValueError):
        auth.create_user("sem-tenant", "st@gasflow.local", "SenhaForte1!")


def test_platform_admin_so_por_papel_explicito():
    def ctx(role, tenant=COMPANY_TENANT_ID):
        return TenantContext(user_id="u1", tenant_id=tenant, role=role)

    assert is_platform_admin(ctx(SystemRole.ADMIN)) is True
    assert is_platform_admin(ctx(SystemRole.SYSTEM, tenant="outro")) is True
    # Pertencer à empresa não é privilégio:
    for role in (SystemRole.OPERATOR, SystemRole.MANAGER, SystemRole.DRIVER, SystemRole.VIEWER):
        assert is_platform_admin(ctx(role)) is False
    # ADMIN de outro tenant legado e SERVICE ficam fora:
    assert is_platform_admin(ctx(SystemRole.ADMIN, tenant="empresa-a")) is False
    assert is_platform_admin(ctx(SystemRole.SERVICE)) is False


def test_repositorio_sem_tenant_explicito_levanta():
    class Repo(TenantMixin):
        pass

    with pytest.raises(ValueError):
        Repo(db=None)
    with pytest.raises(ValueError):
        Repo(db=None, tenant_id="")
    assert Repo(db=None, tenant_id=COMPANY_TENANT_ID).tenant_id == COMPANY_TENANT_ID
