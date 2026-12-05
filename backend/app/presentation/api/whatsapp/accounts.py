"""
WhatsApp API Bridge — FastAPI endpoints that proxy to WhatsApp Service.

FASE 4.1 — Architecture Boundary:
- Frontend → FastAPI Backend → WhatsApp Service (Node.js)
- Frontend NEVER talks to WhatsApp Service directly
- WhatsApp Service NEVER accesses backend database

Service Authentication:
- Backend sends MARCOS_GAS_API_KEY as Bearer token to WhatsApp Service
- WhatsApp Service validates the token
"""

import os
from fastapi import APIRouter, HTTPException, Depends, Path
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.orm import Session

import httpx

from app.domain.security.models import TenantContext
from app.infrastructure.database.dependencies import get_db
from app.presentation.dependencies import get_tenant_context, require_permission


# As 31 rotas deste router são um PROXY para o serviço WhatsApp. Antes elas
# não tinham nenhuma dependência de autenticação: qualquer anônimo podia
# listar contas, ver QR, disparar mensagens e manipular campanhas (achado da
# matriz de rotas de 2026-10-09). Toda rota exige `whatsapp.read`; envio em
# particular sobe para `whatsapp.send`.
router = APIRouter(
    prefix="/whatsapp",
    tags=["WhatsApp"],
    dependencies=[Depends(require_permission("whatsapp.read"))],
)


# ── Config ────────────────────────────────────────────────

WHATSAPP_SERVICE_URL = os.getenv("WHATSAPP_SERVICE_URL", "http://localhost:3001")
WHATSAPP_SERVICE_KEY = os.getenv("MARCOS_GAS_API_KEY", "")
#: Conta alvo das rotas legadas (`/whatsapp/qr`, `/whatsapp/status`...), que não
#: recebem `account_id` no path. Mantém o comportamento antigo para o deploy
#: single-tenant, mas a conta continua tendo de pertencer ao tenant do token.
WHATSAPP_PRIMARY_ACCOUNT_ID = os.getenv("WHATSAPP_PRIMARY_ACCOUNT_ID", "primary")


# ── Escopo de conta por tenant (P0 multiempresa) ──────────
#
# Toda rota que aceita `account_id` passava o valor direto para o serviço Node
# sem nenhuma checagem: um usuário da empresa A lia o QR, enviava mensagem e
# manipulava a sessão da conta da empresa B (IDOR cross-tenant). A autoridade
# sobre "de quem é esta conta" é `whatsapp_accounts`; estas dependências são o
# único caminho de validação das rotas de gateway.


def _owned_account_or_404(db: Session, ctx: TenantContext, account_id: str) -> None:
    """Recusa conta inexistente, revogada ou de outro tenant.

    404 (e não 403) de propósito: 403 confirmaria a existência da conta de
    outra empresa; 404 não distingue "não existe" de "não é sua".
    """
    from app.infrastructure.repositories.whatsapp_account_repository import (
        SQLAlchemyWhatsAppAccountRepository,
    )

    account = SQLAlchemyWhatsAppAccountRepository(db).find_by_account_id(account_id)
    if account is None or not account.is_active or not account.owns(ctx.tenant_id):
        raise HTTPException(status_code=404, detail="Conta WhatsApp não encontrada.")


def require_owned_account(
    account_id: str = Path(...),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
) -> str:
    """Dependência: valida que `{account_id}` pertence ao tenant do token."""
    _owned_account_or_404(db, ctx, account_id)
    return account_id


def require_owned_default_account(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
) -> str:
    """Dependência das rotas legadas que operam na conta primária."""
    _owned_account_or_404(db, ctx, WHATSAPP_PRIMARY_ACCOUNT_ID)
    return WHATSAPP_PRIMARY_ACCOUNT_ID


# ── Helpers ───────────────────────────────────────────────


def _get_headers() -> dict:
    """Build headers for service-to-service authentication."""
    headers = {"Content-Type": "application/json"}
    if WHATSAPP_SERVICE_KEY:
        headers["Authorization"] = f"Bearer {WHATSAPP_SERVICE_KEY}"
    return headers


async def _proxy_get(path: str) -> dict:
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(
                f"{WHATSAPP_SERVICE_URL}/api{path}",
                headers=_get_headers(),
                timeout=10,
            )
            return response.json()
        except httpx.TimeoutException as exc:
            # Timeout também é indisponibilidade, não erro interno. Sem esta
            # captura um `ReadTimeout` (porta que aceita e não responde) virava
            # 500 e o frontend tratava como falha do próprio backend.
            raise HTTPException(
                status_code=503, detail="Serviço WhatsApp não respondeu a tempo."
            ) from exc
        except httpx.ConnectError as exc:
            raise HTTPException(status_code=503, detail="Serviço WhatsApp não está acessível.") from exc
        except Exception:
            # Nunca devolve `str(e)`: mensagem de erro de socket/host vaza
            # topologia interna para o cliente autenticado.
            raise HTTPException(
                status_code=500, detail="Falha ao falar com o serviço WhatsApp."
            ) from None


async def _proxy_post(path: str, data: Optional[dict] = None) -> dict:
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                f"{WHATSAPP_SERVICE_URL}/api{path}",
                json=data or {},
                headers=_get_headers(),
                timeout=10,
            )
            return response.json()
        except httpx.TimeoutException as exc:
            # Timeout também é indisponibilidade, não erro interno. Sem esta
            # captura um `ReadTimeout` (porta que aceita e não responde) virava
            # 500 e o frontend tratava como falha do próprio backend.
            raise HTTPException(
                status_code=503, detail="Serviço WhatsApp não respondeu a tempo."
            ) from exc
        except httpx.ConnectError as exc:
            raise HTTPException(status_code=503, detail="Serviço WhatsApp não está acessível.") from exc
        except Exception:
            # Nunca devolve `str(e)`: mensagem de erro de socket/host vaza
            # topologia interna para o cliente autenticado.
            raise HTTPException(
                status_code=500, detail="Falha ao falar com o serviço WhatsApp."
            ) from None


async def _proxy_put(path: str, data: Optional[dict] = None) -> dict:
    async with httpx.AsyncClient() as client:
        try:
            response = await client.put(
                f"{WHATSAPP_SERVICE_URL}/api{path}",
                json=data or {},
                headers=_get_headers(),
                timeout=10,
            )
            return response.json()
        except httpx.TimeoutException as exc:
            # Timeout também é indisponibilidade, não erro interno. Sem esta
            # captura um `ReadTimeout` (porta que aceita e não responde) virava
            # 500 e o frontend tratava como falha do próprio backend.
            raise HTTPException(
                status_code=503, detail="Serviço WhatsApp não respondeu a tempo."
            ) from exc
        except httpx.ConnectError as exc:
            raise HTTPException(status_code=503, detail="Serviço WhatsApp não está acessível.") from exc
        except Exception:
            # Nunca devolve `str(e)`: mensagem de erro de socket/host vaza
            # topologia interna para o cliente autenticado.
            raise HTTPException(
                status_code=500, detail="Falha ao falar com o serviço WhatsApp."
            ) from None


async def _proxy_delete(path: str) -> dict:
    """DELETE no serviço WhatsApp. 204 sem corpo vira `{"ok": True}`."""
    async with httpx.AsyncClient() as client:
        try:
            response = await client.delete(
                f"{WHATSAPP_SERVICE_URL}/api{path}",
                headers=_get_headers(),
                timeout=10,
            )
            if response.status_code == 204 or not response.content:
                return {"ok": True}
            return response.json()
        except httpx.TimeoutException as exc:
            # Timeout também é indisponibilidade, não erro interno. Sem esta
            # captura um `ReadTimeout` (porta que aceita e não responde) virava
            # 500 e o frontend tratava como falha do próprio backend.
            raise HTTPException(
                status_code=503, detail="Serviço WhatsApp não respondeu a tempo."
            ) from exc
        except httpx.ConnectError as exc:
            raise HTTPException(status_code=503, detail="Serviço WhatsApp não está acessível.") from exc
        except Exception:
            # Nunca devolve `str(e)`: mensagem de erro de socket/host vaza
            # topologia interna para o cliente autenticado.
            raise HTTPException(
                status_code=500, detail="Falha ao falar com o serviço WhatsApp."
            ) from None


# ── Schemas ───────────────────────────────────────────────


class WhatsAppCampaignCreateRequest(BaseModel):
    name: str
    message: str
    list_id: int


# ═══════════════════════════════════════════════════════════
# Multi-Account Endpoints (FASE 4.1)
# ═══════════════════════════════════════════════════════════


@router.get("/accounts")
async def list_accounts(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Lista as contas WhatsApp **do tenant do token**.

    O serviço Node não conhece tenants: devolve todas as sessões que ele
    gerencia. O filtro é aplicado aqui, contra `whatsapp_accounts`, que é a
    autoridade de quem é dono de cada conta.
    """
    from app.infrastructure.repositories.whatsapp_account_repository import (
        SQLAlchemyWhatsAppAccountRepository,
    )

    data = await _proxy_get("/whatsapp/accounts")
    owned = set(SQLAlchemyWhatsAppAccountRepository(db).account_ids_for_tenant(ctx.tenant_id))
    accounts = [a for a in (data.get("accounts") or []) if isinstance(a, dict) and a.get("id") in owned]
    return {"accounts": accounts, "total": len(accounts)}


@router.get("/accounts/{account_id}")
async def get_account(account_id: str = Depends(require_owned_account)):
    """Get single account status."""
    return await _proxy_get(f"/whatsapp/accounts/{account_id}")


@router.post("/accounts/{account_id}/start")
async def start_account(account_id: str = Depends(require_owned_account)):
    """Start a specific WhatsApp account."""
    return await _proxy_post(f"/whatsapp/accounts/{account_id}/start")


@router.post("/accounts/{account_id}/stop")
async def stop_account(account_id: str = Depends(require_owned_account)):
    """Stop a specific WhatsApp account."""
    return await _proxy_post(f"/whatsapp/accounts/{account_id}/stop")


@router.post("/accounts/{account_id}/logout")
async def logout_account(account_id: str = Depends(require_owned_account)):
    """Logout a specific WhatsApp account."""
    return await _proxy_post(f"/whatsapp/accounts/{account_id}/logout")


@router.get("/accounts/{account_id}/qr")
async def get_account_qr(account_id: str = Depends(require_owned_account)):
    """Get QR code for a specific account."""
    return await _proxy_get(f"/whatsapp/accounts/{account_id}/qr")


@router.get("/accounts/{account_id}/health")
async def account_health(account_id: str = Depends(require_owned_account)):
    """Health check for a specific account."""
    return await _proxy_get(f"/whatsapp/accounts/{account_id}/health")


# ═══════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════
# FASE 5: Message Sending
# ═══════════════════════════════════════════════════════════


class WhatsAppSendMessageRequest(BaseModel):
    """Request to send a WhatsApp message."""

    recipient: str
    message: str
    idempotency_key: Optional[str] = None


@router.post("/accounts/{account_id}/messages")
async def send_message(
    data: WhatsAppSendMessageRequest,
    account_id: str = Depends(require_owned_account),
    db: Session = Depends(get_db),
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Send a message via a specific WhatsApp account.

    Persiste o envio na thread do CRM (direction=OUTGOING, sender=human)
    para que mensagens manuais/API apareçam nas Conversas (fix D1 — ver
    docs/whatsapp-fix-spec.md). Falha de persistência NUNCA bloqueia o envio.
    """
    payload = data.model_dump()
    if not payload.get("idempotency_key"):
        import uuid

        payload["idempotency_key"] = str(uuid.uuid4())
    result = await _proxy_post(f"/whatsapp/accounts/{account_id}/messages", payload)

    # ── Persistência CRM (outbound) — tolerante a falhas ─────────────
    if isinstance(result, dict) and result.get("success"):
        try:
            import re as _re

            from app.domain.whatsapp.conversation import Conversation, ConversationMessage, ConversationState
            from app.infrastructure.whatsapp.repositories import (
                SQLAlchemyConversationMessageRepository,
                SQLAlchemyConversationRepository,
            )

            # Mesma regra de normalização do gateway (dígitos, lstrip 0, min 8).
            digits = _re.sub(r"\D", "", payload["recipient"]).lstrip("0")
            if len(digits) >= 8:
                conv_repo = SQLAlchemyConversationRepository(db, _ctx.tenant_id)
                msg_repo = SQLAlchemyConversationMessageRepository(db)
                conv = conv_repo.find_by_phone_and_account(digits, account_id)
                if not conv:
                    conv = conv_repo.create(
                        Conversation(
                            account_id=account_id,
                            customer_phone=digits,
                            state=ConversationState.IDLE,
                        )
                    )
                msg_repo.create(
                    ConversationMessage(
                        conversation_id=conv.id,
                        direction="OUTGOING",
                        sender="human",
                        content=payload["message"],
                        message_type="TEXT",
                        metadata={
                            "provider_message_id": result.get("messageId"),
                            "idempotency_key": payload["idempotency_key"],
                            "origin": "api_send",
                        },
                    )
                )  # repo.create já atualiza last_message/last_message_at da conversa
        except Exception:
            import logging

            logging.getLogger("gasflow.whatsapp.bridge").warning("falha ao persistir outbound no CRM", exc_info=True)
    return result


@router.get("/accounts/{account_id}/messages")
async def list_messages(account_id: str = Depends(require_owned_account), limit: int = 50, offset: int = 0):
    """List sent messages for an account."""
    return await _proxy_get(f"/whatsapp/accounts/{account_id}/messages?limit={limit}&offset={offset}")


# Legacy Endpoints (backward compat)
# ═══════════════════════════════════════════════════════════


# Rotas legadas: operam sempre na conta primária do deploy. A dependência
# garante que essa conta pertence ao tenant do token — um segundo tenant não
# pode usar o caminho legado para alcançar a conta do primeiro.


@router.get("/status")
async def get_status(_account: str = Depends(require_owned_default_account)):
    return await _proxy_get("/whatsapp/status")


@router.get("/health")
async def health_check(_account: str = Depends(require_owned_default_account)):
    return await _proxy_get("/whatsapp/health")


@router.get("/qr")
async def get_qr_code(_account: str = Depends(require_owned_default_account)):
    return await _proxy_get("/whatsapp/qr")


@router.post("/start")
async def start_session(_account: str = Depends(require_owned_default_account)):
    return await _proxy_post("/whatsapp/start")


@router.post("/logout")
async def logout_session(_account: str = Depends(require_owned_default_account)):
    return await _proxy_post("/whatsapp/logout")


# ── Contacts ──────────────────────────────────────────────
# Reorg F5: os endpoints de CONTATOS do CRM mudaram de namespace.
#   GET/POST /whatsapp/contacts/* → app.presentation.api.whatsapp.contacts
# (listagem do CRM, sync, sync-batch, VCF, reativação, enrich).
# Mantidos aqui apenas os proxies de serviço WhatsApp sem conflito de rota.


@router.post("/crm-sync")
async def trigger_crm_sync(
    account_id: str = Depends(require_owned_default_account),
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Dispara o push de contatos (Node → POST /clients/contacts/sync-batch).

    O serviço WhatsApp coleta os contatos 1:1 da conta e envia ao CRM em
    lotes com X-GasFlow-Key. Útil após conectar/parear para popular o CRM
    sem esperar o push automático do boot.
    """
    return await _proxy_post("/whatsapp/crm-sync", {"accountId": account_id})


# ── Customers ─────────────────────────────────────────────


@router.get("/customers")
async def list_customers(limit: int = 50, offset: int = 0):
    return await _proxy_get(f"/customers?limit={limit}&offset={offset}")


@router.post("/customers/{contact_id}/promote")
async def promote_to_customer(contact_id: int, status: str = "UNKNOWN"):
    return await _proxy_post(f"/customers/{contact_id}/promote", {"status": status})


@router.post("/customers/{customer_id}/opt-in")
async def opt_in_customer(customer_id: int):
    return await _proxy_post(f"/customers/{customer_id}/opt-in", {"source": "api"})


@router.post("/customers/{customer_id}/opt-out")
async def opt_out_customer(customer_id: int):
    return await _proxy_post(f"/customers/{customer_id}/opt-out", {"source": "api"})


# ── Lists ─────────────────────────────────────────────────


@router.get("/lists")
async def list_lists():
    return await _proxy_get("/lists")


@router.post("/lists")
async def create_list(name: str, description: Optional[str] = None):
    return await _proxy_post("/lists", {"name": name, "description": description})


@router.post("/lists/seed")
async def seed_lists():
    return await _proxy_post("/lists/seed")


# ── Campaigns ─────────────────────────────────────────────


@router.get("/campaigns")
async def list_campaigns():
    return await _proxy_get("/campaigns")


@router.post("/campaigns")
async def create_campaign(data: WhatsAppCampaignCreateRequest):
    return await _proxy_post("/campaigns", data.model_dump())


@router.post("/campaigns/{campaign_id}/start")
async def start_campaign(campaign_id: int):
    return await _proxy_post(f"/campaigns/{campaign_id}/start")


@router.post("/campaigns/{campaign_id}/pause")
async def pause_campaign(campaign_id: int):
    return await _proxy_post(f"/campaigns/{campaign_id}/pause")


@router.post("/campaigns/{campaign_id}/cancel")
async def cancel_campaign(campaign_id: int):
    return await _proxy_post(f"/campaigns/{campaign_id}/cancel")


@router.get("/campaigns/{campaign_id}/results")
async def get_campaign_results(campaign_id: int):
    return await _proxy_get(f"/campaigns/{campaign_id}/results")


@router.get("/campaigns/{campaign_id}")
async def get_campaign(campaign_id: int):
    """Proxy: detalhe de campanha (o FE consome em CampaignResultsPage)."""
    return await _proxy_get(f"/campaigns/{campaign_id}")


@router.get("/campaigns/{campaign_id}/recipients")
async def get_campaign_recipients(campaign_id: int):
    """Proxy: destinatários de campanha (o FE consome em CampaignResultsPage)."""
    return await _proxy_get(f"/campaigns/{campaign_id}/recipients")


@router.get("/lists/{list_id}")
async def get_list_detail(list_id: int):
    """Proxy: detalhe de lista (o FE consome no wizard de campanha)."""
    return await _proxy_get(f"/lists/{list_id}")


# ═══════════════════════════════════════════════════════════
# Proxy completo (dívida D3 — antes sem consumidor no repo)
#
# Estas rotas existiam no serviço WhatsApp e ficavam na allowlist de
# integridade por não ter consumidor no repo (ver integridade/D3). O proxy
# as expõe: GET fica em `whatsapp.read` (gate do router) e toda MUTAÇâO exige
# `whatsapp.send`.
# ═══════════════════════════════════════════════════════════


class WhatsAppCustomerStatusRequest(BaseModel):
    status: str


# ── Mídia (envio de arquivo/base64) ───────────────────────


@router.post("/accounts/{account_id}/media")
async def send_media(
    payload: dict,
    account_id: str = Depends(require_owned_account),
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Proxy: envio de mídia (data+mimetype base64 ou mediaPath)."""
    return await _proxy_post(f"/whatsapp/accounts/{account_id}/media", payload)


# ── Contatos: deduplicação ────────────────────────────────


@router.post("/contacts/dedupe")
async def dedupe_contacts(_ctx: TenantContext = Depends(require_permission("whatsapp.send"))):
    """Proxy: deduplicação de contatos do serviço Node."""
    return await _proxy_post("/contacts/dedupe")


@router.get("/node-contacts")
async def list_node_contacts(
    limit: int = 100,
    offset: int = 0,
    _ctx: TenantContext = Depends(require_permission("whatsapp.read")),
):
    """Proxy: contatos do serviço Node (ids do Node, não os `codigo` do CRM).

    Necessário para `promote`, que recebe o id do contato no Node — o
    `/whatsapp/contacts` devolve o CRM e não serve para esse fluxo.
    """
    return await _proxy_get(f"/contacts?limit={limit}&offset={offset}")


# ── Clientes: sync e status ───────────────────────────────


@router.post("/customers/sync")
async def sync_customers(_ctx: TenantContext = Depends(require_permission("whatsapp.send"))):
    """Proxy: sync de clientes no serviço Node (empurra ao CRM)."""
    return await _proxy_post("/customers/sync")


@router.put("/customers/{customer_id}/status")
async def update_customer_status(
    customer_id: int,
    data: WhatsAppCustomerStatusRequest,
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Proxy: atualiza o status do cliente (CUSTOMER/PROSPECT/UNKNOWN)."""
    return await _proxy_put(f"/customers/{customer_id}/status", data.model_dump())


# ── Listas: contatos ──────────────────────────────────────


@router.get("/lists/{list_id}/contacts")
async def list_list_contacts(list_id: int):
    """Proxy: contatos de uma lista."""
    return await _proxy_get(f"/lists/{list_id}/contacts")


@router.post("/lists/{list_id}/contacts/{contact_id}")
async def add_list_contact(
    list_id: int,
    contact_id: int,
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Proxy: adiciona contato à lista."""
    return await _proxy_post(f"/lists/{list_id}/contacts/{contact_id}")


@router.delete("/lists/{list_id}/contacts/{contact_id}")
async def remove_list_contact(
    list_id: int,
    contact_id: int,
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Proxy: remove contato da lista."""
    return await _proxy_delete(f"/lists/{list_id}/contacts/{contact_id}")


# ── Listas: clientes ──────────────────────────────────────


@router.get("/lists/{list_id}/customers")
async def list_list_customers(list_id: int):
    """Proxy: clientes de uma lista."""
    return await _proxy_get(f"/lists/{list_id}/customers")


@router.post("/lists/{list_id}/customers/{customer_id}")
async def add_list_customer(
    list_id: int,
    customer_id: int,
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Proxy: adiciona cliente à lista."""
    return await _proxy_post(f"/lists/{list_id}/customers/{customer_id}")


@router.delete("/lists/{list_id}/customers/{customer_id}")
async def remove_list_customer(
    list_id: int,
    customer_id: int,
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Proxy: remove cliente da lista."""
    return await _proxy_delete(f"/lists/{list_id}/customers/{customer_id}")


# ── Listas: sync ──────────────────────────────────────────


@router.post("/lists/{list_id}/sync")
async def sync_list(list_id: int, _ctx: TenantContext = Depends(require_permission("whatsapp.send"))):
    """Proxy: sync de uma lista (contatos + clientes + CRM)."""
    return await _proxy_post(f"/lists/{list_id}/sync")


# ── Campanhas: preview ────────────────────────────────────


@router.post("/campaigns/{campaign_id}/preview")
async def preview_campaign(
    campaign_id: int,
    _ctx: TenantContext = Depends(require_permission("whatsapp.send")),
):
    """Proxy: pré-visualização dos destinatários de uma campanha DRAFT."""
    return await _proxy_post(f"/campaigns/{campaign_id}/preview")
