"""Autorização de `GET /delivery/deliveries` (M2.17-E).

O endpoint usava só `get_tenant_context`: qualquer membro do tenant listava
todas as entregas e ainda escolhia `driver_id` pela query string. A regra
passou a ser:

- ADMIN/MANAGER/OPERATOR/VIEWER (operação logística): entregas do tenant.
- DRIVER: apenas as do próprio vínculo; `driver_id` da query é ignorado.
- CUSTOMER/SERVICE/desconhecido: 403.
- Sem token: 401.

Cobre também o detalhe por id, que antes expunha a entrega de outro entregador.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.domain.security.models import SystemRole, TenantContext
from app.main import app
from app.presentation.api.logistics.delivery_ops import _scoped_driver_id


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _make_driver(client, admin_headers, tag: str):
    """Cria entregador com login e devolve (driver_id, headers)."""
    res = client.post(
        "/admin/drivers",
        headers=admin_headers,
        json={
            "name": f"Entregador {tag}",
            "phone": "91999990000",
            "document": "111.111.111-11",
            "username": f"authz_{tag}_{uuid.uuid4().hex[:6]}",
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


@pytest.fixture(scope="module")
def scenario(client, admin_headers):
    """Duas entregas no tenant default (uma por entregador) e uma em outro tenant."""
    from sqlalchemy.orm import Session as DBSession

    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )

    driver_a, headers_a = _make_driver(client, admin_headers, "a")
    driver_b, headers_b = _make_driver(client, admin_headers, "b")

    db = DBSession(bind=engine)
    try:
        repo = SQLAlchemyDeliveryPersistenceRepository(db, "default")
        own_a = f"dlv-a-{uuid.uuid4().hex[:8]}"
        own_b = f"dlv-b-{uuid.uuid4().hex[:8]}"
        repo.create_delivery(own_a, order_id=f"ord-a-{uuid.uuid4().hex[:6]}", customer_name="Cliente A")
        repo.create_delivery(own_b, order_id=f"ord-b-{uuid.uuid4().hex[:6]}", customer_name="Cliente B")
        assert repo.assign_delivery(own_a, driver_a, None, version=1)
        assert repo.assign_delivery(own_b, driver_b, None, version=1)

        other_tenant = f"dlv-x-{uuid.uuid4().hex[:8]}"
        repo_other = SQLAlchemyDeliveryPersistenceRepository(db, "tenant-b")
        repo_other.create_delivery(other_tenant, order_id="ord-x", customer_name="Outro tenant")
    finally:
        db.close()

    return {
        "driver_a": driver_a,
        "driver_b": driver_b,
        "headers_a": headers_a,
        "headers_b": headers_b,
        "own_a": own_a,
        "own_b": own_b,
        "other_tenant": other_tenant,
    }


class TestListDeliveriesAuthorization:
    def test_requires_authentication(self, client):
        assert client.get("/delivery/deliveries").status_code == 401

    def test_admin_sees_tenant_deliveries(self, client, admin_headers, scenario):
        res = client.get("/delivery/deliveries", headers=admin_headers)
        assert res.status_code == 200, res.text
        ids = {d["id"] for d in res.json()["deliveries"]}
        assert {scenario["own_a"], scenario["own_b"]} <= ids

    def test_admin_filter_by_driver_id(self, client, admin_headers, scenario):
        res = client.get(
            "/delivery/deliveries",
            headers=admin_headers,
            params={"driver_id": scenario["driver_a"]},
        )
        assert res.status_code == 200, res.text
        drivers = {d.get("driver_id") for d in res.json()["deliveries"]}
        assert drivers == {scenario["driver_a"]}

    def test_driver_sees_only_own(self, client, scenario):
        res = client.get("/delivery/deliveries", headers=scenario["headers_a"])
        assert res.status_code == 200, res.text
        ids = {d["id"] for d in res.json()["deliveries"]}
        assert scenario["own_a"] in ids
        assert scenario["own_b"] not in ids
        assert scenario["other_tenant"] not in ids

    def test_driver_cannot_spoof_driver_id(self, client, scenario):
        """Query string não amplia escopo: pedir o id do colega devolve as próprias."""
        res = client.get(
            "/delivery/deliveries",
            headers=scenario["headers_a"],
            params={"driver_id": scenario["driver_b"]},
        )
        assert res.status_code == 200, res.text
        ids = {d["id"] for d in res.json()["deliveries"]}
        assert scenario["own_b"] not in ids
        assert scenario["own_a"] in ids

    def test_other_tenant_delivery_not_visible(self, client, admin_headers, scenario):
        res = client.get("/delivery/deliveries", headers=admin_headers)
        ids = {d["id"] for d in res.json()["deliveries"]}
        assert scenario["other_tenant"] not in ids


class TestGetDeliveryAuthorization:
    def test_driver_reads_own(self, client, scenario):
        res = client.get(f"/delivery/deliveries/{scenario['own_a']}", headers=scenario["headers_a"])
        assert res.status_code == 200, res.text
        assert res.json()["delivery"]["id"] == scenario["own_a"]

    def test_driver_cannot_read_another_drivers_delivery(self, client, scenario):
        res = client.get(f"/delivery/deliveries/{scenario['own_b']}", headers=scenario["headers_a"])
        assert res.status_code == 404, res.text

    def test_admin_reads_any_tenant_delivery(self, client, admin_headers, scenario):
        res = client.get(f"/delivery/deliveries/{scenario['own_b']}", headers=admin_headers)
        assert res.status_code == 200, res.text


class TestScopePolicy:
    """Regra de escopo por papel, independente do HTTP."""

    @pytest.mark.parametrize("role", [SystemRole.CUSTOMER, SystemRole.SERVICE])
    def test_non_logistics_roles_denied(self, role):
        from fastapi import HTTPException

        ctx = TenantContext(user_id="u", tenant_id="default", role=role)
        with pytest.raises(HTTPException) as exc:
            _scoped_driver_id(ctx, None)
        assert exc.value.status_code == 403

    @pytest.mark.parametrize("role", [SystemRole.ADMIN, SystemRole.MANAGER, SystemRole.OPERATOR])
    def test_operator_roles_keep_filter(self, role):
        ctx = TenantContext(user_id="u", tenant_id="default", role=role)
        assert _scoped_driver_id(ctx, "drv-1") == "drv-1"

    def test_driver_without_link_denied(self):
        from fastapi import HTTPException

        ctx = TenantContext(user_id="u", tenant_id="default", role=SystemRole.DRIVER)
        with pytest.raises(HTTPException) as exc:
            _scoped_driver_id(ctx, "drv-1")
        assert exc.value.status_code == 403

    def test_driver_scope_ignores_requested(self):
        ctx = TenantContext(user_id="u", tenant_id="default", role=SystemRole.DRIVER, driver_id="drv-own")
        assert _scoped_driver_id(ctx, "drv-other") == "drv-own"
