"""Paridade Python/Rust das regras puras do plano de pagamento.

Usa os mesmos vetores do núcleo Rust:
`services/gasflow-pay-core/contracts/payment-plan-vectors.json`.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.application.commerce.rules import PaymentRuleError, split_installments
from app.domain.payment.plan_pricing import (
    PaymentPlanError,
    split_pix_allocation,
    validate_allocation_sum,
)

_VECTORS = (
    Path(__file__).resolve().parents[2]
    / "services"
    / "gasflow-pay-core"
    / "contracts"
    / "payment-plan-vectors.json"
)


def _cents(value) -> int:
    return int((Decimal(value) * 100).to_integral_value())


def _vectors():
    return json.loads(_VECTORS.read_text(encoding="utf-8"))


def test_installments_match_shared_vectors():
    for case in _vectors()["installments"]:
        total = Decimal(case["total_cents"]) / Decimal("100")
        parts = split_installments(total, int(case["installments"]))
        assert [_cents(p) for p in parts] == case["parts"]
    for case in _vectors()["invalid_installments"]:
        total = Decimal(case["total_cents"]) / Decimal("100")
        with pytest.raises(PaymentRuleError):
            split_installments(total, int(case["installments"]))


def test_allocations_match_shared_vectors():
    for case in _vectors()["allocations"]:
        total = Decimal(case["total_due_cents"]) / Decimal("100")
        amounts = [Decimal(a) / Decimal("100") for a in case["amounts"]]
        if case["valid"]:
            validate_allocation_sum(total, amounts)
        else:
            with pytest.raises(PaymentPlanError):
                validate_allocation_sum(total, amounts)


def test_pix_split_matches_shared_vectors():
    for case in _vectors()["pix_splits"]:
        total = Decimal(case["total_due_cents"]) / Decimal("100")
        pix = Decimal(case["pix_cents"]) / Decimal("100")
        if case["ok"]:
            got_pix, got_rest = split_pix_allocation(total, pix)
            assert _cents(got_pix) == case["pix"]
            assert _cents(got_rest) == case["remainder"]
        else:
            with pytest.raises(PaymentPlanError):
                split_pix_allocation(total, pix)
