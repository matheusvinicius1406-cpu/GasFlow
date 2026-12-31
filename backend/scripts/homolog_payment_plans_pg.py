"""Homologação PostgreSQL descartável do plano de pagamento.

Executa CRUD, constraints (unique/FK/check), rollback e bloqueio concorrente
(SELECT FOR UPDATE) nas tabelas `payment_plans` e `payment_allocations`.

Uso:
    DATABASE_URL=postgresql+psycopg2://homolog:homolog@127.0.0.1:55432/gasflow_homolog \
        python scripts/homolog_payment_plans_pg.py

Não usar contra produção: o script recusa URLs sem "homolog" ou "127.0.0.1".
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.domain.payment.models import AllocationMethod, AllocationStatus, PaymentPlan, PaymentPlanStatus
from app.domain.payment.models import PaymentAllocation
from app.infrastructure.repositories.payment_model import (
    PaymentAllocationRecord,
    PaymentPlanRecord,
)
from app.infrastructure.repositories.payment_repository import (
    SQLAlchemyPaymentAllocationRepository,
    SQLAlchemyPaymentPlanRepository,
)

TENANT = "homolog-pg"


def _url() -> str:
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql") or ("127.0.0.1" not in url and "homolog" not in url):
        raise SystemExit("Use apenas um PostgreSQL descartável/local de homologação.")
    return url


def main() -> None:
    engine = create_engine(_url(), future=True)
    Session = sessionmaker(bind=engine, future=True, autoflush=False)
    order_codigo = f"HOM-{uuid.uuid4().hex[:8]}"

    # 1. CRUD plano + alocações
    with Session() as db:
        plan_repo = SQLAlchemyPaymentPlanRepository(db)
        alloc_repo = SQLAlchemyPaymentAllocationRepository(db)
        record = plan_repo.create(
            PaymentPlan(
                tenant_id=TENANT,
                order_codigo=order_codigo,
                pricing_plan="PIX_CREDITO_2X",
                installment_count=2,
                base_total_cents=Decimal("120.00"),
                total_due_cents=Decimal("130.00"),
                pricing_snapshot='{"total_due":"130.00"}',
                status=PaymentPlanStatus.PENDING,
            )
        )
        alloc_repo.create(
            PaymentAllocation(
                tenant_id=TENANT,
                plan_id=record.id,
                order_codigo=order_codigo,
                method=AllocationMethod.PIX,
                amount_cents=Decimal("50.00"),
                installments=1,
                status=AllocationStatus.PENDING,
            )
        )
        alloc_repo.create(
            PaymentAllocation(
                tenant_id=TENANT,
                plan_id=record.id,
                order_codigo=order_codigo,
                method=AllocationMethod.CARD,
                amount_cents=Decimal("80.00"),
                installments=2,
                status=AllocationStatus.PENDING_EXTERNAL_COLLECTION,
            )
        )
        total = (
            db.query(func.coalesce(func.sum(PaymentAllocationRecord.amount_cents), 0))
            .filter(PaymentAllocationRecord.plan_id == record.id)
            .scalar()
        )
        assert int(total) == 13000, total
        assert int(plan_repo.get_by_id(record.id).total_due_cents) == 13000
        print("CRUD_OK plan_id=", record.id, "sum_cents=", int(total))

    # 2. Unique (tenant_id, order_codigo)
    with Session() as db:
        try:
            SQLAlchemyPaymentPlanRepository(db).create(
                PaymentPlan(
                    tenant_id=TENANT,
                    order_codigo=order_codigo,
                    pricing_plan="PIX",
                    total_due_cents=Decimal("10.00"),
                    base_total_cents=Decimal("10.00"),
                    status=PaymentPlanStatus.PENDING,
                )
            )
        except IntegrityError:
            db.rollback()
            print("UNIQUE_OK")
        else:
            raise AssertionError("unique constraint não aplicada")

    # 3. FK plan_id inválido
    with Session() as db:
        try:
            SQLAlchemyPaymentAllocationRepository(db).create(
                PaymentAllocation(
                    tenant_id=TENANT,
                    plan_id="plano-inexistente",
                    order_codigo=order_codigo,
                    method=AllocationMethod.CASH,
                    amount_cents=Decimal("10.00"),
                    installments=1,
                    status=AllocationStatus.PENDING,
                )
            )
        except IntegrityError:
            db.rollback()
            print("FK_OK")
        else:
            raise AssertionError("foreign key não aplicada")

    # 4. Check constraint valor negativo (direto, sem conversão de Decimal)
    with Session() as db:
        plan_id = db.query(PaymentPlanRecord.id).filter(PaymentPlanRecord.tenant_id == TENANT).scalar()
        try:
            db.add(
                PaymentAllocationRecord(
                    id=str(uuid.uuid4()),
                    tenant_id=TENANT,
                    plan_id=plan_id,
                    order_codigo=order_codigo,
                    method="CASH",
                    amount_cents=-1,
                    installments=1,
                    status="PENDING",
                    created_at=datetime.utcnow(),
                )
            )
            db.commit()
        except IntegrityError:
            db.rollback()
            print("CHECK_OK")
        else:
            raise AssertionError("check constraint não aplicada")

    # 5. Rollback
    with Session() as db:
        try:
            plan_id = db.query(PaymentPlanRecord.id).filter(PaymentPlanRecord.tenant_id == TENANT).scalar()
            db.add(
                PaymentAllocationRecord(
                    id=str(uuid.uuid4()),
                    tenant_id=TENANT,
                    plan_id=plan_id,
                    order_codigo=order_codigo,
                    method="CASH",
                    amount_cents=100,
                    installments=1,
                    status="PENDING",
                    created_at=datetime.utcnow(),
                )
            )
            db.flush()
            raise RuntimeError("rollback proposital")
        except RuntimeError:
            db.rollback()
    with Session() as db:
        count = (
            db.query(PaymentAllocationRecord)
            .filter(PaymentAllocationRecord.order_codigo == order_codigo)
            .count()
        )
        assert count == 2, count
        print("ROLLBACK_OK count=", count)

    # 6. Concorrência: SELECT FOR UPDATE serializa a confirmação
    with Session() as db:
        target = (
            db.query(PaymentAllocationRecord)
            .filter(
                PaymentAllocationRecord.order_codigo == order_codigo,
                PaymentAllocationRecord.method == "CARD",
            )
            .first()
        )
        target_id = target.id

    results: dict[str, float] = {}

    def worker(idx: int, delay: float, hold: float) -> None:
        time.sleep(delay)
        with Session() as db:
            start = time.monotonic()
            row = (
                db.query(PaymentAllocationRecord)
                .filter(PaymentAllocationRecord.id == target_id)
                .with_for_update()
                .first()
            )
            results[f"wait_{idx}"] = time.monotonic() - start
            results[f"status_{idx}"] = row.status
            if idx == 1:
                row.status = "CONFIRMED"
            time.sleep(hold)
            db.commit()

    t1 = threading.Thread(target=worker, args=(1, 0.0, 0.35))
    t2 = threading.Thread(target=worker, args=(2, 0.10, 0.0))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert results["wait_2"] >= 0.2, results
    assert results["status_1"] == "PENDING_EXTERNAL_COLLECTION", results
    assert results["status_2"] == "CONFIRMED", results
    print("CONCURRENCY_OK", results)

    # Limpeza dos dados do tenant de homologação
    with Session() as db:
        db.query(PaymentAllocationRecord).filter(PaymentAllocationRecord.tenant_id == TENANT).delete()
        db.query(PaymentPlanRecord).filter(PaymentPlanRecord.tenant_id == TENANT).delete()
        db.commit()
    engine.dispose()
    print("HOMOLOG_PG_OK")


if __name__ == "__main__":
    main()
