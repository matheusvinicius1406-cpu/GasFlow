"""
Coupons API — Módulo de Promoções e Cupons.

Endpoints:
    GET    /coupons                       — listar (coupon.read)
    GET    /coupons/{coupon_id}           — detalhe (coupon.read)
    POST   /coupons                       — criar (coupon.write)
    PUT    /coupons/{coupon_id}           — editar (coupon.write)
    DELETE /coupons/{coupon_id}           — excluir soft (coupon.write)
    GET    /coupons/validate/{code}       — validar p/ contexto de pedido (auth)
    GET    /coupons/reports/usage         — relatório de uso (coupon.read)
    GET    /coupons/reports/redemptions   — resgates recentes (coupon.read)
    POST   /coupons/apply                 — aplicar a pedido (order.create)
    POST   /coupons/remove                — remover de pedido (order.update)

Rotas sem prefixo: /orders/apply-coupon e /orders/{codigo}/remove-coupon
também expostas aqui (mesma implementação) para compatibilidade com o plano.
"""

import logging

from decimal import Decimal
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.domain.money import money_to_json_number, rate_to_json_number
from app.presentation.schemas.money import DecimalRate, NonNegativeMoney

from app.infrastructure.database.dependencies import get_db
from sqlalchemy.orm import Session

from app.application.coupon.coupon_service import CouponService, CouponServiceError
from app.domain.coupon.models import CouponValidationError
from app.infrastructure.repositories.order_model import OrderModel
from app.presentation.dependencies import (
    get_tenant_context,
    require_permission,
)
from app.domain.security.models import TenantContext

logger = logging.getLogger("gasflow.coupons")

# Sem prefixo no router: os paths abaixo são absolutos dentro do app.
router = APIRouter(tags=["Coupons"])


def _svc(db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)) -> CouponService:
    return CouponService(db, ctx.tenant_id)


def _safe_coupon_number(serializer, value, field: str, coupon_id) -> Optional[float]:
    """Serializa número do cupom; legado NaN/Infinity não derruba a listagem."""
    try:
        return serializer(value)
    except (ValueError, TypeError):
        logger.warning("coupon.invalid_amount coupon_id=%s field=%s", coupon_id, field)
        return None


def _coupon_dict(c) -> dict:
    return {
        "id": c.id,
        "code": c.code,
        "name": c.name,
        "description": c.description,
        "type": c.type,
        # Número JSON via política única; valor legado inválido (NaN/Infinity)
        # vira null (com log) em vez de 500 na listagem — a aplicação/validação
        # continua recusando o cupom pela política de domínio.
        "value": _safe_coupon_number(rate_to_json_number, c.value, "value", c.id)
        if c.value is not None
        else None,
        "min_order_value": _safe_coupon_number(
            money_to_json_number, c.min_order_value if c.min_order_value is not None else 0, "min_order_value", c.id
        ),
        "max_discount": _safe_coupon_number(money_to_json_number, c.max_discount, "max_discount", c.id)
        if c.max_discount is not None
        else None,
        "applicable_products": list(c.applicable_products or []),
        "applicable_customers": list(c.applicable_customers or []),
        "start_date": c.start_date.isoformat() if c.start_date else None,
        "end_date": c.end_date.isoformat() if c.end_date else None,
        "usage_limit": c.usage_limit,
        "usage_per_customer": c.usage_per_customer,
        "usage_count": c.usage_count,
        "is_active": c.is_active,
        "created_by": c.created_by,
    }


# ── Schemas ──────────────────────────────────────────


class CouponCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    name: Optional[str] = None
    description: Optional[str] = None
    type: str
    value: Optional[DecimalRate] = None
    min_order_value: NonNegativeMoney = Decimal("0.00")
    max_discount: Optional[NonNegativeMoney] = None
    applicable_products: List[str] = Field(default_factory=list)
    applicable_customers: List[str] = Field(default_factory=list)
    start_date: Optional[str] = None
    end_date: str
    usage_limit: int = 0
    usage_per_customer: int = 1
    is_active: bool = True


class CouponUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    min_order_value: Optional[NonNegativeMoney] = None
    max_discount: Optional[NonNegativeMoney] = None
    applicable_products: Optional[List[str]] = None
    applicable_customers: Optional[List[str]] = None
    end_date: Optional[str] = None
    usage_limit: Optional[int] = None
    usage_per_customer: Optional[int] = None
    is_active: Optional[bool] = None


class ApplyCoupon(BaseModel):
    order_codigo: str
    code: str


class RemoveCoupon(BaseModel):
    order_codigo: str


class GenerateInviteRequest(BaseModel):
    client_codigo: str = Field(..., min_length=1)


# ── Rotas de cupom ───────────────────────────────────


@router.get("/coupons")
def list_coupons(
    active_only: bool = Query(default=False),
    svc: CouponService = Depends(_svc),
    _ctx: TenantContext = Depends(require_permission("coupon.read")),
):
    coupons = svc.list_coupons(include_inactive=not active_only)
    return {"coupons": [_coupon_dict(c) for c in coupons]}


@router.get("/coupons/reports/usage")
def usage_report(
    svc: CouponService = Depends(_svc),
    _ctx: TenantContext = Depends(require_permission("coupon.read")),
):
    return {"report": svc.usage_report()}


@router.get("/coupons/reports/redemptions")
def redemptions(
    coupon_id: Optional[str] = Query(default=None),
    limit: int = Query(default=200, le=500),
    svc: CouponService = Depends(_svc),
    _ctx: TenantContext = Depends(require_permission("coupon.read")),
):
    return {"redemptions": svc.list_redemptions(coupon_id, limit)}


@router.get("/coupons/validate/{code}")
def validate_coupon(
    code: str,
    order_codigo: Optional[str] = Query(default=None),
    order_total: Annotated[Optional[NonNegativeMoney], Query()] = None,
    # Annotated + Query(): na forma `Money = Query(default=...)` o FastAPI
    # descarta os metadados do Annotated e o BeforeValidator do Money não
    # roda (5.005 passava sem quantizar e 1e30 sem virar 422).
    delivery_fee: Annotated[NonNegativeMoney, Query()] = Decimal("0.00"),
    client_codigo: Optional[str] = Query(default=None),
    products: Optional[str] = Query(default=None, description="csv de product_codigo"),
    svc: CouponService = Depends(_svc),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Validação leve (pré-checkout).

    - Com order_codigo: valida contra o pedido real.
    - Sem: valida contra order_total/produtos informados (prévia).
    """
    coupon = svc.get_by_code(code)
    if not coupon:
        raise HTTPException(status_code=404, detail=f"Cupom '{code}' não encontrado.")

    if order_codigo:
        order = (
            svc.db.query(OrderModel)
            .filter(OrderModel.codigo == order_codigo, OrderModel.tenant_id == ctx.tenant_id)
            .first()
        )
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado.")
        try:
            app_result = svc.validate_for_order(order, coupon)
        except CouponValidationError as e:
            return {"valid": False, "code": e.code, "message": e.message}
        return {
            "valid": True,
            "coupon": _coupon_dict(coupon),
            "discount_amount": money_to_json_number(app_result.discount_amount),
            "new_total": money_to_json_number(app_result.new_total),
        }

    # Prévia sem pedido: usa domínio puro.
    from decimal import Decimal
    from app.domain.coupon.models import (
        CouponSnapshot,
        OrderContext,
        calculate_discount,
    )

    product_list = [p.strip() for p in (products or "").split(",") if p.strip()]
    ctxo = OrderContext(
        subtotal=Decimal(str(order_total or 0)),
        delivery_fee=Decimal(str(delivery_fee or 0)),
        product_codigos=product_list,
        client_codigo=client_codigo,
        customer_usage_count=svc.customer_usage(coupon.id, client_codigo),
    )
    try:
        # from_model dentro do try: cupom legado negativo/NaN é valid:false,
        # não CouponValidationError escapando como 500 (igual ao caminho
        # com order_codigo acima).
        snapshot = CouponSnapshot.from_model(coupon)
        app_result = calculate_discount(snapshot, ctxo)
    except CouponValidationError as e:
        return {"valid": False, "code": e.code, "message": e.message}
    return {
        "valid": True,
        "coupon": _coupon_dict(coupon),
        "discount_amount": money_to_json_number(app_result.discount_amount),
        "new_total": money_to_json_number(app_result.new_total),
    }


@router.post("/coupons")
def create_coupon(
    body: CouponCreate,
    svc: CouponService = Depends(_svc),
    ctx: TenantContext = Depends(require_permission("coupon.write")),
):
    try:
        coupon = svc.create_coupon(body.model_dump(), created_by=ctx.user_id)
    except CouponServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    return _coupon_dict(coupon)


@router.get("/coupons/{coupon_id}")
def get_coupon(
    coupon_id: str,
    svc: CouponService = Depends(_svc),
    _ctx: TenantContext = Depends(require_permission("coupon.read")),
):
    coupon = svc.get_coupon(coupon_id)
    if not coupon:
        raise HTTPException(status_code=404, detail="Cupom não encontrado.")
    return _coupon_dict(coupon)


@router.put("/coupons/{coupon_id}")
def update_coupon(
    coupon_id: str,
    body: CouponUpdate,
    svc: CouponService = Depends(_svc),
    _ctx: TenantContext = Depends(require_permission("coupon.write")),
):
    try:
        coupon = svc.update_coupon(coupon_id, body.model_dump(exclude_none=True))
    except CouponServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    return _coupon_dict(coupon)


@router.delete("/coupons/{coupon_id}")
def delete_coupon(
    coupon_id: str,
    svc: CouponService = Depends(_svc),
    _ctx: TenantContext = Depends(require_permission("coupon.write")),
):
    try:
        coupon = svc.deactivate(coupon_id)
    except CouponServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    return _coupon_dict(coupon)


# ── Aplicação em pedidos ─────────────────────────────


@router.post("/coupons/apply")
def apply_coupon(
    body: ApplyCoupon,
    svc: CouponService = Depends(_svc),
    ctx: TenantContext = Depends(require_permission("order.create")),
):
    try:
        result = svc.apply_to_order(body.order_codigo, body.code, actor_id=ctx.user_id)
    except CouponValidationError as e:
        # Cupom expirado/inválido na aplicação é 422 com code estável,
        # não 500: validate_for_order levanta CouponValidationError.
        raise HTTPException(status_code=422, detail={"code": e.code, "message": e.message}) from e
    except CouponServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    return {
        "order_codigo": result["order"].codigo,
        "code": result["coupon"].code,
        "discount_amount": money_to_json_number(result["discount_amount"]),
        "new_total": money_to_json_number(result["new_total"]),
        "delivery_fee": money_to_json_number(result["order"].delivery_fee or 0),
    }


@router.post("/coupons/remove")
def remove_coupon(
    body: RemoveCoupon,
    svc: CouponService = Depends(_svc),
    _ctx: TenantContext = Depends(require_permission("order.update")),
):
    try:
        result = svc.remove_from_order(body.order_codigo)
    except CouponServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    return {
        "order_codigo": result["order"].codigo,
        "restored_total": money_to_json_number(result["restored_total"]),
    }


# ── Compatibilidade com o plano: rotas sob /orders ────


@router.post("/orders/apply-coupon")
def apply_coupon_orders_path(
    body: ApplyCoupon,
    svc: CouponService = Depends(_svc),
    ctx: TenantContext = Depends(require_permission("order.create")),
):
    return apply_coupon(body, svc, ctx)


@router.post("/orders/{order_codigo}/remove-coupon")
def remove_coupon_orders_path(
    order_codigo: str,
    svc: CouponService = Depends(_svc),
    ctx: TenantContext = Depends(require_permission("order.update")),
):
    return remove_coupon(RemoveCoupon(order_codigo=order_codigo), svc, ctx)


# ── Indicação / Referral (F4) ──────────────────────────


@router.post("/coupons/generate-invite-token")
def generate_invite_token(
    body: GenerateInviteRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("coupon.write")),
):
    """Gera um token de convite (GF-INV-...) para o cliente indicador.

    F10.2: retorna também `signup_url` — link completo da página pública de
    cadastro quando a setting `referral.signup_base_url` está configurada
    (ex.: site na Vercel). Sem a setting, `signup_url` é None e o frontend
    mantém o link wa.me (legado).
    """
    from app.application.coupon.referral_service import ReferralService, ReferralError

    try:
        rsvc = ReferralService(db, ctx.tenant_id)
        referral = rsvc.generate_invite(body.client_codigo)
        base = ""
        try:
            from app.application.settings.settings_service import SettingsService

            base = str(SettingsService(db).get_value("referral.signup_base_url", "") or "").rstrip("/")
        except Exception:
            logger.debug("referral.signup_base_unavailable", exc_info=True)
            base = ""
        signup_url = f"{base}/cadastro?token={referral.invite_token}" if base else None
        return {"invite_token": referral.invite_token, "signup_url": signup_url}
    except ReferralError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e


@router.get("/coupons/by-client/{client_codigo}")
def client_coupons(
    client_codigo: str,
    status: str = Query(default="all", pattern="^(all|active|used|expired)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, le=100),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("coupon.read")),
):
    """Cupons do cliente (ativo/usado/expirado) com paginação."""
    from app.application.coupon.referral_service import ReferralService

    svc = ReferralService(db, ctx.tenant_id)
    result = svc.client_coupons(client_codigo)

    all_items = []
    for group in ("active", "used", "expired"):
        all_items.extend([{**item, "status": group} for item in result.get(group, [])])

    if status != "all":
        all_items = [i for i in all_items if i["status"] == status]

    total = len(all_items)
    start = (page - 1) * page_size
    items = all_items[start : start + page_size]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/coupons/by-client/{client_codigo}/referrals")
def client_referrals(
    client_codigo: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, le=100),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("coupon.read")),
):
    """Histórico de indicações do cliente (como indicador)."""
    from app.application.coupon.referral_service import ReferralService

    svc = ReferralService(db, ctx.tenant_id)
    result = svc.client_referrals(client_codigo)
    items = result.get("items", [])
    total = len(items)
    start = (page - 1) * page_size
    return {
        "items": items[start : start + page_size],
        "total": total,
        "completed": result.get("completed", 0),
        "pending": result.get("pending", 0),
        "monthly_limit": result.get("monthly_limit", 10),
        "page": page,
        "page_size": page_size,
    }
