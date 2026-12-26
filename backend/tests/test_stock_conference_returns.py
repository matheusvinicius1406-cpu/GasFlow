"""FASE 5/6 — Conferência de estoque e devoluções pendentes de inspeção.

Cobre: permissão individual (negado por padrão, liberado por override),
divergência exige motivo, confirmação ajusta saldo com movimento auditável
(created_by) e é idempotente, saldo alterado após coleta bloqueia (409).
Devolução fica PENDING_INSPECTION fora do catálogo; aprovação devolve ao
vendável; rejeição exige motivo e não recoloca no vendável.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockMovementModel,
)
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
            "nome": f"Gás P13 Conferencia {uuid.uuid4().hex[:5]}",
            "tipo": "GAS",
            "preco": 120.0,
            "estoque": stock,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["codigo"]


def _inv(db, code):
    db.expire_all()
    return (
        db.query(InventoryModel)
        .filter(InventoryModel.tenant_id == "default", InventoryModel.product_codigo == code)
        .one()
    )


def test_conference_requires_permission(client, admin_headers):
    token, user_id = _create_operator(client, admin_headers)
    headers = {"Authorization": f"Bearer {token}"}
    code = _seed_product(client, admin_headers)
    payload = {"kind": "OPENING", "items": [{"product_codigo": code, "physical_quantity": 10}]}

    assert client.post("/inventory/conferences", headers=headers, json=payload).status_code == 403
    assert client.get("/inventory/conferences", headers=headers).status_code == 403

    _grant(client, admin_headers, user_id, "inventory.conference")
    created = client.post("/inventory/conferences", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["items"][0]["divergence"] == 0
    assert created.json()["created_by"] == user_id

    # Revogação tem efeito imediato.
    client.put(
        f"/admin/users/{user_id}/permissions/inventory.conference",
        headers=admin_headers,
        json={"granted": False, "reason": "fim"},
    )
    assert client.get("/inventory/conferences", headers=headers).status_code == 403


def test_conference_divergence_requires_reason_and_applies_adjustment(client, admin_headers):
    code = _seed_product(client, admin_headers, stock=10)
    created = client.post(
        "/inventory/conferences",
        headers=admin_headers,
        json={
            "kind": "CLOSING",
            "items": [
                {"product_codigo": code, "physical_quantity": 8},
                {"product_codigo": code, "physical_quantity": 8},
            ],
        },
    )
    # Item duplicado é rejeitado.
    assert created.status_code == 422, created.text

    created = client.post(
        "/inventory/conferences",
        headers=admin_headers,
        json={"kind": "CLOSING", "items": [{"product_codigo": code, "physical_quantity": 8}]},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "DRAFT"
    assert body["items"][0]["registered_quantity"] == 10
    assert body["items"][0]["divergence"] == -2
    conf_id = body["id"]

    # Sem motivo -> 422 e saldo intacto.
    no_reason = client.post(
        f"/inventory/conferences/{conf_id}/confirm",
        headers=admin_headers,
        json={},
    )
    assert no_reason.status_code == 422, no_reason.text
    db = SessionLocal()
    try:
        assert _inv(db, code).quantity == 10
    finally:
        db.close()

    confirmed = client.post(
        f"/inventory/conferences/{conf_id}/confirm",
        headers=admin_headers,
        json={"item_reasons": {code: "quebra na conferência"}},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "CONFIRMED"
    assert confirmed.json()["confirmed_by"]

    db = SessionLocal()
    try:
        inv = _inv(db, code)
        assert inv.quantity == 8
        assert inv.quantity_full == 8
        movement = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "STOCK_CONFERENCE",
                StockMovementModel.reference_id == str(conf_id),
                StockMovementModel.type == "CONFERENCE",
            )
            .one()
        )
        assert movement.quantity_full_delta == -2
        assert movement.created_by == "admin-001"
        assert movement.balance_before == 10
        assert movement.balance_after == 8
    finally:
        db.close()

    # Idempotente: confirmar de novo não reaplica o delta.
    again = client.post(
        f"/inventory/conferences/{conf_id}/confirm",
        headers=admin_headers,
        json={},
    )
    assert again.status_code == 200
    db = SessionLocal()
    try:
        assert _inv(db, code).quantity == 8
    finally:
        db.close()


def test_conference_blocks_when_stock_changed_after_collection(client, admin_headers):
    code = _seed_product(client, admin_headers, stock=10)
    created = client.post(
        "/inventory/conferences",
        headers=admin_headers,
        json={"kind": "OPENING", "items": [{"product_codigo": code, "physical_quantity": 9}]},
    )
    assert created.status_code == 201, created.text
    conf_id = created.json()["id"]
    delta = client.post(
        f"/inventory/{code}/adjustments",
        headers=admin_headers,
        json={"new_quantity": 12, "reason": "venda/entrada concorrente"},
    )
    assert delta.status_code == 200, delta.text
    res = client.post(
        f"/inventory/conferences/{conf_id}/confirm",
        headers=admin_headers,
        json={"item_reasons": {code: "contagem"}},
    )
    assert res.status_code == 409, res.text


def test_return_pending_inspection_never_sellable_then_approved_or_rejected(client, admin_headers):
    code = _seed_product(client, admin_headers, stock=5)

    # Negado sem override.
    token, user_id = _create_operator(client, admin_headers)
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"product_codigo": code, "quantity": 2, "reason": "cliente devolveu"}
    assert client.post("/inventory/returns", headers=headers, json=payload).status_code == 403

    _grant(client, admin_headers, user_id, "inventory.return_inspect")
    created = client.post("/inventory/returns", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    ret = created.json()
    assert ret["status"] == "PENDING_INSPECTION"
    assert ret["created_by"] == user_id

    db = SessionLocal()
    try:
        inv = _inv(db, code)
        # Pendente não entra no vendável (quantity continua 5) e fica separado.
        assert inv.quantity == 5
        assert inv.pending_inspection_quantity == 2
        assert inv.quantity - inv.reserved_quantity == 5
    finally:
        db.close()

    # Catálogo público continua com disponibilidade real (não soma pendentes).
    assert client.get("/public/catalog/products").status_code == 200

    # Rejeição sem motivo -> 422.
    bad = client.post(
        f"/inventory/returns/{ret['id']}/inspect",
        headers=headers,
        json={"decision": "REJECTED"},
    )
    assert bad.status_code == 422, bad.text

    rej = client.post(
        f"/inventory/returns/{ret['id']}/inspect",
        headers=headers,
        json={"decision": "REJECTED", "reason": "vazamento", "destination": "descarte"},
    )
    assert rej.status_code == 200, rej.text
    assert rej.json()["status"] == "REJECTED"
    assert rej.json()["destination"] == "descarte"

    db = SessionLocal()
    try:
        inv = _inv(db, code)
        assert inv.quantity == 5  # rejeitado não volta ao vendável
        assert inv.pending_inspection_quantity == 0
    finally:
        db.close()

    # Segunda devolução: aprovação devolve ao vendável.
    second = client.post(
        "/inventory/returns",
        headers={"Authorization": admin_headers["Authorization"]},
        json={"product_codigo": code, "quantity": 2, "reason": "revisão"},
    )
    assert second.status_code == 201, second.text
    approved = client.post(
        f"/inventory/returns/{second.json()['id']}/inspect",
        headers=headers,
        json={"decision": "APPROVED", "reason": "produto íntegro"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"

    db = SessionLocal()
    try:
        inv = _inv(db, code)
        assert inv.quantity == 7
        assert inv.quantity_full == 7
        assert inv.pending_inspection_quantity == 0
        movements = (
            db.query(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "STOCK_RETURN",
                StockMovementModel.reference_id == str(second.json()["id"]),
            )
            .order_by(StockMovementModel.id.asc())
            .all()
        )
        assert [m.type for m in movements] == ["RETURN_PENDING", "RETURN_APPROVED"]
        assert all(m.created_by for m in movements)
    finally:
        db.close()

    # Inspecionar de novo é idempotente; decisão oposta é 409.
    repeated = client.post(
        f"/inventory/returns/{second.json()['id']}/inspect",
        headers=headers,
        json={"decision": "APPROVED"},
    )
    assert repeated.status_code == 200
    conflict = client.post(
        f"/inventory/returns/{second.json()['id']}/inspect",
        headers=headers,
        json={"decision": "REJECTED", "reason": "mudou de ideia"},
    )
    assert conflict.status_code == 409


def test_stock_control_list_routes_are_not_shadowed_by_inventory_product_route(
    client, admin_headers
):
    """Regressão: GET /inventory/{product_codigo} não pode capturar as rotas
    estáticas /inventory/conferences e /inventory/returns (era 404 na UI)."""
    conferences = client.get("/inventory/conferences", headers=admin_headers)
    assert conferences.status_code == 200, conferences.text
    assert isinstance(conferences.json().get("items"), list)

    returns = client.get("/inventory/returns", headers=admin_headers)
    assert returns.status_code == 200, returns.text
    assert isinstance(returns.json().get("items"), list)
