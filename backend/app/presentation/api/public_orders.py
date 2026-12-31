"""Pedidos e acompanhamento públicos (Sprint 2.1 — tenant `default`).

Endpoints aditivos, sem auth, consumidos pelo site institucional:

- ``POST /public/orders`` — cria pedido reutilizando `CreateOrderUseCase`
  (preço/estoque/itens são autoridade do backend). Cliente é resolvido/criado
  pelo telefone normalizado; `client_codigo`, preço, taxa e desconto nunca
  vêm do corpo público (payload com `extra="forbid"`).
- ``POST /public/orders/track`` — acompanhamento por código + telefone.
- ``POST /public/orders/track-by-token`` — acompanhamento por token opaco
  (HMAC com escopo/segredo dedicados).

Proteções: honeypot, consentimento LGPD versionado, idempotência persistente
(`Idempotency-Key`), rate limit específico por telefone/IP, resposta mínima
de acompanhamento sem PII/endereço/telefone.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Dict, List, NoReturn, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.application.order.public_order_service import (
    PublicOrderError,
    PublicOrderService,
)
from app.core.client_ip import client_ip
from app.core.whatsapp_limits import get_whatsapp_limit_store
from app.domain.client.entity import normalize_phone
from app.infrastructure.database.dependencies import get_db

router = APIRouter(prefix="/public/orders", tags=["Public Orders"])

PRIVACY_NOTICE_VERSION = "1.0"

# Limites dedicados (o middleware global continua valendo em paralelo).
ORDER_PHONE_LIMIT = 5  # pedidos por telefone / hora
ORDER_IP_LIMIT = 15  # pedidos por IP / hora
ORDER_WINDOW_S = 3600

TRACK_IP_LIMIT = 30  # consultas por IP / 15 min
QUOTE_IP_LIMIT = 120  # cotações por IP / hora
DECLARE_IP_LIMIT = 30  # declarações PIX por IP / hora
DECLARE_ORDER_LIMIT = 10  # declarações PIX por pedido / hora
TRACK_ORDER_LIMIT = 20  # consultas por código de pedido / hora
TRACK_WINDOW_S = 900
TRACK_ORDER_WINDOW_S = 3600

_ORDER_CODE_RE = re.compile(r"^\d{6}$")
_IDEMPOTENCY_MAX_LEN = 180  # prefixo "public_order:" + 180 <= String(200)


# ── Schemas ────────────────────────────────────────────────────────────────


class PublicOrderCustomer(BaseModel):
    """Dados do cliente titulares do pedido (usados só no pedido/entrega)."""

    model_config = ConfigDict(extra="forbid")

    nome: str = Field(..., min_length=2, max_length=120)
    telefone: str = Field(..., min_length=8, max_length=30)
    rua: str = Field(..., min_length=1, max_length=200)
    numero: str = Field(..., min_length=1, max_length=20)
    bairro: str = Field(..., min_length=1, max_length=100)
    complemento: Optional[str] = Field(default=None, max_length=120)
    referencia: Optional[str] = Field(default=None, max_length=120)
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class PublicOrderItem(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    product_codigo: str = Field(..., min_length=1, max_length=32, alias="productCodigo")
    quantity: int = Field(..., gt=0, le=100)

    @field_validator("quantity", mode="before")
    @classmethod
    def _reject_bool_quantity(cls, value):
        # Pydantic converteria `true` em 1; quantidade booleana é inválida.
        if isinstance(value, bool):
            raise ValueError("Quantidade inválida.")
        return value


class PublicOrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    customer: PublicOrderCustomer
    items: List[PublicOrderItem] = Field(..., min_length=1, max_length=50)
    payment_method: Optional[str] = Field(default=None, max_length=40, alias="paymentMethod")
    payment_timing: Optional[str] = Field(default=None, max_length=20, alias="paymentTiming")
    installments: Optional[int] = Field(default=None, alias="installments")
    pricing_plan: Optional[str] = Field(default=None, max_length=40, alias="pricingPlan")
    pix_amount: Optional[Decimal] = Field(
        default=None, alias="pixAmount", ge=0, max_digits=10, decimal_places=2
    )
    notes: Optional[str] = Field(default=None, max_length=1000)
    lgpd_consent: bool = Field(..., alias="lgpdConsent")
    website: str = Field(default="", max_length=64)  # honeypot — deve ficar vazio

    @field_validator("pix_amount", mode="before")
    @classmethod
    def _reject_bool_pix_amount(cls, value):
        if isinstance(value, bool):
            raise ValueError("Valor de PIX inválido.")
        return value


class PublicOrderTrackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    order_codigo: str = Field(..., min_length=6, max_length=6, alias="orderCodigo")
    telefone: str = Field(..., min_length=8, max_length=30)
    website: str = Field(default="", max_length=64)


class PublicOrderTrackByTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    tracking_token: str = Field(..., min_length=10, max_length=4096, alias="token")
    website: str = Field(default="", max_length=64)


class PublicOrderCreatedResponse(BaseModel):
    order_codigo: str
    status: str
    payment_status: str
    subtotal: float
    delivery_fee: float
    discount: float
    total: float
    payment_method: Optional[str] = None
    payment_timing: Optional[str] = None
    installments: int = 1
    installments_amount: Optional[float] = None
    route_distance_km: Optional[float] = None
    warnings: List[str] = []
    created_at: Optional[str] = None
    tracking_token: str
    tracking_expires_in: int
    pricing_plan: Optional[str] = None
    payment_plan: Optional[Dict[str, Any]] = None
    pix: Optional[Dict[str, Any]] = None


class PublicPaymentQuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    customer: PublicOrderCustomer
    items: List[PublicOrderItem] = Field(..., min_length=1, max_length=50)
    pricing_plan: str = Field(..., min_length=1, max_length=40, alias="pricingPlan")
    installments: Optional[int] = Field(default=None, alias="installments")
    pix_amount: Optional[Decimal] = Field(
        default=None, alias="pixAmount", ge=0, max_digits=10, decimal_places=2
    )
    payment_timing: Optional[str] = Field(default=None, max_length=20, alias="paymentTiming")
    website: str = Field(default="", max_length=64)

    @field_validator("pix_amount", mode="before")
    @classmethod
    def _reject_bool_pix_amount(cls, value):
        if isinstance(value, bool):
            raise ValueError("Valor de PIX inválido.")
        return value


class PublicPaymentQuoteResponse(BaseModel):
    pricing_plan: str
    payment_method: str
    payment_timing: str
    installment_count: int
    subtotal: float
    delivery_fee: float
    discount: float
    base_total: float
    total_due: float
    currency: str
    allocations: List[Dict[str, Any]]
    minimum_order: Optional[float] = None
    requires_manual_review: bool
    warnings: List[str] = []


class PublicPixDeclarationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    tracking_token: str = Field(..., min_length=10, max_length=4096, alias="trackingToken")
    declared_sender_name: str = Field(..., min_length=2, max_length=120, alias="declaredSenderName")
    declared_origin_bank: str = Field(default="", max_length=100, alias="declaredOriginBank")
    declared_amount: Optional[Decimal] = Field(
        default=None, alias="declaredAmount", ge=0, max_digits=10, decimal_places=2
    )
    declared_reference: str = Field(default="", max_length=100, alias="declaredReference")
    destination_account_id: str = Field(default="", max_length=36, alias="destinationAccountId")
    website: str = Field(default="", max_length=64)

    @field_validator("declared_amount", mode="before")
    @classmethod
    def _reject_bool_declared_amount(cls, value):
        if isinstance(value, bool):
            raise ValueError("Valor declarado inválido.")
        return value


class PublicPixDeclarationResponse(BaseModel):
    success: bool
    order_codigo: str
    review_status: str
    manual_review_required: bool
    message: str


class PublicOrderStatusResponse(BaseModel):
    """Resposta mínima de acompanhamento — sem PII, endereço ou telefone."""

    order_codigo: str
    status: str
    payment_status: str
    total: float
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class PublicOrderTrackResponse(PublicOrderStatusResponse):
    tracking_token: str
    tracking_expires_in: int


# ── Helpers ────────────────────────────────────────────────────────────────


def _enforce_limit(store, key: str, limit: int, window: int, detail: str) -> None:
    allowed, _ = store.allow(key, limit, window)
    if not allowed:
        raise HTTPException(status_code=429, detail=detail)


def _raise_for_order_error(exc: PublicOrderError) -> NoReturn:
    raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def _reject_honeypot(website: str) -> None:
    if website:
        raise HTTPException(status_code=400, detail="Requisição inválida.")


def _normalize_whatsapp_free_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


# ── Endpoints ──────────────────────────────────────────────────────────────


@router.post("", response_model=PublicOrderCreatedResponse, status_code=201)
def create_public_order(
    body: PublicOrderCreate,
    request: Request,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=8,
        max_length=_IDEMPOTENCY_MAX_LEN,
    ),
    db: Session = Depends(get_db),
) -> PublicOrderCreatedResponse:
    """Cria pedido público no tenant `default` (idempotente por header)."""
    _reject_honeypot(body.website)
    if not body.lgpd_consent:
        raise HTTPException(
            status_code=422,
            detail="É necessário declarar ciência do Aviso de Privacidade.",
        )

    phone = normalize_phone(body.customer.telefone)
    if len(phone) < 10 or len(phone) > 13:
        raise HTTPException(status_code=422, detail="Telefone inválido. Informe DDD + número.")

    ip = client_ip(request)
    store = get_whatsapp_limit_store()
    _enforce_limit(
        store,
        f"public_order:phone:{phone}",
        ORDER_PHONE_LIMIT,
        ORDER_WINDOW_S,
        "Muitos pedidos com este telefone. Aguarde 1 hora ou fale com a loja.",
    )
    _enforce_limit(
        store,
        f"public_order:ip:{ip}",
        ORDER_IP_LIMIT,
        ORDER_WINDOW_S,
        "Muitos pedidos deste endereço. Tente novamente mais tarde.",
    )

    payload = body.model_dump(mode="python")
    storage_key = f"public_order:{idempotency_key.strip()}"
    service = PublicOrderService(db)
    try:
        response, replayed = service.create_order(
            payload,
            idempotency_key=storage_key,
            ip_address=ip,
            user_agent=request.headers.get("user-agent") or "",
        )
    except PublicOrderError as exc:
        _raise_for_order_error(exc)
    if not replayed:
        from app.domain.events.event_bus import EventType, publish_order_event

        publish_order_event(
            EventType.ORDER_CREATED,
            response["order_codigo"],
            service.tenant_id,
            data={
                "codigo": response["order_codigo"],
                "status": response["status"],
                "total": response["total"],
                "source": "WEB",
            },
        )
    return PublicOrderCreatedResponse(**response)


@router.post("/payment-quote", response_model=PublicPaymentQuoteResponse)
def quote_public_payment_plan(
    body: PublicPaymentQuoteRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PublicPaymentQuoteResponse:
    """Cotação oficial do plano de pagamento (sem persistir pedido)."""
    _reject_honeypot(body.website)
    ip = client_ip(request)
    store = get_whatsapp_limit_store()
    _enforce_limit(
        store,
        f"public_order_quote:ip:{ip}",
        QUOTE_IP_LIMIT,
        ORDER_WINDOW_S,
        "Muitas cotações deste endereço. Tente novamente mais tarde.",
    )
    service = PublicOrderService(db)
    payload = body.model_dump(mode="python")
    try:
        quote = service.quote_public_payment_plan(payload)
    except PublicOrderError as exc:
        _raise_for_order_error(exc)
    return PublicPaymentQuoteResponse(**quote)


@router.post(
    "/{order_codigo}/pix-declaration",
    response_model=PublicPixDeclarationResponse,
)
def declare_public_pix(
    order_codigo: str,
    body: PublicPixDeclarationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PublicPixDeclarationResponse:
    """Cliente declara o PIX do pedido; conferência continua manual/admin."""
    _reject_honeypot(body.website)
    codigo = order_codigo.strip()
    if not _ORDER_CODE_RE.match(codigo):
        raise HTTPException(status_code=422, detail="Código de pedido inválido.")
    ip = client_ip(request)
    store = get_whatsapp_limit_store()
    _enforce_limit(
        store,
        f"public_pix_declare:ip:{ip}",
        DECLARE_IP_LIMIT,
        ORDER_WINDOW_S,
        "Muitas declarações deste endereço. Tente novamente mais tarde.",
    )
    _enforce_limit(
        store,
        f"public_pix_declare:order:{codigo}",
        DECLARE_ORDER_LIMIT,
        ORDER_WINDOW_S,
        "Muitas declarações para este pedido. Tente novamente mais tarde.",
    )
    service = PublicOrderService(db)
    payload = body.model_dump(mode="python")
    try:
        result = service.declare_public_pix(codigo, payload)
    except PublicOrderError as exc:
        _raise_for_order_error(exc)
    return PublicPixDeclarationResponse(**result)


@router.post("/track", response_model=PublicOrderTrackResponse)
def track_public_order(
    body: PublicOrderTrackRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PublicOrderTrackResponse:
    """Acompanha pedido por código + telefone do titular (resposta mínima)."""
    _reject_honeypot(body.website)
    codigo = body.order_codigo.strip()
    if not _ORDER_CODE_RE.match(codigo):
        raise HTTPException(status_code=422, detail="Código de pedido inválido.")

    ip = client_ip(request)
    store = get_whatsapp_limit_store()
    _enforce_limit(
        store,
        f"public_order_track:ip:{ip}",
        TRACK_IP_LIMIT,
        TRACK_WINDOW_S,
        "Muitas consultas deste endereço. Tente novamente mais tarde.",
    )
    _enforce_limit(
        store,
        f"public_order_track:order:{codigo}",
        TRACK_ORDER_LIMIT,
        TRACK_ORDER_WINDOW_S,
        "Muitas consultas para este pedido. Tente novamente mais tarde.",
    )

    service = PublicOrderService(db)
    try:
        response = service.track_by_credentials(codigo, body.telefone)
    except PublicOrderError as exc:
        _raise_for_order_error(exc)
    return PublicOrderTrackResponse(**response)


@router.post("/track-by-token", response_model=PublicOrderStatusResponse)
def track_public_order_by_token(
    body: PublicOrderTrackByTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PublicOrderStatusResponse:
    """Acompanha pedido pelo token opaco (sem PII; token vai no corpo)."""
    _reject_honeypot(body.website)
    ip = client_ip(request)
    store = get_whatsapp_limit_store()
    _enforce_limit(
        store,
        f"public_order_track_token:ip:{ip}",
        TRACK_IP_LIMIT,
        TRACK_WINDOW_S,
        "Muitas consultas deste endereço. Tente novamente mais tarde.",
    )

    service = PublicOrderService(db)
    try:
        response = service.track_by_token(body.tracking_token.strip())
    except PublicOrderError as exc:
        _raise_for_order_error(exc)
    return PublicOrderStatusResponse(**response)
