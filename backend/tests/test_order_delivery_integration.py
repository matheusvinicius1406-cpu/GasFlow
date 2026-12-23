"""Integração pedido ↔ entrega ↔ reserva de estoque ↔ eventos.

Cobre o fluxo crítico da operação:
- pedido reserva estoque (RESERVED) e a entrega DELIVERED converte a
  reserva em baixa física (CONVERTED) e sincroniza o status do pedido;
- cancelamento da entrega antes da baixa libera a reserva e cancela o
  pedido; cancelamento pós-DELIVERED reverte a baixa (RETURN) e marca a
  reserva RELEASED;
- falha de estoque na conclusão da entrega desfaz TUDO na mesma
  transação (entrega continua ARRIVED, pedido não vira DELIVERED, sem
  movimento SALE);
- eventos ORDER_UPDATED são publicados uma única vez após o commit,
  somente quando o status do pedido realmente muda.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.domain.events.event_bus import EventType, get_event_bus
from app.infrastructure.database.base import Base
from app.infrastructure.repositories.delivery_persistence_repository import (
    SQLAlchemyDeliveryPersistenceRepository,
)
from app.infrastructure.repositories.financial_models import FinancialLedgerModel, ReceivableModel
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockMovementModel,
    StockReservationModel,
)
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.product_model import ProductModel


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    get_event_bus().clear_history()
    yield session
    session.close()
    engine.dispose()
    get_event_bus().clear_history()


def _seed_scenario(
    db,
    *,
    order_codigo: str,
    product_codigo: str = "P00001",
    quantity: int = 3,
    stock: int = 10,
    order_status: str = "PENDING",
    reserve: bool = True,
    order_total: float = 0,
) -> None:
    db.add(
        OrderModel(
            tenant_id="default",
            codigo=order_codigo,
            client_codigo="CLI001",
            address_snapshot="Rua A, 1",
            status=order_status,
            total=order_total,
        )
    )
    db.add(
        ProductModel(
            tenant_id="default",
            codigo=product_codigo,
            nome="GLP P13",
            tipo="GAS",
            preco=100.0,
            estoque=stock,
        )
    )
    db.add(
        InventoryModel(
            tenant_id="default",
            product_codigo=product_codigo,
            quantity=stock,
            quantity_full=stock,
            quantity_empty=0,
            reserved_quantity=0,
        )
    )
    db.add(
        OrderItemModel(
            tenant_id="default",
            order_codigo=order_codigo,
            product_codigo=product_codigo,
            product_nome="GLP P13",
            quantity=quantity,
            unit_price=100,
            subtotal=100 * quantity,
        )
    )
    db.commit()
    if reserve:
        SQLAlchemyInventoryRepository(db, "default").reserve_order_stock(
            order_codigo, {product_codigo: quantity}
        )


def _order(db, codigo: str) -> OrderModel:
    return (
        db.query(OrderModel)
        .filter(OrderModel.tenant_id == "default", OrderModel.codigo == codigo)
        .one()
    )


def _inv(db, codigo: str = "P00001") -> InventoryModel:
    return (
        db.query(InventoryModel)
        .filter(InventoryModel.tenant_id == "default", InventoryModel.product_codigo == codigo)
        .one()
    )


def _reservation(db, order_codigo: str, product_codigo: str = "P00001") -> StockReservationModel:
    return (
        db.query(StockReservationModel)
        .filter(
            StockReservationModel.tenant_id == "default",
            StockReservationModel.order_codigo == order_codigo,
            StockReservationModel.product_codigo == product_codigo,
        )
        .one()
    )


def _movements(db, *, type_: str, delivery_id: str) -> list[StockMovementModel]:
    return (
        db.query(StockMovementModel)
        .filter(
            StockMovementModel.type == type_,
            StockMovementModel.reference_type == "DELIVERY",
            StockMovementModel.reference_id == delivery_id,
        )
        .all()
    )


def _create_delivery(db, order_codigo: str, delivery_id: str = "d-1"):
    repo = SQLAlchemyDeliveryPersistenceRepository(db, "default")
    delivery = repo.create_delivery(delivery_id, order_codigo, customer_name="Cliente")
    return repo, delivery


def _drive_to_arrived(db, repo, delivery):
    assigned = repo.assign_delivery(delivery.delivery_id, "drv-1", None, delivery.version)
    assert assigned is not None
    started = repo.start_delivery(delivery.delivery_id, assigned.version, "drv-1")
    assert started is not None and started.status == "EN_ROUTE"
    arrived = repo.arrive_delivery(delivery.delivery_id, started.version)
    assert arrived is not None and arrived.status == "ARRIVED"
    return arrived


class TestDeliveryOrderIntegration:
    def test_entrega_delivered_converte_reserva_e_sincroniza_pedido(self, db):
        _seed_scenario(db, order_codigo="000100", quantity=3, stock=10, order_total=300)
        repo, delivery = _create_delivery(db, "000100")
        arrived = _drive_to_arrived(db, repo, delivery)

        # EN_ROUTE sincronizou PENDING -> DELIVERING e é o despacho físico:
        # a reserva vira trânsito (saiu do depósito, não duplica).
        assert _order(db, "000100").status == "DELIVERING"
        assert _inv(db).reserved_quantity == 0
        assert _inv(db).in_transit_quantity == 3
        assert _inv(db).quantity == 7
        assert _reservation(db, "000100").status == "DISPATCHED"
        dispatch = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.type == "DISPATCH",
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id == "d-1:dispatch:1",
            )
            .all()
        )
        assert len(dispatch) == 1
        assert dispatch[0].quantity_full_delta == -3

        completed = repo.complete_delivery("d-1", arrived.version)
        assert completed is not None and completed.status == "DELIVERED"

        # Pedido sincronizado
        assert _order(db, "000100").status == "DELIVERED"

        # Financeiro: entrega materializa o recebível (mesmo sem CONFIRMED)
        receivable = (
            db.query(ReceivableModel)
            .filter(
                ReceivableModel.tenant_id == "default",
                ReceivableModel.order_codigo == "000100",
            )
            .one()
        )
        assert receivable.status == "OPEN"
        assert str(receivable.original_amount) == "300.00"
        ledger = (
            db.query(FinancialLedgerModel)
            .filter(
                FinancialLedgerModel.tenant_id == "default",
                FinancialLedgerModel.reference_type == "RECEIVABLE",
                FinancialLedgerModel.reference_id == str(receivable.id),
            )
            .all()
        )
        assert [entry.event_type for entry in ledger] == ["RECEIVABLE_CREATED"]

        # Reserva convertida em baixa física; trânsito finalizado sem duplicar
        inv = _inv(db)
        assert (inv.quantity, inv.quantity_full, inv.quantity_empty) == (7, 7, 3)
        assert inv.reserved_quantity == 0
        assert inv.in_transit_quantity == 0
        assert _reservation(db, "000100").status == "CONVERTED"

        sales = _movements(db, type_="SALE", delivery_id="d-1")
        assert len(sales) == 1
        assert sales[0].quantity_full_delta == 0
        assert sales[0].quantity_empty_delta == 3

        # Eventos de pedido: DELIVERING no início e DELIVERED na conclusão
        order_events = [
            e
            for e in get_event_bus().get_history(EventType.ORDER_UPDATED, limit=50)
            if e.aggregate_id == "000100"
        ]
        assert [e.data["status"] for e in order_events] == ["DELIVERING", "DELIVERED"]
        assert order_events[-1].data["delivery_id"] == "d-1"
        assert order_events[-1].data["source"] == "delivery_sync"

    def test_cancelar_entrega_antes_da_baixa_libera_reserva_e_cancela_pedido(self, db):
        _seed_scenario(db, order_codigo="000101", quantity=2, stock=10)
        repo, delivery = _create_delivery(db, "000101")

        cancelled = repo.cancel_delivery("d-1", delivery.version)
        assert cancelled is not None and cancelled.status == "CANCELLED"

        assert _order(db, "000101").status == "CANCELLED"
        inv = _inv(db)
        assert (inv.quantity, inv.quantity_full, inv.quantity_empty) == (10, 10, 0)
        assert inv.reserved_quantity == 0
        assert _reservation(db, "000101").status == "RELEASED"
        assert _movements(db, type_="SALE", delivery_id="d-1") == []

        order_events = [
            e
            for e in get_event_bus().get_history(EventType.ORDER_UPDATED, limit=50)
            if e.aggregate_id == "000101"
        ]
        assert [e.data["status"] for e in order_events] == ["CANCELLED"]

    def test_cancelar_entrega_pos_delivered_reverte_baixa_e_marca_reserva_released(self, db):
        _seed_scenario(db, order_codigo="000102", quantity=4, stock=10)
        repo, delivery = _create_delivery(db, "000102")
        arrived = _drive_to_arrived(db, repo, delivery)
        completed = repo.complete_delivery("d-1", arrived.version)
        assert completed is not None
        assert _reservation(db, "000102").status == "CONVERTED"

        cancelled = repo.cancel_delivery("d-1", completed.version)
        assert cancelled is not None and cancelled.status == "CANCELLED"

        assert _order(db, "000102").status == "CANCELLED"
        inv = _inv(db)
        assert (inv.quantity, inv.quantity_full, inv.quantity_empty) == (10, 10, 0)
        assert inv.reserved_quantity == 0
        assert _reservation(db, "000102").status == "RELEASED"

        returns = _movements(db, type_="RETURN", delivery_id="d-1")
        assert len(returns) == 1
        assert returns[0].quantity_full_delta == 4
        assert returns[0].quantity_empty_delta == -4

    def test_falha_de_estoque_na_entrega_faz_rollback_transacional(self, db):
        # Sem reserva (fluxo legado) e saldo insuficiente para o item.
        _seed_scenario(db, order_codigo="000103", quantity=5, stock=2, reserve=False)
        repo, delivery = _create_delivery(db, "000103")
        arrived = _drive_to_arrived(db, repo, delivery)
        assert _order(db, "000103").status == "DELIVERING"

        events_before = len(get_event_bus().get_history(EventType.ORDER_UPDATED, limit=50))
        with pytest.raises(ValueError, match="Estoque insuficiente"):
            repo.complete_delivery("d-1", arrived.version)

        db.expire_all()
        # Nada da transição foi persistido
        persisted_delivery = repo.get_delivery("d-1")
        assert persisted_delivery is not None
        assert persisted_delivery.status == "ARRIVED"
        assert persisted_delivery.version == arrived.version
        assert _order(db, "000103").status == "DELIVERING"
        inv = _inv(db)
        assert (inv.quantity, inv.quantity_full, inv.quantity_empty) == (2, 2, 0)
        assert _movements(db, type_="SALE", delivery_id="d-1") == []
        events_after = len(get_event_bus().get_history(EventType.ORDER_UPDATED, limit=50))
        assert events_after == events_before

    def test_reserva_inconsistente_bloqueia_entrega_com_rollback(self, db):
        _seed_scenario(db, order_codigo="000104", quantity=3, stock=10)
        repo, delivery = _create_delivery(db, "000104")
        arrived = _drive_to_arrived(db, repo, delivery)

        # Simula reserva já consumida por outro fluxo antes da entrega
        _reservation(db, "000104").status = "RELEASED"
        db.commit()

        with pytest.raises(ValueError, match="não é possível entregar"):
            repo.complete_delivery("d-1", arrived.version)

        db.expire_all()
        assert repo.get_delivery("d-1").status == "ARRIVED"
        assert _order(db, "000104").status == "DELIVERING"
        # O despacho (EN_ROUTE) já retirou do depósito; o rollback do complete
        # mantém o trânsito e não cria SALE.
        inv = _inv(db)
        assert inv.quantity == 7
        assert inv.in_transit_quantity == 3
        assert _movements(db, type_="SALE", delivery_id="d-1") == []

    def test_pedido_cancelado_nao_pode_ser_entregue(self, db):
        _seed_scenario(db, order_codigo="000105", quantity=2, stock=10, order_status="CANCELLED")
        repo, delivery = _create_delivery(db, "000105")
        arrived = _drive_to_arrived(db, repo, delivery)
        # Start em pedido cancelado não mexe no status do pedido
        assert _order(db, "000105").status == "CANCELLED"

        with pytest.raises(ValueError, match="cancelado"):
            repo.complete_delivery("d-1", arrived.version)

        db.expire_all()
        assert repo.get_delivery("d-1").status == "ARRIVED"
        assert _order(db, "000105").status == "CANCELLED"
        assert _inv(db).quantity == 10
        assert _movements(db, type_="SALE", delivery_id="d-1") == []


class TestDeliveryFinancialConsistency:
    def _receivable(self, db, order_codigo):
        receivable = (
            db.query(ReceivableModel)
            .filter(
                ReceivableModel.tenant_id == "default",
                ReceivableModel.order_codigo == order_codigo,
            )
            .one()
        )
        return receivable

    def test_cancelamento_pos_entrega_cancela_recebivel_em_aberto(self, db):
        _seed_scenario(db, order_codigo="000110", quantity=2, stock=10, order_total=200)
        repo, delivery = _create_delivery(db, "000110")
        arrived = _drive_to_arrived(db, repo, delivery)
        completed = repo.complete_delivery("d-1", arrived.version)
        assert completed is not None
        receivable = self._receivable(db, "000110")
        assert receivable.status == "OPEN"
        assert str(receivable.paid_amount) == "0.00"

        cancelled = repo.cancel_delivery("d-1", completed.version)
        assert cancelled is not None and cancelled.status == "CANCELLED"
        db.expire_all()
        assert _order(db, "000110").status == "CANCELLED"
        receivable = self._receivable(db, "000110")
        assert receivable.status == "CANCELLED"
        assert receivable.settled_at is not None
        # Estoque também foi revertido (nenhuma inconsistência parcial)
        inv = _inv(db)
        assert (inv.quantity, inv.quantity_full, inv.quantity_empty) == (10, 10, 0)

    def test_cancelamento_pos_entrega_com_pagamento_e_bloqueado_com_rollback(self, db):
        _seed_scenario(db, order_codigo="000111", quantity=2, stock=10, order_total=200)
        repo, delivery = _create_delivery(db, "000111")
        arrived = _drive_to_arrived(db, repo, delivery)
        completed = repo.complete_delivery("d-1", arrived.version)
        assert completed is not None
        receivable = self._receivable(db, "000111")
        receivable.paid_amount = receivable.original_amount
        receivable.status = "PAID"
        db.commit()

        with pytest.raises(ValueError, match="pagamento registrado"):
            repo.cancel_delivery("d-1", completed.version)

        db.expire_all()
        assert repo.get_delivery("d-1").status == "DELIVERED"
        assert _order(db, "000111").status == "DELIVERED"
        assert self._receivable(db, "000111").status == "PAID"
        inv = _inv(db)
        assert (inv.quantity, inv.quantity_full, inv.quantity_empty) == (8, 8, 2)
