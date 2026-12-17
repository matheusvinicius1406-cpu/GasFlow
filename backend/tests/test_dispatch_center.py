"""Central de Despacho (Fleet) — read models, atribuição, viagem e desempenho.

Cobre o backend da integração Fleet:
- painel `/delivery/dispatch/center` derivado do banco (sem zeros fabricados);
- atribuição/reatribuição transacional com validação de estoque/capacidade,
  versão otimista, status do entregador, auditoria e eventos;
- edição de viagem (atraso/prioridade/observação) com timeline + audit;
- desempenho de duas semanas comparando o mesmo dia da semana anterior;
- autorização: VIEWER lê e não escreve; DRIVER lê só o próprio escopo;
  mutações são ADMIN/MANAGER/OPERATOR.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app

TZ_SP = timezone(timedelta(hours=-3))


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _db():
    from sqlalchemy.orm import Session
    from app.infrastructure.database.init_db import engine

    return Session(bind=engine)


def _create_driver(client, admin_headers, tag: str):
    res = client.post(
        "/admin/drivers",
        headers=admin_headers,
        json={
            "name": f"Entregador {tag}",
            "phone": "91999990000",
            "document": "111.111.111-11",
            "username": f"disp_{tag}_{uuid.uuid4().hex[:6]}",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()

    login = client.post(
        "/auth/login",
        json={"username": body["username"], "password": body["temporary_password"]},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['token']}"}
    changed = client.post(
        "/auth/change-password",
        headers=headers,
        json={"current_password": body["temporary_password"], "new_password": "NovaSenha123"},
    )
    assert changed.status_code == 200, changed.text
    return body["driver_id"], headers


def _create_user(client, admin_headers, role: str):
    username = f"disp_{role.lower()}_{uuid.uuid4().hex[:6]}"
    password = "InitialPass1!"
    res = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "username": username,
            "email": f"{username}@gasflow.local",
            "password": password,
            "role": role,
        },
    )
    assert res.status_code == 201, res.text
    login = client.post("/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    changed = client.post(
        "/auth/change-password",
        headers=headers,
        json={"current_password": password, "new_password": "NovaSenha123"},
    )
    assert changed.status_code == 200, changed.text
    return headers


def _create_delivery(client, admin_headers, **overrides):
    payload = {
        "order_id": f"ord_{uuid.uuid4().hex[:10]}",
        "customer_codigo": f"cli_{uuid.uuid4().hex[:6]}",
        "customer_name": "Cliente Despacho",
        "address": {
            "street": "Rua A",
            "number": "10",
            "neighborhood": "Centro",
            "city": "São Paulo",
            "state": "SP",
        },
        "notes": "entrega teste",
    }
    payload.update(overrides)
    res = client.post("/delivery/deliveries", headers=admin_headers, json=payload)
    assert res.status_code == 200, res.text
    return res.json()["delivery"]


def _driver_status(client, admin_headers, driver_id: str) -> str:
    res = client.get(f"/delivery/drivers/{driver_id}", headers=admin_headers)
    assert res.status_code == 200, res.text
    return res.json()["driver"]["status"]


def _add_order_item(order_id: str, product_codigo: str, quantity: int, product_nome: str = "Gás P13"):
    from app.infrastructure.repositories.order_item_model import OrderItemModel

    db = _db()
    try:
        db.add(
            OrderItemModel(
                tenant_id="default",
                order_codigo=order_id,
                product_codigo=product_codigo,
                product_nome=product_nome,
                quantity=quantity,
                unit_price=100,
                subtotal=100 * quantity,
            )
        )
        db.commit()
    finally:
        db.close()


# ── Painel e leituras ────────────────────────────────────


def test_center_summary_trips_performance_sem_dados_fabricados(client, admin_headers):
    driver_id, driver_headers = _create_driver(client, admin_headers, "centro")
    scheduled = (datetime.utcnow() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    created = _create_delivery(client, admin_headers, priority="HIGH", scheduled_at=scheduled)
    delivery_id = created["id"]
    assert created["priority"] == "HIGH"
    assert created["scheduled_at"].startswith(scheduled[:19])

    center = client.get("/delivery/dispatch/center", headers=admin_headers)
    assert center.status_code == 200, center.text
    board = center.json()
    assert board["weight_tracking"] is False
    assert board["summary"]["deliveries"]["total"] >= 1
    assert board["summary"]["deliveries"]["pending"] >= 1
    assert board["summary"]["drivers"]["total"] >= 1
    assert board["generated_at"]

    mine = next(item for item in board["unassigned"] if item["id"] == delivery_id)
    assert mine["priority"] == "HIGH"
    assert mine["has_coordinates"] is False
    assert mine["latitude"] is None and mine["longitude"] is None
    assert mine["driver_id"] is None
    assert mine["driver_name"] is None
    assert mine["notes"] == "entrega teste"
    # Sem itens de pedido, a demanda é lista vazia — não inventamos produto.
    assert mine["demand"] == []

    driver_row = next(d for d in board["drivers"] if d["driver_id"] == driver_id)
    assert driver_row["location"] is None
    assert driver_row["stock"] == []
    assert driver_row["stock_tracked"] is False
    assert driver_row["vehicle"] is None
    assert driver_row["available_to_promise"] == {}

    summary = client.get("/delivery/dispatch/summary", headers=admin_headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["deliveries"]["total"] == board["summary"]["deliveries"]["total"]
    assert summary.json()["drivers"]["total"] == board["summary"]["drivers"]["total"]

    trips = client.get("/delivery/dispatch/trips", headers=admin_headers)
    assert trips.status_code == 200, trips.text
    assert "trips" in trips.json() and isinstance(trips.json()["trips"], list)

    perf = client.get("/delivery/dispatch/performance", headers=admin_headers, params={"days": 14})
    assert perf.status_code == 200, perf.text
    perf_body = perf.json()
    assert len(perf_body["daily"]) == 14
    assert perf_body["period"]["days"] == 14
    for day in perf_body["daily"]:
        assert "previous_week" in day
        assert day["previous_week"]["date"] < day["date"]
        assert day["weekday"] == day["previous_week"]["weekday"]
    assert perf_body["team_availability"]["snapshot"] == "current"
    assert perf_body["today_vs_last_week"]["previous_week_date"] < perf_body["today_vs_last_week"]["date"]

    # DRIVER lê só o próprio escopo (não vê o pool sem atribuição) e não lê performance.
    scoped = client.get("/delivery/dispatch/center", headers=driver_headers)
    assert scoped.status_code == 200, scoped.text
    scoped_body = scoped.json()
    assert [d["driver_id"] for d in scoped_body["drivers"]] == [driver_id]
    assert all(item["id"] != delivery_id for item in scoped_body["unassigned"])
    assert all(delivery["driver_id"] == driver_id for delivery in scoped_body["active"])

    scoped_trips = client.get("/delivery/dispatch/trips", headers=driver_headers)
    assert scoped_trips.status_code == 200, scoped_trips.text
    denied_perf = client.get("/delivery/dispatch/performance", headers=driver_headers)
    assert denied_perf.status_code == 403, denied_perf.text

    assert client.get("/delivery/dispatch/center").status_code == 401


def test_viewer_le_mas_nao_escreve(client, admin_headers):
    viewer_headers = _create_user(client, admin_headers, "VIEWER")
    driver_id, _ = _create_driver(client, admin_headers, "viewer")
    delivery = _create_delivery(client, admin_headers)

    for path in (
        "/delivery/dispatch/center",
        "/delivery/dispatch/summary",
        "/delivery/dispatch/trips",
        "/delivery/dispatch/performance",
    ):
        res = client.get(path, headers=viewer_headers)
        assert res.status_code == 200, f"{path}: {res.text}"

    assign = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=viewer_headers,
        json={"driver_id": driver_id},
    )
    assert assign.status_code == 403, assign.text

    trip = client.patch(
        f"/delivery/deliveries/{delivery['id']}/trip",
        headers=viewer_headers,
        json={"priority": "HIGH"},
    )
    assert trip.status_code == 403, trip.text

    status = client.patch(
        f"/delivery/deliveries/{delivery['id']}/status",
        headers=viewer_headers,
        json={"status": "CANCELLED"},
    )
    assert status.status_code == 403, status.text

    suggest = client.post(
        "/delivery/dispatch/suggest",
        headers=viewer_headers,
        json={"delivery_id": delivery["id"]},
    )
    assert suggest.status_code == 403, suggest.text

    stock = client.post(
        f"/delivery/drivers/{driver_id}/stock/load",
        headers=viewer_headers,
        json={"driver_id": driver_id, "product_codigo": "P13", "quantity": 1},
    )
    assert stock.status_code == 403, stock.text


# ── Atribuição / reatribuição ────────────────────────────


def test_atribuicao_reatribuicao_transacional_auditada(client, admin_headers):
    from app.infrastructure.repositories.auth_model import AuthAuditModel

    driver_a, _ = _create_driver(client, admin_headers, "assA")
    driver_b, _ = _create_driver(client, admin_headers, "assB")
    delivery = _create_delivery(client, admin_headers)
    delivery_id = delivery["id"]

    first = client.patch(
        f"/delivery/deliveries/{delivery_id}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a, "expected_version": delivery["version"]},
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["success"] is True
    assert body["action"] == "assigned"
    assert body["delivery"]["driver_id"] == driver_a
    assert body["delivery"]["status"] == "ASSIGNED"
    assert body["delivery"]["version"] == delivery["version"] + 1
    assert _driver_status(client, admin_headers, driver_a) == "BUSY"

    timeline_entry = body["delivery"]["timeline"][-1]
    assert timeline_entry["status"] == "ASSIGNED"
    assert timeline_entry["metadata"]["action"] == "assigned"
    assert timeline_entry["metadata"]["to_driver_id"] == driver_a
    assert timeline_entry["metadata"]["from_driver_id"] is None

    # Versão defasada → 409 sem efeito colateral.
    stale = client.patch(
        f"/delivery/deliveries/{delivery_id}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b, "expected_version": delivery["version"]},
    )
    assert stale.status_code == 409, stale.text
    assert _driver_status(client, admin_headers, driver_b) == "AVAILABLE"

    reassign = client.patch(
        f"/delivery/deliveries/{delivery_id}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b, "expected_version": body["delivery"]["version"]},
    )
    assert reassign.status_code == 200, reassign.text
    rbody = reassign.json()
    assert rbody["action"] == "reassigned"
    assert rbody["previous_driver_id"] == driver_a
    assert rbody["driver_released"] is True
    assert rbody["delivery"]["driver_id"] == driver_b
    assert rbody["delivery"]["status"] == "ASSIGNED"
    assert _driver_status(client, admin_headers, driver_a) == "AVAILABLE"
    assert _driver_status(client, admin_headers, driver_b) == "BUSY"

    # Segundo pedido no driver B: não libera B ao reatribuir só um deles.
    other = _create_delivery(client, admin_headers)
    second = client.patch(
        f"/delivery/deliveries/{other['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b},
    )
    assert second.status_code == 200, second.text
    moved = client.patch(
        f"/delivery/deliveries/{delivery_id}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["driver_released"] is False
    assert _driver_status(client, admin_headers, driver_b) == "BUSY"

    # Entregador pausado não recebe nova atribuição.
    client.patch(
        f"/delivery/drivers/{driver_a}/status",
        headers=admin_headers,
        params={"status": "PAUSED"},
    )
    blocked = client.patch(
        f"/delivery/deliveries/{other['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a},
    )
    assert blocked.status_code == 409, blocked.text
    assert "PAUSED" in blocked.json()["detail"]

    # Em rota (EN_ROUTE) não pode ser reatribuída.
    third_driver, _ = _create_driver(client, admin_headers, "assC")
    assert _driver_status(client, admin_headers, third_driver) == "AVAILABLE"
    in_route = client.patch(
        f"/delivery/deliveries/{other['id']}/status",
        headers=admin_headers,
        json={"status": "EN_ROUTE"},
    )
    assert in_route.status_code == 200, in_route.text
    locked = client.patch(
        f"/delivery/deliveries/{other['id']}/assign",
        headers=admin_headers,
        json={"driver_id": third_driver},
    )
    assert locked.status_code == 409, locked.text

    # README operacional: status terminal libera o entregador e mantém o
    # outro pedido ativo do mesmo entregador sem liberar cedo demais.
    db = _db()
    try:
        audits = (
            db.query(AuthAuditModel)
            .filter(
                AuthAuditModel.tenant_id == "default",
                AuthAuditModel.action == "DELIVERY_ASSIGNED",
                AuthAuditModel.resource_id == delivery_id,
            )
            .order_by(AuthAuditModel.timestamp.asc())
            .all()
        )
        assert len(audits) >= 3
        assert audits[0].before_json["driver_id"] is None
        assert audits[0].after_json["driver_id"] == driver_a
        assert any(a.details.get("action") == "reassigned" for a in audits)
    finally:
        db.close()


def test_status_terminal_nao_libera_entregador_com_outra_entrega_ativa(client, admin_headers):
    driver_id, _ = _create_driver(client, admin_headers, "term")
    first = _create_delivery(client, admin_headers)
    second = _create_delivery(client, admin_headers)
    for delivery in (first, second):
        res = client.patch(
            f"/delivery/deliveries/{delivery['id']}/assign",
            headers=admin_headers,
            json={"driver_id": driver_id},
        )
        assert res.status_code == 200, res.text
    assert _driver_status(client, admin_headers, driver_id) == "BUSY"

    cancel = client.patch(
        f"/delivery/deliveries/{first['id']}/status",
        headers=admin_headers,
        json={"status": "CANCELLED"},
    )
    assert cancel.status_code == 200, cancel.text
    assert _driver_status(client, admin_headers, driver_id) == "BUSY"

    cancel2 = client.patch(
        f"/delivery/deliveries/{second['id']}/status",
        headers=admin_headers,
        json={"status": "CANCELLED"},
    )
    assert cancel2.status_code == 200, cancel2.text
    assert _driver_status(client, admin_headers, driver_id) == "AVAILABLE"


# ── Estoque / capacidade ─────────────────────────────────


def test_atribuicao_bloqueada_por_estoque_e_liberada_com_carga(client, admin_headers):
    from app.infrastructure.repositories.driver_stock_model import DriverStockModel

    driver_id, _ = _create_driver(client, admin_headers, "stock")
    delivery = _create_delivery(client, admin_headers)
    _add_order_item(delivery["order_id"], "P13", 5)

    db = _db()
    try:
        db.add(
            DriverStockModel(
                tenant_id="default",
                driver_id=driver_id,
                product_codigo="P13",
                full_tanks_loaded=2,
                empty_tanks_returned=0,
                blocked=False,
            )
        )
        db.commit()
    finally:
        db.close()

    short = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id},
    )
    assert short.status_code == 409, short.text
    assert "Estoque carregado insuficiente" in short.json()["detail"]
    assert _driver_status(client, admin_headers, driver_id) == "AVAILABLE"

    db = _db()
    try:
        row = (
            db.query(DriverStockModel)
            .filter(DriverStockModel.tenant_id == "default", DriverStockModel.driver_id == driver_id)
            .first()
        )
        assert row is not None
        row.full_tanks_loaded = 5
        row.blocked = True
        row.blocked_reason = "divergência de turno"
        db.commit()
    finally:
        db.close()

    blocked = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id},
    )
    assert blocked.status_code == 409, blocked.text
    assert "bloqueado" in blocked.json()["detail"].lower()

    db = _db()
    try:
        row = (
            db.query(DriverStockModel)
            .filter(DriverStockModel.tenant_id == "default", DriverStockModel.driver_id == driver_id)
            .first()
        )
        assert row is not None
        row.blocked = False
        row.blocked_reason = None
        db.commit()
    finally:
        db.close()

    ok = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id},
    )
    assert ok.status_code == 200, ok.text
    assert _driver_status(client, admin_headers, driver_id) == "BUSY"

    # A carga de 5 já está comprometida pela entrega ativa; um segundo pedido
    # de 1 unidade não cabe sem nova carga.
    extra = _create_delivery(client, admin_headers)
    _add_order_item(extra["order_id"], "P13", 1)
    over = client.patch(
        f"/delivery/deliveries/{extra['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id},
    )
    assert over.status_code == 409, over.text
    assert "Estoque carregado insuficiente" in over.json()["detail"]

    # O painel mostra o saldo real e o comprometido, sem inventar kg.
    center = client.get("/delivery/dispatch/center", headers=admin_headers)
    assert center.status_code == 200
    driver_row = next(d for d in center.json()["drivers"] if d["driver_id"] == driver_id)
    stock_row = driver_row["stock"][0]
    assert stock_row["product_codigo"] == "P13"
    assert stock_row["full_tanks_loaded"] == 5
    assert stock_row["committed"] == 5
    assert driver_row["available_to_promise"]["P13"] == 0


def test_atribuicao_bloqueada_por_capacidade_do_veiculo(client, admin_headers):
    from app.infrastructure.repositories.vehicle_model import (
        VehicleCapacityModel,
        VehicleLoadModel,
        VehicleModel,
    )

    driver_id, _ = _create_driver(client, admin_headers, "veic")
    delivery = _create_delivery(client, admin_headers)
    _add_order_item(delivery["order_id"], "P45", 3)

    db = _db()
    try:
        vehicle = VehicleModel(
            tenant_id="default",
            plate=f"ABC{uuid.uuid4().hex[:4].upper()}",
            model="Van",
            vehicle_type="VAN",
            capacity_total=5,
            status="AVAILABLE",
            active=True,
        )
        db.add(vehicle)
        db.flush()
        db.add(
            VehicleCapacityModel(
                tenant_id="default",
                vehicle_id=vehicle.id,
                product_codigo="P45",
                product_name="Gás P45",
                max_capacity=2,
                unit="CYLINDERS",
            )
        )
        db.commit()
        vehicle_id = str(vehicle.id)
    finally:
        db.close()

    too_big = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id, "vehicle_id": vehicle_id},
    )
    assert too_big.status_code == 409, too_big.text
    assert "Capacidade do veículo" in too_big.json()["detail"]

    db = _db()
    try:
        cap = (
            db.query(VehicleCapacityModel)
            .filter(VehicleCapacityModel.tenant_id == "default", VehicleCapacityModel.product_codigo == "P45")
            .order_by(VehicleCapacityModel.id.desc())
            .first()
        )
        assert cap is not None
        cap.max_capacity = 5
        db.add(
            VehicleLoadModel(
                tenant_id="default",
                vehicle_id=cap.vehicle_id,
                product_codigo="P45",
                loaded=2,
                reserved=1,
            )
        )
        db.commit()
    finally:
        db.close()

    # 5 de capacidade - 2 carregados - 1 reservado = 2 livres < 3 pedidos.
    still_short = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id, "vehicle_id": vehicle_id},
    )
    assert still_short.status_code == 409, still_short.text
    assert "Capacidade do veículo" in still_short.json()["detail"]

    # Veículo vinculado a outro entregador é recusado.
    other_driver, _ = _create_driver(client, admin_headers, "veic2")
    db = _db()
    try:
        vehicle = db.query(VehicleModel).filter(VehicleModel.id == int(vehicle_id)).first()
        assert vehicle is not None
        vehicle.assigned_driver_id = other_driver
        load = db.query(VehicleLoadModel).filter(VehicleLoadModel.vehicle_id == int(vehicle_id)).first()
        assert load is not None
        load.loaded = 0
        load.reserved = 0
        db.commit()
    finally:
        db.close()

    wrong_owner = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id, "vehicle_id": vehicle_id},
    )
    assert wrong_owner.status_code == 409, wrong_owner.text
    assert "vinculado a outro entregador" in wrong_owner.json()["detail"]

    ok = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": other_driver, "vehicle_id": vehicle_id},
    )
    assert ok.status_code == 200, ok.text
    center = client.get("/delivery/dispatch/center", headers=admin_headers).json()
    driver_row = next(d for d in center["drivers"] if d["driver_id"] == other_driver)
    assert driver_row["vehicle"]["id"] == vehicle_id
    cap_row = next(c for c in driver_row["vehicle"]["capacities"] if c["product_codigo"] == "P45")
    assert cap_row["max_capacity"] == 5
    assert cap_row["committed"] == 3
    assert cap_row["available"] == 2
    assert driver_row["vehicle"]["weight_tracking"] is False


# ── Edição de viagem ─────────────────────────────────────


def test_edicao_de_viagem_prioridade_atraso_e_observacao(client, admin_headers):
    from app.infrastructure.repositories.auth_model import AuthAuditModel

    delivery = _create_delivery(client, admin_headers, priority="NORMAL")
    delivery_id = delivery["id"]
    new_schedule = (datetime.utcnow() + timedelta(hours=3)).replace(microsecond=0)

    res = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={
            "expected_version": delivery["version"],
            "priority": "urgent",
            "notes": "Cliente pediu após as 18h",
            "scheduled_at": new_schedule.isoformat() + "Z",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()["delivery"]
    assert body["priority"] == "URGENT"
    assert body["notes"] == "Cliente pediu após as 18h"
    assert body["scheduled_at"].startswith(new_schedule.isoformat()[:19])
    assert body["version"] == delivery["version"] + 1

    last = body["timeline"][-1]
    assert last["status"] == delivery["status"]
    assert last["metadata"]["action"] == "trip_updated"
    assert last["metadata"]["changed"]["priority"] == {"from": "NORMAL", "to": "URGENT"}
    assert "scheduled_at" in last["metadata"]["changed"]
    assert "notes" in last["metadata"]["changed"]

    # Editar só a observação não muda prioridade nem horário.
    res2 = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={"expected_version": body["version"], "notes": "Atualizado"},
    )
    assert res2.status_code == 200, res2.text
    body2 = res2.json()["delivery"]
    assert body2["notes"] == "Atualizado"
    assert body2["priority"] == "URGENT"
    assert body2["scheduled_at"] == body["scheduled_at"]

    # Sem mudança real: não incrementa versão nem cria timeline.
    res_same = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={"expected_version": body2["version"], "notes": "Atualizado"},
    )
    assert res_same.status_code == 200, res_same.text
    assert res_same.json()["delivery"]["version"] == body2["version"]

    invalid = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={"priority": "TURBO"},
    )
    assert invalid.status_code == 422, invalid.text

    stale = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={"expected_version": 1, "priority": "LOW"},
    )
    assert stale.status_code == 409, stale.text

    # Limpar o horário previsto (scheduled_at: null) é permitido.
    cleared = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={"expected_version": body2["version"], "scheduled_at": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["delivery"]["scheduled_at"] is None

    db = _db()
    try:
        audits = (
            db.query(AuthAuditModel)
            .filter(
                AuthAuditModel.tenant_id == "default",
                AuthAuditModel.action == "DELIVERY_TRIP_UPDATED",
                AuthAuditModel.resource_id == delivery_id,
            )
            .all()
        )
        assert len(audits) == 3  # prioridade+nota+horário, nota, limpar horário
    finally:
        db.close()

    # Viagem encerrada não é editável.
    cancelled = client.patch(
        f"/delivery/deliveries/{delivery_id}/status",
        headers=admin_headers,
        json={"status": "CANCELLED"},
    )
    assert cancelled.status_code == 200, cancelled.text
    after_cancel = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={"priority": "LOW"},
    )
    assert after_cancel.status_code == 409, after_cancel.text


# ── Desempenho (2 semanas / mesmo dia da semana) ─────────


def test_desempenho_compara_mesmo_dia_da_semana_anterior(client, admin_headers):
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    now_local = datetime.now(TZ_SP).replace(tzinfo=None)
    today = now_local.date()
    target_day = today - timedelta(days=9)
    previous_day = target_day - timedelta(days=7)

    def _utc_at(day, hour=15, minute=0):
        local = datetime(day.year, day.month, day.day, hour, minute)
        return (local.replace(tzinfo=TZ_SP)).astimezone(timezone.utc).replace(tzinfo=None)

    baseline = client.get("/delivery/dispatch/performance", headers=admin_headers, params={"days": 14})
    assert baseline.status_code == 200, baseline.text
    baseline_totals = baseline.json()["totals"]

    prefix = uuid.uuid4().hex[:8]
    db = _db()
    try:
        driver_id = f"perf{prefix}"
        from app.infrastructure.repositories.delivery_model import DeliveryDriverModel

        db.add(
            DeliveryDriverModel(
                tenant_id="default",
                codigo=driver_id,
                nome=f"Entregador Perf {prefix}",
                telefone="91999990000",
                ativo=True,
                status="AVAILABLE",
            )
        )

        def _record(tag, status, delivered_at, scheduled_at, driver=driver_id):
            db.add(
                DeliveryRecord(
                    delivery_id=f"perf-{prefix}-{tag}",
                    tenant_id="default",
                    order_id=f"perf-ord-{prefix}-{tag}",
                    status=status,
                    version=2,
                    customer_codigo="cli",
                    customer_name="Cliente Perf",
                    driver_id=driver,
                    priority="NORMAL",
                    scheduled_at=scheduled_at,
                    assigned_at=delivered_at - timedelta(minutes=40),
                    delivered_at=delivered_at if status == "DELIVERED" else None,
                    failed_at=delivered_at if status == "FAILED" else None,
                    timeline=[],
                )
            )

        # Dia alvo: 2 entregues (1 no prazo, 1 atrasada em 30 min).
        base_target = _utc_at(target_day)
        _record("t-on", "DELIVERED", base_target, base_target)
        _record("t-late", "DELIVERED", base_target + timedelta(minutes=10), base_target - timedelta(minutes=20))
        # Semana anterior: 3 entregues + 1 falha.
        base_prev = _utc_at(previous_day)
        _record("p-1", "DELIVERED", base_prev, base_prev - timedelta(minutes=10))
        _record("p-2", "DELIVERED", base_prev + timedelta(minutes=5), base_prev - timedelta(minutes=10))
        _record("p-3", "DELIVERED", base_prev + timedelta(minutes=8), base_prev - timedelta(minutes=10))
        _record("p-fail", "FAILED", base_prev + timedelta(minutes=9), base_prev - timedelta(minutes=10))
        db.commit()
    finally:
        db.close()

    res = client.get("/delivery/dispatch/performance", headers=admin_headers, params={"days": 14})
    assert res.status_code == 200, res.text
    body = res.json()
    day = next(d for d in body["daily"] if d["date"] == target_day.isoformat())
    assert day["delivered"] == 2
    assert day["late_delivered"] == 1
    assert day["on_time_rate"] == 50.0
    assert day["avg_delay_minutes"] == 30.0
    assert day["previous_week"]["date"] == previous_day.isoformat()
    assert day["previous_week"]["weekday"] == day["weekday"]
    assert day["previous_week_delivered"] == 3
    assert day["previous_week_failed"] == 1
    assert day["previous_week"]["success_rate"] == 75.0
    assert day["delta_delivered"] == -1
    assert day["delta_pct"] == -33.3

    driver_row = next(d for d in body["drivers"] if d["driver_id"] == driver_id)
    assert driver_row["delivered"] >= 5
    assert driver_row["failed"] >= 1
    assert driver_row["on_time_rate"] is not None
    # Outros testes da suíte compartilham o SQLite da sessão e podem deixar
    # entregas de hoje; os totais globais são validados por delta.
    assert body["totals"]["delivered"] == baseline_totals["delivered"] + 2
    # O período de 14 dias (hoje-13..hoje) deslocado 7 dias atrás cobre o dia
    # alvo (2) e o mesmo dia da semana anterior (3) = 5.
    assert body["totals"]["previous_week_delivered"] == baseline_totals["previous_week_delivered"] + 5

    # `days` é limitado a faixa segura.
    clamp = client.get("/delivery/dispatch/performance", headers=admin_headers, params={"days": 0})
    assert clamp.status_code == 200, clamp.text
    assert clamp.json()["period"]["days"] == 1
