"""
Auth API — FASE 13 + D2.4 QR Challenge

POST /auth/login — Authenticate (emite access JWT + refresh)
POST /auth/refresh — Rotaciona access+refresh (B5)
POST /auth/logout — Revoke session
GET /auth/me — Current user
GET /auth/users — List users (admin)
POST /auth/users — Create user (admin)
GET /auth/roles — List roles
GET /auth/audit — Audit log (admin)
POST /auth/challenge/generate — QR Challenge generate (admin)
GET /auth/challenge/{id}/status — QR Challenge status (admin)
POST /auth/challenge/consume — QR Challenge consume (public, rate-limited)
POST /auth/challenge/{id}/revoke — QR Challenge revoke (admin)
"""

import logging
from fastapi import APIRouter, HTTPException, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from typing import Optional

from app.core.client_ip import client_ip
from app.domain.security.models import TenantContext
from app.infrastructure.database.dependencies import get_db
from app.presentation.dependencies import (
    get_auth_service,
    get_tenant_context,
    is_platform_admin,
    require_admin,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


# ── QR Challenge Schemas ─────────────────────────────────


class GenerateChallengeRequest(BaseModel):
    driver_id: str = Field(..., min_length=1, max_length=100)


class GenerateChallengeResponse(BaseModel):
    ok: bool
    challenge_id: Optional[str] = None
    qr_payload: Optional[str] = None
    expires_at: Optional[str] = None
    expires_in_seconds: Optional[int] = None
    error: Optional[str] = None


class ChallengeStatusResponse(BaseModel):
    ok: bool
    challenge_id: Optional[str] = None
    status: Optional[str] = None
    expires_at: Optional[str] = None
    device_linked: Optional[bool] = None
    linked_at: Optional[str] = None
    error: Optional[str] = None


class ConsumeChallengeRequest(BaseModel):
    qr_payload: str = Field(..., min_length=1, max_length=200)
    device_name: str = Field(..., min_length=1, max_length=200)
    app_installation_id: str = Field(..., min_length=1, max_length=100)


class RevokeChallengeResponse(BaseModel):
    ok: bool
    message: Optional[str] = None
    error: Optional[str] = None


# ── Schemas ─────────────────────────────────────────────


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)
    # B5: a plataforma entra no access token (desktop x mobile). Default desktop
    # para não quebrar cliente que já chama /auth/login sem esse campo.
    platform: str = Field("desktop", max_length=20)


class LoginResponse(BaseModel):
    success: bool
    # `token` segue sendo o token opaco da sessão (compatibilidade); o console
    # usa `access_token` + `refresh_token`.
    token: Optional[str] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_type: str = "Bearer"
    expires_in: Optional[int] = None
    user: Optional[dict] = None
    tenant_id: Optional[str] = None
    role: Optional[str] = None
    expires_at: Optional[str] = None
    # Credencial assinada do relay (só entregador da empresa, quando o
    # segredo está configurado). Sem o campo aqui o pydantic descartava
    # o que o AuthService emitia e o cliente nunca recebia.
    relay_driver_token: Optional[str] = None
    error: Optional[str] = None


class RefreshRequest(BaseModel):
    """B5: corpo do refresh é o token opaco emitido no login."""

    refresh_token: str = Field(..., min_length=16, max_length=500)


class RefreshResponse(BaseModel):
    success: bool
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_type: str = "Bearer"
    expires_in: Optional[int] = None
    tenant_id: Optional[str] = None
    role: Optional[str] = None
    relay_driver_token: Optional[str] = None
    error: Optional[str] = None


class CreateUserRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=100)
    email: str = Field(..., min_length=5, max_length=200)
    password: str = Field(..., min_length=8, max_length=200)
    display_name: str = ""
    role: str = "OPERATOR"
    tenant_id: Optional[str] = None  # defaults to caller's tenant

    @field_validator("password")
    @classmethod
    def password_policy(cls, v: str) -> str:
        """Alinha a criação de usuário à política mínima de 8+ chars.

        Exige ao menos uma letra e um dígito (mantém compatibilidade com a
        política de senha temporária e com fixtures existentes)."""
        if not (any(c.isalpha() for c in v) and any(c.isdigit() for c in v)):
            raise ValueError("password must contain at least one letter and one digit")
        return v


class CreateTenantRequest(BaseModel):
    tenant_id: str = Field(..., min_length=2, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(..., min_length=1, max_length=200)


class ChangePasswordRequest(BaseModel):
    """P0 (3.8): troca obrigatória/self-service de senha.

    Política mínima (espelha a senha temporária do admin): 8+ chars,
    1 maiúscula, 1 minúscula, 1 dígito.
    """

    current_password: str = Field(..., min_length=1, max_length=200)
    new_password: str = Field(..., min_length=8, max_length=200)

    @field_validator("new_password")
    @classmethod
    def password_policy(cls, v: str) -> str:
        """8+ chars com maiúscula, minúscula e dígito (lookahead não existe
        no engine de regex do pydantic-core → validação explícita)."""
        if not (any(c.islower() for c in v) and any(c.isupper() for c in v) and any(c.isdigit() for c in v)):
            raise ValueError("password must contain uppercase, lowercase and digit")
        return v


class UserInfo(BaseModel):
    id: str
    username: str
    email: str
    display_name: str
    status: str


class TenantInfo(BaseModel):
    id: str
    name: str


# ── Endpoints ───────────────────────────────────────────


@router.post("/login", response_model=LoginResponse)
async def login(req: LoginRequest, request: Request):
    auth = get_auth_service()
    result = auth.login(
        req.username,
        req.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
        platform=req.platform,
    )
    if not result["success"]:
        raise HTTPException(status_code=401, detail=result["error"])
    return LoginResponse(**result)


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(req: RefreshRequest, request: Request):
    """B5: troca o refresh por um par novo (rotação com detecção de reuso).

    401 é a resposta para refresh inválido **e** para reuso de refresh já
    rotacionado (a sessão foi revogada no segundo caso) — o cliente deve voltar
    para a tela de login nos dois.
    """
    auth = get_auth_service()
    result = auth.refresh_session(req.refresh_token, ip_address=_client_ip(request))
    if not result:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    return RefreshResponse(**result)


@router.post("/logout")
async def logout(request: Request, _ctx: TenantContext = Depends(get_tenant_context)):
    """Revoga a sessão do caller (funciona com access JWT ou token opaco).

    Antes isto chamava `revoke()` num modelo ORM que não tem esse método: em
    modo DB o endpoint respondia 500 e a sessão ficava viva. A revogação real é
    pelo repositório, a partir do token que chegou no header.
    """
    auth = get_auth_service()
    token = _bearer_token(request)
    if token and auth.logout(token):
        return {"success": True}
    raise HTTPException(status_code=401, detail="Invalid session")


def _bearer_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return ""


def _client_ip(request: Request) -> str:
    """IP do cliente para a trilha de auditoria.

    Mesma fonte do rate limit (`app.core.client_ip`): header de IP só vale
    quando o peer é um proxy autorizado. Antes, qualquer cliente escrevia a
    própria trilha de auditoria mandando `X-Forwarded-For`.
    """
    return client_ip(request)


@router.get("/me")
async def get_me(ctx: TenantContext = Depends(get_tenant_context)):
    auth = get_auth_service()
    user = auth.get_user(ctx.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "display_name": user.display_name,
        "status": user.status.value,
        "tenant_id": ctx.tenant_id,
        "role": ctx.role.value,
        "permissions": list(ctx.permissions),
        "must_change_password": bool(getattr(user, "must_change_password", False)),
    }


@router.post("/change-password")
async def change_password(req: ChangePasswordRequest, ctx: TenantContext = Depends(get_tenant_context)):
    """P0 (3.8): troca self-service; exige a senha atual.

    Quando o login expõe must_change_password=true (reset admin), o cliente
    bloqueia o app até esta chamada ter sucesso (limpa a flag no backend).
    """
    auth = get_auth_service()
    result = auth.change_password(ctx.user_id, req.current_password, req.new_password, clear_must_change=True)
    if not result["success"]:
        status = 400 if "incorrect" not in result["error"] else 403
        raise HTTPException(status_code=status, detail=result["error"])
    return {"success": True}


@router.get("/users")
async def list_users(ctx: TenantContext = Depends(require_admin)):
    auth = get_auth_service()
    users = auth.get_users(ctx.tenant_id)
    return {
        "users": [
            {
                "id": u.id,
                "username": u.username,
                "email": u.email,
                "display_name": u.display_name,
                "status": u.status.value,
            }
            for u in users
        ]
    }


@router.post("/users")
async def create_user(req: CreateUserRequest, ctx: TenantContext = Depends(require_admin)):
    # SEC-01B: conta é global (auth_users sem tenant_id) e a membership criada
    # aqui define o tenant. Dois vetores fechados para admin de empresa:
    #   1. `tenant_id` explícito de OUTRA empresa → provisionamento alheio
    #      (inclusive o tenant de plataforma "default", via de escalação);
    #   2. papel SYSTEM → cunha administrador global (equivalente legado do
    #      `_reject_global_role` de /admin/users).
    # Ambos exigem escopo de plataforma (operador raiz/SYSTEM) — mesmo
    # contrato do bootstrap: root provisiona em qualquer tenant.
    target_tenant = req.tenant_id or ctx.tenant_id
    if not is_platform_admin(ctx) and (target_tenant != ctx.tenant_id or req.role.upper() == "SYSTEM"):
        raise HTTPException(
            status_code=403,
            detail="Cross-tenant or global (SYSTEM) user provisioning requires platform administrator",
        )
    auth = get_auth_service()
    result = auth.create_user(req.username, req.email, req.password, req.display_name, req.role, target_tenant)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["error"])
    return {"success": True, "user_id": result["user_id"]}


@router.get("/roles")
async def list_roles(_ctx: TenantContext = Depends(get_tenant_context)):
    auth = get_auth_service()
    roles = auth.get_roles()
    return {
        "roles": [
            {"id": r.id, "name": r.name, "system_role": r.system_role.value, "permissions": r.permissions}
            for r in roles
        ]
    }


@router.get("/audit")
async def get_audit(
    ctx: TenantContext = Depends(require_admin),
    limit: int = Query(default=50, ge=1, le=500),
):
    auth = get_auth_service()
    records = auth.get_audit_log(ctx.tenant_id, limit)
    return {
        "records": [
            {
                "id": r.id,
                "actor_id": r.actor_id,
                "action": r.action,
                "resource": r.resource,
                "result": r.result,
                "timestamp": r.timestamp.isoformat(),
            }
            for r in records
        ]
    }


@router.get("/tenants")
async def list_tenants(ctx: TenantContext = Depends(require_admin)):
    """Lista todas as empresas (somente administradores de plataforma).

    SEC-01C: o listing é GLOBAL (cruza todos os tenants) — com apenas
    `require_admin`, qualquer admin de qualquer empresa enumerava todas as
    demais (enumeração cross-tenant). A autorização usa o contexto da sessão
    (token validado + membership vinda do banco); o tenant informado pelo
    cliente nunca decide privilégio.

    Risco residual documentado (heurística SEC-01B): ADMIN não-bootstrap do
    tenant `default` também atende `is_platform_admin`. Mitigação futura:
    flag `is_platform` explícita (migration própria, fora do SEC-01C).
    """
    if not is_platform_admin(ctx):
        raise HTTPException(status_code=403, detail="Tenant management requires platform administrator")
    auth = get_auth_service()
    tenants = auth.get_tenants()
    return {"tenants": [{"id": t.id, "name": t.name} for t in tenants]}


@router.post("/tenants")
async def create_tenant(req: CreateTenantRequest, ctx: TenantContext = Depends(require_admin)):
    """Cria uma nova empresa (somente administradores de plataforma).

    SEC-01C: com apenas `require_admin`, qualquer admin de empresa criava
    tenants novos (spawn de empresas sob controle alheio). Escopo de
    plataforma é validado no `ctx` da sessão; o `req.tenant_id` serve
    apenas para nomear o recurso, nunca para autorizar. Empresa única:
    criar tenant NÃO gera membership automática do criador — uma segunda
    membership tornaria o login dele ambíguo (fail-closed).
    """
    if not is_platform_admin(ctx):
        raise HTTPException(status_code=403, detail="Tenant management requires platform administrator")
    auth = get_auth_service()
    result = auth.create_tenant(req.tenant_id, req.name, ctx.user_id)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["error"])
    return {"success": True, "tenant_id": result["tenant_id"]}


# ── QR Challenge Endpoints (D2.4) ──────────────────────────


def get_qr_challenge_service(
    db: Session = Depends(get_db),
    auth=Depends(get_auth_service),
):
    """Serviço QR com a sessão de banco da requisição.

    A sessão é aberta e fechada pelo ``get_db`` — o código original usava
    ``next(get_db())`` e nunca fechava a sessão, vazando conexões a cada QR
    gerado/consultado.
    """
    from app.application.qr.challenge_service import QrChallengeService

    return QrChallengeService(db, auth_service=auth)


@router.post("/challenge/generate", response_model=GenerateChallengeResponse)
async def generate_challenge(
    req: GenerateChallengeRequest,
    ctx: TenantContext = Depends(require_admin),
    service=Depends(get_qr_challenge_service),
):
    """Gera um desafio QR Code para vinculação de dispositivo.

    Requer autenticação administrativa. O tenant vem do contexto autenticado
    (nunca do cliente). O segredo aparece **uma única vez**, no payload do QR.
    """
    from app.application.qr.challenge_service import QrChallengeError

    try:
        secret, challenge = service.generate_challenge(
            admin_user_id=ctx.user_id,
            tenant_id=ctx.tenant_id,
            driver_id=req.driver_id,
        )
    except QrChallengeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        logger.exception("qr.challenge.generate.error")
        raise HTTPException(status_code=500, detail="Internal error") from None

    qr_payload = f"{service.PAYLOAD_PREFIX}:{challenge.challenge_id}:{secret}"
    return GenerateChallengeResponse(
        ok=True,
        challenge_id=challenge.challenge_id,
        qr_payload=qr_payload,
        expires_at=challenge.expires_at.isoformat() if challenge.expires_at else None,
        expires_in_seconds=service.TTL_SECONDS,
    )


@router.get("/challenge/{challenge_id}/status", response_model=ChallengeStatusResponse)
async def get_challenge_status(
    challenge_id: str,
    ctx: TenantContext = Depends(require_admin),
    service=Depends(get_qr_challenge_service),
):
    """Consulta o status de um desafio QR (somente administrador do tenant)."""
    try:
        challenge = service.get_challenge_by_id(challenge_id)
    except Exception:
        logger.exception("qr.challenge.status.error")
        raise HTTPException(status_code=500, detail="Internal error") from None

    if challenge is None:
        raise HTTPException(status_code=404, detail="Challenge not found")
    if challenge.tenant_id != ctx.tenant_id:
        # 404, não 403: confirmar a existência de um desafio de outro tenant
        # já seria vazamento entre empresas.
        raise HTTPException(status_code=404, detail="Challenge not found")

    return ChallengeStatusResponse(
        ok=True,
        challenge_id=challenge.challenge_id,
        status=challenge.status,
        expires_at=challenge.expires_at.isoformat() if challenge.expires_at else None,
        device_linked=challenge.status == "CONSUMED",
        linked_at=challenge.consumed_at.isoformat() if challenge.consumed_at else None,
    )


@router.post("/challenge/consume")
async def consume_challenge(
    req: ConsumeChallengeRequest,
    request: Request,
    service=Depends(get_qr_challenge_service),
):
    """Consome um desafio QR Code e autentica o entregador.

    Endpoint público (não requer autenticação prévia): a prova é o segredo de
    256 bits embutido no QR. Tenant, entregador e sessão são determinados pelo
    backend a partir do desafio — nunca aceitos do cliente.
    """
    try:
        result = service.consume_challenge(
            qr_payload=req.qr_payload,
            device_name=req.device_name,
            app_installation_id=req.app_installation_id,
            ip_address=_client_ip(request),
            user_agent=request.headers.get("user-agent", ""),
        )
    except Exception:
        logger.exception("qr.challenge.consume.error")
        raise HTTPException(status_code=500, detail="Internal error") from None

    if not result.get("success"):
        # 401 genérico: não distingue inexistente / expirado / consumido.
        raise HTTPException(status_code=401, detail=result.get("error", "Invalid or expired challenge"))

    return {
        "ok": True,
        "access_token": result["access_token"],
        "refresh_token": result["refresh_token"],
        "token_type": "Bearer",
        "expires_in": result["expires_in"],
        "user": result["user"],
        "tenant_id": result["tenant_id"],
        "role": result["role"],
        "expires_at": result["expires_at"],
        "relay_driver_token": result.get("relay_driver_token"),
    }


@router.post("/challenge/{challenge_id}/revoke", response_model=RevokeChallengeResponse)
async def revoke_challenge(
    challenge_id: str,
    ctx: TenantContext = Depends(require_admin),
    service=Depends(get_qr_challenge_service),
):
    """Revoga (cancela) um desafio QR ainda não consumido."""
    try:
        revoked = service.revoke_challenge(challenge_id, ctx.tenant_id)
    except Exception:
        logger.exception("qr.challenge.revoke.error")
        raise HTTPException(status_code=500, detail="Internal error") from None

    if not revoked:
        raise HTTPException(status_code=404, detail="Challenge not found or already consumed")
    return RevokeChallengeResponse(ok=True, message="Challenge revoked")
