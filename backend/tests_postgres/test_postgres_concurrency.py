"""Homologação PostgreSQL descartável — concorrência, idempotência e rollback.

Requer schema criado por `alembic upgrade head` no banco apontado por
GASFLOW_PG_TEST_URL. Todos os dados são sintéticos (tenant e produtos únicos
por teste).
"""

from __future__ import annotations

import os
import threading
import uuid
from typing import Any, Callable, List

import pytest

if not os.environ.get("GASFLOW_PG_TEST_URL", "").strip():
    pytest.skip(
        "GASFLOW_PG_TEST_URL não definido — homologação PostgreSQL ignorada",
        allow_module_level=True,
    )

from sqlalchemy import text  # noqa: E402

from app.domain.inventory.stock_movement import MovementType
from app.domain.security.models import SystemRole, TenantContext
from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord
from app.infrastructure.repositories.delivery_persistence_repository import (
    SQLAlchemyDeliveryPersistenceRepository,
)
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockMovementModel,
    StockReservationModel,
    StockReturnModel,
)
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.product_model import ProductModel
from app.presentation.api.catalog.stock_control import (
    ReturnCreate,
    ReturnInspect,
    create_return as create_return_endpoint,
    inspect_return as inspect_return_endpoint,
)


def _tenant() -> str:
    return f"pg_{uuid.uuid4().hex[:10]}"


def _code() -> str:
    return f"PG{uuid.uuid4().hex[:8].upper()}"


def _run_concurrently(funcs: List[Callable[[], Any]]) -> List[Any]:
    results: List[Any] = [None] * len(funcs)
    barrier = threading.Barrier(len(funcs))

    def worker(idx: int, fn: Callable[[], Any]) -> None:
        barrier.wait()
        try:
            results[idx] = ("ok", fn())
        except Exception as exc:  # noqa: BLE001 — registra o resultado da corrida
            results[idx] = ("err", exc)

    threads = [threading.Thread(target=worker, args=(i, f)) for i, f in enumerate(funcs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def _seed_product(tenant: str, code: str, stock: int = 0) -> None:
    db = SessionLocal()
    try:
        db.add(
            ProductModel(
                tenant_id=tenant,
                codigo=code,
                nome=f"Produto PG {code}",
                tipo="GAS",
                preco=120.0,
                estoque=0,
            )
        )
        db.add(
            InventoryModel(
                tenant_id=tenant,
                product_codigo=code,
                quantity=stock,
                quantity_full=stock,
                quantity_empty=0,
                reserved_quantity=0,
                in_transit_quantity=0,
                pending_inspection_quantity=0,
            )
        )
        db.commit()
    finally:
        db.close()


def _seed_order(tenant: str, code: str, quantity: int) -> str:
    order_codigo = f"OR{uuid.uuid4().hex[:10]}"
    db = SessionLocal()
    try:
        db.add(
            OrderModel(
                tenant_id=tenant,
                codigo=order_codigo,
                client_codigo="CLI001",
                address_snapshot="Rua Teste, 1",
                status="PENDING",
                total=120 * quantity,
            )
        )
        db.add(
            OrderItemModel(
                tenant_id=tenant,
                order_codigo=order_codigo,
                product_codigo=code,
                product_nome="Gás P13",
                quantity=quantity,
                unit_price=120,
                subtotal=120 * quantity,
            )
        )
        db.commit()
    finally:
        db.close()
    return order_codigo


def _seed_delivery(tenant: str, order_codigo: str, status: str = "FAILED") -> str:
    delivery_id = f"dl-{uuid.uuid4().hex[:10]}"
    db = SessionLocal()
    try:
        db.add(
            DeliveryRecord(
                tenant_id=tenant,
                delivery_id=delivery_id,
                order_id=order_codigo,
                status=status,
            )
        )
        db.commit()
    finally:
        db.close()
    return delivery_id


def _inv(tenant: str, code: str) -> InventoryModel:
    db = SessionLocal()
    try:
        return (
            db.query(InventoryModel)
            .filter(InventoryModel.tenant_id == tenant, InventoryModel.product_codigo == code)
            .one()
        )
    finally:
        db.close()


def _ctx(tenant: str) -> TenantContext:
    return TenantContext(
        user_id="pg-admin",
        tenant_id=tenant,
        role=SystemRole.ADMIN,
        permissions={"admin.*", "inventory.return_inspect"},
    )


# ── 1. Duas reservas disputando a última unidade ────────


def test_duas_reservas_disputando_ultima_unidade():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=1)
    o1 = _seed_order(tenant, code, 1)
    o2 = _seed_order(tenant, code, 1)

    def reserve(order: str) -> Any:
        db = SessionLocal()
        try:
            return SQLAlchemyInventoryRepository(db, tenant).reserve_order_stock(order, {code: 1})
        finally:
            db.close()

    results = _run_concurrently([lambda: reserve(o1), lambda: reserve(o2)])
    oks = [r for r in results if r[0] == "ok"]
    errs = [r for r in results if r[0] == "err"]
    assert len(oks) == 1, results
    assert len(errs) == 1, results

    inv = _inv(tenant, code)
    assert inv.quantity == 1
    assert inv.reserved_quantity == 1
    db = SessionLocal()
    try:
        reserved = (
            db.query(StockReservationModel)
            .filter(
                StockReservationModel.tenant_id == tenant,
                StockReservationModel.product_codigo == code,
                StockReservationModel.status == "RESERVED",
            )
            .all()
        )
        assert len(reserved) == 1
    finally:
        db.close()


# ── 2. Dois abastecimentos simultâneos ──────────────────


def test_dois_abastecimentos_simultaneos_somam_sem_perda():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=5)

    def add(idx: int) -> Any:
        db = SessionLocal()
        try:
            return SQLAlchemyInventoryRepository(db, tenant).add_stock_atomic(
                code, 5, reason=f"abastecimento {idx}", created_by=f"admin-{idx}"
            )
        finally:
            db.close()

    results = _run_concurrently([lambda: add(1), lambda: add(2)])
    assert all(r[0] == "ok" for r in results), results
    inv = _inv(tenant, code)
    assert inv.quantity == 15
    db = SessionLocal()
    try:
        entries = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.product_codigo == code,
                StockMovementModel.type == MovementType.ENTRY.value,
            )
            .all()
        )
        assert len(entries) == 2
        assert sum(m.quantity for m in entries) == 10
    finally:
        db.close()


# ── 3. Abastecimento e ajuste de estoque simultâneos ────


def test_ajuste_durante_reserva_mantem_invariante():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=5)
    o1 = _seed_order(tenant, code, 3)
    db = SessionLocal()
    try:
        SQLAlchemyInventoryRepository(db, tenant).reserve_order_stock(o1, {code: 3})
    finally:
        db.close()

    def adjust() -> Any:
        db = SessionLocal()
        try:
            return SQLAlchemyInventoryRepository(db, tenant).adjust_stock_atomic(
                code, 2, reason="ajuste concorrente"
            )
        finally:
            db.close()

    def reserve() -> Any:
        db = SessionLocal()
        try:
            o2 = _seed_order(tenant, code, 1)
            return SQLAlchemyInventoryRepository(db, tenant).reserve_order_stock(o2, {code: 1})
        finally:
            db.close()

    results = _run_concurrently([adjust, reserve])
    # Ajuste abaixo do reservado deve falhar; reserva de 1 cabe no disponível (2).
    statuses = [r[0] for r in results]
    assert statuses[0] == "err", results
    inv = _inv(tenant, code)
    assert inv.quantity == 5
    assert inv.quantity >= inv.reserved_quantity
    assert inv.reserved_quantity == 4


# ── 4. Despacho concorrente do mesmo pedido ─────────────


def test_despacho_concorrente_nao_duplica_transito():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=5)
    order = _seed_order(tenant, code, 2)
    delivery_id = _seed_delivery(tenant, order, status="EN_ROUTE")
    db = SessionLocal()
    try:
        SQLAlchemyInventoryRepository(db, tenant).reserve_order_stock(order, {code: 2})
    finally:
        db.close()

    def dispatch() -> Any:
        db = SessionLocal()
        try:
            return SQLAlchemyInventoryRepository(db, tenant).dispatch_order_stock(
                order, delivery_id, {code: 2}, attempt=1, commit=True
            )
        finally:
            db.close()

    results = _run_concurrently([dispatch, dispatch])
    assert any(r[0] == "ok" for r in results), results
    inv = _inv(tenant, code)
    assert inv.quantity == 3
    assert inv.in_transit_quantity == 2
    assert inv.reserved_quantity == 0
    db = SessionLocal()
    try:
        dispatches = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.product_codigo == code,
                StockMovementModel.type == MovementType.DISPATCH.value,
            )
            .all()
        )
        assert len(dispatches) == 1
    finally:
        db.close()


# ── 5. Conclusão de entrega repetida ────────────────────


def test_conclusao_repetida_finaliza_transito_uma_vez():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=5)
    order = _seed_order(tenant, code, 2)
    delivery_id = _seed_delivery(tenant, order, status="EN_ROUTE")
    db = SessionLocal()
    try:
        repo = SQLAlchemyInventoryRepository(db, tenant)
        repo.reserve_order_stock(order, {code: 2})
        repo.dispatch_order_stock(order, delivery_id, {code: 2}, attempt=1)
    finally:
        db.close()

    def finish() -> Any:
        db = SessionLocal()
        try:
            return SQLAlchemyInventoryRepository(db, tenant).finalize_transit_stock(
                order, delivery_id, {code: 2}, attempt=1, commit=True
            )
        finally:
            db.close()

    results = _run_concurrently([finish, finish])
    assert any(r[0] == "ok" for r in results), results
    inv = _inv(tenant, code)
    assert inv.quantity == 3
    assert inv.in_transit_quantity == 0
    assert inv.quantity_empty == 2
    assert inv.pending_inspection_quantity == 0
    db = SessionLocal()
    try:
        sales = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id == delivery_id,
                StockMovementModel.product_codigo == code,
                StockMovementModel.type == MovementType.SALE.value,
            )
            .all()
        )
        assert len(sales) == 1
    finally:
        db.close()


# ── 6. Devolução duplicada (retorno físico concorrente) ─


def _dispatched_failed(tenant: str, code: str, order: str, delivery_id: str, qty: int) -> None:
    db = SessionLocal()
    try:
        repo = SQLAlchemyInventoryRepository(db, tenant)
        repo.reserve_order_stock(order, {code: qty})
        repo.dispatch_order_stock(order, delivery_id, {code: qty}, attempt=1)
    finally:
        db.close()


def test_retorno_fisico_duplicado_nao_duplica_pendencia():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=5)
    order = _seed_order(tenant, code, 3)
    delivery_id = _seed_delivery(tenant, order, status="FAILED")
    _dispatched_failed(tenant, code, order, delivery_id, 3)

    def ret() -> Any:
        db = SessionLocal()
        try:
            return create_return_endpoint(
                ReturnCreate(product_codigo=code, quantity=3, delivery_id=delivery_id),
                db=db,
                ctx=_ctx(tenant),
            )
        finally:
            db.close()

    results = _run_concurrently([ret, ret])
    oks = [r for r in results if r[0] == "ok"]
    errs = [r for r in results if r[0] == "err"]
    assert len(oks) == 1, results
    assert len(errs) == 1, results
    inv = _inv(tenant, code)
    assert inv.quantity == 2
    assert inv.in_transit_quantity == 0
    assert inv.pending_inspection_quantity == 3
    db = SessionLocal()
    try:
        rows = (
            db.query(StockReturnModel)
            .filter(StockReturnModel.tenant_id == tenant, StockReturnModel.delivery_id == delivery_id)
            .all()
        )
        assert len(rows) == 1
    finally:
        db.close()


# ── 7. Aprovação e rejeição concorrentes ────────────────


def test_aprovacao_e_rejeicao_concorrentes_decidem_uma_so():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=5)
    order = _seed_order(tenant, code, 2)
    delivery_id = _seed_delivery(tenant, order, status="FAILED")
    _dispatched_failed(tenant, code, order, delivery_id, 2)

    db = SessionLocal()
    try:
        created = create_return_endpoint(
            ReturnCreate(product_codigo=code, quantity=2, delivery_id=delivery_id),
            db=db,
            ctx=_ctx(tenant),
        )
        return_id = created["id"]
    finally:
        db.close()

    def inspect(decision: str) -> Any:
        db = SessionLocal()
        try:
            return inspect_return_endpoint(
                return_id,
                ReturnInspect(decision=decision, reason="teste" if decision == "REJECTED" else None),
                db=db,
                ctx=_ctx(tenant),
            )
        finally:
            db.close()

    results = _run_concurrently(
        [lambda: inspect("APPROVED"), lambda: inspect("REJECTED")]
    )
    oks = [r for r in results if r[0] == "ok"]
    errs = [r for r in results if r[0] == "err"]
    assert len(oks) == 1, results
    assert len(errs) == 1, results
    db = SessionLocal()
    try:
        row = db.query(StockReturnModel).filter(StockReturnModel.id == return_id).one()
        assert row.status in ("APPROVED", "REJECTED")
        inv = (
            db.query(InventoryModel)
            .filter(InventoryModel.tenant_id == tenant, InventoryModel.product_codigo == code)
            .one()
        )
        assert inv.pending_inspection_quantity == 0
        if row.status == "APPROVED":
            assert inv.quantity == 5
        else:
            assert inv.quantity == 3
        movements = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "STOCK_RETURN",
                StockMovementModel.reference_id == str(return_id),
                StockMovementModel.type.in_(
                    [MovementType.RETURN_APPROVED.value, MovementType.RETURN_REJECTED.value]
                ),
            )
            .all()
        )
        assert len(movements) == 1
    finally:
        db.close()


# ── 8. Rollback após falha de transação ─────────────────


def test_rollback_apos_falha_de_transacao_no_despacho():
    tenant = _tenant()
    good = _code()
    bad = _code()
    _seed_product(tenant, good, stock=5)
    _seed_product(tenant, bad, stock=1)  # insuficiente para 2
    order = _seed_order(tenant, good, 2)
    delivery_id = _seed_delivery(tenant, order, status="EN_ROUTE")
    db = SessionLocal()
    try:
        SQLAlchemyInventoryRepository(db, tenant).reserve_order_stock(order, {good: 2})
    finally:
        db.close()

    db = SessionLocal()
    try:
        with pytest.raises(ValueError):
            SQLAlchemyInventoryRepository(db, tenant).dispatch_order_stock(
                order, delivery_id, {good: 2, bad: 2}, attempt=1, commit=True
            )
    finally:
        db.close()

    inv_good = _inv(tenant, good)
    inv_bad = _inv(tenant, bad)
    assert inv_good.quantity == 5
    assert inv_good.in_transit_quantity == 0
    assert inv_good.reserved_quantity == 2
    assert inv_bad.quantity == 1
    assert inv_bad.in_transit_quantity == 0
    db = SessionLocal()
    try:
        count = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id == f"{delivery_id}:dispatch:1",
            )
            .count()
        )
        assert count == 0
        # Nenhuma conexão ficou em transação abortada (estado limpo para o pool).
        db.execute(text("SELECT 1"))
    finally:
        db.close()


# ── 9. Conferência × abastecimento simultâneos ──────────


def test_conferencia_e_abastecimento_simultaneos_sem_perda():
    from app.presentation.api.catalog.stock_control import (
        ConferenceConfirm,
        ConferenceCreate,
        ConferenceItemIn,
        confirm_conference,
        create_conference,
    )

    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=10)
    db = SessionLocal()
    try:
        conf = create_conference(
            ConferenceCreate(
                kind="CLOSING", items=[ConferenceItemIn(product_codigo=code, physical_quantity=9)]
            ),
            db=db,
            ctx=_ctx(tenant),
        )
        conf_id = conf["id"]
    finally:
        db.close()

    def confirm() -> Any:
        db = SessionLocal()
        try:
            return confirm_conference(
                conf_id,
                ConferenceConfirm(item_reasons={code: "divergência"}),
                db=db,
                ctx=_ctx(tenant),
            )
        finally:
            db.close()

    def add() -> Any:
        db = SessionLocal()
        try:
            return SQLAlchemyInventoryRepository(db, tenant).add_stock_atomic(
                code, 5, reason="abastecimento concorrente"
            )
        finally:
            db.close()

    results = _run_concurrently([confirm, add])
    # Add sempre ok. Conference: ou aplica antes (9 + 5 = 14) ou bloqueia com 409.
    assert results[1][0] == "ok", results
    inv = _inv(tenant, code)
    if results[0][0] == "ok":
        assert inv.quantity == 14
    else:
        assert "409" in str(results[0][1]) or getattr(results[0][1], "status_code", None) == 409
        assert inv.quantity == 15


# ── 10. Falha pós-despacho permanece em trânsito no PG


def test_falha_pos_despacho_persiste_transito_sem_vendavel():
    tenant = _tenant()
    code = _code()
    _seed_product(tenant, code, stock=4)
    order = _seed_order(tenant, code, 2)

    db = SessionLocal()
    try:
        SQLAlchemyInventoryRepository(db, tenant).reserve_order_stock(order, {code: 2})
        drepo = SQLAlchemyDeliveryPersistenceRepository(db, tenant)
        delivery = drepo.create_delivery(f"dl-{uuid.uuid4().hex[:8]}", order, customer_name="C")
        assigned = drepo.assign_delivery(delivery.delivery_id, "drv-pg", None, delivery.version)
        assert assigned is not None
        started = drepo.start_delivery(delivery.delivery_id, assigned.version, "drv-pg")
        assert started is not None
        failed = drepo.fail_delivery(delivery.delivery_id, started.version, reason="OTHER")
        assert failed is not None and failed.status == "FAILED"
        delivery_id = delivery.delivery_id
    finally:
        db.close()

    inv = _inv(tenant, code)
    assert inv.quantity == 2
    assert inv.in_transit_quantity == 2
    assert inv.pending_inspection_quantity == 0
    db = SessionLocal()
    try:
        res = (
            db.query(StockReservationModel)
            .filter(StockReservationModel.tenant_id == tenant, StockReservationModel.order_codigo == order)
            .one()
        )
        assert res.status == "DISPATCHED"
        assert (
            db.query(StockMovementModel)
            .filter(StockMovementModel.product_codigo == code, StockMovementModel.type == "TRANSIT_RETURN")
            .count()
            == 0
        )
    finally:
        db.close()

    # Retorno físico registrado via endpoint move trânsito → inspeção.
    db = SessionLocal()
    try:
        created = create_return_endpoint(
            ReturnCreate(product_codigo=code, quantity=2, delivery_id=delivery_id),
            db=db,
            ctx=_ctx(tenant),
        )
        assert created["status"] == "PENDING_INSPECTION"
    finally:
        db.close()
    inv = _inv(tenant, code)
    assert inv.quantity == 2
    assert inv.in_transit_quantity == 0
    assert inv.pending_inspection_quantity == 2
