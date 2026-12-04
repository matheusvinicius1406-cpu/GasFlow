"""Coordenadas da entrega no contrato do app (`GET /driver/deliveries`).

O modelo `DeliveryRecord` já persiste `address_lat`/`address_lng` e o
`to_dict()` já os expõe em `address.lat/lng`. O que faltava era o app consumir
esses campos. Este teste fixa o contrato no backend:

- coordenada válida chega como número, com `coordinate_source=DELIVERY_ADDRESS`;
- coordenada ausente chega como `null` (e origem `null`) — nunca inventada;
- coordenada corrompida/fora da faixa geográfica é sanitizada para `null`;
- a entrega de outro entregador não aparece;
- o comprovante (`complete`) aceita coordenada opcional e a grava em
  `proof_data.coordinates` apenas quando há par válido.
"""

from __future__ import annotations

import uuid
from datetime import datetime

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
            "name": f"Entregador Coord {tag}",
            "phone": "91999990000",
            "document": "111.111.111-11",
            "username": f"coord_{tag}_{uuid.uuid4().hex[:6]}",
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


def _insert_delivery(
    driver_codigo: str,
    *,
    lat: float | None = -10.9472,
    lng: float | None = -37.0731,
    status: str = "ASSIGNED",
) -> str:
    from sqlalchemy.orm import Session as DBSession

    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    delivery_id = f"dlv-{uuid.uuid4().hex[:12]}"
    db = DBSession(bind=engine)
    try:
        db.add(
            DeliveryRecord(
                delivery_id=delivery_id,
                tenant_id="default",
                order_id=f"ord-{uuid.uuid4().hex[:8]}",
                status=status,
                version=1,
                driver_id=driver_codigo,
                customer_name="Cliente Coord",
                address_street="Rua Itabaiana",
                address_number="120",
                address_neighborhood="Centro",
                address_city="Aracaju",
                address_lat=lat,
                address_lng=lng,
            )
        )
        db.commit()
    finally:
        db.close()
    return delivery_id


def _driver_item(client, headers, delivery_id: str) -> dict:
    res = client.get("/driver/deliveries", headers=headers)
    assert res.status_code == 200, res.text
    return next(d for d in res.json()["deliveries"] if d["id"] == delivery_id)


def _proof_data(delivery_id: str) -> dict:
    from sqlalchemy.orm import Session as DBSession

    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    db = DBSession(bind=engine)
    try:
        record = db.query(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery_id).first()
        return dict(record.proof_data or {})
    finally:
        db.close()


def test_coordenada_valida_chega_ao_app(client, admin_headers):
    driver_id, headers = _active_driver(client, admin_headers, "ok")
    delivery_id = _insert_delivery(driver_id)

    address = _driver_item(client, headers, delivery_id)["address"]
    assert address["lat"] == pytest.approx(-10.9472)
    assert address["lng"] == pytest.approx(-37.0731)
    assert address["coordinate_source"] == "DELIVERY_ADDRESS"
    # O endereço formatado continua disponível (o app monta o texto a partir
    # das partes; campos nulos não podem quebrar).
    assert address["street"] == "Rua Itabaiana"
    assert address["city"] == "Aracaju"


def test_coordenada_ausente_e_explicita_e_nunca_inventada(client, admin_headers):
    driver_id, headers = _active_driver(client, admin_headers, "sem")
    delivery_id = _insert_delivery(driver_id, lat=None, lng=None)

    address = _driver_item(client, headers, delivery_id)["address"]
    assert address["lat"] is None
    assert address["lng"] is None
    assert address["coordinate_source"] is None


def test_coordenada_fora_da_faixa_e_sanitizada(client, admin_headers):
    driver_id, headers = _active_driver(client, admin_headers, "ruim")
    # 95° de latitude e 200° de longitude são impossíveis: o contrato devolve
    # null em vez de propagar um ponto inválido para a navegação.
    delivery_id = _insert_delivery(driver_id, lat=95.0, lng=200.0)

    address = _driver_item(client, headers, delivery_id)["address"]
    assert address["lat"] is None
    assert address["lng"] is None
    assert address["coordinate_source"] is None


def test_coordenada_de_outro_entregador_nao_aparece(client, admin_headers):
    _driver_a, headers_a = _active_driver(client, admin_headers, "isoA")
    driver_b, _headers_b = _active_driver(client, admin_headers, "isoB")
    delivery_id = _insert_delivery(driver_b)

    res = client.get("/driver/deliveries", headers=headers_a)
    assert res.status_code == 200, res.text
    assert delivery_id not in {d["id"] for d in res.json()["deliveries"]}


def test_complete_grava_coordenada_do_comprovante(client, admin_headers):
    driver_id, headers = _active_driver(client, admin_headers, "proof")
    delivery_id = _insert_delivery(driver_id, status="ARRIVED")

    res = client.post(
        f"/driver/deliveries/{delivery_id}/complete",
        headers=headers,
        json={
            "proof_type": "MANUAL_CONFIRMATION",
            "latitude": -10.9473,
            "longitude": -37.0732,
            "accuracy_m": 12.5,
            "client_timestamp": datetime(2026, 12, 4, 15, 0, 0).isoformat(),
        },
    )
    assert res.status_code == 200, res.text

    proof = _proof_data(delivery_id)
    assert proof["type"] == "MANUAL_CONFIRMATION"
    assert proof["driver_id"] == driver_id
    assert proof["coordinates"]["latitude"] == pytest.approx(-10.9473)
    assert proof["coordinates"]["longitude"] == pytest.approx(-37.0732)
    assert proof["coordinates"]["accuracy_m"] == pytest.approx(12.5)


def test_complete_sem_coordenada_nao_grava_ponto(client, admin_headers):
    driver_id, headers = _active_driver(client, admin_headers, "nopoint")
    delivery_id = _insert_delivery(driver_id, status="ARRIVED")

    res = client.post(
        f"/driver/deliveries/{delivery_id}/complete",
        headers=headers,
        json={"proof_type": "MANUAL_CONFIRMATION"},
    )
    assert res.status_code == 200, res.text

    proof = _proof_data(delivery_id)
    assert "coordinates" not in proof


def test_coordenada_fora_da_faixa_no_complete_e_recusada(client, admin_headers):
    driver_id, headers = _active_driver(client, admin_headers, "badpoint")
    delivery_id = _insert_delivery(driver_id, status="ARRIVED")

    res = client.post(
        f"/driver/deliveries/{delivery_id}/complete",
        headers=headers,
        json={"proof_type": "MANUAL_CONFIRMATION", "latitude": 120, "longitude": 10},
    )
    assert res.status_code == 422, res.text
    assert "coordinates" not in _proof_data(delivery_id)
