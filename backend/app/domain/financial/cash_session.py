"""
CashSession Domain Entity — FASE 9

Um caixa (gaveta) por tenant: só pode existir uma sessão ABERTA por vez.
Abertura e fechamento registram quem operou, quando e a conferência cega
(valor contado pelo operador vs. saldo esperado pelo sistema).

O saldo do caixa NÃO é reiniciado em zero no fechamento: a diferença apurada
vira um movimento ADJUSTMENT (entrada/saída) para que o livro caixa passe a
refletir o dinheiro que realmente existe na gaveta. Assim nenhum real some
sem rastro e o próximo turno começa do valor conferido.
"""

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Optional


class CashSessionStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class CashSessionError(ValueError):
    """Erro de regra de negócio do caixa (abertura/fechamento)."""


def _money(value) -> Decimal:
    if isinstance(value, float):
        value = Decimal(str(value))
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CashSession:
    def __init__(
        self,
        id: Optional[int] = None,
        opening_balance: Decimal = Decimal("0.00"),
        counted_balance: Optional[Decimal] = None,
        expected_balance: Optional[Decimal] = None,
        difference: Optional[Decimal] = None,
        status: CashSessionStatus = CashSessionStatus.OPEN,
        opened_at: Optional[datetime] = None,
        closed_at: Optional[datetime] = None,
        opened_by: Optional[str] = None,
        closed_by: Optional[str] = None,
        opening_notes: Optional[str] = None,
        closing_notes: Optional[str] = None,
    ):
        self.opening_balance = _money(opening_balance)
        if self.opening_balance < 0:
            raise CashSessionError("Opening balance must be >= 0")
        self.id = id
        self.counted_balance = _money(counted_balance) if counted_balance is not None else None
        self.expected_balance = _money(expected_balance) if expected_balance is not None else None
        self.difference = _money(difference) if difference is not None else None
        self.status = CashSessionStatus(status)
        self.opened_at = opened_at or datetime.utcnow()
        self.closed_at = closed_at
        self.opened_by = opened_by
        self.closed_by = closed_by
        self.opening_notes = opening_notes
        self.closing_notes = closing_notes

    @property
    def is_open(self) -> bool:
        return self.status == CashSessionStatus.OPEN

    def close(self, counted_balance: Decimal, expected_balance: Decimal, closed_by: Optional[str] = None,
              notes: Optional[str] = None) -> None:
        """Fecha a sessão calculando a diferença (contado - esperado)."""
        if not self.is_open:
            raise CashSessionError("Cash session is already closed")

        counted = _money(counted_balance)
        expected = _money(expected_balance)
        if counted < 0:
            raise CashSessionError("Counted balance must be >= 0")
        if expected < 0:
            raise CashSessionError("Expected balance must be >= 0")

        self.counted_balance = counted
        self.expected_balance = expected
        self.difference = _money(counted - expected)
        self.status = CashSessionStatus.CLOSED
        self.closed_at = datetime.utcnow()
        self.closed_by = closed_by
        self.closing_notes = notes

    def __repr__(self):
        return (
            f"CashSession(id={self.id}, status={self.status.value}, "
            f"opening=R${self.opening_balance}, difference={self.difference})"
        )
