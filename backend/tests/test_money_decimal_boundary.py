"""
Dinheiro Decimal na borda — regressão de arredondamento/precisão (Onda 1 D/E).

Contrato travado aqui:
- entrada monetária vira Decimal quantizado em centavos, ROUND_HALF_UP
  (mesmo padrão de app.domain.coupon.models.money);
- JSON continua emitindo NÚMERO (painel/mobile tipam number), já
  quantizado; model_dump() emite Decimal para o cálculo interno (Onda 2);
- taxa percentual/fixa ambígua (fee/discount/cupom) é Decimal exato,
  sem truncar em centavos; quem quantiza é o resultado monetário.
"""

import json
from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from app.presentation.schemas.client import Customer360Response
from app.presentation.schemas.money import DecimalRate, Money, NonNegativeMoney, quantize_money
from app.presentation.schemas.order import OrderCreate, OrderResponse
from app.presentation.schemas.product import ProductCreate


class _Probe(BaseModel):
    amount: Money
    fee: NonNegativeMoney = Decimal("0.00")
    rate: DecimalRate = Decimal("0")


# ── Arredondamento ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10.005", "10.01"),  # HALF_UP sobe (banker's/float daria 10.00)
        ("10.004", "10.00"),
        ("2.675", "2.68"),  # clássico float binário: round(2.675, 2) == 2.67
        ("0.125", "0.13"),
        ("19.999", "20.00"),
        (10.005, "10.01"),  # float via str(), não via binário
        (2.675, "2.68"),
        (7, "7.00"),
        ("0.1", "0.10"),
    ],
)
def test_money_quantizes_half_up(raw, expected):
    assert _Probe(amount=raw).amount == Decimal(expected)


def test_quantize_money_matches_domain_pattern():
    assert quantize_money(Decimal("1.005")) == Decimal("1.01")
    assert quantize_money(Decimal("-1.005")) == Decimal("-1.01")


def test_rate_is_exact_decimal_not_quantized():
    # Percentual com 3 casas não pode virar centavos.
    probe = _Probe(amount="100.00", rate="2.999")
    assert probe.rate == Decimal("2.999")
    # Resultado monetário da taxa é que quantiza: 100 * 2.999% = 2.999 -> 3.00
    assert quantize_money(probe.amount * probe.rate / Decimal("100")) == Decimal("3.00")


# ── Precisão / totais ─────────────────────────────────────────────────


def test_order_totals_without_float_drift():
    # 3 x 33.33 + taxa 5.005 - desconto 10.004, tudo em Decimal na borda.
    # Cada campo monetário quantiza em centavos na entrada (5.005 -> 5.01,
    # 10.004 -> 10.00), então o total é 99.99 + 5.01 - 10.00 = 95.00 —
    # não 94.99, que seria o resultado sem quantizar os campos.
    order = OrderCreate(
        client_codigo="C1",
        items=[{"product_codigo": "P13", "quantity": 3}],
        delivery_fee="5.005",
        discount="10.004",
    )
    assert order.delivery_fee == Decimal("5.01")
    assert order.discount == Decimal("10.00")
    subtotal = Decimal("33.33") * 3
    assert subtotal + order.delivery_fee - order.discount == Decimal("95.00")


def test_ten_cents_sum_is_exact():
    total = sum((_Probe(amount="0.10").amount for _ in range(10)), Decimal("0.00"))
    assert total == Decimal("1.00")  # float: 0.9999999999999999


def test_product_price_and_card_prices_are_money():
    product = ProductCreate(
        nome="P13", tipo="GAS", preco="119.995", preco_cartao_1x=124.005, preco_cartao_2x=None
    )
    assert product.preco == Decimal("120.00")
    assert product.preco_cartao_1x == Decimal("124.01")
    assert product.preco_cartao_2x is None


# ── Contrato de serialização (não quebrar painel/mobile) ─────────────


def test_json_stays_numeric_and_quantized():
    payload = json.loads(_Probe(amount="10.005", fee="1.10").model_dump_json())
    assert payload == {"amount": 10.01, "fee": 1.1, "rate": 0.0}
    assert isinstance(payload["amount"], float)


def test_model_dump_emits_decimal_for_internal_calculation():
    # Onda 2: model_dump() (python) emite Decimal — use cases calculam sem
    # perda Decimal->float. JSON continua numérico (teste acima).
    dumped = OrderCreate(
        client_codigo="C1",
        items=[{"product_codigo": "P13", "quantity": 1}],
        delivery_fee="5.005",
        discount=0,
    ).model_dump()
    assert dumped["delivery_fee"] == Decimal("5.01")
    assert isinstance(dumped["delivery_fee"], Decimal)


def test_response_from_float_attributes_is_quantized():
    class _Row:
        codigo = "000001"
        client_codigo = "C1"
        subtotal = 99.999  # coluna float legada
        delivery_fee = 5.0
        discount = 0.0
        total = 104.999
        payment_method = "PIX"
        payment_status = "PENDING"
        address_snapshot = "Rua A"
        delivery_driver_codigo = None
        status = "PENDING"
        source = "MANUAL"
        notes = None
        created_at = "2026-12-19T08:00:00"
        updated_at = None

    response = OrderResponse.model_validate(_Row())
    assert response.subtotal == Decimal("100.00")
    assert json.loads(response.model_dump_json())["total"] == 105.0


def test_customer360_defaults_and_metrics():
    metrics = Customer360Response(
        codigo="C1", nome="Cliente", telefone="1", rua="R", numero="1", bairro="B", ativo=True,
        total_spent="1234.565", average_ticket=0.1 + 0.2,
    )
    assert metrics.total_spent == Decimal("1234.57")
    assert metrics.average_ticket == Decimal("0.30")
    assert metrics.paid_amount == Decimal("0.00")


# ── Rejeições ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw", ["abc", "", True, float("nan"), float("inf"), None])
def test_money_rejects_invalid(raw):
    with pytest.raises(ValidationError):
        _Probe(amount=raw)


def test_non_negative_money_rejects_negative_after_rounding():
    with pytest.raises(ValidationError):
        _Probe(amount="1.00", fee="-0.01")
    with pytest.raises(ValidationError):
        OrderCreate(
            client_codigo="C1",
            items=[{"product_codigo": "P13", "quantity": 1}],
            discount="-1.00",
        )


# ── Regressão revisão: valor enorme (422, não 500) e -0.00 ────────────


@pytest.mark.parametrize("raw", ["1e30", 1e30, Decimal("1e30"), "-1e30"])
def test_money_huge_value_is_validation_error_not_invalid_operation(raw):
    # quantize de 1e30 estoura a precisão do contexto Decimal
    # (InvalidOperation, que não é ValueError): sem converter, escaparia
    # da validação e viraria 500 em vez de 422.
    with pytest.raises(ValidationError):
        _Probe(amount=raw)
    # Onda 2: quantize_money usa precisão local alta e não estoura mais;
    # quem rejeita o enorme é o teto de money()/Money (acima).


def test_money_negative_zero_normalizes_to_positive_zero():
    probe = _Probe(amount="-0.004")
    assert probe.amount == Decimal("0.00")
    assert not probe.amount.is_signed()  # não é -0.00
    assert json.loads(probe.model_dump_json())["amount"] == 0.0
    assert quantize_money(Decimal("-0.001")) == Decimal("0.00")
    assert not quantize_money(Decimal("-0.001")).is_signed()


def test_non_negative_entry_points_reject_negative():
    # ProductCreate.preco é NonNegativeMoney (responses seguem Money).
    with pytest.raises(ValidationError):
        ProductCreate(nome="P13", tipo="GAS", preco="-1.00")
    # -0.004 quantiza para 0.00: não é negativo, aceita.
    assert ProductCreate(nome="P13", tipo="GAS", preco="-0.004").preco == Decimal("0.00")
