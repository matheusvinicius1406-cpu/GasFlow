"""
Shared Dependencies — Authentication, Authorization, Tenant Context.

All protected routers should import and use these dependencies.

Usage in router:
    from app.presentation.dependencies import get_tenant_context, require_admin

    @router.get("/items")
    def list_items(ctx: TenantContext = Depends(get_tenant_context)):
        ...

    @router.get("/admin/items")
    def admin_items(ctx: TenantContext = Depends(require_admin)):
        ...
"""

import logging
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.application.security.auth_service import AuthService
from app.domain.security.models import COMPANY_TENANT_ID, TenantContext, SystemRole


# Repassa a sessão de request para as dependências de serviço. Import tardio
# para não criar ciclo (database.connection → settings → ...).
def _get_request_db():
    from app.infrastructure.database.dependencies import get_db

    yield from get_db()


# ── Singleton Auth Service ──────────────────────────────

_auth_service: Optional[AuthService] = None


def get_auth_service() -> AuthService:
    global _auth_service
    if _auth_service is None:
        from sqlalchemy.orm import Session as DBSession
        from app.infrastructure.database.init_db import engine

        db = DBSession(bind=engine)
        _auth_service = AuthService(db=db)
    return _auth_service


# ── Core Dependency: Tenant Context ─────────────────────

# P0 (3.8 reforçado): rotas que continuam acessíveis enquanto a troca de
# senha está pendente. Qualquer outra responde 403 até a senha ser trocada.
# O `logout` fica aqui de propósito: quem entrou numa sessão forçada precisa
# sair dela sem depender do suporte.
_PASSWORD_CHANGE_ALLOWED_PATHS = frozenset(
    {
        "/auth/me",
        "/auth/change-password",
        "/auth/logout",
    }
)


def _route_without_mount_prefix(path: str) -> str:
    """Remove o prefixo de montagem (/api/v1, /api) para comparar a rota.

    Os mesmos routers são servidos em `/auth/...` e em `/api/auth/...`, então
    a allowlist precisa enxergar a rota canônica nos dois casos.
    """
    for prefix in ("/api/v1", "/api"):
        if path == prefix:
            return "/"
        if path.startswith(prefix + "/"):
            return path[len(prefix) :]
    return path


def _resolve_tenant_context(authorization: Optional[str]) -> TenantContext:
    """Valida o token e devolve o contexto — sem a checagem de senha pendente."""
    auth = get_auth_service()
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    ctx = auth.validate_token(token)
    if not ctx:
        raise HTTPException(status_code=401, detail="Authentication required")
    return ctx


def get_tenant_context(
    request: Request,
    authorization: Optional[str] = Header(None),
) -> TenantContext:
    """Extract and validate tenant context from Authorization header.

    Used by all protected endpoints.
    Returns TenantContext with user_id, tenant_id, role, permissions.
    Levanta 401 se o token está ausente, inválido ou expirado, e 403 enquanto
    o usuário tem troca de senha pendente (fora da allowlist de /auth).
    """
    ctx = _resolve_tenant_context(authorization)

    # P0 (3.8): a flag era só de UI — um cliente que a ignorasse seguia
    # navegando. Aqui o backend passa a recusar toda rota fora da allowlist
    # até a troca de senha acontecer.
    if ctx.must_change_password and _route_without_mount_prefix(request.url.path) not in _PASSWORD_CHANGE_ALLOWED_PATHS:
        raise HTTPException(
            status_code=403,
            detail="Password change required",
            headers={"X-GasFlow-Password-Change-Required": "1"},
        )
    return ctx


# ── Admin-only Dependency ───────────────────────────────


# Contexto empresarial canônico: o GasFlow é uma empresa só, e o tenant
# `default` (bootstrap, onde vivem os dados) é esse contexto — explícito e
# único. `PLATFORM_TENANT_ID` permanece como alias histórico do mesmo valor.
PLATFORM_TENANT_ID = COMPANY_TENANT_ID


def is_platform_admin(ctx: TenantContext) -> bool:
    """Escopo de PLATAFORMA — necessário para mutar recursos GLOBAIS
    (`auth_roles`, `role_permissions`, `system_settings`, tenants).

    Desacoplado da mera associação ao tenant canônico: pertencer à
    empresa não é privilégio. É plataforma quem tem papel explícito de
    administração validado na sessão:

    - `SystemRole.SYSTEM` — administrador global legítimo; ou
    - `SystemRole.ADMIN` no contexto canônico da empresa (o admin da
      empresa única; `ctx.is_platform_admin` já vem derivado assim do
      `validate_token`).

    OPERATOR/MANAGER/DRIVER/VIEWER da empresa, ADMIN de outro tenant
    legado e qualquer identidade SERVICE ficam fora. Contextos montados
    à mão sem o flag são avaliados pelo papel — nunca pelo tenant sozinho.
    """
    if ctx.role == SystemRole.SERVICE:
        return False
    if getattr(ctx, "is_platform_admin", False):
        return True
    if ctx.role == SystemRole.SYSTEM:
        return True
    return ctx.role == SystemRole.ADMIN and ctx.tenant_id == COMPANY_TENANT_ID


def require_admin(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
    """Require admin role. Raises 403 if not admin."""
    if ctx.role != SystemRole.ADMIN and not ctx.has_permission("admin.*"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return ctx


def require_driver(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
    """Exige role DRIVER (403 caso contrário).

    Não recheca `must_change_password`: o gate global (get_tenant_context) já
    recusa rotas fora de /auth enquanto a troca está pendente. Todas as queries
    do app do entregador devem escopar por `ctx.tenant_id` E `ctx.driver_id`.
    """
    if ctx.role != SystemRole.DRIVER:
        raise HTTPException(status_code=403, detail="Driver access required")
    return ctx


# ── Role-based Dependency Factory ───────────────────────


def require_role(*allowed_roles: SystemRole):
    """Dependency factory: require one of the specified roles.

    Usage:
        @router.get("/items")
        def list_items(ctx: TenantContext = Depends(require_role(SystemRole.ADMIN, SystemRole.MANAGER))):
            ...
    """

    def _check(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if ctx.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return ctx

    return _check


# ── Permission-based Dependency Factory ─────────────────


def require_permission(permission: str):
    """Dependency factory: require a specific permission.

    Usage:
        @router.post("/items")
        def create_item(ctx: TenantContext = Depends(require_permission("item.create"))):
            ...
    """

    def _check(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if not ctx.has_permission(permission) and ctx.role != SystemRole.ADMIN:
            raise HTTPException(status_code=403, detail=f"Permission '{permission}' required")
        return ctx

    return _check


# ── Feature flag: renomeador de contatos (D13) ──────────


def require_renamer_enabled() -> None:
    """Bloqueia com 409 quando o renomeador de contatos está desligado (D13).

    A flag existia declarada e inerte no settings — nenhum endpoint a
    consultava ("flag declarada não é flag em vigor", ADR-0004). Desligado
    responde 409 (conflito com o estado do servidor), nunca 200 silencioso:
    quem chamou algo desabilitado precisa saber que está desabilitado.
    """
    from app.core.config import settings

    if not settings.contact_renamer_enabled:
        raise HTTPException(
            status_code=409,
            detail=("Renomeador de contatos desabilitado (CONTACT_RENAMER_ENABLED=false)"),
        )


# ── Public endpoint marker (no auth needed) ─────────────

# Endpoints that DON'T use get_tenant_context are implicitly public.
# The following are explicitly public by convention:
# - POST /auth/login
# - GET /health
# - GET / (root)
# - WhatsApp proxy (backend → WhatsApp service, authenticated via API key)
# - Driver API (own auth mechanism)


# ── Service-to-Service (whatsapp → backend) ─────────────
#
# P0 multiempresa. A autenticação de serviço deixou de ser "uma chave global
# que vira `tenant_id='default'`". Agora cada conta WhatsApp tem credencial
# própria e o tenant vem da CONTA — nunca do corpo da requisição.
#
# Contrato (gateway → backend):
#   X-GasFlow-Account: <account_id>   → identifica a conta
#   X-GasFlow-Key:     <segredo>      → prova a identidade da conta
#
# O par é resolvido em `whatsapp_accounts`. `account_id` sozinho NÃO autoriza
# nada: sem o hash da chave correspondente a requisição é recusada. Como
# `account_id` é único no banco, o tenant resultante nunca é ambíguo.
#
# O que foi removido e por quê: antes, qualquer portador da chave global
# obtinha `tenant_id="default"` + `role=SYSTEM`. Em deploy multiempresa isso
# (a) gravava contatos de todas as empresas no CRM do tenant de bootstrap e
# (b) dava ao gateway poder de administração da plataforma (`admin.*`).


def _service_tenant_context(account) -> TenantContext:
    """Contexto da identidade de SERVIÇO para uma conta já resolvida.

    `SystemRole.SERVICE` (e não SYSTEM) de propósito: SYSTEM carrega `admin.*`
    e é escopo de plataforma (`is_platform_admin`), o que permitiria ao gateway
    administrar tenants e configuração global. SERVICE tem conjunto de
    permissões vazio e só alcança os endpoints dedicados de máquina-para-máquina.
    """
    return TenantContext(
        user_id=f"service:whatsapp:{account.account_id}",
        tenant_id=account.tenant_id,
        role=SystemRole.SERVICE,
        permissions=set(),
        session_id="service",
        whatsapp_account_id=account.account_id,
    )


def _resolve_service_account(account_id: Optional[str], presented_key: Optional[str], db: "Session"):
    """Resolve a conta pela credencial. Devolve `None` (recusa) ou a conta."""
    from app.infrastructure.repositories.whatsapp_account_repository import (
        SQLAlchemyWhatsAppAccountRepository,
    )

    account, reason = SQLAlchemyWhatsAppAccountRepository(db).resolve_credential(account_id or "", presented_key)
    if account is None:
        # Só o motivo; nem a chave nem o hash vão para o log.
        logging.getLogger("gasflow.whatsapp.auth").warning(
            "whatsapp.service_auth.rejected account=%s reason=%s",
            account_id or "<ausente>",
            reason,
        )
    return account


def require_whatsapp_service_or_user(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_gasflow_key: Optional[str] = Header(None),
    x_gasflow_account: Optional[str] = Header(None),
    db: "Session" = Depends(_get_request_db),
) -> TenantContext:
    """Aceita o serviço WhatsApp (conta + credencial) OU usuário autenticado.

    Usado em endpoints que o serviço WhatsApp precisa chamar (ex.:
    `POST /whatsapp/incoming`).

    - Serviço: `X-GasFlow-Account` + `X-GasFlow-Key`. O tenant vem da conta.
    - Usuário: Bearer. O tenant vem do token e o `account_id` do corpo é
      validado em `validate_account_scope` antes de gravar qualquer coisa.
    """
    if x_gasflow_key and x_gasflow_account:
        account = _resolve_service_account(x_gasflow_account, x_gasflow_key, db)
        if account is None:
            raise HTTPException(status_code=401, detail="Invalid service credential")
        return _service_tenant_context(account)
    if x_gasflow_key or x_gasflow_account:
        # Credencial incompleta: nunca degrada para "usuário" silenciosamente,
        # senão um gateway mal configurado passaria a operar como anônimo.
        raise HTTPException(status_code=401, detail="Incomplete service credential")
    # Fallback: usuário normal (Bearer token)
    return get_tenant_context(request, authorization)


def require_whatsapp_service(
    x_gasflow_key: Optional[str] = Header(None),
    x_gasflow_account: Optional[str] = Header(None),
    db: "Session" = Depends(_get_request_db),
) -> TenantContext:
    """Exige credencial de conta WhatsApp — sem fallback para JWT.

    Diferença de `require_whatsapp_service_or_user`: aqui SOMENTE o serviço
    WhatsApp pode chamar (superfície de máquina-para-máquina). Um token de
    usuário roubado (XSS, log vazado) não consegue gravar contatos em lote no
    CRM. Fail-closed: conta inexistente, revogada ou chave errada → 401.
    """
    if not x_gasflow_account or not x_gasflow_key:
        raise HTTPException(status_code=401, detail="Service credential required")
    account = _resolve_service_account(x_gasflow_account, x_gasflow_key, db)
    if account is None:
        raise HTTPException(status_code=401, detail="Invalid service credential")
    return _service_tenant_context(account)


# ── Serviços internos que NÃO são o gateway WhatsApp ─────────────
#
# Impressão (agente do Desktop) e relay de localização são serviços próprios:
# não falam WhatsApp, não herdam a credencial do gateway e não podem escolher
# empresa. Cada um tem uma linha em `service_credentials` com tenant
# registrado e escopo explícito (`printer.agent`, `driver.relay`).
#
# Contrato:
#   X-GasFlow-Key: <segredo>   → identifica a credencial (256 bits, única)
#
# O chamador não declara quem é nem de qual empresa: o servidor resolve a
# identidade a partir do segredo e deriva tenant + escopo da linha. Sem
# `X-GasFlow-Account` nesta rota — esse header é exclusivo do contrato do
# gateway (`require_whatsapp_service`) e é ignorado aqui de propósito.


def _service_credential_context(credential) -> TenantContext:
    """Contexto de uma credencial de serviço já autenticada e com escopo ok.

    `SystemRole.SERVICE` (nunca SYSTEM) e `permissions=set()`: uma credencial
    de impressão não vira "usuário" nem ganha permissão de rota — ela só
    alcança os endpoints que exigem o escopo registrado.
    """
    return TenantContext(
        user_id=f"service:{credential.name}",
        tenant_id=credential.tenant_id,
        role=SystemRole.SERVICE,
        permissions=set(),
        session_id="service",
        whatsapp_account_id=None,
        service_name=credential.name,
        service_scopes=set(credential.scopes),
    )


def require_service(scope: str):
    """Factory de dependência: exige credencial de serviço COM o `scope` dado.

    Fail-closed nas três recusas: sem chave → 401; chave desconhecida ou
    revogada → 401; credencial válida mas sem o escopo → 403. O log registra
    apenas identidade, escopo e motivo — nunca a chave nem o hash.
    """
    from app.domain.security.service_credential import KNOWN_SCOPES

    if scope not in KNOWN_SCOPES:
        raise ValueError(f"escopo de serviço desconhecido: {scope}")

    log = logging.getLogger("gasflow.service.auth")

    def dependency(
        x_gasflow_key: Optional[str] = Header(None),
        db: "Session" = Depends(_get_request_db),
    ) -> TenantContext:
        from app.infrastructure.repositories.service_credential_repository import (
            SQLAlchemyServiceCredentialRepository,
        )

        credential, reason = SQLAlchemyServiceCredentialRepository(db).resolve_credential(x_gasflow_key)
        if credential is None:
            log.warning("service.auth.rejected service=<desconhecida> scope=%s reason=%s", scope, reason)
            raise HTTPException(status_code=401, detail="Service credential required")
        if not credential.allows(scope):
            # Identidade válida, escopo insuficiente: 403 (não 401) para
            # distinguir "credencial errada" de "credencial sem permissão".
            log.warning(
                "service.auth.denied service=%s tenant=%s scope=%s reason=insufficient_scope",
                credential.name,
                credential.tenant_id,
                scope,
            )
            raise HTTPException(status_code=403, detail="Insufficient service scope")
        log.info(
            "service.auth.ok service=%s tenant=%s scope=%s",
            credential.name,
            credential.tenant_id,
            scope,
        )
        return _service_credential_context(credential)

    return dependency


def require_service_or_permission(scope: str, permission: str):
    """Aceita credencial de serviço COM `scope` (X-GasFlow-Key) OU usuário
    autenticado com `permission` (Bearer).

    Usado pelo agente de integrações: a credencial de serviço é a identidade
    própria de menor privilégio; o caminho de usuário mantém compatibilidade.
    Se `X-GasFlow-Key` vier no request, NUNCA há fallback para Bearer: chave
    inválida, vazia ou sem escopo é recusada (401/403).
    """
    from app.domain.security.service_credential import KNOWN_SCOPES

    if scope not in KNOWN_SCOPES:
        raise ValueError(f"escopo de serviço desconhecido: {scope}")

    log = logging.getLogger("gasflow.service.auth")

    def dependency(
        request: Request,
        authorization: Optional[str] = Header(None),
        x_gasflow_key: Optional[str] = Header(None),
        db: "Session" = Depends(_get_request_db),
    ) -> TenantContext:
        if x_gasflow_key is not None:
            presented = x_gasflow_key.strip()
            if not presented:
                raise HTTPException(status_code=401, detail="Service credential required")
            from app.infrastructure.repositories.service_credential_repository import (
                SQLAlchemyServiceCredentialRepository,
            )

            credential, reason = SQLAlchemyServiceCredentialRepository(db).resolve_credential(presented)
            if credential is None:
                log.warning("service.auth.rejected service=<desconhecida> scope=%s reason=%s", scope, reason)
                raise HTTPException(status_code=401, detail="Service credential required")
            if not credential.allows(scope):
                log.warning(
                    "service.auth.denied service=%s tenant=%s scope=%s reason=insufficient_scope",
                    credential.name,
                    credential.tenant_id,
                    scope,
                )
                raise HTTPException(status_code=403, detail="Insufficient service scope")
            log.info(
                "service.auth.ok service=%s tenant=%s scope=%s",
                credential.name,
                credential.tenant_id,
                scope,
            )
            return _service_credential_context(credential)

        ctx = get_tenant_context(request, authorization)
        if not ctx.has_permission(permission) and ctx.role != SystemRole.ADMIN:
            raise HTTPException(status_code=403, detail=f"Permission '{permission}' required")
        return ctx

    return dependency


def validate_account_scope(db: "Session", ctx: TenantContext, account_id: Optional[str]) -> None:
    """Recusa `account_id` de outra empresa (IDOR) para identidades de usuário.

    Duas checagens, porque há duas formas de o chamador estar autenticado:

    1. Identidade de SERVIÇO: a credencial já fixou a conta. Um `account_id`
       diferente no corpo é tentativa de usar a credencial da conta A para
       escrever na conta B → 403.
    2. Usuário (Bearer): a conta precisa pertencer ao tenant do token. Conta
       inexistente no banco também recusa — não há mais caminho que aceite uma
       conta arbitrária vinda do cliente.
    """
    if not account_id:
        raise HTTPException(status_code=422, detail="account_id is required")

    bound = getattr(ctx, "whatsapp_account_id", None)
    if bound:
        if account_id != bound:
            raise HTTPException(status_code=403, detail="Account scope mismatch")
        return

    from app.infrastructure.repositories.whatsapp_account_repository import (
        SQLAlchemyWhatsAppAccountRepository,
    )

    account = SQLAlchemyWhatsAppAccountRepository(db).find_by_account_id(account_id)
    if account is None or not account.is_active or not account.owns(ctx.tenant_id):
        raise HTTPException(status_code=403, detail="Account not available for this tenant")
