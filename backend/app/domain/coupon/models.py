"""
Coupon domain — tipos, validação e cálculo de desconto (puro, sem I/O).

Regras de negócio (prompt Fase 2):
- Cupom ativo e dentro da validade.
- Pedido atende min_order_value.
- Produtos aplicáveis presentes no pedido (se restrito).
- Cliente aplicável no pedido (se restrito).
- Limites de uso: global (usage_limit) e por cliente (usage_per_customer).
- Não acumulável (um cupom por pedido — garantido por constraint no resgate).
- Cálculo:
    PERCENTAGE  → subtotal * value/100, respeitando max_discount.
    FIXED       → min(value, total elegível).
    FREE_SHIPPING → zera o frete (desconto = delivery_fee).
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from typing import List, Optional

from app.domain.money import money as _domain_money
from app.domain.money import quantize_money, rate, to_decimal


def money(v) -> Decimal:
    """Arredonda para centavos (política única em app.domain.money)."""
    return quantize_money(v)


class CouponType:
    PERCENTAGE = "PERCENTAGE"
    FIXED = "FIXED"
    FREE_SHIPPING = "FREE_SHIPPING"

    ALL = (PERCENTAGE, FIXED, FREE_SHIPPING)


class CouponValidationError(Exception):
    """Cupom inválido para o contexto informado. `code` é estável p/ i18n/API."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class CouponSnapshot:
    """Visão imutável do cupom para validação/cálculo (sem ORM)."""

    id: str
    code: str
    type: str
    value: Optional[Decimal]
    min_order_value: Decimal
    max_discount: Optional[Decimal]
    applicable_products: List[str]
    applicable_customers: List[str]
    start_date: datetime
    end_date: datetime
    usage_limit: int  # 0 = ilimitado
    usage_per_customer: int
    usage_count: int
    is_active: bool = True

    @classmethod
    def from_model(cls, m) -> "CouponSnapshot":
        # Coluna legada pode guardar NaN/Infinity/negativo: sanitiza pela
        # política única e falha como cupom inválido, nunca InvalidOperation
        # numa comparação mais adiante (500).
        try:
            value = rate(m.value) if m.value is not None else None
            min_order_value = _domain_money(m.min_order_value or 0)
            max_discount = (
                _domain_money(m.max_discount) if m.max_discount is not None else None
            )
        except ValueError as exc:
            raise CouponValidationError(
                "INVALID_VALUE", "Cupom com valor monetário inválido."
            ) from exc
        if (value is not None and value < 0) or min_order_value < 0 or (
            max_discount is not None and max_discount < 0
        ):
            raise CouponValidationError(
                "INVALID_VALUE", "Cupom com valor monetário inválido."
            )
        return cls(
            id=m.id,
            code=m.code,
            type=m.type,
            value=value,
            min_order_value=min_order_value,
            max_discount=max_discount,
            applicable_products=list(m.applicable_products or []),
            applicable_customers=list(m.applicable_customers or []),
            start_date=m.start_date,
            end_date=m.end_date,
            usage_limit=m.usage_limit or 0,
            usage_per_customer=m.usage_per_customer or 1,
            usage_count=m.usage_count or 0,
            is_active=bool(m.is_active),
        )


@dataclass
class OrderContext:
    """Contexto mínimo do pedido para validar/aplicar o cupom."""

    subtotal: Decimal
    delivery_fee: Decimal
    product_codigos: List[str]
    client_codigo: Optional[str] = None
    now: Optional[datetime] = None
    customer_usage_count: int = 0  # resgates anteriores deste cliente neste cupom

    @property
    def total(self) -> Decimal:
        with localcontext() as ctx:
            ctx.prec = 50
            return money(to_decimal(self.subtotal) + to_decimal(self.delivery_fee))


@dataclass
class CouponApplication:
    """Resultado da aplicação — valores em centavos (Decimal 2 casas).

    discount_amount: quanto entra na coluna `discount` do pedido.
    fee_saved: economia de frete (FREE_SHIPPING) — não entra em `discount`.
    """

    discount_amount: Decimal
    fee_saved: Decimal
    new_delivery_fee: Decimal
    new_total: Decimal


def _sanitize_coupon_amounts(
    coupon: CouponSnapshot, ctx: OrderContext
) -> tuple[Decimal, Decimal, Decimal]:
    """Sanitiza valores do snapshot/contexto; negativo/NaN levanta erro de negócio."""
    try:
        subtotal = to_decimal(ctx.subtotal)
        delivery_fee = to_decimal(ctx.delivery_fee)
        min_order_value = to_decimal(coupon.min_order_value)
        value = to_decimal(coupon.value) if coupon.value is not None else None
        max_discount = (
            to_decimal(coupon.max_discount) if coupon.max_discount is not None else None
        )
    except ValueError as exc:
        raise CouponValidationError(
            "INVALID_VALUE", "Valor monetário inválido para o cupom."
        ) from exc
    if (
        subtotal < 0
        or delivery_fee < 0
        or min_order_value < 0
        or (value is not None and value < 0)
        or (max_discount is not None and max_discount < 0)
    ):
        raise CouponValidationError(
            "INVALID_VALUE", "Valor monetário inválido para o cupom."
        )
    return subtotal, delivery_fee, min_order_value


def validate_coupon(coupon: CouponSnapshot, ctx: OrderContext) -> None:
    """Valida o cupom contra o contexto. Levanta CouponValidationError se inválido."""
    # Snapshot/contexto montados à mão (prévia, legado) também passam pela
    # política: NaN/negativo aqui viraria desconto negativo (total MAIOR
    # que o pedido) ou InvalidOperation na comparação.
    subtotal, _delivery_fee, min_order_value = _sanitize_coupon_amounts(coupon, ctx)
    now = ctx.now or datetime.utcnow()

    if not coupon.is_active:
        raise CouponValidationError("INACTIVE", "Cupom inativo.")
    if now < coupon.start_date:
        raise CouponValidationError("NOT_STARTED", "Cupom ainda não está válido.")
    if now > coupon.end_date:
        raise CouponValidationError("EXPIRED", "Cupom expirado.")

    if coupon.usage_limit and coupon.usage_count >= coupon.usage_limit:
        raise CouponValidationError("USAGE_LIMIT", "Limite de usos do cupom atingido.")

    if ctx.customer_usage_count >= coupon.usage_per_customer:
        raise CouponValidationError("PER_CUSTOMER_LIMIT", "Limite de uso por cliente atingido.")

    # Restrição de produtos: o pedido deve conter ao menos um produto aplicável.
    if coupon.applicable_products and not any(p in ctx.product_codigos for p in coupon.applicable_products):
        raise CouponValidationError("PRODUCT_NOT_ALLOWED", "Cupom não aplicável aos produtos do pedido.")

    # Restrição de clientes.
    if coupon.applicable_customers and ctx.client_codigo not in coupon.applicable_customers:
        raise CouponValidationError("CUSTOMER_NOT_ALLOWED", "Cupom não aplicável a este cliente.")

    if subtotal < min_order_value:
        raise CouponValidationError(
            "MIN_ORDER_VALUE",
            f"Pedido mínimo de R$ {min_order_value} para este cupom.",
        )


def calculate_discount(coupon: CouponSnapshot, ctx: OrderContext) -> CouponApplication:
    """Valida e calcula o desconto. Levanta CouponValidationError se inválido."""
    validate_coupon(coupon, ctx)
    # Calcula sobre os valores SANITIZADOS, não os crus do snapshot/contexto:
    # validate_coupon aceita float legado via to_decimal, mas float * Decimal
    # aqui embaixo seria TypeError (500). localcontext: percentual não herda
    # prec baixa do contexto global de quem chama.
    subtotal = to_decimal(ctx.subtotal)
    delivery_fee = to_decimal(ctx.delivery_fee)
    value = to_decimal(coupon.value) if coupon.value is not None else Decimal("0")
    max_discount = (
        to_decimal(coupon.max_discount) if coupon.max_discount is not None else None
    )

    with localcontext() as lctx:
        lctx.prec = 50
        if coupon.type == CouponType.PERCENTAGE:
            raw = subtotal * value / Decimal("100")
            if max_discount is not None:
                raw = min(raw, max_discount)
            discount = money(min(raw, subtotal))
            new_fee = delivery_fee
            fee_saved = Decimal("0.00")

        elif coupon.type == CouponType.FIXED:
            discount = money(min(value, subtotal + delivery_fee))
            new_fee = delivery_fee
            fee_saved = Decimal("0.00")

        elif coupon.type == CouponType.FREE_SHIPPING:
            # O frete é zerado; NÃO entra na coluna discount (evita descontar 2x).
            discount = Decimal("0.00")
            fee_saved = money(delivery_fee)
            new_fee = Decimal("0.00")

        else:
            raise CouponValidationError("INVALID_TYPE", "Tipo de cupom desconhecido.")

        new_total = money(subtotal + new_fee - discount)
    return CouponApplication(
        discount_amount=discount, fee_saved=fee_saved, new_delivery_fee=new_fee, new_total=new_total
    )
