"""P0 — Ciclo FAILED → trânsito → retorno físico → inspeção.

Regra: FAILED não devolve produto ao vendável. Falha antes do despacho só
libera a reserva. Falha depois do despacho mantém a quantidade em
in_transit_quantity; o retorno físico registrado move trânsito →
pending_inspection_quantity; só a aprovação autorizada devolve ao vendável.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.infrastructure.database.base import Base
from app.infrastructure.repositories.delivery_persistence_repository import (
    SQLAlchemyDeliveryPersistenceRepository,
)
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockMovementModel,
    StockReservationModel,
)
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.product_model import ProductModel


# ── Repository-level (in-memory SQLite) ─────────────────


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
    yield session
    session.close()
    engine.dispose()


def _seed(db, order_codigo: str, quantity: int = 3, stock: int = 10) -> None:
    db.add(
        OrderModel(
            tenant_id="default",
            codigo=order_codigo,
            client_codigo="CLI001",
            address_snapshot="Rua A, 1",
            status="PENDING",
            total=300,
        )
    )
    db.add(
        ProductModel(
            tenant_id="default",
            codigo="P00001",
            nome="GLP P13",
            tipo="GAS",
            preco=100.0,
            estoque=stock,
        )
    )
    db.add(
        InventoryModel(
            tenant_id="default",
            product_codigo="P00001",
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
            product_codigo="P00001",
            product_nome="GLP P13",
            quantity=quantity,
            unit_price=100,
            subtotal=100 * quantity,
        )
    )
    db.commit()
    SQLAlchemyInventoryRepository(db, "default").reserve_order_stock(order_codigo, {"P00001": quantity})


def _inv(db) -> InventoryModel:
    db.expire_all()
    return (
        db.query(InventoryModel)
        .filter(InventoryModel.tenant_id == "default", InventoryModel.product_codigo == "P00001")
        .one()
    )


def _delivery(db, order_codigo: str, delivery_id: str = "d-1"):
    repo = SQLAlchemyDeliveryPersistenceRepository(db, "default")
    delivery = repo.create_delivery(delivery_id, order_codigo, customer_name="Cliente")
    return repo, delivery


def _drive_to_arrived(db, order_codigo: str, delivery_id: str = "d-1"):
    repo, delivery = _delivery(db, order_codigo, delivery_id)
    assigned = repo.assign_delivery(delivery_id, "drv-1", None, delivery.version)
    assert assigned is not None
    started = repo.start_delivery(delivery_id, assigned.version, "drv-1")
    assert started is not None
    arrived = repo.arrive_delivery(delivery_id, started.version)
    assert arrived is not None
    return repo, arrived


class TestFailedFlowRepository:
    def test_falha_antes_do_despacho_libera_reserva_sem_transito(self, db):
        """Falha antes do despacho: nada saiu do depósito; só libera a reserva."""
        _seed(db, "000200", quantity=3, stock=10)
        repo, delivery = _delivery(db, "000200")
        failed = repo.fail_delivery("d-1", delivery.version, reason="OTHER")
        assert failed is not None and failed.status == "FAILED"

        inv = _inv(db)
        assert (inv.quantity, inv.quantity_full, inv.quantity_empty) == (10, 10, 0)
        assert inv.reserved_quantity == 0
        assert inv.in_transit_quantity == 0
        assert inv.pending_inspection_quantity == 0
        reservation = db.query(StockReservationModel).filter_by(order_codigo="000200").one()
        assert reservation.status == "RELEASED"
        assert db.query(StockMovementModel).filter_by(type="DISPATCH").count() == 0
        assert db.query(StockMovementModel).filter_by(type="TRANSIT_RETURN").count() == 0

    def test_falha_pos_despacho_mantem_transito_e_nao_vendavel(self, db):
        """FAILED pós-despacho NÃO devolve ao depósito nem libera a reserva."""
        _seed(db, "000201", quantity=3, stock=10)
        repo, arrived = _drive_to_arrived(db, "000201")
        inv = _inv(db)
        assert inv.in_transit_quantity == 3
        assert inv.quantity == 7

        failed = repo.fail_delivery("d-1", arrived.version, reason="CUSTOMER_ABSENT")
        assert failed is not None and failed.status == "FAILED"

        inv = _inv(db)
        # Continua em trânsito; nada voltou ao vendável.
        assert inv.quantity == 7
        assert inv.quantity_full == 7
        assert inv.quantity - inv.reserved_quantity == 7
        assert inv.in_transit_quantity == 3
        assert inv.pending_inspection_quantity == 0
        reservation = db.query(StockReservationModel).filter_by(order_codigo="000201").one()
        assert reservation.status == "DISPATCHED"
        assert db.query(StockMovementModel).filter_by(type="TRANSIT_RETURN").count() == 0
        assert db.query(StockMovementModel).filter_by(type="RETURN").count() == 0

    def test_evento_failed_duplicado_nao_altera_saldo(self, db):
        _seed(db, "000202", quantity=3, stock=10)
        repo, arrived = _drive_to_arrived(db, "000202")
        stale_version = arrived.version
        first = repo.fail_delivery("d-1", stale_version, reason="OTHER")
        assert first is not None
        # Repetição com a versão antiga (cliente reenviando) é rejeitada.
        assert repo.fail_delivery("d-1", stale_version, reason="OTHER") is None
        # Mesmo com versão nova, FAILED repetido não mexe no estoque.
        assert repo.fail_delivery("d-1", first.version, reason="OTHER") is not None
        inv = _inv(db)
        assert (inv.quantity, inv.in_transit_quantity, inv.pending_inspection_quantity) == (7, 3, 0)


# ── API-level (isolated test DB, TestClient) ────────────


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _create_operator(client, admin_headers) -> tuple[str, str]:
    username = f"op_{uuid.uuid4().hex[:8]}"
    res = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "username": username,
            "email": f"{username}@gasflow.local",
            "password": "InitialPass1!",
            "role": "OPERATOR",
        },
    )
    assert res.status_code == 201, res.text
    user_id = res.json()["user_id"]
    login = client.post("/auth/login", json={"username": username, "password": "InitialPass1!"})
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    changed = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "InitialPass1!", "new_password": "OperatorPass1!"},
    )
    assert changed.status_code == 200, changed.text
    return token, user_id


def _grant(client, admin_headers, user_id: str, permission: str) -> None:
    res = client.put(
        f"/admin/users/{user_id}/permissions/{permission}",
        headers=admin_headers,
        json={"granted": True, "reason": "teste"},
    )
    assert res.status_code == 200, res.text


def _seed_product(client, admin_headers, stock: int = 10) -> str:
    res = client.post(
        "/products/",
        headers=admin_headers,
        json={
            "nome": f"Gás P13 Retorno {uuid.uuid4().hex[:5]}",
            "tipo": "GAS",
            "preco": 120.0,
            "estoque": stock,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["codigo"]


def _inv_db(code: str) -> InventoryModel:
    from app.infrastructure.database.connection import SessionLocal

    db = SessionLocal()
    try:
        db.expire_all()
        return (
            db.query(InventoryModel)
            .filter(InventoryModel.tenant_id == "default", InventoryModel.product_codigo == code)
            .one()
        )
    finally:
        db.close()


def _dispatched_delivery(code: str, quantity: int, *, fail: bool = True) -> str:
    """Cria pedido reservado + entrega despachada (em trânsito) e opcionalmente falha."""
    from app.infrastructure.database.connection import SessionLocal

    # Order.codigo exige 6 dígitos (validação de domínio); outros testes
    # listam todos os pedidos e não podem tropeçar em código inválido.
    order_codigo = f"9{uuid.uuid4().int % 100000:05d}"
    delivery_id = f"dl-{uuid.uuid4().hex[:10]}"
    db = SessionLocal()
    try:
        db.add(
            OrderModel(
                tenant_id="default",
                codigo=order_codigo,
                client_codigo="CLI001",
                address_snapshot="Rua A, 1",
                status="PENDING",
                total=120 * quantity,
            )
        )
        db.add(
            OrderItemModel(
                tenant_id="default",
                order_codigo=order_codigo,
                product_codigo=code,
                product_nome="Gás P13",
                quantity=quantity,
                unit_price=120,
                subtotal=120 * quantity,
            )
        )
        db.commit()
        SQLAlchemyInventoryRepository(db, "default").reserve_order_stock(order_codigo, {code: quantity})
        repo = SQLAlchemyDeliveryPersistenceRepository(db, "default")
        delivery = repo.create_delivery(delivery_id, order_codigo, customer_name="Cliente")
        assigned = repo.assign_delivery(delivery_id, "drv-test", None, delivery.version)
        assert assigned is not None
        started = repo.start_delivery(delivery_id, assigned.version, "drv-test")
        assert started is not None
        if fail:
            failed = repo.fail_delivery(delivery_id, started.version, reason="OTHER")
            assert failed is not None
        return delivery_id
    finally:
        db.close()


def test_retorno_fisico_parcial_e_inspecao_aprovada_rejeitada(client, admin_headers):
    code = _seed_product(client, admin_headers, stock=10)
    delivery_id = _dispatched_delivery(code, 3)

    inv = _inv_db(code)
    assert (inv.quantity, inv.in_transit_quantity, inv.pending_inspection_quantity) == (7, 3, 0)

    # Retorno sem permissão → 403.
    op_token, op_id = _create_operator(client, admin_headers)
    op_headers = {"Authorization": f"Bearer {op_token}"}
    payload = {"product_codigo": code, "quantity": 2, "delivery_id": delivery_id, "reason": "voltou"}
    assert client.post("/inventory/returns", headers=op_headers, json=payload).status_code == 403

    # Funcionário individualmente autorizado registra o retorno físico parcial.
    _grant(client, admin_headers, op_id, "inventory.return_inspect")
    created = client.post("/inventory/returns", headers=op_headers, json=payload)
    assert created.status_code == 201, created.text
    first = created.json()
    assert first["status"] == "PENDING_INSPECTION"
    assert first["delivery_id"] == delivery_id

    inv = _inv_db(code)
    # Parcial: 2 saíram do trânsito para inspeção; 1 continua em trânsito; vendável fica 7.
    assert (inv.quantity, inv.in_transit_quantity, inv.pending_inspection_quantity) == (7, 1, 2)
    assert inv.quantity - inv.reserved_quantity == 7

    # Duplicidade/excesso: 2 + 2 > 3 despachado → 409.
    dup = client.post(
        "/inventory/returns",
        headers=op_headers,
        json={"product_codigo": code, "quantity": 2, "delivery_id": delivery_id},
    )
    assert dup.status_code == 409, dup.text

    # Completa o retorno físico restante.
    rest = client.post(
        "/inventory/returns",
        headers=op_headers,
        json={"product_codigo": code, "quantity": 1, "delivery_id": delivery_id},
    )
    assert rest.status_code == 201, rest.text
    second = rest.json()
    inv = _inv_db(code)
    assert (inv.quantity, inv.in_transit_quantity, inv.pending_inspection_quantity) == (7, 0, 3)

    # Mais um retorno do mesmo trânsito → 409.
    extra = client.post(
        "/inventory/returns",
        headers=op_headers,
        json={"product_codigo": code, "quantity": 1, "delivery_id": delivery_id},
    )
    assert extra.status_code == 409, extra.text

    # Aprovação por funcionário autorizado devolve ao vendável.
    approved = client.post(
        f"/inventory/returns/{first['id']}/inspect",
        headers=op_headers,
        json={"decision": "APPROVED", "reason": "íntegro"},
    )
    assert approved.status_code == 200, approved.text
    inv = _inv_db(code)
    assert (inv.quantity, inv.quantity_full, inv.pending_inspection_quantity) == (9, 9, 1)

    # Rejeição exige motivo; com motivo+destino não volta ao vendável.
    bad = client.post(
        f"/inventory/returns/{second['id']}/inspect",
        headers=op_headers,
        json={"decision": "REJECTED"},
    )
    assert bad.status_code == 422, bad.text
    rejected = client.post(
        f"/inventory/returns/{second['id']}/inspect",
        headers=op_headers,
        json={"decision": "REJECTED", "reason": "amassado", "destination": "descarte"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["destination"] == "descarte"
    inv = _inv_db(code)
    assert (inv.quantity, inv.pending_inspection_quantity) == (9, 0)

    # Repetir mesma decisão é idempotente; decisão oposta é 409.
    again = client.post(
        f"/inventory/returns/{second['id']}/inspect",
        headers=op_headers,
        json={"decision": "REJECTED", "reason": "amassado"},
    )
    assert again.status_code == 200
    opposite = client.post(
        f"/inventory/returns/{second['id']}/inspect",
        headers=op_headers,
        json={"decision": "APPROVED"},
    )
    assert opposite.status_code == 409

    # Revogação é imediata: perde o acesso à inspeção.
    client.put(
        f"/admin/users/{op_id}/permissions/inventory.return_inspect",
        headers=admin_headers,
        json={"granted": False, "reason": "fim"},
    )
    assert client.get("/inventory/returns", headers=op_headers).status_code == 403


def test_retorno_fisico_exige_entrega_failed_ou_cancelled(client, admin_headers):
    code = _seed_product(client, admin_headers, stock=10)
    delivery_id = _dispatched_delivery(code, 2, fail=False)  # segue EN_ROUTE

    res = client.post(
        "/inventory/returns",
        headers=admin_headers,
        json={"product_codigo": code, "quantity": 2, "delivery_id": delivery_id},
    )
    assert res.status_code == 409, res.text
    inv = _inv_db(code)
    assert (inv.quantity, inv.in_transit_quantity, inv.pending_inspection_quantity) == (8, 2, 0)


def test_aprovacao_exige_permissao_individual(client, admin_headers):
    code = _seed_product(client, admin_headers, stock=10)
    delivery_id = _dispatched_delivery(code, 2)
    created = client.post(
        "/inventory/returns",
        headers=admin_headers,
        json={"product_codigo": code, "quantity": 2, "delivery_id": delivery_id},
    )
    assert created.status_code == 201, created.text
    ret_id = created.json()["id"]

    op_token, _ = _create_operator(client, admin_headers)
    op_headers = {"Authorization": f"Bearer {op_token}"}
    denied = client.post(
        f"/inventory/returns/{ret_id}/inspect",
        headers=op_headers,
        json={"decision": "APPROVED"},
    )
    assert denied.status_code == 403, denied.text
    inv = _inv_db(code)
    assert (inv.quantity, inv.pending_inspection_quantity) == (8, 2)

    ok = client.post(
        f"/inventory/returns/{ret_id}/inspect",
        headers=admin_headers,
        json={"decision": "APPROVED"},
    )
    assert ok.status_code == 200, ok.text
    inv = _inv_db(code)
    assert (inv.quantity, inv.pending_inspection_quantity) == (10, 0)


def test_retorno_sem_dispatch_e_rejeitado(client, admin_headers):
    code = _seed_product(client, admin_headers, stock=10)
    delivery_id = f"dl-{uuid.uuid4().hex[:10]}"
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    db = SessionLocal()
    try:
        db.add(
            DeliveryRecord(
                tenant_id="default",
                delivery_id=delivery_id,
                order_id=f"9{uuid.uuid4().int % 100000:05d}",
                status="FAILED",
            )
        )
        db.commit()
    finally:
        db.close()
    res = client.post(
        "/inventory/returns",
        headers=admin_headers,
        json={"product_codigo": code, "quantity": 1, "delivery_id": delivery_id},
    )
    assert res.status_code == 409, res.text


# Importa o app só depois dos helpers (mesmo padrão dos testes da suíte).
from app.main import app  # noqa: E402
