"""RBAC individual: estoque negado por padrão e liberado só por override."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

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


def _seed_product(client, admin_headers, stock: int = 10) -> str:
    res = client.post(
        "/products/",
        headers=admin_headers,
        json={
            "nome": f"Gás P13 Teste RBAC {uuid.uuid4().hex[:5]}",
            "tipo": "GAS",
            "preco": 120.0,
            "estoque": stock,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["codigo"]


def test_unauthenticated_inventory_products_orders_401(client):
    assert client.get("/inventory/").status_code == 401
    assert client.get("/products/").status_code == 401
    assert client.get("/orders/").status_code == 401


def test_public_catalog_remains_public(client):
    assert client.get("/public/catalog/products").status_code == 200
    assert client.get("/public/catalog/config").status_code == 200


def test_operator_inventory_denied_by_default(client, admin_headers):
    token, _ = _create_operator(client, admin_headers)
    headers = {"Authorization": f"Bearer {token}"}
    code = _seed_product(client, admin_headers)

    assert client.get("/inventory/", headers=headers).status_code == 403
    assert client.get(f"/inventory/{code}", headers=headers).status_code == 403
    assert client.get(f"/inventory/{code}/movements", headers=headers).status_code == 403
    assert client.post(
        f"/inventory/{code}/entries",
        headers=headers,
        json={"quantity": 1, "reason": "tentativa"},
    ).status_code == 403
    assert client.post(
        f"/inventory/{code}/adjustments",
        headers=headers,
        json={"new_quantity": 5, "reason": "tentativa"},
    ).status_code == 403
    # Produtos: leitura permitida pelo papel, mutação exige escrita.
    assert client.get("/products/", headers=headers).status_code == 200


def test_override_grant_and_immediate_revocation(client, admin_headers):
    token, user_id = _create_operator(client, admin_headers)
    headers = {"Authorization": f"Bearer {token}"}
    code = _seed_product(client, admin_headers)

    # Antes do override: negado (e cache do loader pode ter sido populado).
    assert client.get("/inventory/", headers=headers).status_code == 403

    grant = client.put(
        f"/admin/users/{user_id}/permissions/inventory.read",
        headers=admin_headers,
        json={"granted": True, "reason": "teste"},
    )
    assert grant.status_code == 200, grant.text
    assert client.get("/inventory/", headers=headers).status_code == 200
    assert client.get(f"/inventory/{code}/movements", headers=headers).status_code == 200

    # Revogação surte efeito na próxima requisição, sem esperar TTL de 60s.
    revoke = client.put(
        f"/admin/users/{user_id}/permissions/inventory.read",
        headers=admin_headers,
        json={"granted": False, "reason": "fim do teste"},
    )
    assert revoke.status_code == 200, revoke.text
    assert client.get("/inventory/", headers=headers).status_code == 403


def test_adjust_can_be_granted_but_supply_remains_admin_only(client, admin_headers):
    token, user_id = _create_operator(client, admin_headers)
    headers = {"Authorization": f"Bearer {token}"}
    code = _seed_product(client, admin_headers, stock=10)

    assert client.put(
        f"/admin/users/{user_id}/permissions/inventory.adjust",
        headers=admin_headers,
        json={"granted": True},
    ).status_code == 200
    assert client.put(
        f"/admin/users/{user_id}/permissions/inventory.read",
        headers=admin_headers,
        json={"granted": True},
    ).status_code == 200

    adj = client.post(
        f"/inventory/{code}/adjustments",
        headers=headers,
        json={"new_quantity": 8, "reason": "contagem"},
    )
    assert adj.status_code == 200, adj.text
    # Abastecimento (entrada) continua exclusivo do admin.
    ent = client.post(
        f"/inventory/{code}/entries",
        headers=headers,
        json={"quantity": 2, "reason": "tentativa"},
    )
    assert ent.status_code == 403


def test_operator_cannot_self_promote_or_manage_permissions(client, admin_headers):
    token, user_id = _create_operator(client, admin_headers)
    headers = {"Authorization": f"Bearer {token}"}

    res = client.put(
        f"/admin/users/{user_id}/permissions/inventory.read",
        headers=headers,
        json={"granted": True},
    )
    assert res.status_code == 403
    assert client.get(f"/admin/users/{user_id}/permissions", headers=headers).status_code == 403
    assert client.put(
        f"/admin/users/{user_id}/permissions/inventory.read",
        headers=admin_headers,
        json={"granted": True},
    ).status_code == 200
    # Mesmo com permissão de estoque, não gerencia permissões.
    assert client.put(
        f"/admin/users/{user_id}/permissions/inventory.adjust",
        headers=headers,
        json={"granted": True},
    ).status_code == 403


def test_wildcard_override_rejected_and_history_audited(client, admin_headers):
    _, user_id = _create_operator(client, admin_headers)
    assert client.put(
        f"/admin/users/{user_id}/permissions/admin.*",
        headers=admin_headers,
        json={"granted": True},
    ).status_code == 400
    assert client.put(
        f"/admin/users/{user_id}/permissions/inventory.read",
        headers=admin_headers,
        json={"granted": True},
    ).status_code == 200
    assert client.delete(
        f"/admin/users/{user_id}/permissions/inventory.read",
        headers=admin_headers,
    ).status_code == 200

    hist = client.get(f"/admin/users/{user_id}/permissions/history", headers=admin_headers)
    assert hist.status_code == 200, hist.text
    actions = [r["action"] for r in hist.json()["records"]]
    assert "PERMISSION_OVERRIDE_GRANTED" in actions
    assert "PERMISSION_OVERRIDE_REMOVED" in actions
    rec = next(r for r in hist.json()["records"] if r["action"] == "PERMISSION_OVERRIDE_GRANTED")
    assert rec["actor_id"]
    assert rec["after_json"]["permission"] == "inventory.read"
    assert rec["after_json"]["result"] == "SUCCESS"
    assert rec["resource_id"] == user_id

    # Override removido: lista limpa.
    listing = client.get(f"/admin/users/{user_id}/permissions", headers=admin_headers)
    assert listing.status_code == 200
    assert listing.json()["overrides"] == []
