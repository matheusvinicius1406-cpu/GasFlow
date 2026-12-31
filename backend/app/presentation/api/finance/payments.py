"""
Payments API — GasFlow

Endpoints for payment methods, PIX configuration, and payment lifecycle.

Endpoints:
    GET    /payments/methods — List payment methods
    POST   /payments/methods — Create payment method
    PATCH  /payments/methods/{id} — Update payment method
    DELETE /payments/methods/{id} — Delete payment method
    PATCH  /payments/methods/{id}/toggle — Enable/disable method

    GET    /payments/pix — Get PIX configuration
    POST   /payments/pix — Create PIX configuration
    PATCH  /payments/pix/{id} — Update PIX configuration
    DELETE /payments/pix/{id} — Delete PIX configuration

    GET    /payments — List payments
    POST   /payments — Create payment
    GET    /payments/{id} — Get payment detail
    POST   /payments/{id}/confirm — Confirm payment
    POST   /payments/{id}/cancel — Cancel payment
    POST   /payments/{id}/refund — Refund payment
    GET    /payments/summary — Payment summary
"""

import hashlib
import json
import re
import time
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, Request
from app.presentation.dependencies import get_tenant_context, require_admin, require_permission
from app.domain.security.models import TenantContext, SystemRole

from pydantic import BaseModel

from app.core.config import settings
from app.presentation.schemas.money import DecimalRate, PositiveMoney
from app.domain.payment.pix_service import validate_pix_key
from app.domain.payment.service import get_payment_service
from app.domain.payment.models import PaymentStatus
from app.infrastructure.payment.psp_gateway import verify_webhook_signature
from app.infrastructure.database.dependencies import get_db
from app.domain.events.event_bus import EventType, publish_payment_event

router = APIRouter(prefix="/payments", tags=["payments"])

# Limite de corpo do webhook PIX (bytes). Payloads reais são pequenos.
PIX_WEBHOOK_MAX_BODY_BYTES = 64 * 1024
_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def _is_admin(ctx: TenantContext) -> bool:
    return ctx.role == SystemRole.ADMIN or ctx.has_permission("admin.*")


# ── Audit (P3 — best-effort, padrão purchase_service) ─


def _audit_payment(ctx: TenantContext, action: str, payment) -> None:
    """Grava a mutação do PSP em auth_audit_log (nunca derruba o negócio)."""
    from sqlalchemy.orm import Session as DBSession

    from app.application.financial.audit import log_finance_audit
    from app.infrastructure.database.init_db import engine

    db = DBSession(bind=engine)
    try:
        log_finance_audit(
            db,
            tenant_id=ctx.tenant_id,
            actor_id=ctx.user_id,
            action=action,
            resource="payment",
            resource_id=str(payment.id),
            after={
                "status": payment.status,
                "amount": payment.amount,
                "method": payment.method_code,
            },
        )
    finally:
        db.close()


# ── Request/Response Schemas ─────────────────────────


class CreateMethodRequest(BaseModel):
    code: str
    name: str
    payment_type: str = "CUSTOM"
    display_order: int = 0
    requires_confirmation: bool = False
    description: str = ""
    fee_type: str = "NONE"
    fee_value: DecimalRate = Decimal("0")
    discount_type: str = "NONE"
    discount_value: DecimalRate = Decimal("0")


class UpdateMethodRequest(BaseModel):
    name: Optional[str] = None
    display_order: Optional[int] = None
    requires_confirmation: Optional[bool] = None
    description: Optional[str] = None
    fee_type: Optional[str] = None
    fee_value: Optional[DecimalRate] = None
    discount_type: Optional[str] = None
    discount_value: Optional[DecimalRate] = None


class CreatePixRequest(BaseModel):
    key: str
    key_type: str = "RANDOM"
    holder_name: str = ""
    holder_document: str = ""
    institution: str = ""
    city: str = ""


class UpdatePixRequest(BaseModel):
    key: Optional[str] = None
    key_type: Optional[str] = None
    holder_name: Optional[str] = None
    holder_document: Optional[str] = None
    institution: Optional[str] = None
    city: Optional[str] = None


class CreatePaymentRequest(BaseModel):
    order_id: str = ""
    order_codigo: str = ""
    customer_codigo: str = ""
    method_code: str  # cliente NÃO envia amount; backend deriva do pedido
    reference: str = ""  # referência opcional do cliente (E2E ID, etc)
    notes: str = ""  # observações opcionais


class ConfirmPaymentRequest(BaseModel):
    notes: str = ""


class GeneratePixPayloadRequest(BaseModel):
    amount: PositiveMoney
    description: str = ""
    order_codigo: str = ""


# ── Payment Methods ──────────────────────────────────


@router.get("/methods")
async def list_methods(db=Depends(get_db), ctx: TenantContext = Depends(require_permission("finance.read"))):
    """List payment methods for current tenant."""
    service = get_payment_service(db)
    methods = service.get_methods(ctx.tenant_id)
    return {"methods": [m.to_dict() for m in methods], "count": len(methods)}


@router.post("/methods")
async def create_method(req: CreateMethodRequest, db=Depends(get_db), ctx: TenantContext = Depends(require_admin)):
    """Create a payment method (admin only)."""
    service = get_payment_service(db)
    try:
        method = service.create_method(
            tenant_id=ctx.tenant_id,
            code=req.code,
            name=req.name,
            payment_type=req.payment_type,
            display_order=req.display_order,
            requires_confirmation=req.requires_confirmation,
            description=req.description,
            fee_type=req.fee_type,
            fee_value=req.fee_value,
            discount_type=req.discount_type,
            discount_value=req.discount_value,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"success": True, "method": method.to_dict()}


@router.patch("/methods/{method_id}")
async def update_method(method_id: str, req: UpdateMethodRequest, db=Depends(get_db), ctx: TenantContext = Depends(require_admin)):
    """Update a payment method (admin only)."""
    service = get_payment_service(db)
    # model_dump() emite Decimal (Onda 2): sem perda via float.
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    try:
        method = service.update_method(method_id, ctx.tenant_id, **updates)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not method:
        raise HTTPException(404, "Payment method not found")
    return {"success": True, "method": method.to_dict()}


@router.delete("/methods/{method_id}")
async def delete_method(method_id: str, db=Depends(get_db), ctx: TenantContext = Depends(require_admin)):
    """Delete a payment method (admin only)."""
    service = get_payment_service(db)
    if not service.delete_method(method_id, ctx.tenant_id):
        raise HTTPException(404, "Payment method not found")
    return {"success": True}


@router.patch("/methods/{method_id}/toggle")
async def toggle_method(method_id: str, db=Depends(get_db), ctx: TenantContext = Depends(require_admin)):
    """Enable/disable a payment method (admin only)."""
    service = get_payment_service(db)
    method = service.toggle_method(method_id, ctx.tenant_id)
    if not method:
        raise HTTPException(404, "Payment method not found")
    return {"success": True, "method": method.to_dict()}


# ── PIX Configuration ────────────────────────────────


@router.get("/pix")
async def get_pix(db=Depends(get_db), ctx: TenantContext = Depends(require_permission("finance.read"))):
    """Get PIX configuration for current tenant.

    Admin recebe o DTO completo; demais roles com ``finance.read`` recebem
    chave/documento mascarados e sem copy-paste (PII/segredo).
    """
    service = get_payment_service(db)
    configs = service.get_pix_configs(ctx.tenant_id)
    if _is_admin(ctx):
        items = [c.to_dict() for c in configs]
    else:
        items = [c.to_public_dict() for c in configs]
    return {"configs": items, "count": len(configs)}


@router.post("/pix")
async def create_pix(req: CreatePixRequest, db=Depends(get_db), ctx: TenantContext = Depends(require_admin)):
    """Create PIX configuration (admin only)."""
    try:
        validate_pix_key(req.key, req.key_type)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    service = get_payment_service(db)
    config = service.create_pix_config(
        tenant_id=ctx.tenant_id,
        key=req.key,
        key_type=req.key_type,
        holder_name=req.holder_name,
        holder_document=req.holder_document,
        institution=req.institution,
        city=req.city,
    )
    return {"success": True, "config": config.to_dict()}


@router.patch("/pix/{config_id}")
async def update_pix(config_id: str, req: UpdatePixRequest, db=Depends(get_db), ctx: TenantContext = Depends(require_admin)):
    """Update PIX configuration (admin only)."""
    service = get_payment_service(db)
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if "key" in updates or "key_type" in updates:
        existing = next(
            (c for c in service.get_pix_configs(ctx.tenant_id) if c.id == config_id),
            None,
        )
        if not existing:
            raise HTTPException(404, "PIX configuration not found")
        new_key = updates.get("key", existing.key)
        new_type = updates.get("key_type", existing.key_type.value)
        try:
            validate_pix_key(new_key, new_type)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    try:
        config = service.update_pix_config(config_id, ctx.tenant_id, **updates)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not config:
        raise HTTPException(404, "PIX configuration not found")
    return {"success": True, "config": config.to_dict()}


@router.delete("/pix/{config_id}")
async def delete_pix(config_id: str, db=Depends(get_db), ctx: TenantContext = Depends(require_admin)):
    """Delete PIX configuration (admin only)."""
    service = get_payment_service(db)
    if not service.delete_pix_config(config_id, ctx.tenant_id):
        raise HTTPException(404, "PIX configuration not found")
    return {"success": True}


# ── PIX Payload (BR Code + QR) ────────────────────────


@router.post("/pix/payload")
async def generate_pix_payload(
    req: GeneratePixPayloadRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.write")),
):
    """Generate a PIX payment payload (BR Code + QR Code) for the tenant.

    Uses the tenant's active PIX config (key, holder, city). Returns 409 if
    no active PIX key is configured.
    """
    service = get_payment_service(db)
    try:
        result = service.generate_pix_payload(
            tenant_id=ctx.tenant_id,
            amount=req.amount,
            description=req.description,
            order_codigo=req.order_codigo,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not result:
        raise HTTPException(409, "Nenhuma chave PIX ativa configurada para este tenant")
    # A chave completa já foi usada no BR Code; não é necessária na resposta.
    result.pop("key", None)
    return result


# ── PSP Webhook (confirmação automática de PIX) ───────


@router.post("/webhook/pix")
async def pix_webhook(request: Request, db=Depends(get_db)):  # noqa: C901
    """Recebe a confirmação de pagamento do PSP (banco) e confirma o Payment.

    Público por natureza (o banco não tem token da aplicação), mas exige:
    - assinatura HMAC-SHA256 do corpo cru (``X-Pix-Signature``) com
      ``PSP_WEBHOOK_SECRET``; sem secret o endpoint responde 503;
    - corpo limitado a ``PIX_WEBHOOK_MAX_BODY_BYTES``;
    - ``event_id`` (idempotência persistente), ``timestamp`` dentro da janela
      ``PSP_WEBHOOK_MAX_AGE_SECONDS``, ``txid``, ``status``, ``amount``,
      ``currency`` (BRL) e ``recipient_key``;
    - valor, moeda, recebedor e tenant conferidos contra o pagamento antes de
      confirmar. Qualquer divergência nunca confirma (HTTP 400).
    """
    secret = settings.psp_webhook_secret
    if not secret:
        raise HTTPException(503, "PIX webhook não configurado (PSP_WEBHOOK_SECRET)")

    body = await request.body()
    if len(body) > PIX_WEBHOOK_MAX_BODY_BYTES:
        raise HTTPException(413, "Corpo do webhook excede o limite")
    signature = request.headers.get("X-Pix-Signature", "")
    if not verify_webhook_signature(body, signature, secret):
        raise HTTPException(401, "Assinatura inválida")

    try:
        data = json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(400, "JSON inválido") from exc
    if not isinstance(data, dict):
        raise HTTPException(400, "JSON inválido")

    event_id = data.get("event_id")
    if not isinstance(event_id, str) or not _EVENT_ID_RE.fullmatch(event_id):
        raise HTTPException(400, "event_id inválido")
    timestamp = data.get("timestamp")
    if isinstance(timestamp, bool) or not isinstance(timestamp, int):
        raise HTTPException(400, "timestamp inválido")
    max_age = max(1, int(getattr(settings, "psp_webhook_max_age_seconds", 300)))
    if abs(int(time.time()) - timestamp) > max_age:
        raise HTTPException(400, "timestamp fora da janela permitida")

    txid = data.get("txid")
    if not isinstance(txid, str) or not txid or len(txid) > 100:
        raise HTTPException(400, "txid é obrigatório")
    status = str(data.get("status") or "").strip().upper()
    if not status:
        raise HTTPException(400, "status é obrigatório")
    currency = data.get("currency")
    if currency != "BRL":
        raise HTTPException(400, "currency deve ser BRL")
    raw_amount = data.get("amount")
    if raw_amount is None or isinstance(raw_amount, bool):
        raise HTTPException(400, "amount é obrigatório")
    try:
        amount = Decimal(str(raw_amount))
    except (InvalidOperation, ValueError):
        raise HTTPException(400, "amount inválido") from None
    if not amount.is_finite() or amount <= 0:
        raise HTTPException(400, "amount inválido")
    recipient_key = data.get("recipient_key")
    if not isinstance(recipient_key, str) or not recipient_key:
        raise HTTPException(400, "recipient_key é obrigatório")

    service = get_payment_service(db)
    if service.webhook_event_seen(event_id):
        return {"success": True, "duplicate": True, "txid": txid}

    payment = service.get_payment_by_txid(txid)
    payload_hash = hashlib.sha256(body).hexdigest()
    if not payment:
        service.record_webhook_event(
            event_id, txid, payload_hash=payload_hash, outcome="NOT_FOUND"
        )
        return {"success": False, "reason": "NOT_FOUND", "txid": txid}

    ev_tenant = data.get("tenant_id")
    if ev_tenant is not None and ev_tenant != payment.tenant_id:
        raise HTTPException(400, "tenant_id divergente")
    expected_key = payment.pix_key_used or ""
    if not expected_key:
        active = service.get_pix_config(payment.tenant_id)
        expected_key = active.key if active else ""
    if not expected_key or recipient_key.strip() != expected_key.strip():
        raise HTTPException(400, "recipient_key divergente")
    if amount != payment.amount:
        raise HTTPException(400, "amount divergente")

    if status == "CONFIRMED" and payment.status == PaymentStatus.PENDING:
        confirmed = service.confirm_payment(
            payment.id,
            payment.tenant_id,
            confirmed_by="psp-webhook",
            notes=f"Confirmado via webhook PIX (txid {txid})",
        )
        if confirmed:
            service.record_webhook_event(
                event_id,
                txid,
                payment_id=payment.id,
                tenant_id=payment.tenant_id,
                payload_hash=payload_hash,
                outcome="CONFIRMED",
            )
            return {"success": True, "txid": txid, "payment_id": payment.id}
        return {
            "success": False,
            "reason": "CONCURRENT_STATE_CHANGE",
            "txid": txid,
            "payment_id": payment.id,
        }

    service.record_webhook_event(
        event_id,
        txid,
        payment_id=payment.id,
        tenant_id=payment.tenant_id,
        payload_hash=payload_hash,
        outcome=f"UNPROCESSED_{status}",
    )
    return {
        "success": False,
        "reason": f"UNPROCESSED status={status}",
        "txid": txid,
        "payment_id": payment.id,
    }


@router.get("/pix/{txid}/status")
async def pix_status(txid: str, db=Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)):
    """Check PIX payment status by TXID (tenant-scoped).

    Looks up payments whose external_id or copy-paste references the TXID.
    Returns NOT_FOUND until a PSP/webhook integration records the payment.
    """
    service = get_payment_service(db)
    payments = service.get_payments_for_tenant(ctx.tenant_id, limit=200)
    for p in payments:
        if p.external_id == txid or (p.pix_copy_paste and txid in p.pix_copy_paste):
            return {"txid": txid, "payment_id": p.id, "status": p.status.value}
    return {"txid": txid, "payment_id": None, "status": "NOT_FOUND"}


# ── Payment Reports (manual PIX declaration) ──────────


class CreateReportRequest(BaseModel):
    """Client's declaration of a PIX transfer."""
    declared_sender_name: str
    declared_origin_bank: str = ""
    declared_amount: Optional[float] = None
    declared_reference: str = ""
    destination_account_id: str = ""


class ConfirmReportRequest(BaseModel):
    """Admin's verification of the credit in the bank."""
    verified_destination_account_id: str
    verified_amount: float
    verified_sender_name: str
    verified_reference: str = ""
    notes: str = ""


class RejectReportRequest(BaseModel):
    """Admin's rejection of a payment declaration."""
    rejection_reason: str


class QuotePlanRequest(BaseModel):
    """Cotação de plano de pagamento para um pedido persistido."""
    order_codigo: str
    plan: str  # PIX, DINHEIRO, CREDITO_1X, CREDITO_2X, PIX_DINHEIRO, ...
    installments: Optional[int] = None
    pix_amount: Optional[float] = None


class CreatePlanRequest(BaseModel):
    order_codigo: str
    plan: str
    installments: Optional[int] = None
    pix_amount: Optional[float] = None


class SettleAllocationRequest(BaseModel):
    settlement_reference: str = ""


@router.post("/{payment_id}/report")
async def declare_payment(
    payment_id: str,
    req: CreateReportRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.write")),
):
    """Client declares a PIX transfer. Moves payment to AWAITING_MANUAL_REVIEW."""
    service = get_payment_service(db)
    payment = service.get_payment(payment_id, ctx.tenant_id)
    if not payment:
        raise HTTPException(404, "Pagamento não encontrado")

    # Derived amount from payment if client didn't provide
    declared_amount = req.declared_amount if req.declared_amount is not None else float(payment.amount)

    try:
        report = service.create_payment_report(
            tenant_id=ctx.tenant_id,
            payment_id=payment_id,
            order_id=payment.order_id,
            order_codigo=payment.order_codigo,
            declared_sender_name=req.declared_sender_name,
            declared_origin_bank=req.declared_origin_bank,
            declared_amount=declared_amount,
            declared_reference=req.declared_reference,
            destination_account_id=req.destination_account_id,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e

    # Notify admins (best-effort)
    try:
        from app.domain.events.event_bus import EventType, publish_payment_event

        publish_payment_event(
            EventType.PAYMENT_PENDING,
            payment.id or payment.order_id,
            ctx.tenant_id,
            order_codigo=payment.order_id or "",
            data={"type": "PIX_MANUAL_DECLARATION", "payment_id": payment_id},
        )
    except Exception:
        pass

    return {"success": True, "report": report.to_dict(), "payment": payment.to_dict()}


@router.get("/reports")
async def list_reports(
    status: Optional[str] = None,
    limit: int = 50,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.read")),
):
    """List payment reports (declarations) for the tenant. Admin sees pending queue."""
    service = get_payment_service(db)
    reports = service.list_payment_reports(ctx.tenant_id, status=status, limit=limit)
    return {"items": [r.to_dict() for r in reports], "count": len(reports)}


@router.get("/{payment_id}/reports")
async def get_payment_reports(
    payment_id: str,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.read")),
):
    """Get all reports for a specific payment."""
    service = get_payment_service(db)
    reports = service.get_payment_reports_for_payment(payment_id, ctx.tenant_id)
    return {"items": [r.to_dict() for r in reports], "count": len(reports)}


@router.post("/{payment_id}/reports/{report_id}/confirm")
async def confirm_report(
    payment_id: str,
    report_id: str,
    req: ConfirmReportRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.receive")),
):
    """Admin confirms a PIX payment after verifying the credit in the bank."""
    service = get_payment_service(db)
    try:
        report = service.confirm_payment_report(
            report_id=report_id,
            tenant_id=ctx.tenant_id,
            admin_id=ctx.user_id,
            verified_destination_account_id=req.verified_destination_account_id,
            verified_amount=req.verified_amount,
            verified_sender_name=req.verified_sender_name,
            verified_reference=req.verified_reference,
            notes=req.notes,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not report:
        raise HTTPException(404, "Declaração não encontrada ou não pode ser confirmada")

    # Audit
    payment = service.get_payment(payment_id, ctx.tenant_id)
    if payment:
        _audit_payment(ctx, "payment.pix_manual_confirmed", payment)

    return {"success": True, "report": report.to_dict(), "payment": payment.to_dict() if payment else None}


@router.post("/{payment_id}/reports/{report_id}/reject")
async def reject_report(
    payment_id: str,
    report_id: str,
    req: RejectReportRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.receive")),
):
    """Admin rejects a PIX payment declaration."""
    service = get_payment_service(db)
    try:
        report = service.reject_payment_report(
            report_id=report_id,
            tenant_id=ctx.tenant_id,
            admin_id=ctx.user_id,
            rejection_reason=req.rejection_reason,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not report:
        raise HTTPException(404, "Declaração não encontrada ou não pode ser rejeitada")

    payment = service.get_payment(payment_id, ctx.tenant_id)
    if payment:
        _audit_payment(ctx, "payment.pix_manual_rejected", payment)

    return {"success": True, "report": report.to_dict(), "payment": payment.to_dict() if payment else None}


# ── Payment Plans & Allocations (split / per-method) ────


@router.post("/plans/quote")
async def quote_payment_plan(
    req: QuotePlanRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.write")),
):
    """Calcula a cotação oficial do plano a partir do pedido persistido."""
    service = get_payment_service(db)
    try:
        quote = service.quote_payment_plan(
            req.order_codigo,
            ctx.tenant_id,
            plan=req.plan,
            installments=req.installments,
            pix_amount=req.pix_amount,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"success": True, "quote": quote}


@router.post("/plans")
async def create_payment_plan(
    req: CreatePlanRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.write")),
):
    """Cria o plano de pagamento e suas alocações (idempotente por pedido)."""
    service = get_payment_service(db)
    try:
        plan = service.create_payment_plan(
            req.order_codigo,
            ctx.tenant_id,
            plan=req.plan,
            installments=req.installments,
            pix_amount=req.pix_amount,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"success": True, **plan}


@router.get("/orders/{order_codigo}/plan")
async def get_order_payment_plan(
    order_codigo: str,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.read")),
):
    """Plano de pagamento do pedido com alocações, recebido e saldo."""
    service = get_payment_service(db)
    plan = service.get_plan_for_order(order_codigo, ctx.tenant_id)
    if not plan:
        raise HTTPException(404, "Plano de pagamento não encontrado")
    return {"success": True, **plan}


@router.post("/allocations/{allocation_id}/settle")
async def settle_allocation(
    allocation_id: str,
    req: SettleAllocationRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.receive")),
):
    """Confirma componente CARD/CASH recebido pelo fluxo autorizado e faz a baixa."""
    service = get_payment_service(db)
    try:
        plan = service.settle_allocation(
            allocation_id,
            ctx.tenant_id,
            actor_id=ctx.user_id,
            settlement_reference=req.settlement_reference,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not plan:
        raise HTTPException(404, "Alocação não encontrada")
    return {"success": True, **plan}


# ── Payments ─────────────────────────────────────────


@router.get("/summary")
async def payment_summary(db=Depends(get_db), ctx: TenantContext = Depends(require_permission("finance.read"))):
    """Get payment summary for dashboard."""
    service = get_payment_service(db)
    return service.get_payment_summary(ctx.tenant_id)


@router.get("/")
async def list_payments(
    status: Optional[str] = None,
    limit: int = 50,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.read")),
):
    """List payments for current tenant."""
    service = get_payment_service(db)
    payments = service.get_payments_for_tenant(ctx.tenant_id, status=status, limit=limit)
    return {"items": [p.to_dict() for p in payments], "count": len(payments)}


@router.post("/")
async def create_payment(req: CreatePaymentRequest, db=Depends(get_db), ctx: TenantContext = Depends(require_permission("finance.write"))):
    """Create a payment for an order.

    O backend deriva o amount do pedido, NÃO aceita valor arbitrário do cliente.
    O cliente envia apenas order_id e method_code.
    """
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    service = get_payment_service(db)

    method = service.get_method_by_code(req.method_code, ctx.tenant_id)
    if method is not None and not method.enabled:
        raise HTTPException(400, "Método de pagamento desabilitado")

    # O backend deriva o amount do pedido persistido — o cliente NÃO controla
    # o valor. Pedido inexistente é rejeitado (sem fallback de amount).
    order_lookup_code = req.order_codigo or req.order_id
    if not order_lookup_code:
        raise HTTPException(400, "Informe o pedido")
    try:
        order_repo = SQLAlchemyOrderRepository(db, ctx.tenant_id)
        order_model = order_repo.buscar_por_codigo(order_lookup_code)
    except Exception as e:
        raise HTTPException(400, "Não foi possível consultar o pedido") from e
    if not order_model:
        raise HTTPException(404, "Pedido não encontrado")
    amount = float(order_model.total) if order_model.total else 0.0
    if amount <= 0:
        raise HTTPException(400, "Pedido sem valor devido")

    resolved_order_codigo = req.order_codigo or order_lookup_code
    resolved_order_id = req.order_id or str(getattr(order_model, "id", "") or resolved_order_codigo)
    resolved_customer = req.customer_codigo or (getattr(order_model, "client_codigo", "") or "")

    # Check for duplicate payment attempt
    existing = service.get_payments_for_order(resolved_order_id, ctx.tenant_id)
    for p in existing:
        if p.method_code == req.method_code and p.status == PaymentStatus.PENDING:
            return {"success": True, "payment": p.to_dict(), "duplicate": True}

    try:
        payment = service.create_payment(
            tenant_id=ctx.tenant_id,
            order_id=resolved_order_id,
            order_codigo=resolved_order_codigo,
            customer_codigo=resolved_customer,
            amount=amount,
            method_code=req.method_code,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    # Realtime (Onda E/I4): pagamento criado entra como PENDING no painel.
    publish_payment_event(
        EventType.PAYMENT_PENDING,
        payment.id or req.order_codigo,
        ctx.tenant_id,
        order_codigo=req.order_codigo,
        data={"amount": str(payment.amount), "method": str(payment.method_code), "status": str(payment.status.value)},
    )
    return {"success": True, "payment": payment.to_dict()}


@router.get("/{payment_id}")
async def get_payment(payment_id: str, db=Depends(get_db), ctx: TenantContext = Depends(require_permission("finance.read"))):
    """Get payment detail."""
    service = get_payment_service(db)
    payment = service.get_payment(payment_id, ctx.tenant_id)
    if not payment:
        raise HTTPException(404, "Payment not found")
    return {"payment": payment.to_dict()}


@router.post("/{payment_id}/confirm")
async def confirm_payment(
    payment_id: str,
    req: ConfirmPaymentRequest,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.receive")),
):
    """Confirm a payment."""
    service = get_payment_service(db)
    payment = service.confirm_payment(payment_id, ctx.tenant_id, confirmed_by=ctx.user_id, notes=req.notes)
    if not payment:
        raise HTTPException(404, "Payment not found or cannot be confirmed")
    publish_payment_event(
        EventType.PAYMENT_CONFIRMED,
        payment.id or payment.order_id,
        ctx.tenant_id,
        order_codigo=payment.order_id or "",
        data={"amount": str(payment.amount), "method": str(payment.method_code), "status": str(payment.status.value)},
    )
    _audit_payment(ctx, "payment.confirmed", payment)
    return {"success": True, "payment": payment.to_dict()}


@router.post("/{payment_id}/cancel")
async def cancel_payment(
    payment_id: str,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.write")),
):
    """Cancel a payment."""
    service = get_payment_service(db)
    payment = service.cancel_payment(payment_id, ctx.tenant_id)
    if not payment:
        raise HTTPException(404, "Payment not found or cannot be cancelled")
    _audit_payment(ctx, "payment.cancelled", payment)
    return {"success": True, "payment": payment.to_dict()}


@router.post("/{payment_id}/refund")
async def refund_payment(
    payment_id: str,
    db=Depends(get_db),
    ctx: TenantContext = Depends(require_permission("finance.refund")),
):
    """Refund a payment (LOCAL apenas; PIX exige estorno confirmado pelo PSP)."""
    service = get_payment_service(db)
    payment = service.get_payment(payment_id, ctx.tenant_id)
    if not payment:
        raise HTTPException(404, "Payment not found or cannot be refunded")
    if payment.method_code in ("PIX", "PIX_DYNAMIC") or (payment.provider or "") not in ("", "manual"):
        raise HTTPException(
            409,
            "Estorno PIX/PSP exige confirmação do provedor; operação local bloqueada",
        )
    payment = service.refund_payment(payment_id, ctx.tenant_id)
    if not payment:
        raise HTTPException(404, "Payment not found or cannot be refunded")
    _audit_payment(ctx, "payment.refunded", payment)
    return {"success": True, "payment": payment.to_dict(), "local_only": True}
