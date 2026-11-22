"""
Financial Repository Implementations — FASE 8

All monetary values stored/returned as Decimal.
Atomic transactions for financial operations.
"""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional, List, Tuple, Dict, cast
from sqlalchemy.orm import Session
from app.infrastructure.repositories.tenant_mixin import TenantMixin
from sqlalchemy import CursorResult, func, text, or_

from app.domain.financial.payment import Payment, PaymentStatus, PaymentMethod
from app.domain.financial.receivable import Receivable, ReceivableStatus
from app.domain.financial.expense import Expense, ExpenseStatus, ExpenseCategory
from app.domain.financial.cash_movement import CashMovement, CashMovementType
from app.domain.financial.cash_session import CashSession, CashSessionStatus
from app.domain.financial.ledger import FinancialLedgerEntry, LedgerEventType
from app.domain.financial.repository import (
    PaymentRepository,
    ReceivableRepository,
    ExpenseRepository,
    CashMovementRepository,
    CashSessionRepository,
    FinancialLedgerRepository,
)
from app.infrastructure.repositories.financial_models import (
    PaymentModel,
    ReceivableModel,
    ExpenseModel,
    CashMovementModel,
    CashSessionModel,
    FinancialLedgerModel,
    FinanceBudgetModel,
    FinanceSavedReportModel,
)


def _parse_day(value) -> date:
    """Normaliza a chave devolvida por `func.date(...)`.

    SQLite devolve string 'YYYY-MM-DD'; PostgreSQL devolve `date`. Aceita os
    dois (e `datetime`, por segurança) para os agrupamentos por dia serem
    portáveis entre os bancos suportados.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _to_decimal(val) -> Decimal:
    if val is None:
        return Decimal("0.00")
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _apply_common_filters(
    q,
    model,
    *,
    q_text: Optional[str] = None,
    search_fields: Tuple[str, ...] = (),
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    date_column=None,
):
    """Filtros aditivos compartilhados pelas listagens financeiras.

    - `q_text`: LIKE em `search_fields` (colunas do model).
    - `date_from`/`date_to`: faixa em `date_column`; `date_to` é INCLUSIVO
      no dia (YYYY-MM-DD vira < dia seguinte 00:00), mesmo ritual do
      `/finance/reports/period`.
    """
    if q_text:
        pattern = f"%{q_text}%"
        clauses = [getattr(model, name).ilike(pattern) for name in search_fields]
        q = q.filter(or_(*clauses))
    if date_from is not None:
        q = q.filter(date_column >= date_from)
    if date_to is not None:
        q = q.filter(date_column < date_to)
    return q


def _apply_order(
    q,
    model,
    *,
    order_by: Optional[str],
    order: Optional[str],
    allowed: Dict[str, str],
    default_col: str,
    default_dir: str,
):
    """Ordenação por whitelist. `order_by` inválido levanta ValueError (→ 400)."""
    col_name = order_by or default_col
    if col_name not in allowed:
        raise ValueError(f"order_by inválido: use um de {sorted(allowed)}")
    direction = (order or default_dir).lower()
    if direction not in ("asc", "desc"):
        raise ValueError("order inválido: use 'asc' ou 'desc'")
    column = getattr(model, allowed[col_name])
    return q.order_by(column.asc() if direction == "asc" else column.desc())


class SQLAlchemyPaymentRepository(TenantMixin, PaymentRepository):
    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def _to_entity(self, m: PaymentModel) -> Payment:
        return Payment(
            id=m.id,
            order_codigo=m.order_codigo,
            amount=_to_decimal(m.amount),
            method=PaymentMethod(m.method),
            status=PaymentStatus(m.status),
            paid_at=m.paid_at,
            reference=m.reference,
            idempotency_key=m.idempotency_key,
            notes=m.notes,
            created_at=m.created_at,
        )

    def create(self, payment: Payment, commit: bool = True) -> Payment:
        model = PaymentModel(
            tenant_id=self.tenant_id,
            order_codigo=payment.order_codigo,
            amount=payment.amount,
            method=payment.method.value,
            status=payment.status.value,
            paid_at=payment.paid_at,
            reference=payment.reference,
            idempotency_key=payment.idempotency_key,
            notes=payment.notes,
            created_at=payment.created_at,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def update_status(self, payment_id: int, status, notes: Optional[str] = None, commit: bool = True) -> Payment:
        model = self._filter_by_tenant(PaymentModel).filter(PaymentModel.id == payment_id).first()
        if not model:
            raise ValueError(f"Payment {payment_id} not found")
        model.status = status.value if hasattr(status, "value") else status
        if notes is not None:
            model.notes = notes
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def get_by_id(self, payment_id: int) -> Optional[Payment]:
        model = self._filter_by_tenant(PaymentModel).filter(PaymentModel.id == payment_id).first()
        return self._to_entity(model) if model else None

    def get_by_order(self, order_codigo: str) -> List[Payment]:
        models = (
            self._filter_by_tenant(PaymentModel)
            .filter(PaymentModel.order_codigo == order_codigo)
            .order_by(PaymentModel.created_at)
            .all()
        )
        return [self._to_entity(m) for m in models]

    def get_by_idempotency_key(self, key: str) -> Optional[Payment]:
        model = self._filter_by_tenant(PaymentModel).filter(PaymentModel.idempotency_key == key).first()
        return self._to_entity(model) if model else None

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
    ) -> Tuple[List[Payment], int]:
        query = self._filter_by_tenant(PaymentModel)
        if status:
            query = query.filter(PaymentModel.status == status.value)
        # Data do lançamento: paid_at quando existe, senão o registro.
        query = _apply_common_filters(
            query,
            PaymentModel,
            q_text=q,
            search_fields=("order_codigo", "reference", "notes"),
            date_from=date_from,
            date_to=date_to,
            date_column=func.coalesce(PaymentModel.paid_at, PaymentModel.created_at),
        )
        total = query.count()
        offset = (page - 1) * page_size
        query = _apply_order(
            query,
            PaymentModel,
            order_by=order_by,
            order=order,
            allowed={
                "created_at": "created_at",
                "paid_at": "paid_at",
                "amount": "amount",
                "order_codigo": "order_codigo",
                "status": "status",
                "method": "method",
            },
            default_col="created_at",
            default_dir="desc",
        )
        models = query.offset(offset).limit(page_size).all()
        return [self._to_entity(m) for m in models], total

    def totals_by_method(self, start: datetime, end: datetime) -> Dict[str, Decimal]:
        """Pagamentos recebidos (PAID/PARTIAL) por forma no período [start, end).

        REFUNDED fica de fora: dinheiro devolvido não conta como recebido.
        """
        rows = (
            self.db.query(PaymentModel.method, func.coalesce(func.sum(PaymentModel.amount), 0))
            .filter(
                PaymentModel.tenant_id == self.tenant_id,
                PaymentModel.status.in_(["PAID", "PARTIAL"]),
                PaymentModel.paid_at >= start,
                PaymentModel.paid_at < end,
            )
            .group_by(PaymentModel.method)
            .all()
        )
        return {method: _to_decimal(total) for method, total in rows}

    def total_paid_for_order(self, order_codigo: str) -> Decimal:
        result = (
            self.db.query(func.coalesce(func.sum(PaymentModel.amount), 0))
            .filter(
                PaymentModel.tenant_id == self.tenant_id,
                PaymentModel.order_codigo == order_codigo,
                PaymentModel.status.in_(["PAID", "PARTIAL"]),
            )
            .scalar()
        )
        return _to_decimal(result)

    def exists_by_idempotency_key(self, key: str) -> bool:
        return self._filter_by_tenant(PaymentModel).filter(PaymentModel.idempotency_key == key).count() > 0


class SQLAlchemyReceivableRepository(TenantMixin, ReceivableRepository):
    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def _to_entity(self, m: ReceivableModel) -> Receivable:
        return Receivable(
            id=m.id,
            customer_codigo=m.customer_codigo,
            order_codigo=m.order_codigo,
            original_amount=_to_decimal(m.original_amount),
            paid_amount=_to_decimal(m.paid_amount),
            due_date=m.due_date,
            status=ReceivableStatus(m.status),
            created_at=m.created_at,
            settled_at=m.settled_at,
        )

    def _from_entity(self, r: Receivable) -> ReceivableModel:
        return ReceivableModel(
            tenant_id=self.tenant_id,
            id=r.id,
            customer_codigo=r.customer_codigo,
            order_codigo=r.order_codigo,
            original_amount=r.original_amount,
            paid_amount=r.paid_amount,
            due_date=r.due_date,
            status=r.status.value,
            created_at=r.created_at,
            settled_at=r.settled_at,
        )

    def create(self, receivable: Receivable, commit: bool = True) -> Receivable:
        model = self._from_entity(receivable)
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def update(self, receivable: Receivable, commit: bool = True) -> Receivable:
        model = self._filter_by_tenant(ReceivableModel).filter(ReceivableModel.id == receivable.id).first()
        if not model:
            raise ValueError(f"Receivable {receivable.id} not found")
        model.paid_amount = receivable.paid_amount
        model.status = receivable.status.value
        model.settled_at = receivable.settled_at
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def get_by_id(self, receivable_id: int) -> Optional[Receivable]:
        model = self._filter_by_tenant(ReceivableModel).filter(ReceivableModel.id == receivable_id).first()
        return self._to_entity(model) if model else None

    def get_by_order(self, order_codigo: str) -> Optional[Receivable]:
        model = self._filter_by_tenant(ReceivableModel).filter(ReceivableModel.order_codigo == order_codigo).first()
        return self._to_entity(model) if model else None

    def get_by_customer(self, customer_codigo: str) -> List[Receivable]:
        models = (
            self._filter_by_tenant(ReceivableModel)
            .filter(ReceivableModel.customer_codigo == customer_codigo)
            .order_by(ReceivableModel.created_at.desc())
            .all()
        )
        return [self._to_entity(m) for m in models]

    def _list_receivables(
        self,
        base,
        page: int,
        page_size: int,
        *,
        q: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        order_by: Optional[str] = None,
        order: Optional[str] = None,
    ) -> Tuple[List[Receivable], int]:
        base = _apply_common_filters(
            base,
            ReceivableModel,
            q_text=q,
            search_fields=("customer_codigo", "order_codigo"),
            date_from=date_from,
            date_to=date_to,
            date_column=ReceivableModel.due_date,
        )
        total = base.count()
        offset = (page - 1) * page_size
        base = _apply_order(
            base,
            ReceivableModel,
            order_by=order_by,
            order=order,
            allowed={
                "due_date": "due_date",
                "created_at": "created_at",
                "original_amount": "original_amount",
                "paid_amount": "paid_amount",
                "status": "status",
                "customer_codigo": "customer_codigo",
            },
            default_col="due_date",
            default_dir="asc",
        )
        models = base.offset(offset).limit(page_size).all()
        return [self._to_entity(m) for m in models], total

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
    ) -> Tuple[List[Receivable], int]:
        base = self._filter_by_tenant(ReceivableModel).filter(
            ReceivableModel.status.in_(["OPEN", "PARTIAL", "OVERDUE"])
        )
        return self._list_receivables(
            base, page, page_size, q=q, date_from=date_from, date_to=date_to, order_by=order_by, order=order
        )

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
    ) -> Tuple[List[Receivable], int]:
        base = self._filter_by_tenant(ReceivableModel).filter(ReceivableModel.status == "OVERDUE")
        return self._list_receivables(
            base, page, page_size, q=q, date_from=date_from, date_to=date_to, order_by=order_by, order=order
        )

    def list_open_all(self) -> List[Receivable]:
        """Todos os recebíveis em aberto — base do aging (poucas dezenas em uso real)."""
        models = (
            self._filter_by_tenant(ReceivableModel)
            .filter(ReceivableModel.status.in_(["OPEN", "PARTIAL", "OVERDUE"]))
            .order_by(ReceivableModel.due_date.asc())
            .all()
        )
        return [self._to_entity(m) for m in models]

    def total_outstanding_for_customer(self, customer_codigo: str) -> Decimal:
        result = (
            self.db.query(func.coalesce(func.sum(ReceivableModel.original_amount - ReceivableModel.paid_amount), 0))
            .filter(
                ReceivableModel.tenant_id == self.tenant_id,
                ReceivableModel.customer_codigo == customer_codigo,
                ReceivableModel.status.in_(["OPEN", "PARTIAL", "OVERDUE"]),
            )
            .scalar()
        )
        return _to_decimal(result)

    def update_overdue_status(self, current_date: datetime) -> int:
        result = self.db.execute(
            text(
                "UPDATE receivables SET status = 'OVERDUE' "
                "WHERE tenant_id = :tenant_id "
                "AND status IN ('OPEN', 'PARTIAL') "
                "AND due_date < :now "
                "AND (original_amount - paid_amount) > 0"
            ),
            {"now": current_date, "tenant_id": self.tenant_id},
        )
        self.db.commit()
        return cast(CursorResult[Any], result).rowcount


class SQLAlchemyExpenseRepository(TenantMixin, ExpenseRepository):
    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def _to_entity(self, m: ExpenseModel) -> Expense:
        return Expense(
            id=m.id,
            description=m.description,
            amount=_to_decimal(m.amount),
            category=ExpenseCategory(m.category),
            date=m.date,
            payment_method=m.payment_method,
            notes=m.notes,
            status=ExpenseStatus(m.status),
            created_at=m.created_at,
        )

    def create(self, expense: Expense, commit: bool = True) -> Expense:
        model = ExpenseModel(
            tenant_id=self.tenant_id,
            description=expense.description,
            amount=expense.amount,
            category=expense.category.value,
            date=expense.date,
            payment_method=expense.payment_method,
            notes=expense.notes,
            status=expense.status.value,
            created_at=expense.created_at,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def get_by_id(self, expense_id: int) -> Optional[Expense]:
        model = self._filter_by_tenant(ExpenseModel).filter(ExpenseModel.id == expense_id).first()
        return self._to_entity(model) if model else None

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
    ) -> Tuple[List[Expense], int]:
        query = self._filter_by_tenant(ExpenseModel)
        if status:
            query = query.filter(ExpenseModel.status == status.value)
        query = _apply_common_filters(
            query,
            ExpenseModel,
            q_text=q,
            search_fields=("description", "notes"),
            date_from=date_from,
            date_to=date_to,
            date_column=ExpenseModel.date,
        )
        total = query.count()
        offset = (page - 1) * page_size
        query = _apply_order(
            query,
            ExpenseModel,
            order_by=order_by,
            order=order,
            allowed={
                "date": "date",
                "created_at": "created_at",
                "amount": "amount",
                "category": "category",
                "description": "description",
            },
            default_col="date",
            default_dir="desc",
        )
        models = query.offset(offset).limit(page_size).all()
        return [self._to_entity(m) for m in models], total

    def cancel(self, expense_id: int, commit: bool = True) -> Optional[Expense]:
        """Cancela somente se ainda estiver ativa.

        O UPDATE condicional é a barreira de concorrência: dois cancelamentos
        simultâneos não podem ambos ver ACTIVE e estornar duas vezes — apenas um
        UPDATE afeta a linha. Devolve None quando a linha não existe ou já está
        cancelada; o caso de uso re-lê para distinguir os dois casos.
        """
        updated = (
            self._filter_by_tenant(ExpenseModel)
            .filter(ExpenseModel.id == expense_id, ExpenseModel.status != ExpenseStatus.CANCELLED.value)
            .update({ExpenseModel.status: ExpenseStatus.CANCELLED.value}, synchronize_session=False)
        )
        if not updated:
            return None
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.expire_all()
        model = self._filter_by_tenant(ExpenseModel).filter(ExpenseModel.id == expense_id).first()
        return self._to_entity(model) if model else None

    def edit(self, expense_id: int, description: Optional[str] = None,
             amount: Optional[Decimal] = None,
             category: Optional[ExpenseCategory] = None,
             notes: Optional[str] = None,
             expected_amount: Optional[Decimal] = None,
             commit: bool = True) -> Optional[Expense]:
        """Editar despesa preservando histórico (não cancela, gera ajuste).

        Regra: despesa é imutável após criação. Alterações de campo geram um
        registro de ajuste (CashMovementType.ADJUSTMENT) no ledger, preservando
        o rastro original. O método só altera o objeto em memória; o caller use case
        é responsável por criar o ledger ADJUSTMENT correspondente.

        `expected_amount` implementa concorrência otimista: o UPDATE só vence se
        o valor ainda for o que o caso de uso leu. Sem isso, duas edições
        simultâneas calculariam o ajuste a partir do mesmo valor antigo e uma
        sobrescreveria a outra com um estorno errado.
        """
        values: dict = {}
        if description is not None:
            values[ExpenseModel.description] = description
        if amount is not None:
            if amount <= 0:
                raise ValueError("Expense amount must be > 0")
            values[ExpenseModel.amount] = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if category is not None:
            values[ExpenseModel.category] = category.value if hasattr(category, "value") else str(category)
        if notes is not None:
            values[ExpenseModel.notes] = notes
        if not values:
            return None

        query = self._filter_by_tenant(ExpenseModel).filter(
            ExpenseModel.id == expense_id,
            ExpenseModel.status != ExpenseStatus.CANCELLED.value,
        )
        if expected_amount is not None:
            query = query.filter(ExpenseModel.amount == expected_amount)
        updated = query.update(values, synchronize_session=False)
        if not updated:
            return None
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.expire_all()
        model = self._filter_by_tenant(ExpenseModel).filter(ExpenseModel.id == expense_id).first()
        return self._to_entity(model) if model else None

    def total_by_period(self, start: datetime, end: datetime) -> Decimal:
        result = (
            self.db.query(func.coalesce(func.sum(ExpenseModel.amount), 0))
                .filter(
                    ExpenseModel.tenant_id == self.tenant_id,
                    ExpenseModel.date >= start,
                    ExpenseModel.date < end,
                    ExpenseModel.status == "ACTIVE",
                )
                .scalar()
            )
        return _to_decimal(result)

    def totals_by_day(self, start: datetime, end: datetime) -> Dict[date, Decimal]:
        """Uma consulta agrupada por dia (em vez de N consultas) para o relatório."""
        day = func.date(ExpenseModel.date)
        rows = (
            self.db.query(day, func.coalesce(func.sum(ExpenseModel.amount), 0))
            .filter(
                ExpenseModel.tenant_id == self.tenant_id,
                ExpenseModel.date >= start,
                ExpenseModel.date < end,
                ExpenseModel.status == "ACTIVE",
            )
            .group_by(day)
            .all()
        )
        return {_parse_day(d): _to_decimal(total) for d, total in rows}

    def totals_by_category(self, start: datetime, end: datetime) -> Dict[str, Decimal]:
        """Despesas ATIVAS por categoria no período [start, end)."""
        rows = (
            self.db.query(ExpenseModel.category, func.coalesce(func.sum(ExpenseModel.amount), 0))
            .filter(
                ExpenseModel.tenant_id == self.tenant_id,
                ExpenseModel.date >= start,
                ExpenseModel.date < end,
                ExpenseModel.status == "ACTIVE",
            )
            .group_by(ExpenseModel.category)
            .all()
        )
        return {category: _to_decimal(total) for category, total in rows}


class SQLAlchemyCashMovementRepository(TenantMixin, CashMovementRepository):
    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def _to_entity(self, m: CashMovementModel) -> CashMovement:
        return CashMovement(
            id=m.id,
            type=CashMovementType(m.type),
            amount=_to_decimal(m.amount),
            description=m.description,
            reference_type=m.reference_type,
            reference_id=m.reference_id,
            balance_after=_to_decimal(m.balance_after),
            created_at=m.created_at,
        )

    def create(self, movement: CashMovement, commit: bool = True) -> CashMovement:
        model = CashMovementModel(
            tenant_id=self.tenant_id,
            type=movement.type.value,
            amount=movement.amount,
            description=movement.description,
            reference_type=movement.reference_type,
            reference_id=movement.reference_id,
            balance_after=movement.balance_after,
            created_at=movement.created_at,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def get_by_id(self, movement_id: int) -> Optional[CashMovement]:
        model = self._filter_by_tenant(CashMovementModel).filter(CashMovementModel.id == movement_id).first()
        return self._to_entity(model) if model else None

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
    ) -> Tuple[List[CashMovement], int]:
        query = self._filter_by_tenant(CashMovementModel)
        if type_filter:
            query = query.filter(CashMovementModel.type == type_filter.value)
        query = _apply_common_filters(
            query,
            CashMovementModel,
            q_text=q,
            search_fields=("description", "reference_id"),
            date_from=date_from,
            date_to=date_to,
            date_column=CashMovementModel.created_at,
        )
        total = query.count()
        offset = (page - 1) * page_size
        query = _apply_order(
            query,
            CashMovementModel,
            order_by=order_by,
            order=order,
            allowed={
                "created_at": "created_at",
                "amount": "amount",
                "type": "type",
                "balance_after": "balance_after",
            },
            default_col="created_at",
            default_dir="desc",
        )
        models = query.offset(offset).limit(page_size).all()
        return [self._to_entity(m) for m in models], total

    def current_balance(self) -> Decimal:
        last = self._filter_by_tenant(CashMovementModel).order_by(CashMovementModel.id.desc()).first()
        if last:
            return _to_decimal(last.balance_after)
        return Decimal("0.00")

    def total_by_type_and_period(self, movement_type: CashMovementType, start: datetime, end: datetime) -> Decimal:
        result = (
            self.db.query(func.coalesce(func.sum(CashMovementModel.amount), 0))
            .filter(
                CashMovementModel.tenant_id == self.tenant_id,
                CashMovementModel.type == movement_type.value,
                CashMovementModel.created_at >= start,
                CashMovementModel.created_at < end,
            )
            .scalar()
        )
        return _to_decimal(result)

    def receipts_by_day(self, start: datetime, end: datetime) -> Dict[date, Decimal]:
        """Uma consulta agrupada por dia (em vez de N consultas) para o relatório."""
        day = func.date(CashMovementModel.created_at)
        rows = (
            self.db.query(day, func.coalesce(func.sum(CashMovementModel.amount), 0))
            .filter(
                CashMovementModel.tenant_id == self.tenant_id,
                CashMovementModel.type == CashMovementType.RECEIPT.value,
                CashMovementModel.created_at >= start,
                CashMovementModel.created_at < end,
            )
            .group_by(day)
            .all()
        )
        return {_parse_day(d): _to_decimal(total) for d, total in rows}


class SQLAlchemyCashSessionRepository(TenantMixin, CashSessionRepository):
    """Sessões de caixa (gaveta) — FASE 9.

    Só existe uma sessão OPEN por tenant por vez. A regra é garantida na
    aplicação (`OpenCashSessionUseCase` recusa abrir uma segunda) e reforçada
    pelo índice `ix_cash_sessions_tenant_status`, que o banco usa para
    acelerar a busca da sessão aberta. A unicidade forte (unique parcial) fica
    a cargo da regra de aplicação porque o SQLite não suporta índice parcial
    na mesma sintaxe do PostgreSQL; o caso de corrida é coberto pelo fluxo de
    abertura transacional.
    """

    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def _to_entity(self, m: CashSessionModel) -> CashSession:
        return CashSession(
            id=m.id,
            opening_balance=_to_decimal(m.opening_balance),
            counted_balance=_to_decimal(m.counted_balance) if m.counted_balance is not None else None,
            expected_balance=_to_decimal(m.expected_balance) if m.expected_balance is not None else None,
            difference=_to_decimal(m.difference) if m.difference is not None else None,
            status=CashSessionStatus(m.status),
            opened_at=m.opened_at,
            closed_at=m.closed_at,
            opened_by=m.opened_by,
            closed_by=m.closed_by,
            opening_notes=m.opening_notes,
            closing_notes=m.closing_notes,
        )

    def _to_model(self, session: CashSession) -> CashSessionModel:
        return CashSessionModel(
            tenant_id=self.tenant_id,
            id=session.id,
            status=session.status.value,
            opening_balance=session.opening_balance,
            expected_balance=session.expected_balance,
            counted_balance=session.counted_balance,
            difference=session.difference,
            opened_at=session.opened_at,
            closed_at=session.closed_at,
            opened_by=session.opened_by,
            closed_by=session.closed_by,
            opening_notes=session.opening_notes,
            closing_notes=session.closing_notes,
        )

    def create(self, session: CashSession, commit: bool = True) -> CashSession:
        model = self._to_model(session)
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def update(self, session: CashSession, commit: bool = True) -> CashSession:
        model = self._filter_by_tenant(CashSessionModel).filter(CashSessionModel.id == session.id).first()
        if not model:
            raise ValueError(f"Cash session {session.id} not found")
        model.status = session.status.value
        model.expected_balance = session.expected_balance
        model.counted_balance = session.counted_balance
        model.difference = session.difference
        model.closed_at = session.closed_at
        model.closed_by = session.closed_by
        model.closing_notes = session.closing_notes
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def get_by_id(self, session_id: int) -> Optional[CashSession]:
        model = self._filter_by_tenant(CashSessionModel).filter(CashSessionModel.id == session_id).first()
        return self._to_entity(model) if model else None

    def get_open(self) -> Optional[CashSession]:
        model = (
            self._filter_by_tenant(CashSessionModel)
            .filter(CashSessionModel.status == CashSessionStatus.OPEN.value)
            .order_by(CashSessionModel.id.desc())
            .first()
        )
        return self._to_entity(model) if model else None

    def list_all(self, page: int = 1, page_size: int = 50) -> Tuple[List[CashSession], int]:
        query = self._filter_by_tenant(CashSessionModel)
        total = query.count()
        offset = (page - 1) * page_size
        models = (
            query.order_by(CashSessionModel.opened_at.desc(), CashSessionModel.id.desc())
            .offset(offset)
            .limit(page_size)
            .all()
        )
        return [self._to_entity(m) for m in models], total


class SQLAlchemyFinancialLedgerRepository(TenantMixin, FinancialLedgerRepository):
    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def _to_entity(self, m: FinancialLedgerModel) -> FinancialLedgerEntry:
        return FinancialLedgerEntry(
            id=m.id,
            event_type=LedgerEventType(m.event_type),
            amount=_to_decimal(m.amount),
            reference_type=m.reference_type,
            reference_id=m.reference_id,
            description=m.description,
            created_at=m.created_at,
        )

    def create(self, entry: FinancialLedgerEntry, commit: bool = True) -> FinancialLedgerEntry:
        model = FinancialLedgerModel(
            tenant_id=self.tenant_id,
            event_type=entry.event_type.value,
            amount=entry.amount,
            reference_type=entry.reference_type,
            reference_id=entry.reference_id,
            description=entry.description,
            created_at=entry.created_at,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def list_all(
        self, event_type: Optional[LedgerEventType] = None, page: int = 1, page_size: int = 50
    ) -> Tuple[List[FinancialLedgerEntry], int]:
        q = self._filter_by_tenant(FinancialLedgerModel)
        if event_type:
            q = q.filter(FinancialLedgerModel.event_type == event_type.value)
        total = q.count()
        offset = (page - 1) * page_size
        models = q.order_by(FinancialLedgerModel.created_at.desc()).offset(offset).limit(page_size).all()
        return [self._to_entity(m) for m in models], total

    def exists(self, reference_type: str, reference_id: str, event_type: LedgerEventType) -> bool:
        return (
            self._filter_by_tenant(FinancialLedgerModel)
            .filter(
                FinancialLedgerModel.reference_type == reference_type,
                FinancialLedgerModel.reference_id == reference_id,
                FinancialLedgerModel.event_type == event_type.value,
            )
            .count()
            > 0
        )


# ── P3 — orçamento mensal + relatórios salvos ────────


class SQLAlchemyFinanceBudgetRepository(TenantMixin):
    """finance_budgets — orçamento mensal por categoria (V4)."""

    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def list_month(self, year: int, month: int) -> List[FinanceBudgetModel]:
        return (
            self._filter_by_tenant(FinanceBudgetModel)
            .filter(FinanceBudgetModel.year == year, FinanceBudgetModel.month == month)
            .order_by(FinanceBudgetModel.category)
            .all()
        )

    def replace_month(self, year: int, month: int, items: List[Tuple[str, Decimal]]) -> List[FinanceBudgetModel]:
        """Substitui todos os itens do mês (delete + insert) numa transação."""
        (
            self._filter_by_tenant(FinanceBudgetModel)
            .filter(FinanceBudgetModel.year == year, FinanceBudgetModel.month == month)
            .delete(synchronize_session=False)
        )
        rows = [
            FinanceBudgetModel(
                tenant_id=self.tenant_id,
                year=year,
                month=month,
                category=category,
                amount=amount,
            )
            for category, amount in items
        ]
        for row in rows:
            self.db.add(row)
        self.db.commit()
        return rows


class SQLAlchemySavedReportRepository(TenantMixin):
    """finance_saved_reports — relatórios filtrados salvos pelo usuário."""

    def __init__(self, db: Session, tenant_id: str = "default"):
        super().__init__(db, tenant_id)

    def list_all(self) -> List[FinanceSavedReportModel]:
        return (
            self._filter_by_tenant(FinanceSavedReportModel)
            .order_by(FinanceSavedReportModel.created_at.desc(), FinanceSavedReportModel.id.desc())
            .all()
        )

    def count(self) -> int:
        return self._filter_by_tenant(FinanceSavedReportModel).count()

    def name_exists(self, name: str) -> bool:
        return self._filter_by_tenant(FinanceSavedReportModel).filter(FinanceSavedReportModel.name == name).count() > 0

    def get_by_id(self, report_id: int) -> Optional[FinanceSavedReportModel]:
        return self._filter_by_tenant(FinanceSavedReportModel).filter(FinanceSavedReportModel.id == report_id).first()

    def create(
        self, name: str, report_type: str, params: Optional[Dict], created_by: Optional[str]
    ) -> FinanceSavedReportModel:
        model = FinanceSavedReportModel(
            tenant_id=self.tenant_id,
            name=name,
            report_type=report_type,
            params=params,
            created_by=created_by,
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def delete(self, report_id: int) -> bool:
        model = self.get_by_id(report_id)
        if model is None:
            return False
        self.db.delete(model)
        self.db.commit()
        return True
