"""
AI API Endpoints — FASE 9 + Item 3

POST /ai/chat — Main chat endpoint
GET /ai/conversations — List conversations
GET /ai/conversations/{id} — Get conversation with messages
GET /ai/tools — List available tools
GET /ai/audit — Get audit log

Item 3 (IA no boot, toggle admin, sem jargão na UI):
GET   /ai/status                   — status p/ o dono (ai.use)
POST  /ai/test                     — prompt de teste (ai.use)
GET   /ai/settings                 — config completa (ai.configure)
PATCH /ai/settings                 — atualiza toggle/modelo/timeout (ai.configure)
Não há download/pull de modelo local: o Ollama foi removido da
operação. Quando nenhum provedor gratuito está elegível, a IA responde
``AI_NO_FREE_PROVIDER`` sem tentar um provedor pago.
"""

import hashlib
import logging
import time
import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, Query
from app.presentation.dependencies import get_tenant_context, require_permission
from app.domain.security.models import TenantContext
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any

from sqlalchemy.orm import Session
from app.infrastructure.database.dependencies import get_db
from app.core.config import settings
from app.infrastructure.ai.factory import get_llm_provider
from app.application.ai.provider_factory import is_openrouter_healthy
from app.application.ai.request_context import bind_request_context
from app.infrastructure.ai.repositories import SQLAlchemyConversationRepository, SQLAlchemyMessageRepository
from app.application.ai.engine import AIEngine
from app.application.ai.tools_impl import AIToolsFactory
from app.application.ai.action_service import AIActionApprovalService, ActionError
from app.application.ai.context_builder import AIContextBuilder, ContextDeniedError
from app.application.ai.tool_executor import AIToolExecutor
from app.application.ai.tool_registry import AIToolRegistry
from app.application.ai.tool_runtime import ToolIdentity
from app.domain.ai.error_codes import describe_ai_error, describe_block_reason
from app.domain.ai.tools import ToolRegistry, ToolDefinition, ToolType, ToolPermission

logger = logging.getLogger("gasflow.ai.api")

router = APIRouter(prefix="/ai", tags=["ai"])

# ── Pydantic Schemas ──────────────────────────────────


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[str] = None
    # Teto opcional de tokens de saída para esta requisição (o provedor ainda
    # aplica o limite global AI_MAX_OUTPUT_TOKENS). Ausente = comportamento
    # anterior; usado em sondas de homologação para limitar o gasto.
    max_tokens: Optional[int] = Field(default=None, ge=1, le=2048)
    # Contexto de tela (Fase 2). Só é aceito se o registro passar pelas
    # permissões do usuário; o cliente não escolhe o que entra no prompt.
    module: Optional[str] = Field(default=None, max_length=40)
    screen: Optional[str] = Field(default=None, max_length=40)
    record_type: Optional[str] = Field(default=None, max_length=40)
    record_id: Optional[str] = Field(default=None, max_length=80)
    # DEPRECATED: aceito por compatibilidade de contrato mas IGNORADO.
    # O nível de permissão é derivado do papel autenticado no servidor —
    # o cliente não escolhe o próprio nível (controle de acesso quebrado).
    permission_level: Optional[str] = Field(
        None, description="Ignored — derived server-side from the authenticated role"
    )


class ChatResponse(BaseModel):
    message: str
    intent: Optional[str] = None
    requires_confirmation: bool = False
    tool_used: Optional[str] = None
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    conversation_id: Optional[str] = None


class ToolInfo(BaseModel):
    name: str
    description: str
    tool_type: str
    permission: str
    requires_confirmation: bool
    category: Optional[str] = None
    risk_level: Optional[int] = None
    allowed_roles: Optional[List[str]] = None
    input_schema: Optional[Dict[str, Any]] = None


class ToolExecuteRequest(BaseModel):
    arguments: Dict[str, Any] = Field(default_factory=dict)
    conversation_id: Optional[str] = None
    approval_id: Optional[str] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


class ToolExecuteResponse(BaseModel):
    success: bool
    tool: str
    status: str
    risk_level: int
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    message: Optional[str] = None
    approval_id: Optional[str] = None
    duplicate: bool = False
    latency_ms: Optional[int] = None
    execution_id: Optional[int] = None


class ContextRequest(BaseModel):
    module: str = Field(max_length=40)
    screen: Optional[str] = Field(default=None, max_length=40)
    record_type: Optional[str] = Field(default=None, max_length=40)
    record_id: Optional[str] = Field(default=None, max_length=80)
    conversation_id: Optional[str] = None


class ActionInfo(BaseModel):
    id: str
    tool_name: str
    risk_level: int
    status: str
    user_id: str
    created_at: Optional[str] = None
    expires_at: Optional[str] = None
    approved_by: Optional[str] = None
    result_summary: Optional[str] = None


class ConversationInfo(BaseModel):
    external_id: str
    title: Optional[str] = None
    created_at: Optional[str] = None
    message_count: int = 0


class AgentInfo(BaseModel):
    name: str
    description: str
    version: str
    intents: List[str]
    allowed_tools: List[str]


class AgentChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[str] = Field(default=None, max_length=80)
    customer_codigo: Optional[str] = Field(default=None, max_length=40)
    approval_id: Optional[str] = Field(default=None, max_length=80)
    max_tokens: Optional[int] = Field(default=None, ge=1, le=2048)


class AgentChatResponse(BaseModel):
    message: str
    agent: Optional[str] = None
    intent: Optional[str] = None
    status: str
    requires_confirmation: bool = False
    approval_id: Optional[str] = None
    tool_used: Optional[str] = None
    tools_used: List[str] = Field(default_factory=list)
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    conversation_id: str
    flags: List[str] = Field(default_factory=list)


class AuditEntry(BaseModel):
    request_id: str
    conversation_id: Optional[str] = None
    intent: Optional[str] = None
    tool: Optional[str] = None
    confidence: Optional[str] = None
    success: Optional[bool] = None
    latency_ms: Optional[float] = None
    model: Optional[str] = None
    timestamp: Optional[str] = None


# ── Role → permission level mapping ──────────────────


def _role_to_permission_level(ctx: TenantContext) -> str:
    """Deriva o nível de permissão IA do papel autenticado (server-side).

    ADMIN/MANAGER → ADMIN; OPERATOR (atendente) → OPERATOR;
    DRIVER/CUSTOMER (PIN baixo privilégio) → READ_ONLY. Chamadores de
    serviço (whatsapp gateway) mantêm OPERATOR — o gateway já limita as
    ferramentas expostas ao canal de mensagens.
    """
    from app.domain.security.models import SystemRole

    if ctx.role in (SystemRole.ADMIN, SystemRole.MANAGER, SystemRole.SYSTEM):
        return "ADMIN"
    if ctx.role == SystemRole.OPERATOR:
        return "OPERATOR"
    return "READ_ONLY"


# ── Tool Registry Setup ───────────────────────────────


def _build_tool_registry(db: Optional[Session], tenant_id: str) -> ToolRegistry:
    """Build the tool registry with all available tools.

    Todas as tools recebem handler (AIToolsFactory) — sem handler a tool
    sempre falhava com "Tool has no handler" e o endpoint principal de chat
    só respondia perguntas genéricas.
    """
    registry = ToolRegistry()
    factory = AIToolsFactory(db_session=db, tenant_id=tenant_id)

    # READ TOOLS
    registry.register(
        ToolDefinition(
            name="get_customer",
            description="Buscar cliente por código, nome ou telefone",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={
                "type": "object",
                "properties": {
                    "customer_codigo": {"type": "string"},
                    "customer_name": {"type": "string"},
                    "phone": {"type": "string"},
                },
            },
            handler=factory.get_customer,
        )
    )
    registry.register(
        ToolDefinition(
            name="search_customers",
            description="Buscar clientes com filtros",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            handler=factory.search_customers,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_customer_360",
            description="Customer 360 com métricas",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={
                "type": "object",
                "properties": {"customer_codigo": {"type": "string"}},
                "required": ["customer_codigo"],
            },
            handler=factory.get_customer_360,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_order",
            description="Buscar pedido por código",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={
                "type": "object",
                "properties": {"order_codigo": {"type": "string"}},
                "required": ["order_codigo"],
            },
            handler=factory.get_order,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_inventory",
            description="Consultar estoque de um produto",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={
                "type": "object",
                "properties": {"product_codigo": {"type": "string"}},
                "required": ["product_codigo"],
            },
            handler=factory.get_inventory,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_low_stock",
            description="Produtos com estoque baixo",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {}},
            handler=factory.get_low_stock,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_inventory_summary",
            description="Resumo do inventário",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {}},
            handler=factory.get_inventory_summary,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_payments",
            description="Consultar pagamentos",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {"order_codigo": {"type": "string"}}},
            handler=factory.get_payments,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_receivables",
            description="Consultar contas a receber",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {"customer_codigo": {"type": "string"}}},
            handler=factory.get_receivables,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_financial_summary",
            description="Resumo financeiro",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {}},
            handler=factory.get_financial_summary,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_sales_summary",
            description="Resumo de vendas",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {}},
            handler=factory.get_sales_summary,
        )
    )
    registry.register(
        ToolDefinition(
            name="search_products",
            description="Buscar produtos",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            handler=factory.search_products,
        )
    )

    # WRITE TOOLS
    registry.register(
        ToolDefinition(
            name="create_order",
            description="Criar pedido (requer confirmação)",
            tool_type=ToolType.WRITE,
            permission=ToolPermission.OPERATOR,
            requires_confirmation=True,
            input_schema={
                "type": "object",
                "properties": {
                    "client_codigo": {"type": "string"},
                    "items": {"type": "array"},
                },
                "required": ["client_codigo", "items"],
            },
            handler=factory.create_order,
        )
    )
    registry.register(
        ToolDefinition(
            name="add_stock",
            description="Entrada de estoque (requer confirmação)",
            tool_type=ToolType.WRITE,
            permission=ToolPermission.OPERATOR,
            requires_confirmation=True,
            input_schema={
                "type": "object",
                "properties": {
                    "product_codigo": {"type": "string"},
                    "quantity": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["product_codigo", "quantity"],
            },
            handler=factory.add_stock,
        )
    )
    registry.register(
        ToolDefinition(
            name="register_payment",
            description="Registrar pagamento (requer confirmação)",
            tool_type=ToolType.WRITE,
            permission=ToolPermission.OPERATOR,
            requires_confirmation=True,
            input_schema={
                "type": "object",
                "properties": {
                    "order_codigo": {"type": "string"},
                    "amount": {"type": "number"},
                    "method": {"type": "string"},
                },
                "required": ["order_codigo", "amount", "method"],
            },
            handler=factory.register_payment,
        )
    )
    # ── F4: Referral tools ─────────────────────────────
    registry.register(
        ToolDefinition(
            name="register_referral",
            description="Registrar cliente novo via token de convite de indicação",
            tool_type=ToolType.WRITE,
            permission=ToolPermission.PUBLIC_WRITE,  # auto-cadastro público via token
            input_schema={
                "type": "object",
                "properties": {
                    "invite_token": {"type": "string"},
                    "name": {"type": "string"},
                    "phone": {"type": "string"},
                    "rua": {"type": "string"},
                    "numero": {"type": "string"},
                    "bairro": {"type": "string"},
                    "ip": {"type": "string"},
                },
                "required": ["invite_token", "name", "phone"],
            },
            handler=factory.register_referral,
        )
    )
    registry.register(
        ToolDefinition(
            name="list_client_coupons",
            description="Listar cupons ativos do cliente (disponíveis para usar)",
            tool_type=ToolType.READ,
            permission=ToolPermission.READ_ONLY,
            input_schema={
                "type": "object",
                "properties": {
                    "customer_codigo": {"type": "string"},
                },
                "required": ["customer_codigo"],
            },
            handler=factory.list_client_coupons,
        )
    )

    return registry


# ── Global instances (lazy init) ──────────────────────

# Engine/registry por tenant: a factory das tools carrega o tenant do
# contexto autenticado, então um singleton global vazaria o contexto de
# um chamador para outro. Um engine por tenant (na prática, a empresa).
_engines: Dict[str, Any] = {}


def _get_engine(tenant_id: str):
    """Engine do tenant, com registry construído uma única vez por tenant.

    IMPORTANTE: o registry é construído com AIToolsFactory(db_session=None)
    — cada chamada de tool abre a própria SessionLocal e a fecha, evitando
    handlers amarrados a uma session de request que já foi fechada. O
    tenant, porém, é o do contexto autenticado que pediu o engine.
    """
    engine = _engines.get(tenant_id)
    if engine is None:
        engine = AIEngine(
            llm_provider=get_llm_provider(),
            tool_registry=_build_tool_registry(None, tenant_id),
        )
        _engines[tenant_id] = engine
    return engine


def _get_tools(tenant_id: str):
    return _get_engine(tenant_id).tools


# ── Fase 2: registry/executor de ferramentas ──────────────
_ai_tool_registry: Optional[AIToolRegistry] = None
_ai_tool_executor: Optional[AIToolExecutor] = None


def _get_ai_tooling():
    global _ai_tool_registry, _ai_tool_executor
    if _ai_tool_executor is None:
        _ai_tool_registry = AIToolRegistry()
        _ai_tool_executor = AIToolExecutor(registry=_ai_tool_registry)
    return _ai_tool_registry, _ai_tool_executor


def _tool_identity(
    ctx: TenantContext, *, module: Optional[str] = None, conversation_id: Optional[str] = None
) -> ToolIdentity:
    """Identidade derivada do token — nunca do corpo da requisição/modelo."""
    return ToolIdentity(
        user_id=ctx.user_id,
        tenant_id=ctx.tenant_id,
        role=ctx.role.value if hasattr(ctx.role, "value") else str(ctx.role),
        permissions=frozenset(getattr(ctx, "permissions", set()) or set()),
        module=module,
        conversation_id=conversation_id,
    )


# ── Endpoints ─────────────────────────────────────────


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)):
    """Main AI chat endpoint.

    O nível de permissão é derivado do papel autenticado (ctx) — o valor
    eventual enviado pelo cliente é ignorado (controle de acesso quebrado
    se o cliente escolhesse o próprio nível). Per-tool, a checagem acontece
    no engine (AIEngine._execute_tool), comparando tool.permission com este
    nível.
    """
    try:
        # Kill switch do admin: o provider é cacheado por processo, então o
        # toggle precisa ser conferido a cada requisição. Sem isto, desligar a
        # IA na UI não interrompia o chat já inicializado.
        if not _ai_enabled_from_db(db):
            return ChatResponse(
                message="Inteligência desativada nas configurações.",
                error="AI_DISABLED",
                conversation_id=request.conversation_id,
            )

        permission_level = _role_to_permission_level(ctx)
        # Identidade autenticada para cotas/auditoria — nunca vem do cliente.
        bind_request_context(user_id=ctx.user_id, tenant_id=ctx.tenant_id, module="ai.chat")

        system_context = None
        if request.module:
            _registry, executor = _get_ai_tooling()
            builder = AIContextBuilder(executor)
            try:
                screen_context = builder.build(
                    _tool_identity(ctx, module=request.module, conversation_id=request.conversation_id),
                    module=request.module,
                    screen=request.screen,
                    record_type=request.record_type,
                    record_id=request.record_id,
                )
            except ContextDeniedError as exc:
                raise HTTPException(status_code=403, detail=exc.message) from exc
            if screen_context.record_type or screen_context.facts:
                system_context = screen_context.to_prompt()

        engine = _get_engine(ctx.tenant_id)
        engine.conversation_repo = SQLAlchemyConversationRepository(db, ctx.tenant_id)
        engine.message_repo = SQLAlchemyMessageRepository(db)

        # Create or get conversation
        conv_id = request.conversation_id
        if not conv_id:
            conv_id = str(uuid.uuid4())
            conv_repo = SQLAlchemyConversationRepository(db, ctx.tenant_id)
            from app.domain.ai.conversation import Conversation

            conv_repo.create(Conversation(external_id=conv_id, title=request.message[:50]))

        result = engine.chat(
            message=request.message,
            conversation_id=conv_id,
            permission_level=permission_level,
            system_context=system_context,
            max_tokens=request.max_tokens,
        )

        return ChatResponse(
            message=result["message"],
            intent=result.get("intent"),
            requires_confirmation=result.get("requires_confirmation", False),
            tool_used=result.get("tool_used"),
            data=result.get("data"),
            error=result.get("error"),
            conversation_id=conv_id,
        )
    except HTTPException:
        # Erros de contrato do próprio endpoint (ex.: módulo/tela de contexto
        # não suportados) já têm status e mensagem corretos — não são 500.
        raise
    except Exception:  # noqa: BLE001 — não vaza detalhe interno para o cliente
        logger.exception("ai.chat_failed user=%s tenant=%s", ctx.user_id, ctx.tenant_id)
        raise HTTPException(status_code=500, detail="AI processing error") from None


@router.get("/tools", response_model=List[ToolInfo])
def list_tools(ctx: TenantContext = Depends(get_tenant_context)):
    """Catálogo de ferramentas da Fase 2, com risco e papéis permitidos.

    Exige sessão: o catálogo revela a superfície de consulta disponível.
    """
    from app.domain.ai.tool_policy import has_permission

    registry, _executor = _get_ai_tooling()
    result: List[ToolInfo] = []
    role = str(getattr(ctx.role, "value", ctx.role))
    for spec in registry.list_specs():
        if not has_permission(set(getattr(ctx, "permissions", set())), role, spec.permission):
            continue
        if role.upper() not in {r.upper() for r in spec.allowed_roles}:
            continue
        result.append(
            ToolInfo(
                name=spec.name,
                description=spec.description,
                tool_type="READ" if spec.is_write is False else "WRITE",
                permission=spec.permission,
                requires_confirmation=spec.requires_confirmation,
                category=spec.category.value,
                risk_level=int(spec.risk_level),
                allowed_roles=list(spec.allowed_roles),
                input_schema=spec.input_schema,
            )
        )
    return result


@router.post("/tools/{tool_name}/execute", response_model=ToolExecuteResponse)
def execute_tool(
    tool_name: str,
    body: ToolExecuteRequest,
    ctx: TenantContext = Depends(require_permission("ai.use")),
):
    """Executa uma ferramenta registrada, com permissões e aprovação.

    Nenhuma ferramenta fora da allowlist pode ser chamada. Operações de risco
    >= 2 não executam: devolvem uma proposta (`status=pending_approval`).
    """
    _registry, executor = _get_ai_tooling()
    identity = _tool_identity(ctx, conversation_id=body.conversation_id)
    result = executor.execute(
        identity,
        tool_name,
        body.arguments,
        conversation_id=body.conversation_id,
        approval_id=body.approval_id,
        idempotency_key=body.idempotency_key,
    )
    if result.status == "denied":
        detail = f"{result.error}: {result.message}" if result.error else result.message
        raise HTTPException(status_code=403, detail=detail)
    return ToolExecuteResponse(**result.to_dict())


@router.post("/context")
def build_context(
    body: ContextRequest,
    ctx: TenantContext = Depends(require_permission("ai.use")),
):
    """Contexto autorizado de uma tela — recorte, não banco inteiro."""
    _registry, executor = _get_ai_tooling()
    builder = AIContextBuilder(executor)
    identity = _tool_identity(ctx, module=body.module, conversation_id=body.conversation_id)
    try:
        context = builder.build(
            identity,
            module=body.module,
            screen=body.screen,
            record_type=body.record_type,
            record_id=body.record_id,
        )
    except ContextDeniedError as exc:
        raise HTTPException(status_code=403, detail=exc.message) from exc
    return context.to_dict()


@router.get("/actions", response_model=List[ActionInfo])
def list_actions(
    status: Optional[str] = None,
    limit: int = 50,
    ctx: TenantContext = Depends(require_permission("ai.use")),
):
    """Propostas de ação — admin vê o tenant, operador vê as próprias."""
    is_admin = _role_to_permission_level(ctx) == "ADMIN"
    service = _action_service()
    actions = service.list(
        tenant_id=ctx.tenant_id,
        user_id=None if is_admin else ctx.user_id,
        status=status,
        limit=limit,
    )
    return [ActionInfo(**_action_payload(a)) for a in actions]


@router.get("/actions/{action_id}", response_model=ActionInfo)
def get_action(action_id: str, ctx: TenantContext = Depends(require_permission("ai.use"))):
    service = _action_service()
    try:
        action = service.get(action_id, ctx.tenant_id)
    except ActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if _role_to_permission_level(ctx) != "ADMIN" and action.user_id != ctx.user_id:
        raise HTTPException(status_code=403, detail="Ação pertence a outro usuário")
    return ActionInfo(**_action_payload(action))


@router.post("/actions/{action_id}/approve", response_model=ActionInfo)
def approve_action(action_id: str, ctx: TenantContext = Depends(require_permission("ai.use"))):
    """Aprovação humana explícita. O modelo não tem caminho para aprovar."""
    if _role_to_permission_level(ctx) not in ("ADMIN", "OPERATOR"):
        raise HTTPException(status_code=403, detail="Aprovação exige ADMIN ou OPERATOR")
    service = _action_service()
    try:
        action = service.approve(action_id, approver=_tool_identity(ctx))
    except ActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    audit_db = next(get_db())
    try:
        _ai_audit(db=audit_db, ctx=ctx, action="ai.action.approved", resource_id=action_id)
    finally:
        audit_db.close()
    return ActionInfo(**_action_payload(action))


@router.post("/actions/{action_id}/reject", response_model=ActionInfo)
def reject_action(
    action_id: str,
    reason: str = "",
    ctx: TenantContext = Depends(require_permission("ai.use")),
):
    if _role_to_permission_level(ctx) not in ("ADMIN", "OPERATOR"):
        raise HTTPException(status_code=403, detail="Rejeição exige ADMIN ou OPERATOR")
    service = _action_service()
    try:
        action = service.reject(action_id, rejecter=_tool_identity(ctx), reason=reason)
    except ActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ActionInfo(**_action_payload(action))


def _action_payload(action) -> Dict[str, Any]:
    return {
        "id": action.id,
        "tool_name": action.tool_name,
        "risk_level": action.risk_level,
        "status": action.status,
        "user_id": action.user_id,
        "created_at": action.created_at,
        "expires_at": action.expires_at,
        "approved_by": action.approved_by,
        "result_summary": action.result_summary,
    }


def _tool_session_factory():
    from app.infrastructure.database.connection import SessionLocal

    return SessionLocal()


def _action_service() -> AIActionApprovalService:
    registry, _executor = _get_ai_tooling()
    return AIActionApprovalService(_tool_session_factory, registry=registry)


@router.get("/conversations", response_model=List[ConversationInfo])
def list_conversations(db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)):
    """List recent conversations (somente as do tenant do usuário)."""
    repo = SQLAlchemyConversationRepository(db, ctx.tenant_id)
    convs = repo.list_all(limit=20)
    return [
        ConversationInfo(
            external_id=c.external_id,
            title=c.title,
            created_at=c.created_at.isoformat() if c.created_at else None,
            message_count=len(c.messages),
        )
        for c in convs
    ]


@router.get("/audit")
def get_audit_log(
    limit: int = Query(default=50, ge=1, le=500),
    ctx: TenantContext = Depends(require_permission("ai.use")),
):
    """Get AI audit log (exige `ai.use` e limita o tamanho da consulta)."""
    engine = _get_engine(ctx.tenant_id)
    return engine.get_audit_log(limit=limit)


# ═════════════════════════════════════════════════════════
#  Item 3 — Status / Teste / Config da IA (sem jargão na UI)
# ═════════════════════════════════════════════════════════


def _ai_audit(
    db: Session,
    ctx: TenantContext,
    action: str,
    resource_id: str = "",
    details: Optional[Dict[str, Any]] = None,
    result: str = "SUCCESS",
    before_json: Optional[Dict[str, Any]] = None,
    after_json: Optional[Dict[str, Any]] = None,
) -> None:
    """Audit trail de IA (best-effort, convenção P0 3.3).

    NUNCA grava conteúdo de prompt/resposta — só metadados (latência,
    provider, hash do prompt quando aplicável).
    """
    try:
        from app.infrastructure.repositories.auth_model import AuthAuditModel

        db.add(
            AuthAuditModel(
                id=str(uuid.uuid4()),
                actor_id=ctx.user_id,
                actor_type="USER",
                tenant_id=ctx.tenant_id,
                action=action,
                resource="ai",
                resource_id=resource_id,
                result=result,
                timestamp=datetime.utcnow(),
                ip_address="",
                user_agent="",
                platform="backend",
                details=details,
                before_json=before_json,
                after_json=after_json,
            )
        )
        db.commit()
    except Exception:  # pragma: no cover — audit nunca derruba a operação
        logger.warning("ai.audit_failed", exc_info=True)
        db.rollback()


class AiStatus(BaseModel):
    # Texto pronto para a UI — sem nome de provedor/modelo (guard 3.6).
    state: str = Field(description="ready | preparing | unavailable | disabled")
    message: str
    progress: Optional[int] = None
    provider: str = Field(description="online | none — nunca exposto na UI principal")


class AiTestRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)


class AiTestResponse(BaseModel):
    response: str
    provider: str = Field(description="local | online | none")
    error: Optional[str] = None
    error_code: Optional[str] = None


class AiSettingsIn(BaseModel):
    enabled: Optional[bool] = None
    model: Optional[str] = Field(default=None, max_length=100)
    timeout_seconds: Optional[int] = Field(default=None, ge=5, le=300)


class AiSettingsOut(BaseModel):
    enabled: bool
    provider: str
    model: str
    timeout_seconds: int
    last_health_check: Optional[str] = None
    # GasFlow AI / OpenRouter — garantia de custo zero visível ao admin.
    zero_cost_only: bool = True
    primary_model: Optional[str] = None
    advanced_model: Optional[str] = None
    global_daily_limit: Optional[int] = None
    user_daily_limit: Optional[int] = None


def _ai_enabled_from_db(db: Session) -> bool:
    from app.application.settings.settings_service import SettingsService

    return bool(SettingsService(db).get_value("ai.enabled", True))


def _ai_settings_from_db(db: Session) -> AiSettingsOut:
    from app.application.settings.settings_service import SettingsService

    svc = SettingsService(db)
    is_openrouter = settings.ai_provider in ("openrouter", "multi")
    return AiSettingsOut(
        enabled=bool(svc.get_value("ai.enabled", True)),
        provider=settings.ai_provider,
        model=settings.openrouter_primary_model if is_openrouter else "",
        timeout_seconds=settings.ai_timeout_seconds,
        last_health_check=None,
        zero_cost_only=bool(settings.ai_zero_cost_only and not settings.ai_allow_paid_models),
        primary_model=settings.openrouter_primary_model,
        advanced_model=settings.openrouter_advanced_model,
        global_daily_limit=settings.ai_global_daily_limit,
        user_daily_limit=settings.ai_user_daily_limit,
    )


@router.get("/catalog")
def ai_catalog(_ctx: TenantContext = Depends(require_permission("ai.use"))):
    """Catálogo centralizado de provedores e modelos (missão §4).

    Consolida classificação, capacidades, disponibilidade, limites e situação
    de cada provedor/modelo. Somente leitura; nunca expõe chaves.
    """
    from app.application.ai.provider_catalog_service import ProviderCatalogService

    service = ProviderCatalogService()
    return service.snapshot()


@router.get("/providers")
def ai_providers(_ctx: TenantContext = Depends(require_permission("ai.use"))):
    """Painel administrativo dos provedores — nunca expõe chaves.

    Cada item traz classificação da franquia, se a gratuidade foi verificada,
    limites, modelos, validade de trial, circuit breaker e o motivo exato de
    qualquer bloqueio. É somente leitura: habilitar/desabilitar provedor exige
    alterar o ambiente do Home Server (proteção de custo não é um toggle de UI).
    """
    from datetime import timezone
    from app.application.ai.provider_factory import get_multi_provider_status

    zero_cost_only = bool(settings.ai_zero_cost_only and not settings.ai_allow_paid_models)
    priority = list(settings.ai_provider_priority)
    providers = []
    for row in get_multi_provider_status():
        row = dict(row)
        reason = row.get("block_reason")
        last_error = row.get("last_error")
        row["reason"] = reason
        row["reason_message"] = describe_block_reason(reason)
        row["last_error_message"] = describe_ai_error(last_error).message if last_error else None
        providers.append(row)

    summary = {
        "total": len(providers),
        "configured": sum(1 for p in providers if p.get("configured")),
        "eligible": sum(1 for p in providers if p.get("eligible")),
        "blocked": sum(1 for p in providers if not p.get("eligible")),
        "circuit_open": sum(1 for p in providers if p.get("circuit_open")),
    }
    return {
        "zero_cost_only": zero_cost_only,
        "allow_paid_models": bool(settings.ai_allow_paid_models),
        "priority": priority,
        "active_provider_mode": settings.ai_provider,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "policy": {
            "zero_cost_only": zero_cost_only,
            "allow_paid_models": bool(settings.ai_allow_paid_models),
            "active_provider_mode": settings.ai_provider,
            "priority": priority,
            "global_daily_limit": settings.ai_global_daily_limit,
            "user_daily_limit": settings.ai_user_daily_limit,
            "global_rpm_limit": settings.ai_global_rpm_limit,
            "circuit_failure_threshold": settings.ai_circuit_failure_threshold,
            "circuit_cooldown_seconds": settings.ai_circuit_cooldown_seconds,
            "privacy_guard": True,
        },
        "summary": summary,
        "providers": providers,
    }


@router.get("/status", response_model=AiStatus)
def ai_status(
    db: Session = Depends(get_db),
    _ctx: TenantContext = Depends(require_permission("ai.use")),
):
    """Status da IA para o dono do depósito — sem termos técnicos.

    Estado derivado: disabled (toggle off) → ready (provedor elegível
    respondeu) → unavailable (nenhum provedor saudável). "preparing" é
    emitido pelo desktop apenas durante a inicialização local (não vem daqui).
    """
    if not _ai_enabled_from_db(db):
        return AiStatus(state="disabled", message="Inteligência desativada nas configurações.", provider="none")

    if settings.ai_provider == "mock":
        return AiStatus(state="ready", message="IA pronta (modo demonstração).", provider="local")

    if settings.ai_provider == "multi":
        from app.application.ai.provider_factory import get_multi_provider

        provider = get_multi_provider()
        if provider.__class__.__name__ == "NullProvider":
            return AiStatus(
                state="unavailable",
                message="Inteligência desativada: proteção de custo zero violada.",
                provider="none",
            )
        if provider.health_check():
            return AiStatus(state="ready", message="IA pronta.", provider="online")
        return AiStatus(state="unavailable", message="IA temporariamente indisponível.", provider="none")

    if settings.ai_provider == "openrouter":
        if not settings.openrouter_api_key:
            return AiStatus(
                state="unavailable",
                message="Inteligência sem chave configurada no servidor.",
                provider="none",
            )
        if is_openrouter_healthy():
            return AiStatus(state="ready", message="IA pronta.", provider="online")
        return AiStatus(state="unavailable", message="IA temporariamente indisponível.", provider="none")

    return AiStatus(state="unavailable", message="IA temporariamente indisponível.", provider="none")


# ── Agentes (orquestrador) ─────────────────────────────
_ai_orchestrator = None


def _get_orchestrator():
    """Orquestrador único do processo, sobre o AIToolExecutor existente."""
    global _ai_orchestrator
    if _ai_orchestrator is None:
        from app.application.ai.orchestrator import AIOrchestrator

        _ai_orchestrator = AIOrchestrator(
            get_llm_provider(),
            session_factory=_tool_session_factory,
        )
    return _ai_orchestrator


@router.get("/agents", response_model=List[AgentInfo])
def list_agents(_ctx: TenantContext = Depends(require_permission("ai.use"))):
    """Lista os agentes registrados (allowlist)."""
    orchestrator = _get_orchestrator()
    return [
        AgentInfo(
            name=spec.name,
            description=spec.description,
            version=spec.version,
            intents=list(spec.intents),
            allowed_tools=list(spec.allowed_tools),
        )
        for spec in orchestrator.agent_registry.list_specs()
    ]


@router.post("/agents/{agent_name}/chat", response_model=AgentChatResponse)
def agent_chat(
    agent_name: str,
    request: AgentChatRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("ai.use")),
):
    """Conversa com um agente do orquestrador. Sem acesso direto ao banco."""
    try:
        if not _ai_enabled_from_db(db):
            return AgentChatResponse(
                message="Inteligência desativada nas configurações.",
                status="error",
                error="AI_DISABLED",
                conversation_id=request.conversation_id or "",
            )
        bind_request_context(user_id=ctx.user_id, tenant_id=ctx.tenant_id, module="ai.agent")
        orchestrator = _get_orchestrator()
        if not orchestrator.agent_registry.has(agent_name):
            raise HTTPException(status_code=404, detail="Agente não encontrado")
        identity = _tool_identity(ctx, conversation_id=request.conversation_id)
        result = orchestrator.handle(
            identity,
            request.message,
            conversation_id=request.conversation_id,
            customer_codigo=request.customer_codigo,
            agent_name=agent_name,
            approval_id=request.approval_id,
            max_tokens=request.max_tokens,
        )
        payload = result.to_dict()
        payload.pop("audit", None)
        payload.pop("llm_called", None)
        return AgentChatResponse(**payload)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 — não vaza detalhe interno
        logger.exception("ai.agent_chat_failed user=%s tenant=%s", ctx.user_id, ctx.tenant_id)
        raise HTTPException(status_code=500, detail="AI processing error") from None


@router.get("/usage")
def ai_usage(ctx: TenantContext = Depends(require_permission("ai.use"))):
    """Consumo de IA do dia — sem conteúdo de prompt/resposta.

    ADMIN/MANAGER veem o total do tenant; OPERATOR/DRIVER veem apenas o
    próprio consumo. É a base do painel administrativo da Fase 9.
    """
    from app.application.ai.quota_service import AIQuotaService

    is_admin = _role_to_permission_level(ctx) == "ADMIN"
    quota = AIQuotaService()
    if is_admin:
        return quota.snapshot(tenant_id=ctx.tenant_id)
    return quota.snapshot(tenant_id=ctx.tenant_id, user_id=ctx.user_id)


@router.get("/status")
def ai_ecosystem_status(_ctx: TenantContext = Depends(require_permission("ai.use"))):
    """Status administrativo do ecossistema GasFlow AI (agentes, provedores)."""
    orchestrator = _get_orchestrator()
    from app.application.ai.provider_catalog_service import ProviderCatalogService
    from app.application.ai.provider_factory import build_provider_profiles

    catalog = ProviderCatalogService(build_provider_profiles()).snapshot()
    agents = [
        {"name": s.name, "intents": list(s.intents), "tools": len(s.allowed_tools)}
        for s in orchestrator.agent_registry.list_specs()
    ]
    return {
        "agents": agents,
        "agent_count": len(agents),
        "provider_count": catalog.get("summary", {}).get("total_providers", 0),
        "model_count": catalog.get("summary", {}).get("total_models", 0),
        "providers": catalog.get("providers", []),
        "models": catalog.get("models", []),
    }


@router.post("/reconcile")
def ai_reconcile(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("admin.*")),
):
    """Reconcilia ações de IA presas em EXECUTING (admin)."""
    from app.application.ai.reconciliation_service import AIReconciliationService

    svc = AIReconciliationService(db)
    return svc.reconcile_stale_executing(tenant_id=ctx.tenant_id)


@router.post("/retention/purge")
def ai_retention_purge(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("admin.*")),
    older_than_days: int = 30,
):
    """Expurgo de sessões/logs antigos (admin)."""
    from app.application.ai.retention_service import AIRetentionService

    svc = AIRetentionService(db)
    return {
        "sessions": svc.purge_sessions(older_than_days=older_than_days, tenant_id=ctx.tenant_id),
        "audit": svc.purge_audit_logs(older_than_days=max(older_than_days, 90), tenant_id=ctx.tenant_id),
    }


@router.post("/test", response_model=AiTestResponse)
def ai_test(
    body: AiTestRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("ai.use")),
):
    """Teste rápido: envia um prompt ao provider ativo e devolve a resposta.

    Auditoria registra provider + latência + hash do prompt — nunca o
    conteúdo (regra de privacidade do Item 3).
    """
    start = time.monotonic()
    enabled = _ai_enabled_from_db(db)
    # Não chama nenhum provedor com a IA desligada: o teste também consome
    # franquia gratuita e não pode furar o kill switch.
    if not enabled:
        return AiTestResponse(
            response="",
            provider="none",
            error="Inteligência desativada nas configurações.",
            error_code="AI_DISABLED",
        )

    bind_request_context(user_id=ctx.user_id, tenant_id=ctx.tenant_id, module="ai.test")
    provider = get_llm_provider()
    from app.domain.ai.provider import LLMMessage, LLMRole

    result = provider.generate([LLMMessage(role=LLMRole.USER, content=body.prompt)])
    latency_ms = (time.monotonic() - start) * 1000
    if provider.__class__.__name__ == "NullProvider":
        provider_label = "none"
    elif settings.ai_provider == "mock":
        provider_label = "local"
    else:
        provider_label = "online"

    audit_details = {
        "provider": provider_label,
        "model": provider.model_name,
        "latency_ms": round(latency_ms, 1),
        "prompt_hash": hashlib.sha256(body.prompt.encode("utf-8")).hexdigest()[:16],
        "success": result.error is None,
    }
    if result.error:
        audit_details["error_code"] = describe_ai_error(result.error).code
        audit_details["http_status"] = result.http_status
    _ai_audit(
        db,
        ctx,
        action="ai.test.prompt",
        details=audit_details,
        result="SUCCESS" if result.error is None else "FAILURE",
    )

    error = result.error
    if error or not enabled:
        info = describe_ai_error(error)
        return AiTestResponse(
            response="",
            provider=provider_label,
            error=info.message,
            error_code=info.code,
        )
    return AiTestResponse(response=result.content, provider=provider_label)


@router.get("/settings", response_model=AiSettingsOut)
def get_ai_settings(
    db: Session = Depends(get_db),
    _ctx: TenantContext = Depends(require_permission("ai.configure")),
):
    """Config completa da IA (tela Admin → Inteligência)."""
    return _ai_settings_from_db(db)


@router.patch("/settings", response_model=AiSettingsOut)
def patch_ai_settings(
    body: AiSettingsIn,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("ai.configure")),
):
    """Atualiza toggle da IA (e, no futuro, modelo/timeout por settings).

    Auditoria com snapshot before/after (convenção P0 3.3).
    """
    from app.application.settings.settings_service import SettingsService

    before = _ai_settings_from_db(db).model_dump()
    svc = SettingsService(db)
    if body.enabled is not None:
        svc.update("ai.enabled", bool(body.enabled), updated_by=ctx.user_id)
    after = _ai_settings_from_db(db).model_dump()
    _ai_audit(db, ctx, action="ai.settings.changed", before_json=before, after_json=after)
    return _ai_settings_from_db(db)
