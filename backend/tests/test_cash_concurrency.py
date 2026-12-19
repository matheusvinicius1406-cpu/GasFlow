"""Concorrência entre operações financeiras DIFERENTES.

Cada operação é atômica por si só, mas duas podem ler o mesmo saldo antes de
gravar. Estes testes executam threads reais com sessões independentes e exigem
que o lock do caixa serialize a leitura + gravação.

Banco: SQLite em memória com StaticPool (mesmo arquivo/conexão compartilhada),
que é o ambiente da suíte. O mecanismo de produção é o advisory lock do
PostgreSQL; ver evidência `03-CONCORRENCIA-POSTGRESQL.md`.
"""

import threading
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.financial.use_cases import (
    CancelExpenseUseCase,
    RegisterExpenseUseCase,
    RegisterPaymentUseCase,
)
from app.infrastructure.database.base import Base
from app.infrastructure.repositories.client_model import ClientModel
from app.infrastructure.repositories.financial_repositories import (
    SQLAlchemyCashMovementRepository,
    SQLAlchemyExpenseRepository,
    SQLAlchemyFinancialLedgerRepository,
    SQLAlchemyPaymentRepository,
    SQLAlchemyReceivableRepository,
)
from app.infrastructure.repositories.financial_models import (
    CashMovementModel,
    ExpenseModel,
    FinancialLedgerModel,
    PaymentModel,
    ReceivableModel,
)
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.product_model import ProductModel


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def set_pragma(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys = ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    seed = factory()
    seed.add(
        ClientModel(
            codigo="000001",
            nome="Cliente Concorrência",
            telefone="11999999999",
            rua="Rua A",
            numero="1",
            bairro="Centro",
        )
    )
    seed.add(ProductModel(codigo="P00001", nome="GLP P13", tipo="GAS", preco=100.0, estoque=0))
    seed.add(
        OrderModel(
            codigo="ORD001",
            client_codigo="000001",
            subtotal=300.0,
            delivery_fee=0.0,
            discount=0.0,
            total=300.0,
            payment_method="CASH",
            payment_status="PENDING",
            status="CONFIRMED",
            source="MANUAL",
            address_snapshot="Rua A, 1",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
    )
    seed.add(
        ReceivableModel(
            order_codigo="ORD001",
            customer_codigo="000001",
            original_amount=Decimal("300.00"),
            paid_amount=Decimal("0.00"),
            status="OPEN",
            created_at=datetime.utcnow(),
        )
    )
    seed.commit()
    seed.close()
    yield factory
    engine.dispose()


def _run_concurrently(factory, jobs):
    """Executa jobs (callables que recebem uma Session) em threads simultâneas."""
    barrier = threading.Barrier(len(jobs))
    results, errors = [], []

    def worker(job):
        session = factory()
        try:
            barrier.wait(timeout=5)
            results.append(job(session))
        except Exception as exc:  # noqa: BLE001 — o teste inspeciona o erro
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(job,)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
        assert not thread.is_alive(), "thread travou: lock não foi liberado"
    return results, errors


def _expense(session, amount, description):
    return RegisterExpenseUseCase(
        SQLAlchemyExpenseRepository(session, "default"),
        SQLAlchemyCashMovementRepository(session, "default"),
        SQLAlchemyFinancialLedgerRepository(session, "default"),
    ).execute({"description": description, "amount": Decimal(amount)})


def _payment(session, amount, idem):
    return RegisterPaymentUseCase(
        SQLAlchemyPaymentRepository(session, "default"),
        SQLAlchemyReceivableRepository(session, "default"),
        SQLAlchemyCashMovementRepository(session, "default"),
        SQLAlchemyFinancialLedgerRepository(session, "default"),
    ).execute(
        {
            "order_codigo": "ORD001",
            "amount": Decimal(amount),
            "method": "CASH",
            "idempotency_key": idem,
        }
    )


def _balance(factory):
    session = factory()
    try:
        return SQLAlchemyCashMovementRepository(session, "default").current_balance()
    finally:
        session.close()


def _count(factory, model) -> int:
    session = factory()
    try:
        return session.query(model).count()
    finally:
        session.close()


def _movements(factory):
    session = factory()
    try:
        return (
            session.query(CashMovementModel)
            .order_by(CashMovementModel.id)
            .all()
        )
    finally:
        session.close()


class TestCashConcurrency:
    def test_duas_despesas_simultaneas(self, session_factory):
        _results, errors = _run_concurrently(
            session_factory,
            [
                lambda s: _expense(s, "100.00", "despesa A"),
                lambda s: _expense(s, "30.00", "despesa B"),
            ],
        )
        assert not errors, errors
        assert _balance(session_factory) == Decimal("-130.00")

        movements = _movements(session_factory)
        assert [m.type for m in movements] == ["EXPENSE", "EXPENSE"]
        assert Decimal(str(movements[-1].balance_after)) == Decimal("-130.00")

    def test_duas_entradas_simultaneas(self, session_factory):
        _results, errors = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "100.00", "idem-entrada-1"),
                lambda s: _payment(s, "50.00", "idem-entrada-2"),
            ],
        )
        assert not errors, errors
        assert _balance(session_factory) == Decimal("150.00")
        assert _count(session_factory, PaymentModel) == 2
        assert _count(session_factory, CashMovementModel) == 2

    def test_entrada_e_saida_simultaneas(self, session_factory):
        _results, errors = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "100.00", "idem-misto-1"),
                lambda s: _expense(s, "40.00", "despesa junto"),
            ],
        )
        assert not errors, errors
        assert _balance(session_factory) == Decimal("60.00")

    def test_pagamento_e_despesa_simultaneos_nao_repetem_saldo(self, session_factory):
        _results, errors = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "70.00", "idem-pag-despesa"),
                lambda s: _expense(s, "20.00", "despesa pagamento"),
            ],
        )
        assert not errors, errors
        movements = _movements(session_factory)
        assert len(movements) == 2
        # A corrente de balance_after tem de fechar com o saldo final.
        assert Decimal(str(movements[-1].balance_after)) == Decimal("50.00")

    def test_cancelamento_e_nova_despesa_simultaneos(self, session_factory):
        seed = session_factory()
        try:
            created = _expense(seed, "70.00", "despesa a cancelar")
        finally:
            seed.close()
        expense_id = created["expense"].id

        _results, errors = _run_concurrently(
            session_factory,
            [
                lambda s: CancelExpenseUseCase(
                    SQLAlchemyExpenseRepository(s, "default"),
                    SQLAlchemyCashMovementRepository(s, "default"),
                    SQLAlchemyFinancialLedgerRepository(s, "default"),
                ).execute(expense_id),
                lambda s: _expense(s, "20.00", "despesa nova"),
            ],
        )
        assert not errors, errors
        assert _balance(session_factory) == Decimal("-20.00")

        adjustments = [
            m for m in _movements(session_factory)
            if m.type == "ADJUSTMENT"
        ]
        assert len(adjustments) == 1  # só o estorno do cancelamento

    def test_falha_em_uma_operacao_nao_afeta_a_outra(self, session_factory):
        _results, errors = _run_concurrently(
            session_factory,
            [
                lambda s: _expense(s, "25.00", "despesa válida"),
                lambda s: _expense(s, "-10.00", "despesa inválida"),
            ],
        )
        assert len(errors) == 1
        assert _balance(session_factory) == Decimal("-25.00")
        assert _count(session_factory, ExpenseModel) == 1
        assert _count(session_factory, FinancialLedgerModel) == 1

    def test_lock_bloqueia_outra_thread_ate_o_commit(self, session_factory):
        """Prova que o lock é exclusivo: a segunda thread não entra antes."""
        from app.infrastructure.database.cash_lock import cash_balance_lock

        session = session_factory()
        entered = threading.Event()
        release = threading.Event()

        def worker():
            own = session_factory()
            try:
                with cash_balance_lock(own, "default"):
                    entered.set()
                    release.wait(timeout=5)
            finally:
                own.close()

        try:
            with cash_balance_lock(session, "default"):
                thread = threading.Thread(target=worker)
                thread.start()
                assert not entered.wait(timeout=0.3), "segunda thread entrou com o lock ocupado"
            release.set()
            assert entered.wait(timeout=5)
            thread.join(timeout=5)
            assert not thread.is_alive()
        finally:
            session.close()

    def test_mesma_idempotency_key_simultanea_nao_duplica(self, session_factory):
        _results, errors = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "30.00", "idem-repetida"),
                lambda s: _payment(s, "30.00", "idem-repetida"),
            ],
        )
        assert not errors, errors
        assert _count(session_factory, PaymentModel) == 1
        assert _balance(session_factory) == Decimal("30.00")
