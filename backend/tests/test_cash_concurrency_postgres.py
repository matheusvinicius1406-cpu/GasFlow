"""Concorrência do caixa contra PostgreSQL real.

Só executa quando `GASFLOW_TEST_PG_URL` aponta para um banco de laboratório
descartável. O banco é limpo entre os testes; nunca use uma URL de produção.

O teste SQLite (`test_cash_concurrency.py`) cobre threads com RLock. Este arquivo
cobre o mecanismo oficial: `pg_advisory_xact_lock` entre sessões independentes,
incluindo liberação após commit e rollback, idempotência e tenants distintos.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.application.financial.use_cases import (
    CancelExpenseUseCase,
    RegisterExpenseUseCase,
    RegisterPaymentUseCase,
)
from app.infrastructure.database.base import Base
from app.infrastructure.database.cash_lock import cash_balance_lock
from app.infrastructure.repositories.financial_repositories import (
    SQLAlchemyCashMovementRepository,
    SQLAlchemyExpenseRepository,
    SQLAlchemyFinancialLedgerRepository,
    SQLAlchemyPaymentRepository,
    SQLAlchemyReceivableRepository,
)
from app.infrastructure.repositories.financial_models import (
    CashMovementModel,
    FinancialLedgerModel,
    PaymentModel,
    ReceivableModel,
)
from app.infrastructure.repositories.order_model import OrderModel

PG_URL = os.getenv("GASFLOW_TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="GASFLOW_TEST_PG_URL não definido")

TENANT = "pg-concurrency-test"
TENANT_B = "pg-concurrency-tenant-b"


@pytest.fixture(scope="module")
def engine():
    eng = create_engine(PG_URL, pool_size=8, max_overflow=4, pool_pre_ping=True)
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session_factory(engine):
    with engine.begin() as conn:
        # Só as tabelas exercitadas; truncar as 77 tabelas do schema gastava
        # minutos de fsync no HDD do laboratório sem necessidade.
        conn.execute(
            text(
                "TRUNCATE TABLE orders, receivables, payments, expenses, "
                "cash_movements, financial_ledger RESTART IDENTITY CASCADE"
            )
        )

    factory = sessionmaker(bind=engine, expire_on_commit=False)
    seed = factory()
    try:
        for tenant, order in ((TENANT, "ORD-PG"), (TENANT_B, "ORD-PG-B")):
            seed.add(
                OrderModel(
                    tenant_id=tenant,
                    codigo=order,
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
                    tenant_id=tenant,
                    order_codigo=order,
                    customer_codigo="000001",
                    original_amount=Decimal("300.00"),
                    paid_amount=Decimal("0.00"),
                    status="OPEN",
                    created_at=datetime.utcnow(),
                )
            )
        seed.commit()
    finally:
        seed.close()
    yield factory


def _run_concurrently(factory, jobs, timeout=45):
    barrier = threading.Barrier(len(jobs))
    results, errors = [], []

    def worker(job):
        session = factory()
        try:
            barrier.wait(timeout=15)
            results.append(job(session))
        except Exception as exc:  # noqa: BLE001 — o teste inspeciona o erro
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(job,)) for job in jobs]
    started = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=timeout)
        assert not thread.is_alive(), "thread travou: lock não foi liberado"
    return results, errors, time.monotonic() - started


def _expense(session, amount, description, tenant=TENANT):
    return RegisterExpenseUseCase(
        SQLAlchemyExpenseRepository(session, tenant),
        SQLAlchemyCashMovementRepository(session, tenant),
        SQLAlchemyFinancialLedgerRepository(session, tenant),
    ).execute({"description": description, "amount": Decimal(amount)})


def _payment(session, amount, idem, tenant=TENANT, order="ORD-PG"):
    return RegisterPaymentUseCase(
        SQLAlchemyPaymentRepository(session, tenant),
        SQLAlchemyReceivableRepository(session, tenant),
        SQLAlchemyCashMovementRepository(session, tenant),
        SQLAlchemyFinancialLedgerRepository(session, tenant),
    ).execute(
        {
            "order_codigo": order,
            "amount": Decimal(amount),
            "method": "CASH",
            "idempotency_key": idem,
        }
    )


def _balance(factory, tenant=TENANT):
    session = factory()
    try:
        return SQLAlchemyCashMovementRepository(session, tenant).current_balance()
    finally:
        session.close()


def _count(factory, model, tenant=TENANT):
    session = factory()
    try:
        return session.query(model).filter(model.tenant_id == tenant).count()
    finally:
        session.close()


def _movements(factory, tenant=TENANT):
    session = factory()
    try:
        return (
            session.query(CashMovementModel)
            .filter(CashMovementModel.tenant_id == tenant)
            .order_by(CashMovementModel.id)
            .all()
        )
    finally:
        session.close()


class TestPostgresCashConcurrency:
    def test_duas_despesas_simultaneas(self, session_factory):
        _r, errors, _ = _run_concurrently(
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
        _r, errors, _ = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "100.00", "pg-idem-1"),
                lambda s: _payment(s, "50.00", "pg-idem-2"),
            ],
        )
        assert not errors, errors
        assert _balance(session_factory) == Decimal("150.00")
        assert _count(session_factory, PaymentModel) == 2
        assert _count(session_factory, CashMovementModel) == 2

    def test_entrada_e_saida_simultaneas(self, session_factory):
        _r, errors, _ = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "100.00", "pg-idem-misto"),
                lambda s: _expense(s, "40.00", "despesa junto"),
            ],
        )
        assert not errors, errors
        assert _balance(session_factory) == Decimal("60.00")
        assert _count(session_factory, CashMovementModel) == 2

    def test_pagamento_e_despesa_simultaneos(self, session_factory):
        _r, errors, _ = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "70.00", "pg-idem-pd"),
                lambda s: _expense(s, "20.00", "despesa pd"),
            ],
        )
        assert not errors, errors
        movements = _movements(session_factory)
        assert len(movements) == 2
        assert Decimal(str(movements[-1].balance_after)) == Decimal("50.00")
        assert _balance(session_factory) == Decimal("50.00")

    def test_cancelamento_e_nova_despesa(self, session_factory):
        session = session_factory()
        try:
            original = _expense(session, "70.00", "despesa original")
            expense_id = original["expense"].id
        finally:
            session.close()

        def cancel(s):
            return CancelExpenseUseCase(
                SQLAlchemyExpenseRepository(s, TENANT),
                SQLAlchemyCashMovementRepository(s, TENANT),
                SQLAlchemyFinancialLedgerRepository(s, TENANT),
            ).execute(expense_id)

        _r, errors, _ = _run_concurrently(
            session_factory,
            [cancel, lambda s: _expense(s, "20.00", "despesa nova")],
        )
        assert not errors, errors
        assert _balance(session_factory) == Decimal("-20.00")
        types = [m.type for m in _movements(session_factory)]
        assert types.count("ADJUSTMENT") == 1

    def test_mesma_idempotency_key_simultanea(self, session_factory):
        _r, errors, _ = _run_concurrently(
            session_factory,
            [
                lambda s: _payment(s, "30.00", "pg-mesma-chave"),
                lambda s: _payment(s, "30.00", "pg-mesma-chave"),
            ],
        )
        assert not errors, errors
        assert _count(session_factory, PaymentModel) == 1
        assert _balance(session_factory) == Decimal("30.00")

    def test_falha_em_uma_operacao_nao_afeta_a_outra(self, session_factory):
        def invalid(s):
            return _expense(s, "-10.00", "despesa inválida")

        _r, errors, _ = _run_concurrently(
            session_factory,
            [invalid, lambda s: _expense(s, "25.00", "despesa válida")],
        )
        assert len(errors) == 1
        assert isinstance(errors[0], ValueError)
        assert _balance(session_factory) == Decimal("-25.00")
        assert _count(session_factory, CashMovementModel) == 1

    def test_tenants_diferentes_nao_se_bloqueiam_nem_misturam_saldo(self, session_factory):
        _r, errors, elapsed = _run_concurrently(
            session_factory,
            [
                lambda s: _expense(s, "100.00", "tenant A", TENANT),
                lambda s: _expense(s, "30.00", "tenant B", TENANT_B),
            ],
        )
        assert not errors, errors
        assert _balance(session_factory, TENANT) == Decimal("-100.00")
        assert _balance(session_factory, TENANT_B) == Decimal("-30.00")
        assert _count(session_factory, CashMovementModel, TENANT) == 1
        assert _count(session_factory, CashMovementModel, TENANT_B) == 1
        # Não é uma prova de tempo rígida; apenas detecta bloqueio global óbvio.
        assert elapsed < 30

    def test_lock_e_liberado_apos_rollback(self, session_factory):
        holder = session_factory()
        try:
            with cash_balance_lock(holder, TENANT):
                raise RuntimeError("força rollback")
        except RuntimeError:
            holder.rollback()
        finally:
            holder.close()

        other = session_factory()
        try:
            started = time.monotonic()
            with cash_balance_lock(other, TENANT):
                pass
            other.commit()
            assert time.monotonic() - started < 5
        finally:
            other.close()

    def test_lock_e_liberado_apos_commit(self, session_factory):
        holder = session_factory()
        try:
            with cash_balance_lock(holder, TENANT):
                holder.execute(text("SELECT 1"))
            holder.commit()
        finally:
            holder.close()

        other = session_factory()
        try:
            started = time.monotonic()
            with cash_balance_lock(other, TENANT):
                pass
            other.commit()
            assert time.monotonic() - started < 5
        finally:
            other.close()

    def test_ledger_e_movimentos_fecham(self, session_factory):
        session = session_factory()
        try:
            _expense(session, "15.00", "despesa ledger")
            _payment(session, "40.00", "pg-idem-ledger")
        finally:
            session.close()
        movements = _movements(session_factory)
        assert len(movements) == 2
        session = session_factory()
        try:
            ledger = (
                session.query(FinancialLedgerModel)
                .filter(FinancialLedgerModel.tenant_id == TENANT)
                .count()
            )
        finally:
            session.close()
        assert ledger >= 2
        assert _balance(session_factory) == Decimal("25.00")
