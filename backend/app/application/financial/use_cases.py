"""
Financial Use Cases — FASE 8

Atomic transactions for all financial operations.
- RegisterPayment: create payment, update receivable, cash movement, ledger
- CreateReceivable: initial receivable from order
- RegisterExpense: expense + cash movement + ledger
- RefundPayment: reverse payment + cash movement
- FinancialReports: aggregated queries
"""

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional

from app.domain.financial.payment import Payment, PaymentStatus, PaymentMethod
from app.domain.financial.receivable import Receivable, ReceivableStatus
from app.domain.financial.expense import Expense, ExpenseCategory, ExpenseStatus
from app.domain.financial.cash_movement import CashMovement, CashMovementType
from app.domain.financial.cash_session import CashSession, CashSessionStatus, CashSessionError
from app.domain.financial.ledger import FinancialLedgerEntry, LedgerEventType
from app.domain.financial.repository import (
    PaymentRepository,
    ReceivableRepository,
    ExpenseRepository,
    CashMovementRepository,
    CashSessionRepository,
    FinancialLedgerRepository,
)
from app.domain.order.entity import PaymentStatus as OrderPaymentStatus, OrderStatus
from app.domain.order.repository import OrderRepository
from app.infrastructure.database.cash_lock import cash_balance_lock


def _session_of(*repos):
    """Sessão SQLAlchemy compartilhada pelos repositórios do caso de uso.

    Os repositórios expõem `db`; usar a mesma sessão é o que permite ao caso de
    uso abrir uma única transação (repositórios só fazem flush quando
    `commit=False`). Sem sessão (repositório fake em teste) o caso de uso mantém
    o comportamento antigo de deixar cada repositório confirmar.
    """
    for repo in repos:
        db = getattr(repo, "db", None)
        if db is not None:
            return db
    return None


def _tenant_of(repo) -> str:
    return getattr(repo, "tenant_id", None) or "default"


def _execute_locked(db, cash_repo, fn, *args, **kwargs):
    """Executa sob o lock do caixa e nunca o deixa preso em exceção.

    No caminho de sucesso com `commit=False`, o lock continua até o commit do
    endpoint (SQLite) ou até o fim da transação (advisory lock no PostgreSQL).
    """
    with cash_balance_lock(db, _tenant_of(cash_repo)):
        try:
            return fn(*args, **kwargs)
        except Exception:
            db.rollback()
            raise


class RegisterPaymentUseCase:
    """Register a payment for an order. Atomic: payment + receivable + cash + ledger + order status."""

    def __init__(
        self,
        payment_repo: PaymentRepository,
        receivable_repo: ReceivableRepository,
        cash_repo: CashMovementRepository,
        ledger_repo: FinancialLedgerRepository,
        order_repo: Optional[OrderRepository] = None,
    ):
        self.payment_repo = payment_repo
        self.receivable_repo = receivable_repo
        self.cash_repo = cash_repo
        self.ledger_repo = ledger_repo
        self.order_repo = order_repo

    def execute(self, data: dict, commit: bool = True) -> dict:
        db = _session_of(self.cash_repo)
        return _execute_locked(db, self.cash_repo, self._execute, data, commit=commit)

    def _execute(self, data: dict, commit: bool = True) -> dict:
        db = _session_of(self.cash_repo)
        order_codigo = data["order_codigo"]
        amount = Decimal(str(data["amount"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        method = PaymentMethod(data.get("method", "CASH"))
        idempotency_key = data.get("idempotency_key")
        reference = data.get("reference")
        notes = data.get("notes")

        if amount <= 0:
            raise ValueError("Payment amount must be > 0")

        # 1. Idempotency check
        if idempotency_key and self.payment_repo.exists_by_idempotency_key(idempotency_key):
            existing = self.payment_repo.get_by_idempotency_key(idempotency_key)
            return {"payment": existing, "status": "already_exists"}

        # 2. Get or create receivable
        receivable = self.receivable_repo.get_by_order(order_codigo)
        if not receivable:
            receivable = self._recebivel_do_pedido(order_codigo, commit=False)

        self._validar_recebivel_do_pagamento(order_codigo, receivable, amount)

        # 4. Create payment
        now = datetime.utcnow()
        payment = Payment(
            order_codigo=order_codigo,
            amount=amount,
            method=method,
            status=PaymentStatus.PAID,
            paid_at=now,
            reference=reference,
            idempotency_key=idempotency_key,
            notes=notes,
            created_at=now,
        )
        payment = self.payment_repo.create(payment, commit=False)

        # 5. Update receivable
        new_paid = receivable.paid_amount + amount
        new_status = ReceivableStatus.PAID if new_paid >= receivable.original_amount else ReceivableStatus.PARTIAL
        receivable.paid_amount = new_paid.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        receivable.status = new_status
        if new_status == ReceivableStatus.PAID:
            receivable.settled_at = now
        receivable = self.receivable_repo.update(receivable, commit=False)

        # 6. Sync order.payment_status
        self._sincronizar_status_pedido(order_codigo, new_paid, receivable, now)

        # 7. Cash movement (receipt)
        current_balance = self.cash_repo.current_balance()
        new_balance = current_balance + amount
        cash_movement = CashMovement(
            type=CashMovementType.RECEIPT,
            amount=amount,
            description=f"Payment for Order #{order_codigo}",
            reference_type="PAYMENT",
            reference_id=str(payment.id),
            balance_after=new_balance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            created_at=now,
        )
        cash_movement = self.cash_repo.create(cash_movement, commit=False)

        # 8. Ledger entry
        ledger_entry = FinancialLedgerEntry(
            event_type=LedgerEventType.PAYMENT_CREATED,
            amount=amount,
            reference_type="PAYMENT",
            reference_id=str(payment.id),
            description=f"Payment R${amount} for Order #{order_codigo} via {method.value}",
            created_at=now,
        )
        self.ledger_repo.create(ledger_entry, commit=False)

        if commit and db is not None:
            db.commit()
        return {
            "payment": payment,
            "receivable": receivable,
            "cash_movement": cash_movement,
            "status": "created",
        }

    def _validar_recebivel_do_pagamento(self, order_codigo: str, receivable: Receivable, amount: Decimal) -> None:
        if receivable.status in (ReceivableStatus.PAID, ReceivableStatus.CANCELLED):
            raise ValueError(f"Order {order_codigo} is already {receivable.status.value}")

        # Check overpayment
        if amount > receivable.remaining_amount:
            raise ValueError(f"Payment R${amount} exceeds remaining R${receivable.remaining_amount}")

    def _sincronizar_status_pedido(
        self, order_codigo: str, new_paid: Decimal, receivable: Receivable, now: datetime
    ) -> None:
        if not self.order_repo:
            return
        order = self.order_repo.buscar_por_codigo(order_codigo)
        if not order:
            return
        if new_paid >= receivable.original_amount:
            order.payment_status = OrderPaymentStatus.PAID
        elif new_paid > 0:
            order.payment_status = OrderPaymentStatus.PARTIAL
        order.updated_at = now
        self.order_repo.criar(order, commit=False)  # _to_model handles update via entity.id

    def _recebivel_do_pedido(self, order_codigo: str, commit: bool = False) -> Receivable:
        """Materializa o recebível de um pedido confirmado que não tem um.

        Antes do fix (UpdateOrderStatusUseCase → CreateReceivable) nenhum caminho
        de produção criava recebível: pedidos confirmados antes do deploy também
        ficariam sem ele, e nenhum backfill os alcançaria. Pedido PENDING/CANCELLED
        mantém o erro original — nele o recebível nunca existiu por desenho.
        """
        order = self.order_repo.buscar_por_codigo(order_codigo) if self.order_repo else None
        if order is None or order.status in (OrderStatus.PENDING, OrderStatus.CANCELLED) or order.total <= 0:
            raise ValueError(f"No receivable found for order {order_codigo}")

        return CreateReceivableUseCase(
            receivable_repo=self.receivable_repo,
            ledger_repo=self.ledger_repo,
        ).execute(order_codigo, order.client_codigo, Decimal(str(order.total)), commit=commit)


class CreateReceivableUseCase:
    """Create receivable when order is confirmed."""

    def __init__(self, receivable_repo: ReceivableRepository, ledger_repo: FinancialLedgerRepository):
        self.receivable_repo = receivable_repo
        self.ledger_repo = ledger_repo

    def execute(
        self,
        order_codigo: str,
        customer_codigo: str,
        total: Decimal,
        due_date: Optional[datetime] = None,
        commit: bool = True,
    ) -> Receivable:
        # Check if receivable already exists
        existing = self.receivable_repo.get_by_order(order_codigo)
        if existing:
            return existing

        receivable = Receivable(
            customer_codigo=customer_codigo,
            order_codigo=order_codigo,
            original_amount=total,
            paid_amount=Decimal("0.00"),
            due_date=due_date,
            status=ReceivableStatus.OPEN,
        )
        receivable = self.receivable_repo.create(receivable, commit=False)

        # Ledger
        self.ledger_repo.create(
            FinancialLedgerEntry(
                event_type=LedgerEventType.RECEIVABLE_CREATED,
                amount=total,
                reference_type="RECEIVABLE",
                reference_id=str(receivable.id),
                description=f"Receivable R${total} for Order #{order_codigo}",
            ),
            commit=False,
        )

        if commit:
            db = _session_of(self.receivable_repo)
            if db is not None:
                db.commit()
        return receivable


class RegisterExpenseUseCase:
    """Register an expense. Atomic: expense + cash movement + ledger."""

    def __init__(
        self, expense_repo: ExpenseRepository, cash_repo: CashMovementRepository, ledger_repo: FinancialLedgerRepository
    ):
        self.expense_repo = expense_repo
        self.cash_repo = cash_repo
        self.ledger_repo = ledger_repo

    def execute(self, data: dict, commit: bool = True) -> dict:
        db = _session_of(self.cash_repo)
        return _execute_locked(db, self.cash_repo, self._execute, data, commit=commit)

    def _execute(self, data: dict, commit: bool = True) -> dict:
        amount = Decimal(str(data["amount"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if amount <= 0:
            raise ValueError("Expense amount must be > 0")

        db = _session_of(self.expense_repo, self.cash_repo, self.ledger_repo)
        try:
            now = datetime.utcnow()
            expense = Expense(
                description=data["description"],
                amount=amount,
                category=ExpenseCategory(data.get("category", "OTHER")),
                date=data.get("date", now),
                payment_method=data.get("payment_method"),
                notes=data.get("notes"),
                created_at=now,
            )
            expense = self.expense_repo.create(expense, commit=False)

            # Cash movement (outflow)
            current_balance = self.cash_repo.current_balance()
            new_balance = current_balance - amount
            cash_movement = CashMovement(
                type=CashMovementType.EXPENSE,
                amount=amount,
                description=f"Expense: {expense.description}",
                reference_type="EXPENSE",
                reference_id=str(expense.id),
                balance_after=new_balance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                created_at=now,
            )
            cash_movement = self.cash_repo.create(cash_movement, commit=False)

            # Ledger
            self.ledger_repo.create(
                FinancialLedgerEntry(
                    event_type=LedgerEventType.EXPENSE_CREATED,
                    amount=amount,
                    reference_type="EXPENSE",
                    reference_id=str(expense.id),
                    description=f"Expense R${amount}: {expense.description}",
                    created_at=now,
                ),
                commit=False,
            )

            if commit and db is not None:
                db.commit()
            return {"expense": expense, "cash_movement": cash_movement}
        except Exception:
            if db is not None:
                db.rollback()
            raise


class EditExpenseUseCase:
    """Edit an expense and leave the cash book consistent.

    The expense is immutable history: changing the amount does not rewrite a
    cash outflow, it emits a compensating ADJUSTMENT movement (positive when
    the amount shrinks, negative when it grows) plus an immutable ledger entry.
    Editing a cancelled expense is refused — the correction would resurrect a
    record whose cash was already returned.
    """

    def __init__(
        self,
        expense_repo: ExpenseRepository,
        cash_repo: CashMovementRepository,
        ledger_repo: FinancialLedgerRepository,
    ):
        self.expense_repo = expense_repo
        self.cash_repo = cash_repo
        self.ledger_repo = ledger_repo

    def execute(self, expense_id: int, data: dict, commit: bool = True) -> dict:
        db = _session_of(self.cash_repo)
        return _execute_locked(db, self.cash_repo, self._execute, expense_id, data, commit=commit)

    def _execute(self, expense_id: int, data: dict, commit: bool = True) -> dict:
        existing = self.expense_repo.get_by_id(expense_id)
        if not existing:
            raise ValueError("Expense not found")
        if existing.status == ExpenseStatus.CANCELLED:
            raise ValueError("Despesa cancelada não pode ser editada")

        old_amount = existing.amount
        new_amount = None
        if data.get("amount") is not None:
            new_amount = Decimal(str(data["amount"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if new_amount <= 0:
                raise ValueError("Expense amount must be > 0")

        category = None
        if data.get("category") is not None:
            category = ExpenseCategory(data["category"])

        db = _session_of(self.expense_repo, self.cash_repo, self.ledger_repo)
        try:
            return self._persist(
                expense_id=expense_id,
                old_amount=old_amount,
                new_amount=new_amount,
                data=data,
                category=category,
                commit=commit,
                db=db,
            )
        except Exception:
            if db is not None:
                db.rollback()
            raise

    def _persist(
        self,
        *,
        expense_id: int,
        old_amount: Decimal,
        new_amount: Optional[Decimal],
        data: dict,
        category: Optional[ExpenseCategory],
        commit: bool,
        db,
    ) -> dict:
        updated = self.expense_repo.edit(
            expense_id,
            description=data.get("description"),
            amount=new_amount,
            category=category,
            notes=data.get("notes"),
            expected_amount=old_amount,
            commit=False,
        )
        if updated is None:
            return self._resultado_sem_alteracao(expense_id, old_amount, new_amount, commit, db)

        movement = None
        amount_changed = None
        if new_amount is not None and new_amount != old_amount:
            movement, amount_changed = self._compensar(expense_id, old_amount, new_amount, updated.description)

        if commit and db is not None:
            db.commit()
        return {"expense": updated, "cash_movement": movement, "amount_changed": amount_changed}

    def _resultado_sem_alteracao(
        self, expense_id: int, old_amount: Decimal, new_amount: Optional[Decimal], commit: bool, db
    ) -> dict:
        current = self.expense_repo.get_by_id(expense_id)
        if not current:
            raise ValueError("Expense not found")
        if current.status == ExpenseStatus.CANCELLED:
            raise ValueError("Despesa cancelada não pode ser editada")
        if new_amount is not None and current.amount != old_amount:
            raise ValueError("Despesa alterada por outra requisição; recarregue antes de editar")
        # Nenhum campo mudou: devolve o estado persistido sem inventar movimento.
        if commit and db is not None:
            db.commit()
        return {"expense": current, "cash_movement": None, "amount_changed": None}

    def _compensar(
        self, expense_id: int, old_amount: Decimal, new_amount: Decimal, description: str
    ) -> tuple[CashMovement, dict]:
        now = datetime.utcnow()
        delta = (old_amount - new_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        direction = "redução" if delta > 0 else "aumento"
        current_balance = self.cash_repo.current_balance()
        movement = self.cash_repo.create(
            CashMovement(
                type=CashMovementType.ADJUSTMENT,
                amount=abs(delta),
                description=(
                    f"Ajuste de despesa #{expense_id} ({direction}): "
                    f"R${old_amount} → R${new_amount} — {description}"
                ),
                reference_type="EXPENSE",
                reference_id=str(expense_id),
                balance_after=(current_balance + delta).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                created_at=now,
            ),
            commit=False,
        )
        self.ledger_repo.create(
            FinancialLedgerEntry(
                event_type=LedgerEventType.EXPENSE_ADJUSTED,
                amount=abs(delta),
                reference_type="EXPENSE",
                reference_id=str(expense_id),
                description=f"Ajuste de despesa R${old_amount} → R${new_amount}: {description}",
                created_at=now,
            ),
            commit=False,
        )
        return movement, {"from": old_amount, "to": new_amount, "delta": delta}


class CancelExpenseUseCase:
    """Cancel an expense and return the money to the cash book.

    Idempotente: cancelar uma despesa já cancelada não gera novo movimento nem
    novo lançamento no ledger. Sem isso o caixa continuava descontado de uma
    despesa que não existe mais.
    """

    def __init__(
        self,
        expense_repo: ExpenseRepository,
        cash_repo: CashMovementRepository,
        ledger_repo: FinancialLedgerRepository,
    ):
        self.expense_repo = expense_repo
        self.cash_repo = cash_repo
        self.ledger_repo = ledger_repo

    def execute(self, expense_id: int, commit: bool = True) -> dict:
        db = _session_of(self.cash_repo)
        return _execute_locked(db, self.cash_repo, self._execute, expense_id, commit=commit)

    def _execute(self, expense_id: int, commit: bool = True) -> dict:
        existing = self.expense_repo.get_by_id(expense_id)
        if not existing:
            raise ValueError("Expense not found")
        if existing.status == ExpenseStatus.CANCELLED:
            return {"expense": existing, "cash_movement": None, "status": "already_cancelled"}

        db = _session_of(self.expense_repo, self.cash_repo, self.ledger_repo)
        try:
            cancelled = self.expense_repo.cancel(expense_id, commit=False)
            if not cancelled:
                current = self.expense_repo.get_by_id(expense_id)
                if current and current.status == ExpenseStatus.CANCELLED:
                    # Outra requisição cancelou entre a leitura e o UPDATE: não estorna de novo.
                    if commit and db is not None:
                        db.commit()
                    return {"expense": current, "cash_movement": None, "status": "already_cancelled"}
                raise ValueError("Expense not found")

            now = datetime.utcnow()
            current_balance = self.cash_repo.current_balance()
            movement = CashMovement(
                type=CashMovementType.ADJUSTMENT,
                amount=existing.amount,
                description=f"Estorno de despesa cancelada #{expense_id}: {existing.description}",
                reference_type="EXPENSE",
                reference_id=str(expense_id),
                balance_after=(current_balance + existing.amount).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                ),
                created_at=now,
            )
            movement = self.cash_repo.create(movement, commit=False)
            self.ledger_repo.create(
                FinancialLedgerEntry(
                    event_type=LedgerEventType.EXPENSE_CANCELLED,
                    amount=existing.amount,
                    reference_type="EXPENSE",
                    reference_id=str(expense_id),
                    description=f"Despesa cancelada R${existing.amount}: {existing.description}",
                    created_at=now,
                ),
                commit=False,
            )
            if commit and db is not None:
                db.commit()
            return {"expense": cancelled, "cash_movement": movement, "status": "cancelled"}
        except Exception:
            if db is not None:
                db.rollback()
            raise


class RefundPaymentUseCase:
    """Refund a payment. Atomic: refund payment + cash movement + ledger."""

    def __init__(
        self,
        payment_repo: PaymentRepository,
        receivable_repo: ReceivableRepository,
        cash_repo: CashMovementRepository,
        ledger_repo: FinancialLedgerRepository,
    ):
        self.payment_repo = payment_repo
        self.receivable_repo = receivable_repo
        self.cash_repo = cash_repo
        self.ledger_repo = ledger_repo

    def execute(self, payment_id: int, reason: str = "", commit: bool = True) -> dict:
        db = _session_of(self.cash_repo)
        return _execute_locked(db, self.cash_repo, self._execute, payment_id, reason, commit=commit)

    def _execute(self, payment_id: int, reason: str = "", commit: bool = True) -> dict:
        db = _session_of(self.cash_repo)
        payment = self.payment_repo.get_by_id(payment_id)
        if not payment:
            raise ValueError(f"Payment {payment_id} not found")
        if payment.status == PaymentStatus.REFUNDED:
            return {"payment": payment, "status": "already_refunded"}

        # Mark payment as refunded
        notes = f"REFUNDED: {reason}" if reason else "REFUNDED"
        if payment.id is None:
            raise ValueError(f"Payment {payment_id} sem id persistido — não dá para estornar")
        payment = self.payment_repo.update_status(
            payment.id, PaymentStatus.REFUNDED, notes=notes, commit=False
        )

        # Update receivable
        receivable = self.receivable_repo.get_by_order(payment.order_codigo)
        if receivable:
            new_paid = max(Decimal("0.00"), receivable.paid_amount - payment.amount)
            receivable.paid_amount = new_paid.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            receivable.status = (
                ReceivableStatus.PAID
                if new_paid >= receivable.original_amount
                else ReceivableStatus.PARTIAL
                if new_paid > 0
                else ReceivableStatus.OPEN
            )
            self.receivable_repo.update(receivable, commit=False)

        # Cash movement (refund outflow)
        current_balance = self.cash_repo.current_balance()
        new_balance = current_balance - payment.amount
        cash_movement = CashMovement(
            type=CashMovementType.REFUND,
            amount=payment.amount,
            description=f"Refund for Order #{payment.order_codigo}",
            reference_type="REFUND",
            reference_id=str(payment.id),
            balance_after=new_balance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        )
        cash_movement = self.cash_repo.create(cash_movement, commit=False)

        # Ledger
        self.ledger_repo.create(
            FinancialLedgerEntry(
                event_type=LedgerEventType.PAYMENT_REFUNDED,
                amount=payment.amount,
                reference_type="PAYMENT",
                reference_id=str(payment.id),
                description=f"Refund R${payment.amount} for Order #{payment.order_codigo}",
            ),
            commit=False,
        )

        if commit and db is not None:
            db.commit()
        return {"payment": payment, "cash_movement": cash_movement}


def _pct_change(current: Decimal, previous: Decimal) -> Optional[float]:
    """Variação percentual vs. o período anterior (None quando não há base)."""
    if previous == 0:
        return None
    change = ((current - previous) / abs(previous)) * 100
    return float(change.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _pct_share(part: Decimal, total: Decimal) -> Optional[float]:
    """Parte (%) de `part` em `total` (None quando o total é zero)."""
    if total == 0:
        return None
    share = (part / total) * 100
    return float(share.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


class OpenCashSessionUseCase:
    """Abre uma sessão de caixa (gaveta) — FASE 9.

    Regras:
    - Um caixa por tenant: recusa abrir uma segunda sessão enquanto houver
      uma OPEN (evita dois turnos "abertos" ao mesmo tempo).
    - O fundo de abertura reconcilia o livro caixa (`cash_movements`) para o
      valor declarado: se o saldo do livro difere do fundo informado, cria um
      movimento ADJUSTMENT que fixa `balance_after` no fundo de abertura. O
      saldo do livro NÃO é zerado — apenas passa a refletir o fundo real.
    - Registra evento CASH_INFLOW no ledger (introdução do fundo).

    `opened_by` é o ator (user_id) vindo do contexto de tenant.
    """

    def __init__(
        self,
        session_repo: CashSessionRepository,
        cash_repo: CashMovementRepository,
        ledger_repo: FinancialLedgerRepository,
    ):
        self.session_repo = session_repo
        self.cash_repo = cash_repo
        self.ledger_repo = ledger_repo

    def execute(
        self,
        opening_balance: Decimal,
        opened_by: Optional[str] = None,
        opening_notes: Optional[str] = None,
        commit: bool = True,
    ) -> dict:
        db = _session_of(self.cash_repo)
        return _execute_locked(
            db,
            self.cash_repo,
            self._execute,
            opening_balance,
            opened_by=opened_by,
            opening_notes=opening_notes,
            commit=commit,
        )

    def _execute(
        self,
        opening_balance: Decimal,
        opened_by: Optional[str] = None,
        opening_notes: Optional[str] = None,
        commit: bool = True,
    ) -> dict:
        if self.session_repo.get_open() is not None:
            raise CashSessionError("Já existe um caixa aberto para este tenant")

        opening_balance = Decimal(str(opening_balance)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if opening_balance < 0:
            raise CashSessionError("Fundo de abertura não pode ser negativo")

        now = datetime.utcnow()
        session = CashSession(
            opening_balance=opening_balance,
            status=CashSessionStatus.OPEN,
            opened_at=now,
            opened_by=opened_by,
            opening_notes=opening_notes,
        )
        session = self.session_repo.create(session, commit=False)

        current_book = self.cash_repo.current_balance()
        adjustment: Optional[CashMovement] = None
        delta = opening_balance - current_book
        if delta != 0:
            adjustment = self.cash_repo.create(
                CashMovement(
                    type=CashMovementType.ADJUSTMENT,
                    amount=abs(delta),
                    description=f"Abertura de caixa: fundo ajustado para R${opening_balance}",
                    reference_type="CASH_SESSION",
                    reference_id=str(session.id),
                    balance_after=opening_balance,
                    created_at=now,
                ),
                commit=False,
            )

        self.ledger_repo.create(
            FinancialLedgerEntry(
                event_type=LedgerEventType.CASH_INFLOW,
                amount=opening_balance,
                reference_type="CASH_SESSION",
                reference_id=str(session.id),
                description=f"Caixa aberto (sessão #{session.id}) — fundo R${opening_balance}",
                created_at=now,
            ),
            commit=False,
        )

        if commit:
            db = _session_of(self.cash_repo)
            if db is not None:
                db.commit()
        return {
            "session": session,
            "cash_movement": adjustment,
            "opening_balance": opening_balance,
            "status": "opened",
        }


class CloseCashSessionUseCase:
    """Fecha a sessão de caixa com conferência cega — FASE 9.

    O operador informa o valor CONTADO na gaveta (cega). O sistema calcula o
    saldo ESPERADO a partir do livro caixa (`cash_movements.current_balance`)
    e a diferença (`counted - expected`). A diferença vira um movimento
    ADJUSTMENT que fixa `balance_after` no valor contado, de modo que o livro
    passe a refletir o dinheiro real da gaveta e o próximo turno comece do
    valor conferido. Nada é zerado silenciosamente: a diferença fica
    registrada na sessão (auditoria) e no ledger.
    """

    def __init__(
        self,
        session_repo: CashSessionRepository,
        cash_repo: CashMovementRepository,
        ledger_repo: FinancialLedgerRepository,
    ):
        self.session_repo = session_repo
        self.cash_repo = cash_repo
        self.ledger_repo = ledger_repo

    def execute(
        self,
        counted_balance: Decimal,
        closed_by: Optional[str] = None,
        notes: Optional[str] = None,
        commit: bool = True,
    ) -> dict:
        db = _session_of(self.cash_repo)
        return _execute_locked(
            db,
            self.cash_repo,
            self._execute,
            counted_balance,
            closed_by=closed_by,
            notes=notes,
            commit=commit,
        )

    def _execute(
        self,
        counted_balance: Decimal,
        closed_by: Optional[str] = None,
        notes: Optional[str] = None,
        commit: bool = True,
    ) -> dict:
        session = self.session_repo.get_open()
        if session is None:
            raise CashSessionError("Nenhum caixa aberto para fechar")

        counted_balance = Decimal(str(counted_balance)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if counted_balance < 0:
            raise CashSessionError("Valor contado não pode ser negativo")

        now = datetime.utcnow()
        # Saldo esperado = livro caixa. Uma gaveta física nunca é negativa; se
        # o livro ficou negativo (gastos > recebimentos) compara-se com 0 e a
        # descrição registra o livro bruto.
        raw_book = self.cash_repo.current_balance()
        expected = raw_book if raw_book > 0 else Decimal("0.00")

        session.close(counted_balance, expected, closed_by=closed_by, notes=notes)
        session = self.session_repo.update(session, commit=False)

        difference = session.difference or Decimal("0.00")
        adjustment: Optional[CashMovement] = None
        if difference != 0:
            adjustment = self.cash_repo.create(
                CashMovement(
                    type=CashMovementType.ADJUSTMENT,
                    amount=abs(difference),
                    description=(
                        f"Diferença de caixa na sessão #{session.id}: "
                        f"contado R${counted_balance} vs esperado R${expected}"
                    ),
                    reference_type="CASH_SESSION",
                    reference_id=str(session.id),
                    balance_after=counted_balance,
                    created_at=now,
                ),
                commit=False,
            )

        self.ledger_repo.create(
            FinancialLedgerEntry(
                event_type=LedgerEventType.CASH_OUTFLOW if difference < 0 else LedgerEventType.CASH_INFLOW,
                amount=abs(difference),
                reference_type="CASH_SESSION",
                reference_id=str(session.id),
                description=(
                    f"Caixa fechado (sessão #{session.id}) — "
                    f"contado R${counted_balance}, esperado R${expected}, diferença R${difference}"
                ),
                created_at=now,
            ),
            commit=False,
        )

        if commit:
            db = _session_of(self.cash_repo)
            if db is not None:
                db.commit()
        return {
            "session": session,
            "difference": difference,
            "adjustment": adjustment,
            "expected_balance": expected,
            "counted_balance": counted_balance,
            "book_balance": raw_book,
            "status": "closed",
        }


class FinancialReportsUseCase:
    """Basic financial reports for a period."""

    def __init__(
        self,
        payment_repo: PaymentRepository,
        receivable_repo: ReceivableRepository,
        expense_repo: ExpenseRepository,
        cash_repo: CashMovementRepository,
    ):
        self.payment_repo = payment_repo
        self.receivable_repo = receivable_repo
        self.expense_repo = expense_repo
        self.cash_repo = cash_repo

    def daily_summary(self, date: datetime) -> dict:
        start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        # `timedelta` e não `replace(day=day+1)`: o cálculo anterior virava o
        # mês inteiro a partir do dia 28 (28/jan virava 1º/fev = "dia" de 4 dias).
        end = start + timedelta(days=1)

        total_receipts = self.cash_repo.total_by_type_and_period(CashMovementType.RECEIPT, start, end)
        total_expenses = self.expense_repo.total_by_period(start, end)

        return {
            "date": start.isoformat(),
            "total_receipts": total_receipts,
            "total_expenses": total_expenses,
            "net_result": (total_receipts - total_expenses).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        }

    def period_summary(self, start: datetime, end: datetime) -> dict:
        """Reuno do período [start, end) + série diária + período anterior.

        A comparação usa o período ANTERIOR de mesma duração (ex.: 30 dias
        contra os 30 dias anteriores), que é o que o operador quer ver ao
        trocar o filtro — não "o mês passado" genérico. Percentuais ficam
        `None` quando não há base de comparação (período anterior zerado),
        para a tela mostrar "—" em vez de divisão por zero.
        """
        span = end - start
        prev_start = start - span

        receipts = self.cash_repo.receipts_by_day(start, end)
        expenses = self.expense_repo.totals_by_day(start, end)

        daily = []
        cursor = start
        while cursor < end:
            day = cursor.date()
            day_receipts = receipts.get(day, Decimal("0.00"))
            day_expenses = expenses.get(day, Decimal("0.00"))
            daily.append(
                {
                    "date": day.isoformat(),
                    "receipts": day_receipts,
                    "expenses": day_expenses,
                    "net_result": (day_receipts - day_expenses).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                }
            )
            cursor += timedelta(days=1)

        total_receipts = sum(receipts.values(), Decimal("0.00"))
        total_expenses = sum(expenses.values(), Decimal("0.00"))
        net_result = (total_receipts - total_expenses).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        prev_receipts = self.cash_repo.total_by_type_and_period(CashMovementType.RECEIPT, prev_start, start)
        prev_expenses = self.expense_repo.total_by_period(prev_start, start)
        prev_net = (prev_receipts - prev_expenses).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return {
            "from": start.date().isoformat(),
            "to": (end - timedelta(days=1)).date().isoformat(),
            "days": span.days,
            "total_receipts": total_receipts,
            "total_expenses": total_expenses,
            "net_result": net_result,
            "daily": daily,
            "previous": {
                "from": prev_start.date().isoformat(),
                "to": (start - timedelta(days=1)).date().isoformat(),
                "total_receipts": prev_receipts,
                "total_expenses": prev_expenses,
                "net_result": prev_net,
            },
            "comparison": {
                "receipts_pct": _pct_change(total_receipts, prev_receipts),
                "expenses_pct": _pct_change(total_expenses, prev_expenses),
                "net_pct": _pct_change(net_result, prev_net),
            },
        }

    def categories_summary(self, start: datetime, end: datetime) -> dict:
        """Despesas ATIVAS por categoria no período — donut da Visão Geral."""
        totals = self.expense_repo.totals_by_category(start, end)
        grand = sum(totals.values(), Decimal("0.00"))
        items = [
            {
                "category": category,
                "total": total,
                "pct": _pct_share(total, grand),
            }
            for category, total in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
        ]
        return {
            "from": start.date().isoformat(),
            "to": (end - timedelta(days=1)).date().isoformat(),
            "days": (end - start).days,
            "total": grand,
            "items": items,
        }

    def methods_summary(self, start: datetime, end: datetime) -> dict:
        """Pagamentos recebidos por forma no período — donut de Pagamentos."""
        totals = self.payment_repo.totals_by_method(start, end)
        grand = sum(totals.values(), Decimal("0.00"))
        items = [
            {
                "method": method,
                "total": total,
                "pct": _pct_share(total, grand),
            }
            for method, total in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
        ]
        return {
            "from": start.date().isoformat(),
            "to": (end - timedelta(days=1)).date().isoformat(),
            "days": (end - start).days,
            "total": grand,
            "items": items,
        }

    def receivables_summary(self, now: Optional[datetime] = None) -> dict:
        """Aging dos recebíveis em aberto: totais + buckets 0-30/31-60/61-90/90+.

        Dias de atraso = max(0, hoje - due_date); sem vencimento ou não
        vencido entra em "0-30". `overdue_*` conta só o que já venceu — é o
        número que a UI mostra como "atrasado".
        """
        now = now or datetime.utcnow()
        today = now.date()

        open_items = self.receivable_repo.list_open_all()
        buckets: Dict[str, Dict[str, Any]] = {
            "0-30": {"count": 0, "total": Decimal("0.00")},
            "31-60": {"count": 0, "total": Decimal("0.00")},
            "61-90": {"count": 0, "total": Decimal("0.00")},
            "90+": {"count": 0, "total": Decimal("0.00")},
        }
        open_count = 0
        open_total = Decimal("0.00")
        overdue_count = 0
        overdue_total = Decimal("0.00")

        for r in open_items:
            remaining = r.remaining_amount
            open_count += 1
            open_total += remaining

            overdue_days = 0
            if r.due_date is not None:
                overdue_days = max(0, (today - r.due_date.date()).days)
            if overdue_days > 0:
                overdue_count += 1
                overdue_total += remaining

            if overdue_days <= 30:
                key = "0-30"
            elif overdue_days <= 60:
                key = "31-60"
            elif overdue_days <= 90:
                key = "61-90"
            else:
                key = "90+"
            buckets[key]["count"] = int(buckets[key]["count"]) + 1
            buckets[key]["total"] = Decimal(buckets[key]["total"]) + remaining

        return {
            "generated_at": now,
            "open_count": open_count,
            "open_total": open_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            "overdue_count": overdue_count,
            "overdue_total": overdue_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            "buckets": [
                {
                    "bucket": name,
                    "count": int(b["count"]),
                    "total": Decimal(b["total"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                }
                for name, b in buckets.items()
            ],
        }
