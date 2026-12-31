"""Cálculo determinístico de plano de pagamento (PIX, dinheiro, cartão, dividido).

Regras centrais:
- O preço vem do catálogo do produto e das regras comerciais existentes
  (`unit_price_for_payment`), nunca do cliente.
- Para planos com cartão, o total é calculado com o preço de cartão do
  produto (1x/2x) UMA única vez. O valor de PIX é subtraído do total e o
  restante fica no cartão (sem reaplicar adicional).
- A soma das alocações deve ser exatamente igual ao total devido.

Nenhuma operação usa float: tudo em Decimal/centavos.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, Iterable, List

from app.application.commerce.rules import (
    PaymentRuleError,
    split_installments,
    unit_price_for_payment,
)
from app.domain.money import ZERO, money_to_json_number, non_negative_money, quantize_money
from app.domain.payment.models import AllocationMethod, AllocationStatus


class PaymentPlanError(ValueError):
    """Plano de pagamento inválido (soma, método ou valores inconsistentes)."""


# Planos suportados: nome canônico -> (métodos, parcelas)
SUPPORTED_PLANS = {
    "PIX": ("PIX", 1),
    "DINHEIRO": ("CASH", 1),
    "CREDITO_1X": ("CARD", 1),
    "CREDITO_2X": ("CARD", 2),
    "PIX_DINHEIRO": ("PIX+CASH", 1),
    "PIX_CREDITO_1X": ("PIX+CARD", 1),
    "PIX_CREDITO_2X": ("PIX+CARD", 2),
}

_SPLIT_PREFIX = "PIX+"


@dataclass(frozen=True)
class PricedAllocation:
    method: AllocationMethod
    amount_cents: Decimal
    installments: int
    status: AllocationStatus

    @property
    def installment_amount(self) -> Decimal:
        if self.installments <= 1:
            return self.amount_cents
        cents = int((quantize_money(self.amount_cents) * 100).to_integral_value())
        base = cents // self.installments
        remainder = cents - base * self.installments
        return Decimal(base + remainder) / Decimal("100")


def normalize_pricing_plan(value: Any, installments: Any = None) -> str:
    """Normaliza o nome do plano vindo do cliente."""
    raw = str(value or "").strip().upper().replace(" ", "_").replace("-", "_")
    aliases = {
        "CASH": "DINHEIRO",
        "CREDITO": "CREDITO_1X",
        "CREDIT": "CREDITO_1X",
        "CARD": "CREDITO_1X",
        "DEBITO": "CREDITO_1X",
        "CREDITO_2": "CREDITO_2X",
        "CREDITO_2X_": "CREDITO_2X",
        "PIX_CASH": "PIX_DINHEIRO",
        "PIX_CREDITO": "PIX_CREDITO_1X",
        "PIX_CARD_1X": "PIX_CREDITO_1X",
        "PIX_CARD_2X": "PIX_CREDITO_2X",
    }
    raw = aliases.get(raw, raw)
    if raw in SUPPORTED_PLANS:
        # Ajuste do parcelamento quando o plano de crédito não informou o `n`.
        if raw == "CREDITO" and installments:
            raw = "CREDITO_2X" if int(installments) >= 2 else "CREDITO_1X"
        return raw
    raise PaymentPlanError("Plano de pagamento indisponível.")


def validate_allocation_sum(total_due: Decimal, amounts: Iterable[Decimal]) -> None:
    """Invariante central: soma das alocações == total devido (sem float)."""
    total = quantize_money(total_due)
    normalized = [quantize_money(a) for a in amounts]
    if any(a < 0 for a in normalized):
        raise PaymentPlanError("Alocação de pagamento não pode ser negativa.")
    allocated = quantize_money(sum(normalized, ZERO))
    if allocated != total:
        raise PaymentPlanError("Soma das alocações difere do total devido.")


def split_pix_allocation(total_due: Decimal, pix_amount: Any) -> tuple[Decimal, Decimal]:
    """Divide o total em (PIX, restante). PIX deve ser > 0 e < total."""
    from app.domain.money import to_decimal

    total = quantize_money(total_due)
    if total <= 0:
        raise PaymentPlanError("Total do pedido deve ser maior que zero.")
    try:
        pix_value = quantize_money(non_negative_money(to_decimal(pix_amount)))
    except (ValueError, TypeError) as exc:
        raise PaymentPlanError("Valor de PIX inválido.") from exc
    if pix_value <= 0:
        raise PaymentPlanError("Valor de PIX deve ser maior que zero.")
    if pix_value >= total:
        raise PaymentPlanError(
            "Valor de PIX deve ser menor que o total para haver saldo no outro método."
        )
    return pix_value, quantize_money(total - pix_value)


def _price_item(product: Any, *, plan: str, card_installments: int) -> Decimal:
    """Preço unitário do produto para o plano escolhido."""
    methods, _ = SUPPORTED_PLANS[plan]
    if "CARD" in methods:
        return unit_price_for_payment(
            product,
            method="CREDITO",
            installments=card_installments,
        )
    # PIX / DINHEIRO / PIX+DINHEIRO usam o preço-base.
    return unit_price_for_payment(product, method="PIX")


def _price_order(
    order: Any,
    product_lookup,
    *,
    plan: str,
    card_installments: int,
) -> Dict[str, Any]:
    """Calcula subtotal/base e itens precificados do pedido para o plano."""
    items_snapshot: List[Dict[str, Any]] = []
    subtotal = ZERO
    base_subtotal = ZERO
    for item in getattr(order, "items", []) or []:
        code = getattr(item, "product_codigo", None) or (
            item.get("product_codigo") if isinstance(item, dict) else None
        )
        if not code:
            continue
        raw_quantity = (
            getattr(item, "quantity", None)
            if not isinstance(item, dict)
            else item.get("quantity")
        )
        quantity = int(raw_quantity or 0)
        product = product_lookup(code)
        if product is None:
            raise PaymentPlanError(f"Produto {code} não encontrado no catálogo.")
        try:
            unit_price = _price_item(product, plan=plan, card_installments=card_installments)
        except PaymentRuleError as exc:
            raise PaymentPlanError(str(exc)) from exc
        if unit_price <= 0:
            raise PaymentPlanError(f"Preço do produto {getattr(product, 'nome', code)} não configurado.")
        line_total = quantize_money(unit_price * quantity)
        subtotal = quantize_money(subtotal + line_total)
        try:
            base_unit = unit_price_for_payment(product, method="PIX")
            base_subtotal = quantize_money(base_subtotal + quantize_money(base_unit * quantity))
        except PaymentRuleError:
            base_subtotal = quantize_money(base_subtotal + line_total)
        items_snapshot.append(
            {
                "product_codigo": code,
                "quantity": quantity,
                "unit_price": str(quantize_money(unit_price)),
                "subtotal": str(quantize_money(line_total)),
            }
        )

    delivery_fee = non_negative_money(getattr(order, "delivery_fee", ZERO) or ZERO)
    discount = non_negative_money(getattr(order, "discount", ZERO) or ZERO)
    if discount > subtotal:
        raise PaymentPlanError("Desconto não pode exceder o subtotal do pedido.")
    total_due = quantize_money(subtotal + delivery_fee - discount)
    base_total = quantize_money(base_subtotal + delivery_fee - discount)
    if total_due <= 0:
        raise PaymentPlanError("Total do pedido deve ser maior que zero.")
    return {
        "items": items_snapshot,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "discount": discount,
        "total_due": total_due,
        "base_total": base_total,
    }


def build_quote(
    order: Any,
    product_lookup,
    *,
    plan: Any,
    installments: Any = None,
    pix_amount: Any = None,
) -> Dict[str, Any]:
    """Monta a cotação oficial do plano de pagamento para um pedido.

    `product_lookup(codigo)` deve devolver o produto do catálogo (com preços).
    Retorna dict serializável com total, alocações e snapshot de preços.
    """
    plan_name = normalize_pricing_plan(plan, installments)
    methods, card_installments = SUPPORTED_PLANS[plan_name]
    priced = _price_order(
        order,
        product_lookup,
        plan=plan_name,
        card_installments=card_installments,
    )
    total_due = priced["total_due"]

    allocations: List[PricedAllocation] = []
    if plan_name == "PIX":
        allocations.append(
            PricedAllocation(AllocationMethod.PIX, total_due, 1, AllocationStatus.PENDING)
        )
    elif plan_name == "DINHEIRO":
        allocations.append(
            PricedAllocation(AllocationMethod.CASH, total_due, 1, AllocationStatus.PENDING_COLLECTION)
        )
    elif plan_name in ("CREDITO_1X", "CREDITO_2X"):
        allocations.append(
            PricedAllocation(
                AllocationMethod.CARD,
                total_due,
                int(card_installments),
                AllocationStatus.PENDING_EXTERNAL_COLLECTION,
            )
        )
    else:
        # PIX + outro método
        if pix_amount is None or str(pix_amount).strip() == "":
            raise PaymentPlanError("Informe o valor que deseja pagar via PIX.")
        pix_value, remainder = split_pix_allocation(total_due, pix_amount)
        allocations.append(
            PricedAllocation(AllocationMethod.PIX, pix_value, 1, AllocationStatus.PENDING)
        )
        other_method = AllocationMethod.CASH if "CASH" in methods else AllocationMethod.CARD
        other_installments = int(card_installments) if other_method == AllocationMethod.CARD else 1
        other_status = (
            AllocationStatus.PENDING_EXTERNAL_COLLECTION
            if other_method == AllocationMethod.CARD
            else AllocationStatus.PENDING_COLLECTION
        )
        allocations.append(
            PricedAllocation(other_method, remainder, other_installments, other_status)
        )

    # Invariante: soma das alocações == total devido.
    validate_allocation_sum(total_due, [a.amount_cents for a in allocations])

    return {
        "pricing_plan": plan_name,
        "installment_count": int(card_installments) if "CARD" in methods else 1,
        "base_total": priced["base_total"],
        "total_due": total_due,
        "subtotal": priced["subtotal"],
        "delivery_fee": priced["delivery_fee"],
        "discount": priced["discount"],
        "currency": "BRL",
        "allocations": allocations,
        "items": priced["items"],
        "pricing_snapshot": {
            "pricing_plan": plan_name,
            "card_installments": int(card_installments),
            "items": priced["items"],
            "subtotal": str(priced["subtotal"]),
            "delivery_fee": str(priced["delivery_fee"]),
            "discount": str(priced["discount"]),
            "base_total": str(priced["base_total"]),
            "total_due": str(total_due),
            "calculated_at": __import__("datetime").datetime.utcnow().isoformat(),
        },
    }


def quote_to_json(quote: Dict[str, Any]) -> Dict[str, Any]:
    """Serializa a cotação para a resposta HTTP (valores JSON numéricos)."""
    allocations = []
    for alloc in quote["allocations"]:
        entry = {
            "method": alloc.method.value,
            "amount": money_to_json_number(alloc.amount_cents),
            "installments": alloc.installments,
            "status": alloc.status.value,
        }
        if alloc.method == AllocationMethod.CARD and alloc.installments > 1:
            parts = split_installments(alloc.amount_cents, alloc.installments)
            entry["installment_amount"] = money_to_json_number(parts[0])
        allocations.append(entry)
    return {
        "pricing_plan": quote["pricing_plan"],
        "installment_count": quote["installment_count"],
        "subtotal": money_to_json_number(quote["subtotal"]),
        "delivery_fee": money_to_json_number(quote["delivery_fee"]),
        "discount": money_to_json_number(quote["discount"]),
        "base_total": money_to_json_number(quote["base_total"]),
        "total_due": money_to_json_number(quote["total_due"]),
        "currency": quote["currency"],
        "allocations": allocations,
    }
