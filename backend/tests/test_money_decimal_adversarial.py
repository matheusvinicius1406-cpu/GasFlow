"""
Revisão adversarial do financeiro Decimal (#109) — regressões de fronteira.

Cada teste aqui nasceu de um vetor que passava antes desta revisão:
overflow de Numeric(10,2) via soma/qty, contexto Decimal envenenado,
desconto percentual >100%, cupom negativo/NaN virando desconto negativo,
Decimal serializado como string no financeiro, taxa negativa persistida
antes da validação e desconto pré-existente cobrado de novo no cupom.
"""

import json
from datetime import datetime, timedelta
from decimal import Decimal, getcontext, localcontext

import pytest
from pydantic import BaseModel, ValidationError

from app.domain.coupon.models import (
    CouponSnapshot,
    CouponValidationError,
    OrderContext,
    calculate_discount,
)
from app.domain.money import MAX_MONEY, money, sum_money
from app.domain.order.entity import Order
from app.domain.order_item.entity import OrderItem
from app.domain.payment.models import PaymentMethod
from app.domain.payment.pix_service import build_pix_copy_paste
from app.domain.payment.service import PaymentService
from app.presentation.schemas.financial import (
    DailySummaryResponse,
    ExpenseCreate,
    PaymentCreate,
    PaymentResponse,
)
from app.presentation.schemas.money import DecimalRate, PositiveMoney


# ── Fronteira Numeric(10,2): soma/qty não estoura a coluna ────────────


def test_money_exact_boundary_and_rounding_over_it():
    assert money("99999999.99") == MAX_MONEY
    assert money("99999999.994") == MAX_MONEY
    # Arredonda PARA CIMA do teto: rejeita, não grava 100000000.00.
    with pytest.raises(ValueError):
        money("99999999.995")
    with pytest.raises(ValueError):
        money("-99999999.995")
    assert money("-2.675") == Decimal("-2.68")  # HALF_UP simétrico
    assert money("-0.004") == Decimal("0.00")  # -0 normaliza


def _item(price, qty=1, **kwargs):
    return OrderItem(
        order_codigo="000001",
        product_codigo="P13",
        product_nome="P13",
        quantity=qty,
        unit_price=price,
        **kwargs,
    )


def test_order_item_quantity_type_and_subtotal_cap():
    for bad_qty in (0, -1, 1.5, "2", True):
        with pytest.raises(ValueError):
            _item("10.00", qty=bad_qty)
    # qty x preço acima do teto da coluna falha limpo, não no INSERT.
    with pytest.raises(ValueError):
        _item("99999999.99", qty=2)
    with pytest.raises(ValueError):
        _item("10.00", qty=2, subtotal="-5.00")
    with pytest.raises(ValueError):
        _item("10.00", qty=2, subtotal="100000000.00")


def test_order_calcular_totais_respects_column_cap():
    order = Order(
        codigo="000001",
        client_codigo="C1",
        address_snapshot="Rua A",
        delivery_fee="99999999.99",
        items=[_item("60000000.00"), _item("60000000.00")],
    )
    with pytest.raises(ValueError):
        order.calcular_totais()


# ── Contexto Decimal global não envenena a soma ───────────────────────


def test_sum_money_ignores_global_context_precision():
    with localcontext() as ctx:
        ctx.prec = 5  # contexto hostil de quem chama
        assert sum_money(["123456.78", "0.01"]) == Decimal("123456.79")
    assert getcontext().prec >= 28  # não vazou para o global


def test_sum_money_does_not_mask_invalid_parcels_as_zero():
    assert sum_money([None, "1.00"]) == Decimal("1.00")  # coluna nula = 0
    for bad in ("", False, True, float("nan")):
        with pytest.raises(ValueError):
            sum_money([bad, "1.00"])


# ── Método de pagamento: percentual, mutação e teto do resultado ─────


def test_calculate_amount_percentage_discount_over_100_rejected():
    with pytest.raises(ValueError):
        PaymentMethod(discount_type="PERCENTAGE", discount_value="150")
    method = PaymentMethod(discount_type="PERCENTAGE", discount_value="10")
    method.discount_value = Decimal("150")  # mutação pós-construção
    with pytest.raises(ValueError):
        method.calculate_amount("100.00")
    method.discount_value = Decimal("10")
    method.fee_type = "PERCENTAGE"
    method.fee_value = Decimal("-50")  # fee negativa = desconto disfarçado
    with pytest.raises(ValueError):
        method.calculate_amount("100.00")


def test_calculate_amount_result_over_column_cap_fails_cleanly():
    method = PaymentMethod(fee_type="PERCENTAGE", fee_value="1000000")
    with pytest.raises(ValueError):
        method.calculate_amount(MAX_MONEY)
    # Desconto de 100% continua válido e zera.
    full = PaymentMethod(discount_type="PERCENTAGE", discount_value="100")
    assert full.calculate_amount("100.00") == Decimal("0.00")


def test_create_method_validates_before_persisting_and_payment_positive():
    service = PaymentService()  # in-memory: mesma validação do caminho DB
    with pytest.raises(ValueError):
        service.create_method(
            tenant_id="t1", code="X", name="X", fee_value="-5"
        )
    with pytest.raises(ValueError):
        service.create_method(
            tenant_id="t1",
            code="Y",
            name="Y",
            discount_type="PERCENTAGE",
            discount_value="150",
        )
    service.create_method(tenant_id="t1", code="CASH", name="Dinheiro")
    with pytest.raises(ValueError):
        service.create_payment("t1", "o1", "000001", "C1", "0.00", "CASH")


# ── Cupom: negativo/NaN nunca vira desconto negativo ──────────────────


def _coupon(type_="PERCENTAGE", value="10", max_discount=None, min_order="0"):
    now = datetime.utcnow()
    return CouponSnapshot(
        id="1",
        code="X",
        type=type_,
        value=Decimal(value) if value is not None else None,
        min_order_value=Decimal(min_order),
        max_discount=Decimal(max_discount) if max_discount else None,
        applicable_products=[],
        applicable_customers=[],
        start_date=now - timedelta(days=1),
        end_date=now + timedelta(days=1),
        usage_limit=0,
        usage_per_customer=1,
        usage_count=0,
    )


_CTX = OrderContext(
    subtotal=Decimal("100.00"), delivery_fee=Decimal("10.00"), product_codigos=["P13"]
)


@pytest.mark.parametrize(
    "coupon",
    [
        _coupon(value="-10"),
        _coupon(type_="FIXED", value="-10"),
        _coupon(max_discount="-5"),
        _coupon(value="NaN"),
        _coupon(min_order="NaN"),
        _coupon(value="Infinity"),
    ],
)
def test_coupon_invalid_values_fail_as_coupon_error_not_500(coupon):
    with pytest.raises(CouponValidationError):
        calculate_discount(coupon, _CTX)


def test_coupon_context_negative_or_nan_rejected():
    for ctx in (
        OrderContext(subtotal=Decimal("-100"), delivery_fee=Decimal("0"), product_codigos=[]),
        OrderContext(subtotal=Decimal("NaN"), delivery_fee=Decimal("0"), product_codigos=[]),
        OrderContext(subtotal=Decimal("100"), delivery_fee=Decimal("-1"), product_codigos=[]),
    ):
        with pytest.raises(CouponValidationError):
            calculate_discount(_coupon(), ctx)


def test_coupon_over_100_percent_still_capped_at_subtotal():
    result = calculate_discount(_coupon(value="150"), _CTX)
    assert result.discount_amount == Decimal("100.00")
    assert result.new_total == Decimal("10.00")  # só o frete


# ── Borda: positivo de verdade e taxa-magnitude ───────────────────────


class _Probe(BaseModel):
    amount: PositiveMoney
    rate: DecimalRate = Decimal("0")


def test_positive_money_rejects_zero_after_quantize():
    for bad in ("0", "0.004", "-0.004", "-1.00"):
        with pytest.raises(ValidationError):
            _Probe(amount=bad)
    assert _Probe(amount="0.005").amount == Decimal("0.01")
    with pytest.raises(ValidationError):
        _Probe(amount="1.00", rate="-5")
    assert _Probe(amount="1.00", rate="2.999").rate == Decimal("2.999")


def test_financial_create_schemas_reject_zero_amount():
    with pytest.raises(ValidationError):
        PaymentCreate(amount="0")
    with pytest.raises(ValidationError):
        ExpenseCreate(description="x", amount="0.004")


def test_financial_responses_serialize_money_as_json_number_not_string():
    payment = PaymentResponse(
        id=1,
        order_codigo="000001",
        amount=Decimal("2.68"),
        method="PIX",
        status="PAID",
        created_at=datetime.utcnow(),
    )
    payload = json.loads(payment.model_dump_json())
    assert payload["amount"] == 2.68
    assert isinstance(payload["amount"], float)

    summary = DailySummaryResponse(
        date="2026-12-19",
        total_receipts=Decimal("10.10"),
        total_expenses=Decimal("1.00"),
        net_result=Decimal("-9.10"),  # negativo legítimo continua número
    )
    payload = json.loads(summary.model_dump_json())
    assert payload == {
        "date": "2026-12-19",
        "total_receipts": 10.1,
        "total_expenses": 1.0,
        "net_result": -9.1,
    }


# ── PIX: valor não-positivo não entra no BR Code ──────────────────────


def test_pix_copy_paste_rejects_non_positive_amount():
    for bad in ("-5.00", "0.00", float("nan")):
        with pytest.raises(ValueError):
            build_pix_copy_paste(
                key="teste@exemplo.com", key_type="EMAIL", amount=bad
            )
    payload = build_pix_copy_paste(
        key="teste@exemplo.com", key_type="EMAIL", amount="2.675"
    )
    # BR Code/EMV usa PONTO decimal (nunca vírgula); HALF_UP mantém 2.68.
    assert "54042.68" in payload
    assert "2,68" not in payload


# ── Cupom em pedido com desconto pré-existente ────────────────────────


def test_coupon_dict_legacy_nan_does_not_break_listing():
    from types import SimpleNamespace

    from app.presentation.api.coupons import _coupon_dict

    c = SimpleNamespace(
        id="1", code="X", name=None, description=None, type="FIXED",
        value=Decimal("NaN"), min_order_value=Decimal("NaN"),
        max_discount=Decimal("NaN"), applicable_products=[],
        applicable_customers=[], start_date=None, end_date=None,
        usage_limit=0, usage_per_customer=1, usage_count=0, is_active=True,
        created_by=None,
    )
    d = _coupon_dict(c)
    assert d["value"] is None
    assert d["min_order_value"] is None
    assert d["max_discount"] is None


def _ensure_partial_orm_stubs() -> None:
    """Stubs de models ORM só para cópias parciais sem os módulos completos."""
    import sys
    import types

    # coupon_service importa models ORM que nem toda cópia parcial tem;
    # no repo completo eles existem e nada é stubado.
    for mod_name, attrs in (
        ("app.infrastructure.repositories.coupon_model",
         ("CouponModel", "CouponRedemptionModel")),
        ("app.infrastructure.repositories.order_model", ("OrderModel",)),
        ("app.infrastructure.repositories.order_item_model", ("OrderItemModel",)),
    ):
        if mod_name not in sys.modules:
            try:
                __import__(mod_name)
            except ImportError:
                stub = types.ModuleType(mod_name)

                class _Col:
                    def __eq__(self, other):
                        return True

                    __hash__ = object.__hash__

                class _Meta(type):
                    def __getattr__(cls, name):
                        return _Col()

                class _Model:
                    def __init__(self, **kwargs):
                        self.__dict__.update(kwargs)

                for attr in attrs:
                    setattr(stub, attr, _Meta(attr, (_Model,), {}))
                sys.modules[mod_name] = stub


class _CouponFakeQuery:
    def __init__(self, result):
        self._result = result

    def filter(self, *args):
        return self

    def first(self):
        return self._result

    def all(self):
        return []

    def count(self):
        return 0


class _CouponFakeDB:
    def __init__(self, order):
        self.order = order
        self.added = []

    def query(self, model):
        if getattr(model, "__name__", "") == "OrderModel":
            return _CouponFakeQuery(self.order)
        return _CouponFakeQuery(None)  # sem resgate anterior / sem itens

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        pass

    def refresh(self, obj):
        pass


def test_apply_coupon_does_not_charge_existing_discount_twice():
    """Pedido 100 + frete 0 - desconto 10 = 90; cupom fixo 10 => total 80.

    Antes: total gravado era o new_total do domínio (90), cobrando o
    desconto antigo de novo, com discount=20 e total inconsistente.
    """
    from types import SimpleNamespace

    _ensure_partial_orm_stubs()

    from app.application.coupon.coupon_service import CouponService

    now = datetime.utcnow()
    order = SimpleNamespace(
        codigo="000001", tenant_id="t1", client_codigo="C1",
        subtotal=Decimal("100.00"), delivery_fee=Decimal("0.00"),
        discount=Decimal("10.00"), total=Decimal("90.00"),
    )
    coupon = SimpleNamespace(
        id="c1", code="DEZ", type="FIXED", value=Decimal("10.00"),
        min_order_value=Decimal("0.00"), max_discount=None,
        applicable_products=[], applicable_customers=[],
        start_date=now - timedelta(days=1), end_date=now + timedelta(days=1),
        usage_limit=0, usage_per_customer=1, usage_count=0, is_active=True,
    )

    service = CouponService(_CouponFakeDB(order), "t1")
    service.get_by_code = lambda code: coupon
    result = service.apply_to_order("000001", "DEZ")

    assert order.discount == Decimal("20.00")
    assert order.total == Decimal("80.00")
    assert result["new_total"] == Decimal("80.00")
    assert result["discount_amount"] == Decimal("10.00")


# ── Auditoria estática (rodada seguinte): cálculo sobre valor sanitizado ──


def test_coupon_calculate_accepts_legacy_float_context_without_type_error():
    """validate_coupon aceita float legado (to_decimal); calculate_discount
    tem que calcular sobre o valor sanitizado, não float * Decimal."""
    ctx = OrderContext(subtotal=100.00, delivery_fee=10.00, product_codigos=["P13"])
    result = calculate_discount(_coupon(value="10"), ctx)  # 10% de 100
    assert result.discount_amount == Decimal("10.00")
    assert result.new_total == Decimal("100.00")


def test_coupon_calculate_ignores_global_context_precision():
    with localcontext() as ctx:
        ctx.prec = 5
        result = calculate_discount(
            _coupon(value="10"),
            OrderContext(
                subtotal=Decimal("123456.78"),
                delivery_fee=Decimal("0.01"),
                product_codigos=["P13"],
            ),
        )
    # 123456.78 * 10% = 12345.678 -> 12345.68 (prec=5 daria 12346.00)
    assert result.discount_amount == Decimal("12345.68")
