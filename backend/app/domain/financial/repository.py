"""
Financial Repository Interfaces — FASE 8

Abstract interfaces for financial data access.
All monetary values use Decimal.
"""

from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Dict, Optional, List, Tuple

from app.domain.financial.payment import Payment, PaymentStatus
from app.domain.financial.receivable import Receivable
from app.domain.financial.expense import Expense, ExpenseCategory, ExpenseStatus
from app.domain.financial.cash_movement import CashMovement, CashMovementType
from app.domain.financial.cash_session import CashSession
from app.domain.financial.ledger import FinancialLedgerEntry, LedgerEventType


class PaymentRepository(ABC):
    @abstractmethod
    def create(self, payment: Payment, commit: bool = True) -> Payment: ...

    @abstractmethod
    def update_status(
        self, payment_id: int, status, notes: Optional[str] = None, commit: bool = True
    ) -> Payment: ...

    @abstractmethod
    def get_by_id(self, payment_id: int) -> Optional[Payment]: ...

    @abstractmethod
    def get_by_order(self, order_codigo: str) -> List[Payment]: ...

    @abstractmethod
    def get_by_idempotency_key(self, key: str) -> Optional[Payment]: ...

    @abstractmethod
    def list_all(
        self,
        status: Optional[PaymentStatus] = None,
        page: int = 1,
        page_size: int = 50,
        *,
        q: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        order_by: Optional[str] = None,
        order: Optional[str] = None,
    ) -> Tuple[List[Payment], int]: ...

    @abstractmethod
    def totals_by_method(self, start: datetime, end: datetime) -> Dict[str, Decimal]:
        """Soma de pagamentos não estornados (PAID/PARTIAL) por forma no
        período [start, end), filtrado por `paid_at`."""

    @abstractmethod
    def total_paid_for_order(self, order_codigo: str) -> Decimal: ...

    @abstractmethod
    def exists_by_idempotency_key(self, key: str) -> bool: ...


class ReceivableRepository(ABC):
    @abstractmethod
    def create(self, receivable: Receivable, commit: bool = True) -> Receivable: ...

    @abstractmethod
    def update(self, receivable: Receivable, commit: bool = True) -> Receivable: ...

    @abstractmethod
    def get_by_id(self, receivable_id: int) -> Optional[Receivable]: ...

    @abstractmethod
    def get_by_order(self, order_codigo: str) -> Optional[Receivable]: ...

    @abstractmethod
    def get_by_customer(self, customer_codigo: str) -> List[Receivable]: ...

    @abstractmethod
    def list_open(
        self,
        page: int = 1,
        page_size: int = 50,
        *,
        q: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        order_by: Optional[str] = None,
        order: Optional[str] = None,
    ) -> Tuple[List[Receivable], int]: ...

    @abstractmethod
    def list_overdue(
        self,
        page: int = 1,
        page_size: int = 50,
        *,
        q: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        order_by: Optional[str] = None,
        order: Optional[str] = None,
    ) -> Tuple[List[Receivable], int]: ...

    @abstractmethod
    def list_open_all(self) -> List[Receivable]:
        """Todos os recebíveis em aberto (sem paginação) — base do aging."""

    @abstractmethod
    def total_outstanding_for_customer(self, customer_codigo: str) -> Decimal: ...

    @abstractmethod
    def update_overdue_status(self, current_date: datetime) -> int: ...


class ExpenseRepository(ABC):
    @abstractmethod
    def create(self, expense: Expense, commit: bool = True) -> Expense: ...

    @abstractmethod
    def get_by_id(self, expense_id: int) -> Optional[Expense]: ...

    @abstractmethod
    def list_all(
        self,
        status: Optional[ExpenseStatus] = None,
        page: int = 1,
        page_size: int = 50,
        *,
        q: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        order_by: Optional[str] = None,
        order: Optional[str] = None,
    ) -> Tuple[List[Expense], int]: ...

    @abstractmethod
    def cancel(self, expense_id: int, commit: bool = True) -> Optional[Expense]: ...

    @abstractmethod
    def edit(
        self,
        expense_id: int,
        description: Optional[str] = None,
        amount: Optional[Decimal] = None,
        category: Optional[ExpenseCategory] = None,
        notes: Optional[str] = None,
        expected_amount: Optional[Decimal] = None,
        commit: bool = True,
    ) -> Optional[Expense]:
        """Atualiza os campos informados e devolve a despesa resultante.

        A entidade de domínio é imutável; quem garante o rastro (auditoria,
        ajuste de caixa e lançamento no ledger) é o caso de uso
        `EditExpenseUseCase`, que chama este método apenas depois de ler o
        estado anterior. Devolve `None` quando a despesa não existe no tenant.
        """

    @abstractmethod
    def total_by_period(self, start: datetime, end: datetime) -> Decimal: ...

    @abstractmethod
    def totals_by_category(self, start: datetime, end: datetime) -> Dict[str, Decimal]:
        """Despesas ATIVAS por categoria no período [start, end)."""

    def totals_by_day(self, start: datetime, end: datetime) -> Dict[date, Decimal]:
        """Despesas ATIVAS por dia no período [start, end).

        Implementação padrão: itera dia a dia com `total_by_period`, correta
        para qualquer repositório. Os repositórios SQL sobrescrevem com uma
        única consulta agrupada — relatório de 90 dias não deve fazer 180
        consultas. Dias sem despesa saem como 0.
        """
        totals: Dict[date, Decimal] = {}
        cursor = start
        while cursor < end:
            nxt = cursor + timedelta(days=1)
            totals[cursor.date()] = self.total_by_period(cursor, nxt)
            cursor = nxt
        return totals


class CashMovementRepository(ABC):
    @abstractmethod
    def create(self, movement: CashMovement, commit: bool = True) -> CashMovement: ...

    @abstractmethod
    def get_by_id(self, movement_id: int) -> Optional[CashMovement]: ...

    @abstractmethod
    def list_all(
        self,
        type_filter: Optional[CashMovementType] = None,
        page: int = 1,
        page_size: int = 50,
        *,
        q: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        order_by: Optional[str] = None,
        order: Optional[str] = None,
    ) -> Tuple[List[CashMovement], int]: ...

    @abstractmethod
    def current_balance(self) -> Decimal: ...

    @abstractmethod
    def total_by_type_and_period(self, movement_type: CashMovementType, start: datetime, end: datetime) -> Decimal: ...

    def receipts_by_day(self, start: datetime, end: datetime) -> Dict[date, Decimal]:
        """Recebimentos por dia no período [start, end) — ver `totals_by_day`."""
        totals: Dict[date, Decimal] = {}
        cursor = start
        while cursor < end:
            nxt = cursor + timedelta(days=1)
            totals[cursor.date()] = self.total_by_type_and_period(CashMovementType.RECEIPT, cursor, nxt)
            cursor = nxt
        return totals


class CashSessionRepository(ABC):
    """Sessões de caixa (um caixa aberto por tenant)."""

    @abstractmethod
    def create(self, session: CashSession, commit: bool = True) -> CashSession: ...

    @abstractmethod
    def update(self, session: CashSession, commit: bool = True) -> CashSession: ...

    @abstractmethod
    def get_by_id(self, session_id: int) -> Optional[CashSession]: ...

    @abstractmethod
    def get_open(self) -> Optional[CashSession]: ...

    @abstractmethod
    def list_all(self, page: int = 1, page_size: int = 50) -> Tuple[List[CashSession], int]: ...


class FinancialLedgerRepository(ABC):
    @abstractmethod
    def create(self, entry: FinancialLedgerEntry, commit: bool = True) -> FinancialLedgerEntry: ...

    @abstractmethod
    def list_all(
        self, event_type: Optional[LedgerEventType] = None, page: int = 1, page_size: int = 50
    ) -> Tuple[List[FinancialLedgerEntry], int]: ...

    @abstractmethod
    def exists(self, reference_type: str, reference_id: str, event_type: LedgerEventType) -> bool: ...
