"""
Dinheiro Decimal no cálculo interno — regressão Onda 2 (frente B).

Contrato travado aqui:
- cálculo interno (pedido, item, método de pagamento, agregação) é Decimal
  em centavos com ROUND_HALF_UP; float só aparece como número JSON de saída
  ou na escrita de coluna Float legada;
- ``model_dump()`` emite Decimal (sem perda intermediária), JSON continua
  numérico;
- negativo legítimo (estorno/ajuste/diferença/troco a maior) não é
  rejeitado; negativo indevido, NaN/Infinity e enorme falham com
  ValueError/ValidationError limpos, nunca InvalidOperation/500.
"""

import json
from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from app.domain.financial.cash_movement import CashMovement, CashMovementType
from app.domain.financial.cash_session import CashSession
from app.domain.financial.ledger import FinancialLedgerEntry, LedgerEventType
from app.domain.financial.payment import Payment as FinancialPayment
from app.domain.financial.receivable import Receivable
from app.domain.money import (
    MAX_MONEY,
    change_due,
    money,
    non_negative_money,
    rate,
    sum_money,
)
from app.domain.order.entity import Order
from app.domain.order_item.entity import OrderItem
from app.domain.payment.models import Payment, PaymentMethod
from app.domain.payment.service import PaymentService
from app.domain.product.entity import Product
from app.presentation.schemas.money import DecimalRate, Money, NonNegativeMoney
from app.presentation.schemas.order import OrderCreate


class _Probe(BaseModel):
    amount: Money
    fee: NonNegativeMoney = Decimal("0.00")
    rate: DecimalRate = Decimal("0")


# ── Política / valores clássicos ──────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0.01", "0.01"),
        ("0.05", "0.05"),
        ("0.10", "0.10"),
        ("0.29", "0.29"),
        ("1.99", "1.99"),
        ("2.675", "2.68"),  # float round() dava 2.67 (banker's/binário)
        (2.675, "2.68"),  # float legado entra via str
        ("0.125", "0.13"),
        ("99999999.99", "99999999.99"),  # teto Numeric(10,2)
        ("-2.675", "-2.68"),  # negativo legítimo quantiza igual
        (7, "7.00"),
    ],
)
def test_money_policy_values(raw, expected):
    assert money(raw) == Decimal(expected)
    assert isinstance(money(raw), Decimal)


@pytest.mark.parametrize(
    "raw",
    ["1e30", 1e30, float("nan"), float("inf"), "-inf", "abc", "", True, None],
)
def test_money_rejects_huge_and_invalid_cleanly(raw):
    with pytest.raises(ValueError):
        money(raw)
    with pytest.raises(ValidationError):
        _Probe(amount=raw, fee="1.00") if raw is not None else _Probe(amount="1.00", fee=raw)


def test_money_above_column_limit_rejected_on_entry_not_on_aggregate_read():
    # 100 milhões não cabe em Numeric(10,2): entrada/persistência rejeita,
    # leitura agregada (Money) aceita — soma de pedidos pode passar disso.
    with pytest.raises(ValueError):
        money("100000000.00")
    with pytest.raises(ValidationError):
        _Probe(amount="1.00", fee="100000000.00")
    assert _Probe(amount="100000000.00").amount == Decimal("100000000.00")


def test_money_at_limit_and_just_above():
    assert money(MAX_MONEY) == MAX_MONEY
    with pytest.raises(ValueError):
        money(MAX_MONEY + Decimal("0.01"))
    # Agregação pode passar do teto de uma coluna.
    assert sum_money([MAX_MONEY, MAX_MONEY]) == MAX_MONEY * 2


def test_rate_exact_and_bounded():
    assert rate("2.999") == Decimal("2.999")
    with pytest.raises(ValueError):
        rate("1e30")
    with pytest.raises(ValueError):
        rate(float("nan"))


def test_sum_money_exact():
    assert sum_money(["0.10"] * 10) == Decimal("1.00")
    assert sum_money([Decimal("0.29"), Decimal("0.01"), 1.99, "0.05"]) == Decimal("2.34")
    assert sum_money([]) == Decimal("0.00")


# ── Pedido / itens / desconto ─────────────────────────────────────────


def _order(items, delivery_fee="0.00", discount="0.00"):
    order = Order(
        codigo="000001",
        client_codigo="C1",
        address_snapshot="Rua A",
        delivery_fee=delivery_fee,
        discount=discount,
        items=items,
    )
    order.calcular_totais()
    return order


def _item(price, qty=1):
    return OrderItem(
        order_codigo="000001", product_codigo="P13", product_nome="P13",
        quantity=qty, unit_price=price,
    )


def test_order_totals_decimal_multiple_items():
    order = _order([_item("0.10"), _item("0.10"), _item("0.10"), _item("1.99", 3)],
                   delivery_fee="5.005", discount="0.29")
    assert order.subtotal == Decimal("6.27")  # 0.30 + 5.97
    assert order.delivery_fee == Decimal("5.01")
    assert order.total == Decimal("10.99")
    assert all(isinstance(v, Decimal) for v in (order.subtotal, order.total))


def test_order_item_subtotal_half_up():
    assert _item("2.675").subtotal == Decimal("2.68")
    assert _item("33.33", 3).valor_total == Decimal("99.99")
    with pytest.raises(ValueError):
        _item("-1.00")
    with pytest.raises(ValueError):
        _item(float("nan"))


def test_order_discount_cannot_exceed_subtotal_or_be_negative():
    with pytest.raises(ValueError):
        _order([_item("10.00")], discount="10.01")
    with pytest.raises(ValueError):
        _order([_item("10.00")], discount="-1.00")
    # Desconto == subtotal + frete: total é só o frete, válido.
    assert _order([_item("10.00")], delivery_fee="5.00", discount="10.00").total == Decimal("5.00")


def test_product_price_decimal_and_negative_rejected():
    product = Product(codigo="000001", nome="P13", tipo="GAS", preco=119.995,
                      preco_cartao_1x="124.005")
    assert product.preco == Decimal("120.00")
    assert product.preco_cartao_1x == Decimal("124.01")
    with pytest.raises(ValueError):
        product.atualizar_preco("-0.01")
    with pytest.raises(ValueError):
        Product(codigo="000001", nome="P13", tipo="GAS", preco="1e30")


# ── Método de pagamento: percentual, fixo, 2.675 ──────────────────────


def test_calculate_amount_no_bankers_rounding():
    method = PaymentMethod(code="PIX", name="Pix")
    assert method.calculate_amount("2.675") == Decimal("2.68")
    assert method.calculate_amount(2.675) == Decimal("2.68")
    assert isinstance(method.calculate_amount("10.00"), Decimal)


def test_calculate_amount_percentage_discount_and_fee():
    method = PaymentMethod(
        code="CARD", name="Cartão",
        discount_type="PERCENTAGE", discount_value="10",
        fee_type="PERCENTAGE", fee_value="2.999",
    )
    # 100 -10% = 90; 90 + 2.999% = 92.6991 -> 92.70
    assert method.calculate_amount("100.00") == Decimal("92.70")
    # 0.29 com 10% de desconto: 0.261 -> 0.26
    only_discount = PaymentMethod(discount_type="PERCENTAGE", discount_value="10")
    assert only_discount.calculate_amount("0.29") == Decimal("0.26")


def test_calculate_amount_fixed_and_floor_zero():
    method = PaymentMethod(discount_type="FIXED", discount_value="5.005",
                           fee_type="FIXED", fee_value="1.00")
    assert method.calculate_amount("10.00") == Decimal("6.00")  # 10-5.005+1=5.995->6.00
    huge_discount = PaymentMethod(discount_type="FIXED", discount_value="999.00")
    assert huge_discount.calculate_amount("10.00") == Decimal("0.00")


def test_calculate_amount_rejects_negative_base_and_rate():
    with pytest.raises(ValueError):
        PaymentMethod().calculate_amount("-1.00")
    with pytest.raises(ValueError):
        PaymentMethod(fee_type="PERCENTAGE", fee_value="-1")
    with pytest.raises(ValueError):
        PaymentMethod(fee_value=float("inf"))


def test_payment_method_to_dict_json_numbers():
    payload = PaymentMethod(code="PIX", fee_value="2.999").to_dict()
    assert payload["fee_value"] == 2.999
    json.dumps(payload)  # serializável sem Decimal vazando


# ── Pagamentos parciais, troco, estorno ───────────────────────────────


def test_partial_payments_sum_exact_and_refund_status():
    service = PaymentService()  # in-memory
    service.create_method(tenant_id="t1", code="CASH", name="Dinheiro")
    payments = [
        service.create_payment("t1", "o1", "000001", "C1", amount, "CASH")
        for amount in ("0.10", "0.10", "0.10", "9.70")
    ]
    for payment in payments:
        service.confirm_payment(payment.id, "t1")
    assert service.get_order_total_paid("o1", "t1") == Decimal("10.00")
    summary = service.get_payment_summary("t1")
    assert summary["total_received"] == 10.0  # número JSON na saída

    # Estorno: status muda, amount continua positivo e sai do total pago.
    service.refund_payment(payments[-1].id, "t1", reason="cliente desistiu")
    assert service.get_order_total_paid("o1", "t1") == Decimal("0.30")


def test_payment_amount_negative_or_huge_rejected():
    with pytest.raises(ValueError):
        Payment(amount="-1.00")
    service = PaymentService()
    with pytest.raises(ValueError):
        service.create_payment("t1", "o1", "000001", "C1", "1e30", "CASH")
    with pytest.raises(ValueError):
        service.create_payment("t1", "o1", "000001", "C1", float("nan"), "CASH")


def test_change_due_troco():
    assert change_due("20.00", "19.99") == Decimal("0.01")
    assert change_due("50.00", "47.35") == Decimal("2.65")
    # Pago a menor: negativo = falta, não exceção.
    assert change_due("10.00", "12.50") == Decimal("-2.50")


def test_receivable_partial_and_overpayment_remaining():
    receivable = Receivable(original_amount="100.00", paid_amount="33.33")
    assert receivable.remaining_amount == Decimal("66.67")
    receivable.paid_amount = Decimal("100.01")
    assert receivable.remaining_amount == Decimal("-0.01")  # crédito/troco


def test_negative_legitimate_financial_entries_not_rejected():
    # Ledger assinado (estorno/ajuste), diferença de caixa negativa,
    # saldo após movimento negativo: todos legítimos.
    entry = FinancialLedgerEntry(
        event_type=LedgerEventType.PAYMENT_REFUNDED, amount="-25.005"
    )
    assert entry.amount == Decimal("-25.01")
    session = CashSession(opening_balance="100.00")
    session.close(counted_balance="97.35", expected_balance="100.00")
    assert session.difference == Decimal("-2.65")
    movement = CashMovement(type=CashMovementType.REFUND, amount="10.00",
                            balance_after="-5.00")
    assert movement.balance_after == Decimal("-5.00")
    # Mas magnitude de movimento/pagamento financeiro continua > 0.
    with pytest.raises(ValueError):
        CashMovement(type=CashMovementType.REFUND, amount="-10.00")
    with pytest.raises(ValueError):
        FinancialPayment(amount=0)
    # int/str não quebram mais com AttributeError.
    assert FinancialPayment(amount=10).amount == Decimal("10.00")
    assert FinancialPayment(amount="2.675").amount == Decimal("2.68")


# ── Borda: model_dump Decimal, JSON numérico ──────────────────────────


def test_model_dump_emits_decimal_json_stays_numeric():
    probe = _Probe(amount="10.005", fee="1.10", rate="2.999")
    dumped = probe.model_dump()
    assert dumped["amount"] == Decimal("10.01")
    assert isinstance(dumped["amount"], Decimal)
    assert dumped["rate"] == Decimal("2.999")
    payload = json.loads(probe.model_dump_json())
    assert payload == {"amount": 10.01, "fee": 1.1, "rate": 2.999}
    assert isinstance(payload["amount"], float)


def test_order_create_model_dump_feeds_use_case_without_float():
    dumped = OrderCreate(
        client_codigo="C1",
        items=[{"product_codigo": "P13", "quantity": 1}],
        delivery_fee="5.005",
        discount="0.29",
    ).model_dump()
    assert dumped["delivery_fee"] == Decimal("5.01")
    assert dumped["discount"] == Decimal("0.29")


def test_non_negative_entry_rejects_negative_money_allows_signed():
    with pytest.raises(ValidationError):
        _Probe(amount="1.00", fee="-0.01")
    assert _Probe(amount="-25.01").amount == Decimal("-25.01")  # estorno
    assert non_negative_money("0.00") == Decimal("0.00")


# ── Persistência/leitura (SQLite em memória) ──────────────────────────


def test_persistence_numeric_and_legacy_float_roundtrip():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.infrastructure.database.base import Base
    from app.infrastructure.repositories.order_item_model import OrderItemModel
    from app.infrastructure.repositories.order_model import OrderModel
    from app.infrastructure.repositories.product_model import ProductModel
    from app.infrastructure.repositories.product_repository import (
        SQLAlchemyProductRepository,
    )

    engine = create_engine("sqlite://")
    Base.metadata.create_all(
        engine, tables=[OrderModel.__table__, OrderItemModel.__table__, ProductModel.__table__]
    )
    with Session(engine) as db:
        order = _order([_item("2.675"), _item("0.10", 3)], delivery_fee="5.00")
        db.add(OrderModel(
            tenant_id="t1", codigo=order.codigo, client_codigo="C1",
            subtotal=order.subtotal, delivery_fee=order.delivery_fee,
            discount=order.discount, total=order.total,
            status="PENDING", payment_status="PENDING", address_snapshot="Rua A",
        ))
        db.commit()
        row = db.query(OrderModel).one()
        # Numeric(10,2): volta Decimal exato em centavos.
        assert order.total == Decimal("7.98")  # 2.68 + 0.30 + 5.00
        assert row.total == order.total
        assert isinstance(row.total, Decimal)

        # Produto: coluna Float legada recebe float na escrita e o domínio
        # lê de volta Decimal em centavos (2.68, não 2.67).
        repo = SQLAlchemyProductRepository(db, "t1")
        created = repo.criar(Product(codigo="000002", nome="Água", tipo="AGUA", preco="2.675"))
        assert created.preco == Decimal("2.68")
        fetched = repo.buscar_por_codigo("000002")
        assert fetched.preco == Decimal("2.68")
        assert isinstance(fetched.preco, Decimal)
