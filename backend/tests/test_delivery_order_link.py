"""Endpoints de vínculo pedido → entrega e publicação de eventos.

Cobre:
- `POST /delivery/orders/{codigo}/delivery` cria a entrega a partir do
  pedido com endereço do cliente e é idempotente (`created: false`);
- `GET /delivery/orders/{codigo}/delivery` devolve a entrega do pedido;
- pedido inexistente → 404; pedido CANCELLED/DELIVERED → 409;
- `DELIVERY_CREATED` e `DELIVERY_CANCELLED` publicados nos endpoints;
- `POST /delivery/deliveries` rejeita pedido que já tem entrega.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DBSession

from app.domain.events.event_bus import EventType, get_event_bus
from app.infrastructure.database.init_db import engine
from app.infrastructure.repositories.client_model import ClientModel
from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord
from app.infrastructure.repositories.order_model import OrderModel
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture
def seeded_order():
    suffix = uuid.uuid4().hex[:10]
    order_codigo = f"it-{suffix}"
    client_codigo = f"cli-{suffix}"
    created = {"deliveries": [], "orders": [order_codigo], "clients": [client_codigo]}

    db = DBSession(bind=engine)
    try:
        db.add(
            ClientModel(
                tenant_id="default",
                codigo=client_codigo,
                nome="Cliente Integração",
                telefone=f"119{uuid.uuid4().int % 100_000_000:08d}",
                rua="Rua das Flores",
                numero="120",
                bairro="Centro",
                cidade="São Paulo",
                uf="SP",
                cep="01000-000",
            )
        )
        db.add(
            OrderModel(
                tenant_id="default",
                codigo=order_codigo,
                client_codigo=client_codigo,
                address_snapshot="Rua das Flores, 120",
                status="PENDING",
                notes="sem gordura",
            )
        )
        db.commit()
    finally:
        db.close()

    def _cleanup():
        db2 = DBSession(bind=engine)
        try:
            db2.query(DeliveryRecord).filter(
                DeliveryRecord.tenant_id == "default",
                (DeliveryRecord.order_id == order_codigo)
                | (DeliveryRecord.delivery_id.in_(created["deliveries"] or [""])),
            ).delete(synchronize_session=False)
            db2.query(OrderModel).filter(
                OrderModel.tenant_id == "default",
                OrderModel.codigo.in_(created["orders"]),
            ).delete(synchronize_session=False)
            db2.query(ClientModel).filter(
                ClientModel.tenant_id == "default",
                ClientModel.codigo.in_(created["clients"]),
            ).delete(synchronize_session=False)
            db2.commit()
        finally:
            db2.close()

    yield {
        "order_codigo": order_codigo,
        "client_codigo": client_codigo,
        "created": created,
    }
    _cleanup()


def _add_order(order_codigo: str, status: str) -> None:
    db = DBSession(bind=engine)
    try:
        db.add(
            OrderModel(
                tenant_id="default",
                codigo=order_codigo,
                client_codigo="inexistente",
                address_snapshot="Rua B, 2",
                status=status,
            )
        )
        db.commit()
    finally:
        db.close()


@pytest.fixture
def order_factory(seeded_order):
    suffix = uuid.uuid4().hex[:8]
    codes = []

    def _make(status: str) -> str:
        code = f"st-{status.lower()}-{suffix}-{uuid.uuid4().hex[:4]}"
        _add_order(code, status)
        codes.append(code)
        seeded_order["created"]["orders"].append(code)
        return code

    yield _make
    db = DBSession(bind=engine)
    try:
        db.query(DeliveryRecord).filter(
            DeliveryRecord.tenant_id == "default",
            DeliveryRecord.order_id.in_(codes or [""]),
        ).delete(synchronize_session=False)
        db.query(OrderModel).filter(
            OrderModel.tenant_id == "default",
            OrderModel.codigo.in_(codes or [""]),
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


class TestOrderDeliveryLink:
    def test_cria_entrega_do_pedido_e_repeticao_e_idempotente(
        self, client, admin_headers, seeded_order
    ):
        order_codigo = seeded_order["order_codigo"]
        events = []
        bus = get_event_bus()
        handler = lambda e: events.append(e)  # noqa: E731
        bus.subscribe(EventType.DELIVERY_CREATED, handler)
        try:
            first = client.post(
                f"/delivery/orders/{order_codigo}/delivery",
                headers=admin_headers,
                json={"priority": "HIGH", "notes": "portão azul"},
            )
            assert first.status_code == 200, first.text
            body = first.json()
            assert body["created"] is True
            delivery = body["delivery"]
            seeded_order["created"]["deliveries"].append(delivery["id"])

            # Endereço reaproveitado do cliente
            assert delivery["customer_codigo"] == seeded_order["client_codigo"]
            assert delivery["customer_name"] == "Cliente Integração"
            assert delivery["address"]["street"] == "Rua das Flores"
            assert delivery["address"]["number"] == "120"
            assert delivery["address"]["neighborhood"] == "Centro"
            assert delivery["notes"] == "portão azul"
            assert delivery["priority"] == "HIGH"

            # Repetição devolve a mesma entrega sem duplicar
            second = client.post(
                f"/delivery/orders/{order_codigo}/delivery",
                headers=admin_headers,
            )
            assert second.status_code == 200, second.text
            assert second.json()["created"] is False
            assert second.json()["delivery"]["id"] == delivery["id"]

            got = client.get(
                f"/delivery/orders/{order_codigo}/delivery",
                headers=admin_headers,
            )
            assert got.status_code == 200, got.text
            assert got.json()["delivery"]["id"] == delivery["id"]

            # POST legado também reconhece a duplicidade
            dup = client.post(
                "/delivery/deliveries",
                headers=admin_headers,
                json={
                    "order_id": order_codigo,
                    "customer_codigo": seeded_order["client_codigo"],
                    "customer_name": "Cliente Integração",
                },
            )
            assert dup.status_code == 400

            assert [e.aggregate_id for e in events] == [delivery["id"]]
            assert events[0].type == EventType.DELIVERY_CREATED
            assert events[0].tenant_id == "default"
        finally:
            bus.unsubscribe(EventType.DELIVERY_CREATED, handler)

    def test_pedido_inexistente_retorna_404(self, client, admin_headers):
        res = client.post(
            "/delivery/orders/nao-existe-xyz/delivery",
            headers=admin_headers,
        )
        assert res.status_code == 404

    @pytest.mark.parametrize("status", ["CANCELLED", "DELIVERED"])
    def test_pedido_em_status_terminal_nao_gera_entrega(
        self, client, admin_headers, order_factory, status
    ):
        order_codigo = order_factory(status)
        res = client.post(
            f"/delivery/orders/{order_codigo}/delivery",
            headers=admin_headers,
        )
        assert res.status_code == 409

    def test_patch_status_cancelled_publica_evento_e_cancela_pedido(
        self, client, admin_headers, seeded_order
    ):
        order_codigo = seeded_order["order_codigo"]
        created = client.post(
            f"/delivery/orders/{order_codigo}/delivery",
            headers=admin_headers,
        )
        assert created.status_code == 200, created.text
        delivery_id = created.json()["delivery"]["id"]
        seeded_order["created"]["deliveries"].append(delivery_id)

        events = []
        bus = get_event_bus()
        handler = lambda e: events.append(e)  # noqa: E731
        bus.subscribe(EventType.DELIVERY_CANCELLED, handler)
        try:
            res = client.patch(
                f"/delivery/deliveries/{delivery_id}/status",
                headers=admin_headers,
                json={"status": "CANCELLED"},
            )
            assert res.status_code == 200, res.text
            assert res.json()["delivery"]["status"] == "CANCELLED"
            assert [e.aggregate_id for e in events] == [delivery_id]
        finally:
            bus.unsubscribe(EventType.DELIVERY_CANCELLED, handler)

        db = DBSession(bind=engine)
        try:
            order = (
                db.query(OrderModel)
                .filter(OrderModel.tenant_id == "default", OrderModel.codigo == order_codigo)
                .one()
            )
            assert order.status == "CANCELLED"
        finally:
            db.close()
