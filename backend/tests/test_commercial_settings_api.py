"""Configurações comerciais (Desktop) — API administrativa.

Cobre: somente admin lê/grava (funcionário 403, anônimo 401), validações de
horários/bairros/fuso/depot, persistência, edição de preços com validação de
combinação, histórico auditado e não alteração do `ordering_enabled`.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.domain.settings.models import DEFAULT_SETTINGS
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def _restore_commercial_settings():
    """Restaura as chaves alteradas neste módulo ao final (banco da suíte é compartilhado)."""
    yield
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.settings_model import SystemSettingModel

    defaults = {key: value for key, _cat, value, _desc in DEFAULT_SETTINGS}
    keys = (
        "commerce.weekly_schedule",
        "commerce.delivery_neighborhoods",
        "commerce.cancellation_policy",
        "timezone",
        "commerce.depot_latitude",
        "commerce.depot_longitude",
    )
    db = SessionLocal()
    try:
        for key in keys:
            if key not in defaults:
                continue
            row = db.get(SystemSettingModel, key)
            if row is not None:
                row.value = defaults[key]
                row.updated_by = "test-restore"
        db.commit()
    finally:
        db.close()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _create_operator(client, admin_headers) -> str:
    username = f"cs_{uuid.uuid4().hex[:8]}"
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
    login = client.post("/auth/login", json={"username": username, "password": "InitialPass1!"})
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    changed = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "InitialPass1!", "new_password": "OperatorPass1!"},
    )
    assert changed.status_code == 200, changed.text
    return token


def _seed_product(client, admin_headers) -> str:
    res = client.post(
        "/products/",
        headers=admin_headers,
        json={
            "nome": f"Gás P13 Config {uuid.uuid4().hex[:5]}",
            "tipo": "GAS",
            "preco": 120.0,
            "estoque": 1,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["codigo"]


def test_settings_only_admin_reads_and_writes(client, admin_headers):
    assert client.get("/settings/commercial").status_code == 401
    assert client.put("/settings/commercial", json={"cancellation_policy": "x"}).status_code == 401
    op_token = _create_operator(client, admin_headers)
    op_headers = {"Authorization": f"Bearer {op_token}"}
    assert client.get("/settings/commercial", headers=op_headers).status_code == 403
    assert (
        client.put(
            "/settings/commercial",
            headers=op_headers,
            json={"cancellation_policy": "x"},
        ).status_code
        == 403
    )
    assert client.get("/settings/commercial/history", headers=op_headers).status_code == 403
    assert client.get("/settings/commercial", headers=admin_headers).status_code == 200


def test_settings_payload_exposes_rules_and_pending_decisions(client, admin_headers):
    res = client.get("/settings/commercial", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["delivery"]["free_delivery_max_km"] == 4.0
    assert body["delivery"]["above_free_km_fee"] == 5.0
    assert body["delivery"]["water_max_km"] == 2.8
    assert body["payments"]["prepaid"] == ["PIX"]
    assert body["payments"]["on_delivery"] == ["PIX", "DINHEIRO", "DEBITO", "CREDITO"]
    assert body["schedule"]["timezone"]
    assert set(body["schedule"]["weekly_schedule"].keys()) == {str(i) for i in range(7)}
    keys = {item["key"] for item in body["pending_decisions"]}
    assert {"depot_coordinates", "minimum_order", "p13_max_distance"} <= keys
    assert "ordering" in body
    assert "orders_enabled_setting" in body["ordering"]
    assert "block_reason" in body["ordering"]


def test_schedule_validation_and_persistence(client, admin_headers):
    bad_format = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"weekly_schedule": {"0": {"start": "7h", "end": "20:00"}}},
    )
    assert bad_format.status_code == 422, bad_format.text

    bad_day = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"weekly_schedule": {"9": {"start": "07:00", "end": "20:00"}}},
    )
    assert bad_day.status_code == 422, bad_day.text

    empty = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"weekly_schedule": {"0": None, "6": None}},
    )
    assert empty.status_code == 422, empty.text

    schedule = {
        str(d): {"start": "07:00", "end": "20:00"} for d in range(6)
    }
    schedule["6"] = {"start": "07:00", "end": "13:00"}
    ok = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"weekly_schedule": schedule},
    )
    assert ok.status_code == 200, ok.text
    saved = ok.json()["schedule"]["weekly_schedule"]
    assert saved["0"]["start"] == "07:00" and saved["0"]["end"] == "20:00"
    assert saved["6"]["start"] == "07:00" and saved["6"]["end"] == "13:00"

    reloaded = client.get("/settings/commercial", headers=admin_headers)
    assert reloaded.json()["schedule"]["weekly_schedule"]["6"]["end"] == "13:00"


def test_neighborhoods_validation_and_preserve_maracuera(client, admin_headers):
    bad = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"delivery_neighborhoods": ["  ", ""]},
    )
    assert bad.status_code == 422, bad.text

    res = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={
            "delivery_neighborhoods": [
                "Cruzeiro",
                "Maracuera",
                " maracuera ",
                "Agulha",
            ]
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["neighborhoods"] == ["Cruzeiro", "Maracuera", "Agulha"]


def test_cancellation_policy_and_timezone_validation(client, admin_headers):
    bad_tz = client.put(
        "/settings/commercial", headers=admin_headers, json={"timezone": "Marte/Olympus"}
    )
    assert bad_tz.status_code == 422, bad_tz.text

    ok = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"cancellation_policy": "Cancelamento gratuito antes do despacho.", "timezone": "America/Belem"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["cancellation_policy"] == "Cancelamento gratuito antes do despacho."
    assert ok.json()["schedule"]["timezone"] == "America/Belem"


def test_depot_coordinates_requires_pair_and_can_clear(client, admin_headers):
    only_lat = client.put(
        "/settings/commercial", headers=admin_headers, json={"depot_latitude": -1.3}
    )
    assert only_lat.status_code == 422, only_lat.text

    out_of_range = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"depot_latitude": 999, "depot_longitude": 0},
    )
    assert out_of_range.status_code == 422, out_of_range.text

    ok = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"depot_latitude": -1.3, "depot_longitude": -48.5},
    )
    assert ok.status_code == 200, ok.text
    depot = ok.json()["delivery"]["depot"]
    assert depot is not None and depot["source"] == "settings"
    assert depot["latitude"] == -1.3 and depot["longitude"] == -48.5

    cleared = client.put(
        "/settings/commercial", headers=admin_headers, json={"clear_depot": True}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["delivery"]["depot"] is None
    assert cleared.json()["delivery"]["depot_configured"] is False


def test_ordering_enabled_cannot_be_changed_by_commercial_api(client, admin_headers):
    before = client.get("/settings/commercial", headers=admin_headers).json()["ordering"][
        "orders_enabled_setting"
    ]
    rejected = client.put(
        "/settings/commercial",
        headers=admin_headers,
        json={"ordering_enabled": not before},
    )
    # Campo não pertence à API administrativa (rejeitado pela validação).
    assert rejected.status_code == 422, rejected.text
    after = client.get("/settings/commercial", headers=admin_headers).json()["ordering"][
        "orders_enabled_setting"
    ]
    assert after == before


def test_price_edit_and_stock_bump_catalog_version_and_public_catalog(client, admin_headers):
    code = _seed_product(client, admin_headers)
    v1 = client.get("/public/catalog/version").json()["version"]

    ok = client.put(
        f"/settings/commercial/products/{code}",
        headers=admin_headers,
        json={
            "preco": 121.5,
            "cartao_habilitado": True,
            "preco_cartao_1x": 126.5,
            "preco_cartao_2x": 131.0,
        },
    )
    assert ok.status_code == 200, ok.text
    v2 = client.get("/public/catalog/version").json()["version"]
    assert v2 != v1

    catalog = client.get("/public/catalog/products").json()
    item = {row["codigo"]: row for row in catalog}[code]
    assert item["preco"] == 121.5
    assert item["preco_cartao_1x"] == 126.5

    # Estoque alterado pelo Desktop/fluxo de inventário também muda a versão.
    adj = client.post(
        f"/inventory/{code}/adjustments",
        headers=admin_headers,
        json={"new_quantity": 0, "reason": "teste de sincronização"},
    )
    assert adj.status_code == 200, adj.text
    v3 = client.get("/public/catalog/version").json()["version"]
    assert v3 != v2
    catalog = client.get("/public/catalog/products").json()
    item = {row["codigo"]: row for row in catalog}[code]
    assert item["disponivel"] is False


def test_product_price_edit_validation_persistence_and_history(client, admin_headers):
    code = _seed_product(client, admin_headers)

    # Cartão habilitado sem preço 1x → 422.
    bad = client.put(
        f"/settings/commercial/products/{code}",
        headers=admin_headers,
        json={"cartao_habilitado": True},
    )
    assert bad.status_code == 422, bad.text

    ok = client.put(
        f"/settings/commercial/products/{code}",
        headers=admin_headers,
        json={
            "preco": 120.0,
            "cartao_habilitado": True,
            "preco_cartao_1x": 125.0,
            "preco_cartao_2x": 130.0,
        },
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["preco"] == 120.0
    assert ok.json()["preco_cartao_1x"] == 125.0
    assert ok.json()["preco_cartao_2x"] == 130.0

    # 2x menor que 1x → 422.
    worse = client.put(
        f"/settings/commercial/products/{code}",
        headers=admin_headers,
        json={"preco_cartao_2x": 100.0},
    )
    assert worse.status_code == 422, worse.text

    # Persistência em nova leitura.
    listing = client.get("/settings/commercial", headers=admin_headers).json()["products"]
    saved = next(p for p in listing if p["codigo"] == code)
    assert saved["preco_cartao_2x"] == 130.0 and saved["cartao_habilitado"] is True

    # Histórico contém a alteração auditada.
    history = client.get("/settings/commercial/history?limit=20", headers=admin_headers)
    assert history.status_code == 200, history.text
    items = history.json()["items"]
    assert any(
        item["action"] == "COMMERCIAL_PRODUCT_UPDATED" and item["resource_id"] == code
        for item in items
    )
    assert any(item["action"] == "COMMERCIAL_CONFIG_UPDATED" for item in items)
    assert all(item["actor_id"] for item in items)

    # Produto inexistente → 404.
    missing = client.put(
        "/settings/commercial/products/NAOEXISTE",
        headers=admin_headers,
        json={"preco": 10.0},
    )
    assert missing.status_code == 404, missing.text
