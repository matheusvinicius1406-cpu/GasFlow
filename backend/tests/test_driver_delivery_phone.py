"""Telefone do cliente na lista de entregas do app (`GET /driver/deliveries`).

Regressão do P2-3 da auditoria de entrega: o endpoint devolvia
`DeliveryRecord.to_dict()`, que só carrega `customer_codigo` — o app recebia
`phone` vazio e o botão "Ligar" da tela de entrega ficava inútil.

O telefone é resolvido no cadastro de clientes **do mesmo tenant**; código sem
cliente não pode quebrar a listagem.
"""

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


def _active_driver(client, admin_headers, tag: str):
    res = client.post(
        "/admin/drivers",
        headers=admin_headers,
        json={
            "name": f"Entregador {tag}",
            "phone": "91999990000",
            "document": "111.111.111-11",
            "username": f"ph_{tag}_{uuid.uuid4().hex[:6]}",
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


def _create_client(client, admin_headers, telefone: str) -> str:
    res = client.post(
        "/clients/",
        headers=admin_headers,
        json={
            "nome": "Cliente Telefone",
            "telefone": telefone,
            "rua": "Rua das Cargas",
            "numero": "10",
            "bairro": "Centro",
        },
    )
    assert res.status_code in (200, 201), res.text
    return res.json()["codigo"]


def _create_and_assign(client, admin_headers, driver_id: str, customer_codigo: str) -> str:
    created = client.post(
        "/delivery/deliveries",
        headers=admin_headers,
        json={
            "order_id": f"ord_{uuid.uuid4().hex[:10]}",
            "customer_codigo": customer_codigo,
            "customer_name": "Cliente Telefone",
        },
    )
    assert created.status_code == 200, created.text
    delivery_id = created.json()["delivery"]["id"]
    assigned = client.patch(
        f"/delivery/deliveries/{delivery_id}/assign",
        headers=admin_headers,
        json={"driver_id": driver_id},
    )
    assert assigned.status_code == 200, assigned.text
    return delivery_id


def test_lista_traz_telefone_do_cliente(client, admin_headers):
    driver_id, driver_headers = _active_driver(client, admin_headers, "tel")
    codigo = _create_client(client, admin_headers, "(11) 98888-7777")
    delivery_id = _create_and_assign(client, admin_headers, driver_id, codigo)

    res = client.get("/driver/deliveries", headers=driver_headers)
    assert res.status_code == 200, res.text
    item = next(d for d in res.json()["deliveries"] if d["id"] == delivery_id)
    assert item["phone"] == "11988887777", "telefone normalizado precisa chegar ao app"


def test_codigo_sem_cliente_nao_quebra_e_nao_inventa_telefone(client, admin_headers):
    driver_id, driver_headers = _active_driver(client, admin_headers, "semtel")
    delivery_id = _create_and_assign(
        client, admin_headers, driver_id, f"fantasma_{uuid.uuid4().hex[:8]}"
    )

    res = client.get("/driver/deliveries", headers=driver_headers)
    assert res.status_code == 200, res.text
    item = next(d for d in res.json()["deliveries"] if d["id"] == delivery_id)
    assert item["phone"] in ("", None)


def test_telefone_de_outro_entregador_nao_aparece(client, admin_headers):
    """Isolamento: a lista é sempre do próprio entregador autenticado."""
    driver_a, headers_a = _active_driver(client, admin_headers, "tela")
    driver_b, _headers_b = _active_driver(client, admin_headers, "telb")
    codigo = _create_client(client, admin_headers, "11977776666")
    delivery_id = _create_and_assign(client, admin_headers, driver_b, codigo)

    res = client.get("/driver/deliveries", headers=headers_a)
    assert res.status_code == 200, res.text
    ids = {d["id"] for d in res.json()["deliveries"]}
    assert delivery_id not in ids
    assert all(d.get("phone") is None or d["id"] != delivery_id for d in res.json()["deliveries"])
