"""Contrato de `PATCH /orders/{codigo}/status` (M2.17-D).

Regressão do 422 observado em campo: pedido inexistente respondia
`422 {"detail": "404: Pedido não encontrado"}` porque o `except Exception`
do endpoint rebaixava o `HTTPException(404)` lançado dentro do `try`.
O contrato correto diferencia:

- 404  → pedido inexistente / de outro tenant (via repositório escopado);
- 401  → sem autenticação;
- 422  → corpo inválido, status desconhecido ou transição proibida;
- 200  → transição válida (idempotente na repetição).

Isolamento multi-tenant já é coberto por `test_tenant_isolation.py`; aqui o
foco é o contrato HTTP do endpoint e a persistência do estado final.
"""

from __future__ import annotations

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


_counter = 0


def _unique() -> int:
    global _counter
    _counter += 1
    return _counter


def _create_order(client, headers, suffix: str = "") -> str:
    """Cria cliente, produto, estoque e pedido; devolve o código do pedido."""
    n = _unique()

    client_resp = client.post(
        "/clients/",
        json={
            "nome": f"StatusTest Client {n} {suffix}",
            "telefone": f"119888{n:06d}",
            "rua": "Rua Teste",
            "numero": str(n),
            "bairro": "Centro",
        },
        headers=headers,
    )
    assert client_resp.status_code == 200, client_resp.text

    prod_resp = client.post(
        "/products/",
        json={"nome": f"StatusTest Product {n} {suffix}", "preco": 50.0, "tipo": "GAS"},
        headers=headers,
    )
    assert prod_resp.status_code == 200, prod_resp.text

    stock_resp = client.post(
        f"/inventory/{prod_resp.json()['codigo']}/entries",
        json={"quantity": 10},
        headers=headers,
    )
    assert stock_resp.status_code == 200, stock_resp.text

    order_resp = client.post(
        "/orders/",
        json={
            "client_codigo": client_resp.json()["codigo"],
            "items": [{"product_codigo": prod_resp.json()["codigo"], "quantity": 1}],
        },
        headers=headers,
    )
    assert order_resp.status_code == 200, order_resp.text
    return order_resp.json()["codigo"]


class TestOrderStatusPatch:
    def test_valid_transition_persists(self, client, admin_headers):
        codigo = _create_order(client, admin_headers, "valid")

        res = client.patch(
            f"/orders/{codigo}/status",
            json={"status": "CONFIRMED"},
            headers=admin_headers,
        )
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "CONFIRMED"

        persisted = client.get(f"/orders/{codigo}", headers=admin_headers)
        assert persisted.status_code == 200, persisted.text
        assert persisted.json()["status"] == "CONFIRMED"

    def test_repeat_is_idempotent(self, client, admin_headers):
        codigo = _create_order(client, admin_headers, "repeat")

        first = client.patch(
            f"/orders/{codigo}/status", json={"status": "CONFIRMED"}, headers=admin_headers
        )
        second = client.patch(
            f"/orders/{codigo}/status", json={"status": "CONFIRMED"}, headers=admin_headers
        )
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert second.json()["status"] == "CONFIRMED"

    def test_missing_order_returns_404_not_422(self, client, admin_headers):
        """Regressão do bug de campo: 404 não pode virar 422."""
        res = client.patch(
            "/orders/nao-existe-xyz/status",
            json={"status": "CONFIRMED"},
            headers=admin_headers,
        )
        assert res.status_code == 404, res.text
        assert res.json()["detail"] == "Pedido não encontrado"

    def test_invalid_transition_rejected(self, client, admin_headers):
        codigo = _create_order(client, admin_headers, "invalid-transition")

        # PENDING → DELIVERED não está em VALID_TRANSITIONS.
        res = client.patch(
            f"/orders/{codigo}/status",
            json={"status": "DELIVERED"},
            headers=admin_headers,
        )
        assert res.status_code == 422, res.text

        persisted = client.get(f"/orders/{codigo}", headers=admin_headers)
        assert persisted.json()["status"] == "PENDING"

    def test_unknown_status_rejected(self, client, admin_headers):
        codigo = _create_order(client, admin_headers, "unknown-status")

        res = client.patch(
            f"/orders/{codigo}/status",
            json={"status": "BANANA"},
            headers=admin_headers,
        )
        assert res.status_code == 422, res.text

    def test_missing_status_field_rejected(self, client, admin_headers):
        codigo = _create_order(client, admin_headers, "missing-field")

        res = client.patch(f"/orders/{codigo}/status", json={}, headers=admin_headers)
        assert res.status_code == 422, res.text

    def test_empty_status_rejected(self, client, admin_headers):
        codigo = _create_order(client, admin_headers, "empty-status")

        res = client.patch(
            f"/orders/{codigo}/status", json={"status": ""}, headers=admin_headers
        )
        assert res.status_code == 422, res.text

    def test_requires_authentication(self, client, admin_headers):
        codigo = _create_order(client, admin_headers, "no-auth")

        res = client.patch(f"/orders/{codigo}/status", json={"status": "CONFIRMED"})
        assert res.status_code == 401, res.text
