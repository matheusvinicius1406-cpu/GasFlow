"""
CashMovement Domain Entity — FASE 8

CashMovement = cash inflow/outflow record. Immutable ledger entry.
Balance is DERIVED, never sent by frontend.
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from app.domain.money import money


class CashMovementType(str, Enum):
    RECEIPT = "RECEIPT"  # Money received (payment from customer)
    EXPENSE = "EXPENSE"  # Money paid out (operational cost)
    REFUND = "REFUND"  # Money returned to customer
    ADJUSTMENT = "ADJUSTMENT"  # Manual correction


class CashMovement:
    def __init__(
        self,
        id: Optional[int] = None,
        type: CashMovementType = CashMovementType.RECEIPT,
        amount: Decimal = Decimal("0.00"),
        description: str = "",
        reference_type: Optional[str] = None,  # "PAYMENT", "EXPENSE", "REFUND"
        reference_id: Optional[str] = None,  # payment.id, expense.id
        balance_after: Decimal = Decimal("0.00"),
        created_at: Optional[datetime] = None,
    ):
        # amount é magnitude (>0); o sinal vem do type (REFUND/EXPENSE saem).
        amount = money(amount)
        if amount <= 0:
            raise ValueError("CashMovement amount must be > 0")
        # balance_after pode ser negativo (caixa descoberto): sinal livre.
        balance_after = money(balance_after)

        self.id = id
        self.type = type
        self.amount = amount
        self.description = description
        self.reference_type = reference_type
        self.reference_id = reference_id
        self.balance_after = balance_after
        self.created_at = created_at or datetime.utcnow()

    def __repr__(self):
        return f"CashMovement(type={self.type.value}, amount=R${self.amount}, balance_after=R${self.balance_after})"
