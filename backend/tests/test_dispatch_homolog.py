"""Homologação final da Central de Despacho — cenários adicionais.

Cobre os requisitos de homologação que não estavam nos 8 testes iniciais:
- duas atribuições concorrentes para a mesma entrega (uma vence, outra 409);
- motorista ocupado (aceita múltiplas paradas) x indisponível (PAUSED/OFFLINE);
- falha no meio da transação (atribuição e edição de viagem) sem estado parcial;
- repetição/idempotência de edição de viagem e ausência de evento redundante;
- publicação de eventos e roteamento WebSocket (delivery.updated/dispatch.*);
- escopo do papel DRIVER no painel (sem vazar contadores/falhas de colegas);
- 403 em mutações para DRIVER e localização só do próprio entregador.
"""

from __future__ import annotations

import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app

TZ_SP_OFFSET = timedelta(hours=-3)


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
            "username": f"hom_{tag}_{uuid.uuid4().hex[:6]}",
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


def _create_delivery(client, admin_headers, **overrides):
    payload = {
        "order_id": f"hom_ord_{uuid.uuid4().hex[:10]}",
        "customer_codigo": f"cli_{uuid.uuid4().hex[:6]}",
        "customer_name": "Cliente Homologação",
        "address": {
            "street": "Rua H",
            "number": "100",
            "neighborhood": "Centro",
            "city": "São Paulo",
            "state": "SP",
        },
        "notes": "homologação",
    }
    payload.update(overrides)
    res = client.post("/delivery/deliveries", headers=admin_headers, json=payload)
    assert res.status_code == 200, res.text
    return res.json()["delivery"]


def _driver_status(client, admin_headers, driver_id: str) -> str:
    res = client.get(f"/delivery/drivers/{driver_id}", headers=admin_headers)
    assert res.status_code == 200, res.text
    return res.json()["driver"]["status"]


def _audit_count(delivery_id: str, action: str) -> int:
    from app.infrastructure.repositories.auth_model import AuthAuditModel

    db = _db()
    try:
        return (
            db.query(AuthAuditModel)
            .filter(
                AuthAuditModel.tenant_id == "default",
                AuthAuditModel.action == action,
                AuthAuditModel.resource_id == delivery_id,
            )
            .count()
        )
    finally:
        db.close()


# ── Concorrência / versão ────────────────────────────────


def test_duas_atribuicoes_concorrentes_mesma_entrega(client, admin_headers):
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    driver_a, _ = _create_driver(client, admin_headers, "concA")
    driver_b, _ = _create_driver(client, admin_headers, "concB")
    delivery = _create_delivery(client, admin_headers)
    expected = delivery["version"]
    barrier = threading.Barrier(2)

    def attempt(driver_id: str):
        barrier.wait(timeout=10)
        return client.patch(
            f"/delivery/deliveries/{delivery['id']}/assign",
            headers=admin_headers,
            json={"driver_id": driver_id, "expected_version": expected},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(attempt, [driver_a, driver_b]))

    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 409], [(r.status_code, r.text) for r in responses]
    winner = next(r for r in responses if r.status_code == 200).json()
    loser_driver = driver_b if winner["delivery"]["driver_id"] == driver_a else driver_a

    db = _db()
    try:
        record = db.query(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery["id"]).one()
        assert record.driver_id == winner["delivery"]["driver_id"]
        assert record.version == expected + 1
        assigned_entries = [e for e in (record.timeline or []) if e.get("status") == "ASSIGNED"]
        assert len(assigned_entries) == 1
    finally:
        db.close()

    assert _audit_count(delivery["id"], "DELIVERY_ASSIGNED") == 1
    assert _driver_status(client, admin_headers, winner["delivery"]["driver_id"]) == "BUSY"
    assert _driver_status(client, admin_headers, loser_driver) == "AVAILABLE"


def test_versao_antiga_no_repositorio_nao_sobrescreve(client, admin_headers):
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )

    driver_a, _ = _create_driver(client, admin_headers, "repA")
    driver_b, _ = _create_driver(client, admin_headers, "repB")
    delivery = _create_delivery(client, admin_headers)

    s_old = _db()
    s_new = _db()
    try:
        old_repo = SQLAlchemyDeliveryPersistenceRepository(s_old, "default")
        new_repo = SQLAlchemyDeliveryPersistenceRepository(s_new, "default")
        stale = old_repo.get_delivery(delivery["id"])
        assert stale is not None and stale.version == 1

        won = new_repo.assign_delivery(delivery["id"], driver_a, None, 1)
        assert won is not None and won.driver_id == driver_a and won.version == 2

        # A sessão antiga ainda tem a versão 1 em cache: não pode sobrescrever.
        lost = old_repo.assign_delivery(delivery["id"], driver_b, None, 1)
        assert lost is None
        s_old.rollback()

        fresh = new_repo.get_delivery(delivery["id"])
        assert fresh is not None
        assert fresh.driver_id == driver_a
        assert fresh.version == 2
    finally:
        s_old.close()
        s_new.close()


# ── Repetição de requisição ─────────────────────────────


def test_repeticao_de_atribuicao_com_versao_antiga_nao_duplica_efeitos(client, admin_headers):
    from app.domain.events.event_bus import EventType, get_event_bus

    driver_a, _ = _create_driver(client, admin_headers, "retryA")
    driver_b, _ = _create_driver(client, admin_headers, "retryB")
    delivery = _create_delivery(client, admin_headers)
    expected = delivery["version"]

    bus = get_event_bus()
    bus.clear_history()
    first = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a, "expected_version": expected},
    )
    assert first.status_code == 200, first.text
    events_after_first = [e for e in bus.get_history(limit=200) if e.aggregate_id == delivery["id"]]
    audit_after_first = _audit_count(delivery["id"], "DELIVERY_ASSIGNED")
    assert audit_after_first == 1

    # Retry idêntico (mesma expected_version) → 409, sem reatribuir nem
    # republicar eventos ou duplicar timeline/auditoria.
    retry = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a, "expected_version": expected},
    )
    assert retry.status_code == 409, retry.text
    # Retry tentando outro motorista com versão antiga também não sobrescreve.
    stale = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b, "expected_version": expected},
    )
    assert stale.status_code == 409, stale.text

    after = client.get(f"/delivery/deliveries/{delivery['id']}", headers=admin_headers)
    assert after.status_code == 200, after.text
    body = after.json()["delivery"]
    assert body["driver_id"] == driver_a
    assert body["version"] == expected + 1
    assert _audit_count(delivery["id"], "DELIVERY_ASSIGNED") == 1
    events_after = [
        e
        for e in bus.get_history(limit=200)
        if e.aggregate_id == delivery["id"] and e.type in (EventType.DELIVERY_ASSIGNED, EventType.DISPATCH_ASSIGNED)
    ]
    assert len(events_after) == len(events_after_first)
    assert _driver_status(client, admin_headers, driver_a) == "BUSY"
    assert _driver_status(client, admin_headers, driver_b) == "AVAILABLE"


# ── Disponibilidade do motorista ─────────────────────────


def test_motorista_ocupado_aceita_paradas_e_indisponivel_recusa(client, admin_headers):
    driver_a, _ = _create_driver(client, admin_headers, "ocupaA")
    driver_b, _ = _create_driver(client, admin_headers, "ocupaB")
    d1 = _create_delivery(client, admin_headers)
    d2 = _create_delivery(client, admin_headers)
    d3 = _create_delivery(client, admin_headers)

    first = client.patch(
        f"/delivery/deliveries/{d1['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a},
    )
    assert first.status_code == 200, first.text
    assert _driver_status(client, admin_headers, driver_a) == "BUSY"

    # BUSY não impede receber outra parada (rota com múltiplas entregas).
    second = client.patch(
        f"/delivery/deliveries/{d2['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a},
    )
    assert second.status_code == 200, second.text
    center = client.get("/delivery/dispatch/center", headers=admin_headers).json()
    row_a = next(d for d in center["drivers"] if d["driver_id"] == driver_a)
    assert row_a["active_deliveries"] == 2

    # PAUSED / OFFLINE recusam com 409 e mantêm o status original.
    for unavailable in ("PAUSED", "OFFLINE"):
        set_status = client.patch(
            f"/delivery/drivers/{driver_b}/status",
            headers=admin_headers,
            params={"status": unavailable},
        )
        assert set_status.status_code == 200, set_status.text
        blocked = client.patch(
            f"/delivery/deliveries/{d3['id']}/assign",
            headers=admin_headers,
            json={"driver_id": driver_b},
        )
        assert blocked.status_code == 409, blocked.text
        assert unavailable in blocked.json()["detail"]
        assert _driver_status(client, admin_headers, driver_b) == unavailable

    back = client.patch(
        f"/delivery/drivers/{driver_b}/status",
        headers=admin_headers,
        params={"status": "AVAILABLE"},
    )
    assert back.status_code == 200, back.text
    accepted = client.patch(
        f"/delivery/deliveries/{d3['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b},
    )
    assert accepted.status_code == 200, accepted.text
    assert _driver_status(client, admin_headers, driver_b) == "BUSY"

    # Reatribuir a única parada de B libera B (ocioso); A continua BUSY
    # enquanto ainda tem a outra parada ativa.
    move_b = client.patch(
        f"/delivery/deliveries/{d3['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a, "expected_version": accepted.json()["delivery"]["version"]},
    )
    assert move_b.status_code == 200, move_b.text
    assert move_b.json()["driver_released"] is True
    assert _driver_status(client, admin_headers, driver_b) == "AVAILABLE"

    move_a = client.patch(
        f"/delivery/deliveries/{d1['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b, "expected_version": first.json()["delivery"]["version"]},
    )
    assert move_a.status_code == 200, move_a.text
    assert move_a.json()["driver_released"] is False
    assert _driver_status(client, admin_headers, driver_a) == "BUSY"

    move_a2 = client.patch(
        f"/delivery/deliveries/{d2['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b, "expected_version": second.json()["delivery"]["version"]},
    )
    assert move_a2.status_code == 200, move_a2.text
    # A ainda tem d3 (o pedido que veio de B no meio do caminho): não libera.
    assert move_a2.json()["driver_released"] is False
    assert _driver_status(client, admin_headers, driver_a) == "BUSY"

    # Ao mover a última parada de A (d3), A é liberado.
    current_d3 = client.get(f"/delivery/deliveries/{d3['id']}", headers=admin_headers)
    assert current_d3.status_code == 200, current_d3.text
    move_a3 = client.patch(
        f"/delivery/deliveries/{d3['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b, "expected_version": current_d3.json()["delivery"]["version"]},
    )
    assert move_a3.status_code == 200, move_a3.text
    assert move_a3.json()["driver_released"] is True
    assert _driver_status(client, admin_headers, driver_a) == "AVAILABLE"


# ── Falha no meio da transação ───────────────────────────


def test_falha_no_meio_da_transacao_nao_deixa_estado_parcial(client, admin_headers, monkeypatch):
    import app.presentation.api.logistics.delivery_ops as delivery_ops
    from app.domain.events.event_bus import EventType, get_event_bus
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    driver_id, _ = _create_driver(client, admin_headers, "rollback")
    delivery = _create_delivery(
        client,
        admin_headers,
    )
    db = _db()
    try:
        initial_timeline_len = len(
            db.query(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery["id"]).one().timeline or []
        )
    finally:
        db.close()

    def boom(*_args, **_kwargs):
        raise RuntimeError("falha simulada de auditoria")

    monkeypatch.setattr(delivery_ops, "_write_dispatch_audit", boom)

    bus = get_event_bus()
    bus.clear_history()
    with pytest.raises(RuntimeError):
        client.patch(
            f"/delivery/deliveries/{delivery['id']}/assign",
            headers=admin_headers,
            json={"driver_id": driver_id, "expected_version": delivery["version"]},
        )

    db = _db()
    try:
        record = db.query(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery["id"]).one()
        assert record.status == "PENDING"
        assert record.driver_id is None
        assert record.version == delivery["version"]
        assert len(record.timeline or []) == initial_timeline_len
    finally:
        db.close()
    assert _driver_status(client, admin_headers, driver_id) == "AVAILABLE"
    assert _audit_count(delivery["id"], "DELIVERY_ASSIGNED") == 0
    published = [e for e in bus.get_history(limit=200) if e.aggregate_id == delivery["id"]]
    assert all(e.type != EventType.DELIVERY_ASSIGNED for e in published)

    # Falha no meio da edição de viagem também reverte tudo.
    with pytest.raises(RuntimeError):
        client.patch(
            f"/delivery/deliveries/{delivery['id']}/trip",
            headers=admin_headers,
            json={"expected_version": delivery["version"], "priority": "URGENT"},
        )
    db = _db()
    try:
        record = db.query(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery["id"]).one()
        assert record.priority == "NORMAL"
        assert record.version == delivery["version"]
        assert len(record.timeline or []) == initial_timeline_len
    finally:
        db.close()
    assert _audit_count(delivery["id"], "DELIVERY_TRIP_UPDATED") == 0


# ── Eventos / WebSocket ──────────────────────────────────


def test_eventos_de_atribuicao_reatribuicao_e_viagem(client, admin_headers):
    from app.domain.events.event_bus import EventType, get_event_bus

    bus = get_event_bus()
    driver_a, _ = _create_driver(client, admin_headers, "evtA")
    driver_b, _ = _create_driver(client, admin_headers, "evtB")
    delivery = _create_delivery(client, admin_headers)
    delivery_id = delivery["id"]

    bus.clear_history()
    assigned = client.patch(
        f"/delivery/deliveries/{delivery_id}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a, "expected_version": delivery["version"]},
    )
    assert assigned.status_code == 200, assigned.text
    events = [e for e in bus.get_history(limit=200) if e.aggregate_id == delivery_id]
    types = {e.type for e in events}
    assert EventType.DELIVERY_ASSIGNED in types
    assert EventType.DISPATCH_ASSIGNED in types
    assigned_evt = next(e for e in events if e.type == EventType.DELIVERY_ASSIGNED)
    assert assigned_evt.data["delivery_id"] == delivery_id
    assert assigned_evt.data["driver_id"] == driver_a
    assert assigned_evt.data["reassigned"] is False
    assert assigned_evt.tenant_id == "default"

    version_after_assign = assigned.json()["delivery"]["version"]
    bus.clear_history()
    reassigned = client.patch(
        f"/delivery/deliveries/{delivery_id}/assign",
        headers=admin_headers,
        json={"driver_id": driver_b, "expected_version": version_after_assign},
    )
    assert reassigned.status_code == 200, reassigned.text
    events = bus.get_history(limit=200)
    types = [e.type for e in events]
    assert EventType.DELIVERY_ASSIGNED in types
    assert EventType.DISPATCH_ASSIGNED in types
    released = [e for e in events if e.type == EventType.DRIVER_AVAILABLE]
    assert any(e.aggregate_id == driver_a for e in released)
    assert any(e.type == EventType.DELIVERY_ASSIGNED and e.data.get("reassigned") is True for e in events)

    version_after_reassign = reassigned.json()["delivery"]["version"]
    bus.clear_history()
    updated = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={"expected_version": version_after_reassign, "priority": "URGENT"},
    )
    assert updated.status_code == 200, updated.text
    updated_events = [
        e for e in bus.get_history(limit=200) if e.aggregate_id == delivery_id and e.type == EventType.DELIVERY_UPDATED
    ]
    assert len(updated_events) == 1
    assert updated_events[0].data["action"] == "trip_updated"
    assert updated_events[0].data["priority"] == "URGENT"

    # Repetir a mesma edição (sem mudança real) não publica evento novo.
    bus.clear_history()
    same = client.patch(
        f"/delivery/deliveries/{delivery_id}/trip",
        headers=admin_headers,
        json={
            "expected_version": updated.json()["delivery"]["version"],
            "priority": "URGENT",
        },
    )
    assert same.status_code == 200, same.text
    assert same.json()["delivery"]["version"] == updated.json()["delivery"]["version"]
    assert not [e for e in bus.get_history(limit=200) if e.type == EventType.DELIVERY_UPDATED]


@pytest.mark.asyncio
async def test_delivery_updated_e_dispatch_assinados_e_roteados_para_websocket():
    import app.infrastructure.realtime.websocket as ws_module
    from app.domain.events.event_bus import DomainEvent, EventBus, EventType
    from app.infrastructure.realtime.websocket import ConnectionManager

    class FakeWS:
        def __init__(self, conn_id: int):
            self.conn_id = conn_id
            self.sent: list[str] = []

        async def accept(self):
            pass

        async def send_text(self, message: str):
            self.sent.append(message)

        def __hash__(self):
            return hash(("homws", self.conn_id))

    # A ponte assina delivery.updated, dispatch.* e route.*.
    bus = EventBus()
    original = ws_module.get_event_bus
    ws_module.get_event_bus = lambda: bus
    try:
        ws_module.setup_realtime_bridge()
    finally:
        ws_module.get_event_bus = original
    subscribed = set(bus._handlers.keys())
    assert EventType.DELIVERY_UPDATED in subscribed
    assert EventType.DISPATCH_ASSIGNED in subscribed
    assert EventType.ROUTE_OPTIMIZED in subscribed
    assert EventType.DRIVER_AVAILABLE in subscribed

    manager = ConnectionManager()
    tenant_ws = FakeWS(1)
    driver_ws = FakeWS(2)
    await manager.connect(tenant_ws, "tenant:default", {})
    await manager.connect(driver_ws, "driver:d1", {})

    updated = DomainEvent(
        type=EventType.DELIVERY_UPDATED,
        tenant_id="default",
        aggregate_id="del-1",
        data={"delivery_id": "del-1", "driver_id": "d1", "action": "trip_updated"},
    )
    await manager.broadcast_event(updated)
    tenant_msgs = [json.loads(m) for m in tenant_ws.sent]
    driver_msgs = [json.loads(m) for m in driver_ws.sent]
    assert any(m["event"]["type"] == "delivery.updated" for m in tenant_msgs)
    assert any(m["event"]["type"] == "delivery.updated" for m in driver_msgs)

    dispatched = DomainEvent(
        type=EventType.DISPATCH_ASSIGNED,
        tenant_id="default",
        aggregate_id="del-1",
        data={"delivery_id": "del-1", "driver_id": "d1"},
    )
    await manager.broadcast_event(dispatched)
    tenant_msgs = [json.loads(m) for m in tenant_ws.sent]
    driver_msgs = [json.loads(m) for m in driver_ws.sent]
    assert any(m["event"]["type"] == "dispatch.assigned" for m in tenant_msgs)
    assert any(m["event"]["type"] == "dispatch.assigned" for m in driver_msgs)


# ── Escopo e permissões ──────────────────────────────────


def test_driver_nao_ve_falhas_entregues_totais_de_colegas(client, admin_headers):
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    driver_a, headers_a = _create_driver(client, admin_headers, "scopeA")
    driver_b, _ = _create_driver(client, admin_headers, "scopeB")
    own = _create_delivery(client, admin_headers)
    assigned = client.patch(
        f"/delivery/deliveries/{own['id']}/assign",
        headers=admin_headers,
        json={"driver_id": driver_a},
    )
    assert assigned.status_code == 200, assigned.text

    now = datetime.utcnow().replace(microsecond=0)
    # Dados do colega B: uma entrega concluída e uma falha hoje. Removidos no
    # finally para não poluir o teste de desempenho (que roda no mesmo banco
    # de sessão) com contadores de hoje.
    delivered_id = f"hom-scope-b-del-{uuid.uuid4().hex[:8]}"
    failed_id = f"hom-scope-b-fail-{uuid.uuid4().hex[:8]}"
    db = _db()
    try:
        db.add(
            DeliveryRecord(
                delivery_id=delivered_id,
                tenant_id="default",
                order_id=f"hom-scope-b-ord-{uuid.uuid4().hex[:8]}",
                status="DELIVERED",
                version=2,
                customer_codigo="cli_b",
                customer_name="Cliente Entregue B",
                driver_id=driver_b,
                priority="NORMAL",
                assigned_at=now - timedelta(hours=2),
                delivered_at=now - timedelta(hours=1),
                timeline=[],
            )
        )
        db.add(
            DeliveryRecord(
                delivery_id=failed_id,
                tenant_id="default",
                order_id=f"hom-scope-b-failord-{uuid.uuid4().hex[:8]}",
                status="FAILED",
                version=3,
                customer_codigo="cli_b",
                customer_name="Cliente Secreto B",
                driver_id=driver_b,
                priority="NORMAL",
                assigned_at=now - timedelta(hours=2),
                failed_at=now - timedelta(minutes=30),
                failed_reason="ABSENT",
                timeline=[],
            )
        )
        db.commit()
    finally:
        db.close()

    try:
        admin_board = client.get("/delivery/dispatch/center", headers=admin_headers).json()
        scoped_res = client.get("/delivery/dispatch/center", headers=headers_a)
        assert scoped_res.status_code == 200, scoped_res.text
        scoped = scoped_res.json()

        assert [d["driver_id"] for d in scoped["drivers"]] == [driver_a]
        # Nenhum alerta/dado do colega B vaza para o entregador A.
        assert all(a.get("driver_id") in (None, driver_a) for a in scoped["alerts"])
        assert "Cliente Secreto B" not in json.dumps(scoped)
        assert scoped["summary"]["deliveries"]["delivered_today"] == 0
        assert scoped["summary"]["deliveries"]["failed_today"] == 0
        assert admin_board["summary"]["deliveries"]["delivered_today"] >= 1
        assert admin_board["summary"]["deliveries"]["failed_today"] >= 1
        assert (
            admin_board["summary"]["deliveries"]["delivered_today"] > scoped["summary"]["deliveries"]["delivered_today"]
        )
    finally:
        db = _db()
        try:
            db.query(DeliveryRecord).filter(DeliveryRecord.delivery_id.in_((delivered_id, failed_id))).delete(
                synchronize_session=False
            )
            db.commit()
        finally:
            db.close()


def test_driver_permissoes_de_mutacao_e_localizacao_propria(client, admin_headers):
    driver_a, headers_a = _create_driver(client, admin_headers, "permA")
    driver_b, _ = _create_driver(client, admin_headers, "permB")
    delivery = _create_delivery(client, admin_headers)

    # DRIVER não atribui, não edita viagem e não lê performance.
    assign = client.patch(
        f"/delivery/deliveries/{delivery['id']}/assign",
        headers=headers_a,
        json={"driver_id": driver_a},
    )
    assert assign.status_code == 403, assign.text
    trip = client.patch(
        f"/delivery/deliveries/{delivery['id']}/trip",
        headers=headers_a,
        json={"priority": "HIGH"},
    )
    assert trip.status_code == 403, trip.text
    perf = client.get("/delivery/dispatch/performance", headers=headers_a)
    assert perf.status_code == 403, perf.text

    # DRIVER só reporta a própria localização; a de outro entregador dá 403.
    own_loc = client.patch(
        f"/delivery/drivers/{driver_a}/location",
        headers=headers_a,
        json={"lat": -30.0346, "lng": -51.2177},
    )
    assert own_loc.status_code == 200, own_loc.text
    other_loc = client.patch(
        f"/delivery/drivers/{driver_b}/location",
        headers=headers_a,
        json={"lat": -30.1, "lng": -51.2},
    )
    assert other_loc.status_code == 403, other_loc.text

    # Sem token → 401.
    assert client.get("/delivery/dispatch/center").status_code == 401
    assert client.patch(f"/delivery/deliveries/{delivery['id']}/trip", json={"priority": "HIGH"}).status_code == 401
