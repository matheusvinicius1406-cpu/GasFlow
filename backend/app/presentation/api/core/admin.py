"""Admin API — P0 3.3 (RBAC persistido + auditoria).

Todos os endpoints exigem permissão explícita via require_permission —
sem exceção. Mutações gravam auth_audit_log com before_json/after_json
(snapshot SEM segredos — senha nunca entra em log). Mutação de
role/permissão invalida o cache do PermissionPolicyLoader
(evento `permissions.changed`).

Nota: /auth (auth.py) mantém os endpoints legados (require_admin); este
router é a superfície fine-grained do admin console (3.4/3.5).
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.application.security.permission_policy_loader import get_policy_loader
from app.domain.security.models import SystemRole, TenantContext
from app.infrastructure.database.init_db import engine
from app.infrastructure.repositories.auth_model import AuthMembershipModel, AuthRoleModel, AuthUserModel
from app.infrastructure.repositories.delivery_model import DeliveryDriverModel
from app.presentation.dependencies import is_platform_admin, require_admin, require_permission
from app.presentation.schemas.delivery import CreateDriverResponse

router = APIRouter(prefix="/admin", tags=["admin"])


# ── Helpers ─────────────────────────────────────────────


def _session():
    from sqlalchemy.orm import Session as DBSession

    return DBSession(bind=engine)


# ── SEC-01: isolamento multi-tenant ─────────────────────
#
# `auth_users` é global (não tem tenant_id): a pertença de um usuário a uma
# empresa vive só em `auth_memberships`. Sem a checagem abaixo, qualquer
# admin enxergava/editava/reseta/desativava usuários de outras empresas
# (IDOR cross-tenant). A membership é a fronteira de tenant.


def _is_global_admin(ctx: TenantContext) -> bool:
    """Administrador global de plataforma — único papel global do modelo.

    `SystemRole.SYSTEM` é a identidade de serviço/plataforma (ROLE_PERMISSIONS
    = admin.*), construída fora do fluxo de membership por tenant. Preserva o
    acesso global legítimo; todo ADMIN de tenant continua estrito na
    membership do tenant da sessão.
    """
    return ctx.role == SystemRole.SYSTEM


def _has_membership(db, user_id: str, tenant_id: str) -> bool:
    return (
        db.query(AuthMembershipModel.id)
        .filter(AuthMembershipModel.user_id == user_id, AuthMembershipModel.tenant_id == tenant_id)
        .first()
        is not None
    )


def _ensure_actor_in_tenant(db, ctx: TenantContext) -> None:
    """SEC-01: exige membership do ATOR no tenant da sessão.

    `validate_token` deriva o papel da membership, mas as permissões vêm
    também de `user_permissions_override` — usuário sem membership nenhuma
    no tenant poderia passar no `require_permission` e operar a administração
    da empresa. 403 (o tenant é o da própria sessão; não vaza nada).
    """
    if _is_global_admin(ctx):
        return
    if not _has_membership(db, ctx.user_id, ctx.tenant_id):
        raise HTTPException(status_code=403, detail="Tenant membership required")


def _get_tenant_user(db, ctx: TenantContext, user_id: str) -> AuthUserModel:
    """SEC-01: carrega o usuário-alvo só se ele pertence ao tenant do ator.

    Responde 404 (não 403) quando o id existe em outra empresa — um 403
    confirmaria a existência do recurso alheio. Usuário multi-tenant passa:
    basta membership no tenant do ator (as mutações continuam afetando a
    conta global — status/senha são colunas globais por design).
    """
    user = db.query(AuthUserModel).filter(AuthUserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if _is_global_admin(ctx):
        return user
    if not _has_membership(db, user_id, ctx.tenant_id):
        raise HTTPException(status_code=404, detail="User not found")
    return user


def _scoped_users_query(db, ctx: TenantContext):
    """Query de usuários restrita aos membros do tenant do ator."""
    query = db.query(AuthUserModel)
    if not _is_global_admin(ctx):
        query = query.filter(
            AuthUserModel.id.in_(
                select(AuthMembershipModel.user_id).where(AuthMembershipModel.tenant_id == ctx.tenant_id)
            )
        )
    return query


def _reject_global_role(role) -> None:
    """SEC-01: a administração por tenant não pode cunhar papel global.

    `SYSTEM` concede admin.* e ainda o cartão de administrador global de
    `_is_global_admin` — atribuído aqui, um admin de empresa nomearia um
    administrador de todas as empresas.

    `SERVICE` (P0 multiempresa) também é recusado aqui: é identidade interna de
    máquina-para-máquina, sem linha em `auth_roles` (invariante do enum
    `SystemRole.SERVICE`). A guarda vale mesmo se uma instalação legada tiver a
    linha — criada pelo loop de defaults anterior a esta correção — para que
    ninguém consiga associar um usuário a uma identidade de serviço.
    """
    if role is None:
        return
    if role.system_role == SystemRole.SYSTEM.value:
        raise HTTPException(status_code=400, detail="SYSTEM role cannot be assigned from tenant admin")
    if role.system_role == SystemRole.SERVICE.value:
        raise HTTPException(status_code=400, detail="SERVICE is an internal identity and cannot be assigned to users")


def _ensure_unique_username(db, user_id: Optional[str], username: str) -> None:
    """SEC-01B: unicidade de username é GLOBAL (uq_auth_user_username) —
    o conflito com conta de OUTRA empresa respondia 500 (IntegrityError)
    expondo stack interno. Mesmo contrato do POST (400 controlado)."""
    query = db.query(AuthUserModel.id).filter(AuthUserModel.username == username)
    if user_id:
        query = query.filter(AuthUserModel.id != user_id)
    if query.first() is not None:
        raise HTTPException(status_code=400, detail="Username already exists")


def _commit_or_username_conflict(db) -> None:
    """Rede de segurança p/ corrida no INSERT: violar o unique de username
    vira 400 controlado, nunca 500. Outras violações seguem como erro."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "username" in str(exc).lower():
            raise HTTPException(status_code=400, detail="Username already exists") from exc
        raise


def _audit_mutation(
    ctx: TenantContext,
    action: str,
    resource: str,
    resource_id: str,
    before: Optional[dict],
    after: Optional[dict],
) -> None:
    """Grava mutação sensível em auth_audit_log com before/after.

    Snapshot SEM segredos: password_hash e password são sempre removidos.
    """

    from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository

    def _clean(snapshot: Optional[dict]) -> Optional[dict]:
        if snapshot is None:
            return None
        return {k: v for k, v in snapshot.items() if k not in ("password", "password_hash")}

    db = _session()
    try:
        SQLAlchemyAuditRepository(db).create(
            actor_id=ctx.user_id,
            tenant_id=ctx.tenant_id,
            action=action,
            resource=resource,
            resource_id=resource_id,
            before_json=_clean(before),
            after_json=_clean(after),
            platform="desktop",
        )
    finally:
        db.close()


def _user_snapshot(user: AuthUserModel) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "display_name": user.display_name,
        "status": user.status,
        "role_id": user.role_id,
        "must_change_password": bool(user.must_change_password),
    }


def _generate_temp_password() -> str:
    """Senha temporária legível para ditado: 3 grupos de 4 (A-Z, 2-9 sem ambíguos)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
    return "-".join(groups)


def _resolve_role(db, role_id: Optional[str], role_name: Optional[str]):
    if role_id:
        return db.query(AuthRoleModel).filter(AuthRoleModel.id == role_id).first()
    if role_name:
        return db.query(AuthRoleModel).filter(AuthRoleModel.name == role_name).first()
    return None


# ── Schemas ─────────────────────────────────────────────


class CreateUserBody(BaseModel):
    username: str = Field(..., min_length=3, max_length=100)
    email: str = Field(..., min_length=5, max_length=200)
    password: str = Field(..., min_length=6, max_length=200)
    display_name: str = ""
    role_id: Optional[str] = None
    role: Optional[str] = None  # nome do role (ex.: "OPERATOR") — atalho


class UpdateUserBody(BaseModel):
    username: Optional[str] = Field(None, min_length=3, max_length=100)
    email: Optional[str] = Field(None, min_length=5, max_length=200)
    display_name: Optional[str] = Field(None, max_length=200)
    role_id: Optional[str] = None


class ResetPasswordResponse(BaseModel):
    success: bool
    temporary_password: str
    must_change_password: bool


class CreateDriverBody(BaseModel):
    """Cadastro do entregador: cria a entidade de negócio + a credencial."""

    name: str = Field(..., min_length=1, max_length=200)
    phone: str = Field(..., min_length=1, max_length=50)
    document: Optional[str] = Field(None, max_length=50)  # CPF/CNH (nullable)
    username: Optional[str] = Field(None, min_length=3, max_length=100)


# O contrato de resposta do cadastro de entregador mora em
# `presentation/schemas/delivery.py`: os dois entrypoints (canônico e alias)
# devolvem o mesmo formato.


class UpdateRolePermissionsBody(BaseModel):
    permissions: List[str] = Field(..., description="Lista completa de permissões do role")


# ── Users ───────────────────────────────────────────────


@router.get("/users")
async def list_users(
    ctx: TenantContext = Depends(require_permission("user.read")),
    search: Optional[str] = None,
    role_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = Query(200, ge=1, le=1000),
):
    db = _session()
    try:
        # SEC-01: antes listava TODAS as auth_users (todas as empresas).
        _ensure_actor_in_tenant(db, ctx)
        query = _scoped_users_query(db, ctx)
        if search:
            like = f"%{search}%"
            query = query.filter(
                AuthUserModel.username.ilike(like)
                | AuthUserModel.email.ilike(like)
                | AuthUserModel.display_name.ilike(like)
            )
        if role_id:
            query = query.filter(AuthUserModel.role_id == role_id)
        if status:
            query = query.filter(AuthUserModel.status == status)
        users = query.limit(limit).all()
        return {
            "users": [
                {
                    "id": u.id,
                    "username": u.username,
                    "email": u.email,
                    "display_name": u.display_name,
                    "status": u.status,
                    "role_id": u.role_id,
                    "must_change_password": bool(u.must_change_password),
                    "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
                    "created_at": u.created_at.isoformat() if u.created_at else None,
                }
                for u in users
            ]
        }
    finally:
        db.close()


@router.post("/users", status_code=201)
async def create_user(
    body: CreateUserBody,
    ctx: TenantContext = Depends(require_permission("user.create")),
):
    from app.domain.security.models import hash_password

    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        _ensure_unique_username(db, None, body.username)

        role = _resolve_role(db, body.role_id, body.role)
        if role is None:
            raise HTTPException(status_code=400, detail="Role not found")
        _reject_global_role(role)

        user = AuthUserModel(
            id=str(uuid.uuid4()),
            username=body.username,
            email=body.email,
            display_name=body.display_name or body.username,
            password_hash=hash_password(body.password),
            status="ACTIVE",
            role_id=role.id,
            must_change_password=True,
            created_by=ctx.user_id,
        )
        # A membership é obrigatória: `validate_token` resolve o papel lendo
        # `auth_memberships` (não `auth_users.role_id`) — sem ela o login cai
        # em OPERATOR sem permissões. Mesma transação que o usuário.
        db.add(
            AuthMembershipModel(
                id=str(uuid.uuid4()),
                user_id=user.id,
                tenant_id=ctx.tenant_id,
                role_id=role.id,
            )
        )
        db.add(user)
        _commit_or_username_conflict(db)
        db.refresh(user)

        _audit_mutation(ctx, "USER_CREATED", "user", str(user.id), None, _user_snapshot(user))
        return {"success": True, "user_id": user.id}
    finally:
        db.close()


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    body: UpdateUserBody,
    ctx: TenantContext = Depends(require_permission("user.update")),
):
    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        user = _get_tenant_user(db, ctx, user_id)
        # SEC-01B: renomear para username de OUTRA empresa violava o unique
        # global no commit → 500. Checagem prévia (400) + rede no commit.
        if body.username is not None:
            _ensure_unique_username(db, user_id, body.username)
        before = _user_snapshot(user)

        if body.role_id is not None:
            role = db.query(AuthRoleModel).filter(AuthRoleModel.id == body.role_id).first()
            if not role:
                raise HTTPException(status_code=400, detail="Role not found")
            _reject_global_role(role)
        for field in ("username", "email", "display_name", "role_id"):
            value = getattr(body, field)
            if value is not None:
                setattr(user, field, value)
        user.updated_at = datetime.utcnow()
        if body.role_id is not None:
            # Troca de papel precisa refletir na membership (fonte que
            # `validate_token` lê) — upsert no tenant do ator.
            membership = (
                db.query(AuthMembershipModel)
                .filter(
                    AuthMembershipModel.user_id == user_id,
                    AuthMembershipModel.tenant_id == ctx.tenant_id,
                )
                .first()
            )
            if membership:
                membership.role_id = body.role_id
            else:
                db.add(
                    AuthMembershipModel(
                        id=str(uuid.uuid4()),
                        user_id=user_id,
                        tenant_id=ctx.tenant_id,
                        role_id=body.role_id,
                    )
                )
            get_policy_loader().invalidate_user(user_id)
        _commit_or_username_conflict(db)
        db.refresh(user)

        _audit_mutation(ctx, "RESOURCE_MODIFIED", "user", user.id, before, _user_snapshot(user))
        return {"success": True, "user": _user_snapshot(user)}
    finally:
        db.close()


@router.post("/users/{user_id}/reset-password", response_model=ResetPasswordResponse)
async def reset_password(
    user_id: str,
    ctx: TenantContext = Depends(require_permission("user.reset_password")),
):
    """Gera senha temporária (bcrypt), força troca no próximo login.

    A senha volta ao caller UMA vez e nunca vai para log/audit.
    """
    from app.domain.security.models import hash_password

    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        user = _get_tenant_user(db, ctx, user_id)
        before = _user_snapshot(user)

        temp_password = _generate_temp_password()
        user.password_hash = hash_password(temp_password)
        user.must_change_password = True
        user.updated_at = datetime.utcnow()
        db.commit()

        _audit_mutation(
            ctx,
            "PASSWORD_CHANGED",
            "user",
            user.id,
            before,
            {"must_change_password": True, "reset_by": ctx.user_id},
        )
        return ResetPasswordResponse(success=True, temporary_password=temp_password, must_change_password=True)
    finally:
        db.close()


@router.post("/users/{user_id}/deactivate")
async def deactivate_user(
    user_id: str,
    ctx: TenantContext = Depends(require_permission("user.deactivate")),
):
    """Soft delete: status=DISABLED (preserva histórico e auditoria).

    SEC-01B (contrato documentado, comportamento INALTERADO):
    - **Desativar conta** (aqui): coluna global `auth_users.status` — o login
      cessa em TODOS os tenants onde o usuário é membro. Efeito colateral
      esperado para usuário multi-tenant (conta é única por design).
    - **Revogar membership** (auth_memberships): não existe endpoint hoje —
      só remoção direta no DB. É o que corta o acesso a UM tenant sem tocar
      nos demais.
    - **Suspender só em uma empresa**: exige revogar a membership daquele
      tenant (sem endpoint) ou um status por tenant (coluna nova) — modelo
      atual não tem. Contrato de produto recomendado: desativação global
      explicitamente rotulada como "conta inteira" + fluxo de revogação de
      membership por tenant; implementação em elemento separado (não SEC-01B).
    """
    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        user = _get_tenant_user(db, ctx, user_id)
        if user.id == ctx.user_id:
            raise HTTPException(status_code=400, detail="Cannot deactivate yourself")
        before = _user_snapshot(user)

        user.status = "DISABLED"
        user.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(user)

        _audit_mutation(ctx, "USER_DISABLED", "user", user.id, before, _user_snapshot(user))
        return {"success": True, "user": _user_snapshot(user)}
    finally:
        db.close()


@router.post("/users/{user_id}/activate")
async def activate_user(
    user_id: str,
    ctx: TenantContext = Depends(require_permission("user.deactivate")),
):
    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        user = _get_tenant_user(db, ctx, user_id)
        before = _user_snapshot(user)

        user.status = "ACTIVE"
        user.failed_login_attempts = 0
        user.locked_until = None
        user.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(user)

        _audit_mutation(ctx, "RESOURCE_MODIFIED", "user", user.id, before, _user_snapshot(user))
        return {"success": True, "user": _user_snapshot(user)}
    finally:
        db.close()


# ── Drivers (entregador ↔ credencial) ───────────────────


def _driver_role(db):
    return db.query(AuthRoleModel).filter(AuthRoleModel.name == "DRIVER").first()


def _find_driver_user(db, ctx: TenantContext, driver_id: str, role_id: Optional[str]):
    """SEC-01: credencial do entregador restrita ao tenant do ator.

    `auth_users.driver_id` guarda o `codigo`, sequencial POR TENANT (dois
    empresas têm "000001"): sem o escopo, `.first()` podia devolver a
    credencial — e o reset de senha batia — em outra empresa.
    """
    query = _scoped_users_query(db, ctx).filter(AuthUserModel.driver_id == driver_id)
    if role_id:
        query = query.filter(AuthUserModel.role_id == role_id)
    return query.first()


def _driver_payload(driver: DeliveryDriverModel, user: Optional[AuthUserModel]) -> dict:
    """Serializa entregador + credencial vinculada. NUNCA inclui senha/hash."""
    return {
        "driver_id": driver.codigo,
        "name": driver.nome,
        "phone": driver.telefone,
        "document": driver.document,
        "active": bool(driver.ativo),
        "status": driver.status,
        "username": user.username if user else None,
        "credential_status": user.status if user else None,
        "must_change_password": bool(user.must_change_password) if user else None,
    }


@router.get("/drivers")
async def list_drivers(ctx: TenantContext = Depends(require_permission("user.read"))):
    """Lista entregadores do tenant com a credencial vinculada (sem senha)."""
    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        role = _driver_role(db)
        drivers = (
            db.query(DeliveryDriverModel)
            .filter(DeliveryDriverModel.tenant_id == ctx.tenant_id)
            .order_by(DeliveryDriverModel.codigo)
            .all()
        )
        # SEC-01: credenciais também escopadas — `driver_id` (codigo) colide
        # entre tenants; sem o filtro o username de outra empresa vazava aqui.
        users = {
            u.driver_id: u
            for u in _scoped_users_query(db, ctx).filter(AuthUserModel.driver_id.isnot(None)).all()
            if role is None or u.role_id == role.id
        }
        return {"drivers": [_driver_payload(d, users.get(d.codigo)) for d in drivers]}
    finally:
        db.close()


@router.post("/drivers", status_code=201, response_model=CreateDriverResponse)
async def create_driver(
    body: CreateDriverBody,
    ctx: TenantContext = Depends(require_permission("user.create")),
):
    """Cadastra o entregador: entidade `delivery_drivers` + credencial de acesso.

    Cria a entidade de negócio e o `User(role=DRIVER, driver_id=codigo,
    must_change_password=True)` na MESMA transação. A senha temporária aparece
    apenas nesta resposta — nunca em log/audit/listagem.

    O efeito vive no `CreateDriverWithCredentialUseCase` (camada de aplicação),
    compartilhado com o alias `POST /delivery/drivers` — uma implementação, dois
    entrypoints, para não voltarem a divergir (o alias criava entregador sem
    login).
    """
    from app.application.delivery.use_cases import (
        CreateDriverWithCredentialUseCase,
        DriverRoleMissingError,
        DriverUsernameTakenError,
    )

    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        try:
            result = CreateDriverWithCredentialUseCase(db, ctx.tenant_id, actor_id=ctx.user_id or "").execute(
                nome=body.name,
                telefone=body.phone,
                document=body.document,
                username=body.username,
            )
        except DriverRoleMissingError as exc:
            raise HTTPException(status_code=400, detail="Role DRIVER not found") from exc
        except DriverUsernameTakenError as exc:
            raise HTTPException(status_code=400, detail="Username already exists") from exc
    finally:
        db.close()

    return CreateDriverResponse(
        driver_id=result["driver_id"],
        username=result["username"],
        temporary_password=result["temporary_password"],
    )


@router.post("/drivers/{driver_id}/reset-password", response_model=ResetPasswordResponse)
async def reset_driver_password(
    driver_id: str,
    ctx: TenantContext = Depends(require_permission("user.reset_password")),
):
    """Nova senha temporária para o entregador; religa a troca obrigatória."""
    from app.domain.security.models import hash_password

    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        role = _driver_role(db)
        user = _find_driver_user(db, ctx, driver_id, role.id if role else None)
        if not user:
            raise HTTPException(status_code=404, detail="Driver credential not found")
        before = _user_snapshot(user)

        temp_password = _generate_temp_password()
        user.password_hash = hash_password(temp_password)
        user.must_change_password = True
        user.updated_at = datetime.utcnow()
        db.commit()

        _audit_mutation(ctx, "PASSWORD_CHANGED", "driver", driver_id, before, {"must_change_password": True})
        return ResetPasswordResponse(success=True, temporary_password=temp_password, must_change_password=True)
    finally:
        db.close()


@router.delete("/drivers/{driver_id}")
async def deactivate_driver(
    driver_id: str,
    ctx: TenantContext = Depends(require_admin),
):
    """Exclui o entregador (soft delete): cadastro, credencial e rastreio.

    Desativa o cadastro (`ativo`) e o estado operacional (`status`), desliga o
    `User` vinculado, revoga as sessões e incrementa o `tracking_epoch` — os
    links públicos de rastreio já emitidos passam a responder 410. Fica o
    registro completo em `auth_audit_log`.

    Entrega em rota (ASSIGNED/DISPATCHED/EN_ROUTE) → **409**, e o entregador
    continua ativo: excluir deixaria entrega órfã.

    O efeito vive no `DeleteDriverUseCase`, compartilhado com o alias
    `PATCH /delivery-drivers/{codigo}/disable` — uma implementação, dois
    entrypoints.
    """
    from app.application.delivery.use_cases import DeleteDriverUseCase, DriverInRouteError

    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        result = DeleteDriverUseCase(db, ctx.tenant_id, actor_id=ctx.user_id or "").execute(driver_id)
    except DriverInRouteError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        db.close()

    if not result:
        raise HTTPException(status_code=404, detail="Driver not found")
    return {"success": True, **result}


# ── Roles ───────────────────────────────────────────────


@router.get("/roles")
async def list_roles(ctx: TenantContext = Depends(require_permission("role.manage"))):
    db = _session()
    try:
        # SEC-01B: mesmo contrato dos endpoints de usuário — membership no
        # tenant da sessão é o que autoriza a administração (leitura do
        # catálogo permanece permitida a qualquer admin de empresa).
        _ensure_actor_in_tenant(db, ctx)
        roles = db.query(AuthRoleModel).order_by(AuthRoleModel.name).all()
        return {
            "roles": [
                {
                    "id": r.id,
                    "name": r.name,
                    "system_role": r.system_role,
                    "permissions": r.permissions or [],
                }
                for r in roles
            ]
        }
    finally:
        db.close()


@router.patch("/roles/{role_id}/permissions")
async def update_role_permissions(
    role_id: str,
    body: UpdateRolePermissionsBody,
    ctx: TenantContext = Depends(require_permission("permission.assign")),
):
    """Atualiza a matriz role→permissões (JSON do auth_roles) e a normalizada.

    Invalida o cache do PermissionPolicyLoader (permissions.changed).

    SEC-01B: a matriz é GLOBAL (auth_roles/role_permissions não têm
    tenant_id) e vale para todas as empresas do deploy — admin de uma empresa
    alterava permissões usadas por outra (cross-tenant indireto). Muta só
    administrador de plataforma (is_platform_admin). Roles por tenant é a
    evolução documentada — não introduzida aqui.
    """
    from sqlalchemy import text

    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        if not is_platform_admin(ctx):
            raise HTTPException(
                status_code=403,
                detail="Global role permissions can only be changed by platform administrators",
            )
        role = db.query(AuthRoleModel).filter(AuthRoleModel.id == role_id).first()
        if not role:
            raise HTTPException(status_code=404, detail="Role not found")
        if role.system_role == SystemRole.SERVICE.value:
            # `SERVICE` nunca carrega permissões (identidade de request com
            # permissions=set()); uma linha legada não pode virar role de
            # usuário por este caminho.
            raise HTTPException(status_code=400, detail="SERVICE role cannot receive permissions")
        before = {"name": role.name, "permissions": list(role.permissions or [])}

        # Valida códigos contra o catálogo (desconhecido = 400).
        id_by_code = {row.code: row.id for row in db.execute(text("SELECT id, code FROM permissions")).fetchall()}
        unknown = [c for c in body.permissions if c not in id_by_code]
        if unknown:
            raise HTTPException(status_code=400, detail=f"Unknown permissions: {unknown}")

        # 1. JSON legacy (fonte do loader quando matriz vazia).
        role.permissions = sorted(set(body.permissions))
        # 2. Matriz normalizada (fonte primária do loader).
        db.execute(text("DELETE FROM role_permissions WHERE role_id = :rid"), {"rid": role_id})
        for code in sorted(set(body.permissions)):
            db.execute(
                # `ON CONFLICT DO NOTHING` e não `INSERT OR IGNORE`: a segunda é
                # sintaxe só do SQLite e quebra no PostgreSQL (produção/E2E).
                text(
                    "INSERT INTO role_permissions (role_id, permission_id) VALUES (:rid, :pid) ON CONFLICT DO NOTHING"
                ),
                {"rid": role_id, "pid": id_by_code[code]},
            )
        db.commit()

        # permissions.changed: cache de 60s não pode servir dados velhos.
        get_policy_loader().invalidate_all()

        _audit_mutation(
            ctx,
            "ROLE_CHANGED",
            "role",
            role_id,
            before,
            {"name": role.name, "permissions": role.permissions},
        )
        return {"success": True, "role": {"id": role.id, "name": role.name, "permissions": role.permissions}}
    finally:
        db.close()


# ── Individual permission overrides (RBAC por funcionário) ──


class PermissionOverrideBody(BaseModel):
    granted: bool = Field(..., description="True concede, False revoga a permissão herdada")
    reason: Optional[str] = Field(None, max_length=300)


def _require_override_admin(ctx: TenantContext) -> None:
    """Gerenciar permissões individuais é exclusivo do admin da empresa."""
    if not is_platform_admin(ctx):
        raise HTTPException(
            status_code=403,
            detail="Permission management is restricted to administrators",
        )


def _permission_catalog(db) -> dict[str, int]:
    from sqlalchemy import text

    return {
        row.code: row.id
        for row in db.execute(text("SELECT id, code FROM permissions")).fetchall()
    }


def _user_role_permissions(db, user: AuthUserModel, tenant_id: str) -> set[str]:
    from sqlalchemy import text

    membership = (
        db.query(AuthMembershipModel)
        .filter(AuthMembershipModel.user_id == user.id, AuthMembershipModel.tenant_id == tenant_id)
        .first()
    )
    role_id = membership.role_id if membership else user.role_id
    if not role_id:
        return set()
    rows = db.execute(
        text(
            "SELECT p.code FROM role_permissions rp "
            "JOIN permissions p ON p.id = rp.permission_id WHERE rp.role_id = :rid"
        ),
        {"rid": role_id},
    ).fetchall()
    perms = {row.code for row in rows}
    if perms:
        return perms
    role = db.query(AuthRoleModel).filter(AuthRoleModel.id == role_id).first()
    if role and role.permissions:
        return set(role.permissions)
    return set()


def _user_overrides(db, user_id: str) -> list[dict]:
    from sqlalchemy import text

    rows = db.execute(
        text(
            "SELECT o.id, p.code, o.granted, o.created_by, o.created_at "
            "FROM user_permissions_override o "
            "JOIN permissions p ON p.id = o.permission_id "
            "WHERE o.user_id = :uid ORDER BY p.code"
        ),
        {"uid": user_id},
    ).fetchall()
    return [
        {
            "id": row.id,
            "permission": row.code,
            "granted": bool(row.granted),
            "created_by": row.created_by,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def _effective_permissions(role_perms: set[str], overrides: list[dict]) -> set[str]:
    effective = set(role_perms)
    for override in overrides:
        if override["granted"]:
            effective.add(override["permission"])
        else:
            effective.discard(override["permission"])
    return effective


@router.get("/users/{user_id}/permissions")
async def get_user_permissions(
    user_id: str,
    ctx: TenantContext = Depends(require_permission("permission.assign")),
):
    """Permissões herdadas, overrides individuais e efetivas do usuário."""
    _require_override_admin(ctx)
    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        user = _get_tenant_user(db, ctx, user_id)
        role_perms = _user_role_permissions(db, user, ctx.tenant_id)
        overrides = _user_overrides(db, user_id)
        effective = _effective_permissions(role_perms, overrides)
        return {
            "user_id": user.id,
            "username": user.username,
            "role_permissions": sorted(role_perms),
            "overrides": overrides,
            "effective_permissions": sorted(effective),
        }
    finally:
        db.close()


@router.put("/users/{user_id}/permissions/{permission_code}")
async def set_user_permission_override(
    user_id: str,
    permission_code: str,
    body: PermissionOverrideBody,
    ctx: TenantContext = Depends(require_permission("permission.assign")),
):
    """Concede (granted=true) ou revoga (granted=false) permissão individual.

    Efeito imediato: invalida o cache do PermissionPolicyLoader do usuário.
    Auditado com ator, afetado, permissão, antes/depois e resultado.
    """
    from datetime import datetime as _dt

    from sqlalchemy import text

    _require_override_admin(ctx)
    if user_id == ctx.user_id:
        raise HTTPException(status_code=403, detail="Cannot modify own permissions")
    if permission_code.endswith(".*"):
        raise HTTPException(status_code=400, detail="Wildcard permissions cannot be overridden individually")

    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        user = _get_tenant_user(db, ctx, user_id)
        catalog = _permission_catalog(db)
        permission_id = catalog.get(permission_code)
        if permission_id is None:
            raise HTTPException(status_code=400, detail=f"Unknown permission: {permission_code}")

        role_perms = _user_role_permissions(db, user, ctx.tenant_id)
        existing = db.execute(
            text(
                "SELECT id, granted FROM user_permissions_override "
                "WHERE user_id = :uid AND permission_id = :pid"
            ),
            {"uid": user_id, "pid": permission_id},
        ).fetchone()
        before = {
            "actor_id": ctx.user_id,
            "target_user_id": user.id,
            "target_username": user.username,
            "permission": permission_code,
            "inherited": permission_code in role_perms,
            "override": None if existing is None else bool(existing.granted),
            "effective": (permission_code in role_perms) if existing is None else (
                True if existing.granted else False
            ),
        }
        if existing is None:
            db.execute(
                text(
                    "INSERT INTO user_permissions_override "
                    "(user_id, permission_id, granted, created_by, created_at) "
                    "VALUES (:uid, :pid, :granted, :by, :at)"
                ),
                {
                    "uid": user_id,
                    "pid": permission_id,
                    "granted": 1 if body.granted else 0,
                    "by": ctx.user_id,
                    "at": _dt.utcnow(),
                },
            )
        else:
            db.execute(
                text("UPDATE user_permissions_override SET granted = :granted WHERE id = :id"),
                {"granted": 1 if body.granted else 0, "id": existing.id},
            )
        db.commit()

        # Revogação/concessão com efeito imediato: não espera TTL de 60s.
        get_policy_loader().invalidate_user(user_id)

        after = {
            "actor_id": ctx.user_id,
            "target_user_id": user.id,
            "target_username": user.username,
            "permission": permission_code,
            "inherited": permission_code in role_perms,
            "override": bool(body.granted),
            "effective": bool(body.granted) if body.granted else (permission_code in role_perms),
            "result": "SUCCESS",
            "reason": body.reason,
        }
        action = "PERMISSION_OVERRIDE_GRANTED" if body.granted else "PERMISSION_OVERRIDE_REVOKED"
        _audit_mutation(ctx, action, "user_permission_override", user.id, before, after)
        return {
            "success": True,
            "user_id": user.id,
            "permission": permission_code,
            "granted": bool(body.granted),
        }
    finally:
        db.close()


@router.delete("/users/{user_id}/permissions/{permission_code}")
async def delete_user_permission_override(
    user_id: str,
    permission_code: str,
    ctx: TenantContext = Depends(require_permission("permission.assign")),
):
    """Remove o override individual (volta a valer a permissão do papel)."""
    from sqlalchemy import text

    _require_override_admin(ctx)
    if user_id == ctx.user_id:
        raise HTTPException(status_code=403, detail="Cannot modify own permissions")
    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        user = _get_tenant_user(db, ctx, user_id)
        catalog = _permission_catalog(db)
        permission_id = catalog.get(permission_code)
        if permission_id is None:
            raise HTTPException(status_code=400, detail=f"Unknown permission: {permission_code}")
        existing = db.execute(
            text(
                "SELECT id, granted FROM user_permissions_override "
                "WHERE user_id = :uid AND permission_id = :pid"
            ),
            {"uid": user_id, "pid": permission_id},
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Override not found")
        role_perms = _user_role_permissions(db, user, ctx.tenant_id)
        before = {
            "actor_id": ctx.user_id,
            "target_user_id": user.id,
            "target_username": user.username,
            "permission": permission_code,
            "inherited": permission_code in role_perms,
            "override": bool(existing.granted),
            "effective": True if existing.granted else (permission_code in role_perms),
        }
        db.execute(
            text("DELETE FROM user_permissions_override WHERE id = :id"),
            {"id": existing.id},
        )
        db.commit()
        get_policy_loader().invalidate_user(user_id)
        after = {
            "actor_id": ctx.user_id,
            "target_user_id": user.id,
            "target_username": user.username,
            "permission": permission_code,
            "inherited": permission_code in role_perms,
            "override": None,
            "effective": permission_code in role_perms,
            "result": "SUCCESS",
        }
        _audit_mutation(ctx, "PERMISSION_OVERRIDE_REMOVED", "user_permission_override", user.id, before, after)
        return {"success": True, "user_id": user.id, "permission": permission_code}
    finally:
        db.close()


@router.get("/users/{user_id}/permissions/history")
async def get_user_permissions_history(
    user_id: str,
    ctx: TenantContext = Depends(require_permission("permission.assign")),
    limit: int = Query(100, ge=1, le=500),
):
    """Histórico auditável de concessões/revogações do usuário."""
    from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository

    _require_override_admin(ctx)
    db = _session()
    try:
        _ensure_actor_in_tenant(db, ctx)
        _get_tenant_user(db, ctx, user_id)
        rows = SQLAlchemyAuditRepository(db).list_filtered(
            tenant_id=ctx.tenant_id,
            resource="user_permission_override",
            limit=limit,
        )
        return {
            "user_id": user_id,
            "records": [
                {
                    "id": r.id,
                    "actor_id": r.actor_id,
                    "action": r.action,
                    "resource": r.resource,
                    "resource_id": r.resource_id,
                    "result": r.result,
                    "timestamp": r.timestamp.isoformat(),
                    "before_json": r.before_json,
                    "after_json": r.after_json,
                    "platform": r.platform,
                }
                for r in rows
                if r.resource_id == user_id
                and str(r.action).startswith("PERMISSION_OVERRIDE_")
            ],
        }
    finally:
        db.close()


# ── Audit ───────────────────────────────────────────────


@router.get("/audit")
async def list_audit(
    ctx: TenantContext = Depends(require_permission("audit.view")),
    actor_id: Optional[str] = None,
    action: Optional[str] = None,
    resource: Optional[str] = None,
    from_ts: Optional[datetime] = None,
    to_ts: Optional[datetime] = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
):
    db = _session()
    try:
        from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository

        # SEC-01B: auditoria é filtrada por tenant, mas a membership do ator
        # continua sendo a fronteira — consistente com o resto do router.
        _ensure_actor_in_tenant(db, ctx)
        rows = SQLAlchemyAuditRepository(db).list_filtered(
            tenant_id=ctx.tenant_id,
            actor_id=actor_id,
            action=action,
            resource=resource,
            from_ts=from_ts,
            to_ts=to_ts,
            offset=offset,
            limit=limit,
        )
        return {
            "records": [
                {
                    "id": r.id,
                    "actor_id": r.actor_id,
                    "action": r.action,
                    "resource": r.resource,
                    "resource_id": r.resource_id,
                    "result": r.result,
                    "timestamp": r.timestamp.isoformat(),
                    "before_json": r.before_json,
                    "after_json": r.after_json,
                    "platform": r.platform,
                }
                for r in rows
            ]
        }
    finally:
        db.close()


# ── Credenciais de serviço (impressão, relay e dispositivos) ────────────
#
# Ciclo de vida administrativo do que o Desktop usa como identidade de
# máquina. Duas regras que o endpoint garante:
#
# 1. a chave em claro aparece UMA vez (criação/rotação) e nunca mais — o
#    banco guarda só SHA-256, e a listagem devolve apenas prefixo/escopos;
# 2. administrar credencial é operação de ADMIN do PRÓPRIO tenant: um
#    administrador de outra empresa recebe 404 (não 403, que confirmaria a
#    existência do recurso alheio).
#
# A recuperação após perda do cofre do Desktop é a ROTAÇÃO: o administrador
# confere fisicamente o dispositivo, obtém a chave nova aqui e a instala no
# app. O seed de boot nunca sobrescreve a credencial registrada — aceitar
# automaticamente qualquer chave nova enviada pelo Desktop seria um bypass
# de autenticação, não uma recuperação.


class CreateDeviceCredentialBody(BaseModel):
    """Cadastro de um dispositivo no modo central."""

    device_id: str = Field(..., min_length=2, max_length=40, description="Apelido estável (hostname/patrimônio)")
    scopes: List[str] = Field(
        default_factory=lambda: ["printer.agent", "driver.relay"],
        description="Escopos mínimos do dispositivo",
    )


class RotateCredentialBody(BaseModel):
    """Janela de transição opcional para o componente receber a chave nova."""

    grace_minutes: int = Field(0, ge=0, le=120)


def _service_credential_repo():
    from app.infrastructure.repositories.service_credential_repository import (
        SQLAlchemyServiceCredentialRepository,
    )

    return SQLAlchemyServiceCredentialRepository(_session())


def _credential_public(credential) -> dict:
    """Snapshot público: nunca inclui chave, hash ou hash anterior."""
    from app.domain.security.service_credential import is_device_credential

    return {
        "name": credential.name,
        "kind": "device" if is_device_credential(credential.name) else "service",
        "tenant_id": credential.tenant_id,
        "scopes": sorted(credential.scopes),
        "status": credential.status.value,
        "key_prefix": credential.key_prefix,
        "created_at": credential.created_at.isoformat() if credential.created_at else None,
        "updated_at": credential.updated_at.isoformat() if credential.updated_at else None,
        "revoked_at": credential.revoked_at.isoformat() if credential.revoked_at else None,
        "previous_key_valid_until": (
            credential.previous_key_expires_at.isoformat()
            if credential.previous_key_expires_at
            else None
        ),
    }


def _get_tenant_credential(repo, ctx: TenantContext, name: str):
    """Carrega a credencial do tenant do ator; outro tenant é 404."""
    credential = repo.find_by_name(name)
    if credential is None or credential.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="Service credential not found")
    return credential


def _rotate_and_audit(ctx: TenantContext, name: str, grace_minutes: int) -> dict:
    """Rotação compartilhada entre o nome do serviço e o id do dispositivo."""
    repo = _service_credential_repo()
    db = repo.db
    try:
        before = _credential_public(_get_tenant_credential(repo, ctx, name))
        credential, key = repo.rotate_key(name, grace_minutes=grace_minutes)
        payload = {**_credential_public(credential), "service_key": key}
        _audit_mutation(
            ctx,
            "SERVICE_CREDENTIAL_ROTATED",
            "service_credential",
            credential.name,
            before,
            _credential_public(credential),
        )
        return payload
    finally:
        db.close()


@router.get("/service-credentials")
async def list_service_credentials(
    ctx: TenantContext = Depends(require_permission("settings.update")),
):
    """Credenciais do tenant (inclusive revogadas) — sem material secreto."""
    repo = _service_credential_repo()
    try:
        return {
            "credentials": [
                _credential_public(c) for c in repo.list_by_tenant(ctx.tenant_id, include_revoked=True)
            ]
        }
    finally:
        repo.db.close()


@router.post("/service-credentials/devices", status_code=201)
async def create_device_credential(
    body: CreateDeviceCredentialBody,
    ctx: TenantContext = Depends(require_permission("settings.update")),
):
    """Registra um dispositivo e devolve a chave UMA vez (instalar no app).

    O `device_id` é único globalmente: o mesmo apelido em outra empresa
    responde 409 — é o que impede um dispositivo de uma empresa ser adotado
    por outra. O tenant gravado é o da sessão do administrador; o corpo não
    escolhe empresa.
    """
    from app.domain.security.service_credential import device_credential_name, validate_device_id

    try:
        device_id = validate_device_id(body.device_id)
        name = device_credential_name(device_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    repo = _service_credential_repo()
    db = repo.db
    try:
        existing = repo.find_by_name(name)
        if existing is not None:
            # Mensagem igual nos dois casos: não confirma se o dispositivo
            # pertence a outra empresa.
            raise HTTPException(
                status_code=409,
                detail="device_id indisponível; se for este dispositivo, use a rotação",
            )
        try:
            credential, key = repo.register(
                name=name,
                tenant_id=ctx.tenant_id,
                scopes=body.scopes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        payload = {**_credential_public(credential), "service_key": key}
        _audit_mutation(
            ctx,
            "SERVICE_CREDENTIAL_CREATED",
            "service_credential",
            credential.name,
            None,
            _credential_public(credential),
        )
        return payload
    finally:
        db.close()


@router.post("/service-credentials/devices/{device_id}/rotate")
async def rotate_device_credential(
    device_id: str,
    body: RotateCredentialBody,
    ctx: TenantContext = Depends(require_permission("settings.update")),
):
    """Rotação/recuperação de um dispositivo (ex.: cofre do Desktop perdido)."""
    from app.domain.security.service_credential import device_credential_name, validate_device_id

    try:
        name = device_credential_name(validate_device_id(device_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _rotate_and_audit(ctx, name, body.grace_minutes)


@router.post("/service-credentials/{name}/rotate")
async def rotate_service_credential(
    name: str,
    body: RotateCredentialBody,
    ctx: TenantContext = Depends(require_permission("settings.update")),
):
    """Rotação explícita do serviço semeado (`print`, `relay`)."""
    return _rotate_and_audit(ctx, name, body.grace_minutes)


def _revoke_and_audit(ctx: TenantContext, name: str) -> dict:
    repo = _service_credential_repo()
    db = repo.db
    try:
        before = _credential_public(_get_tenant_credential(repo, ctx, name))
        revoked = repo.revoke(name)
        _audit_mutation(
            ctx,
            "SERVICE_CREDENTIAL_REVOKED",
            "service_credential",
            revoked.name,
            before,
            _credential_public(revoked),
        )
        return _credential_public(revoked)
    finally:
        db.close()


@router.post("/service-credentials/devices/{device_id}/revoke")
async def revoke_device_credential(
    device_id: str,
    ctx: TenantContext = Depends(require_permission("settings.update")),
):
    """Revoga a credencial de um dispositivo (efeito imediato)."""
    from app.domain.security.service_credential import device_credential_name, validate_device_id

    try:
        name = device_credential_name(validate_device_id(device_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _revoke_and_audit(ctx, name)


@router.post("/service-credentials/{name}/revoke")
async def revoke_service_credential(
    name: str,
    ctx: TenantContext = Depends(require_permission("settings.update")),
):
    """Revoga a credencial: chamadas seguintes recebem 401 na hora."""
    return _revoke_and_audit(ctx, name)
