"""Histórico de entregas e comprovantes do app do entregador (Fase 3).

Fixa o contrato de:

- `GET /driver/history` — só estados finais, escopado no entregador autenticado,
  com paginação por `limit/offset` e `has_more` sem `count(*)` global;
- `POST /driver/deliveries/{id}/proof` — foto/assinatura validada por conteúdo
  (Pillow), integridade por SHA-256, limites por tipo e bloqueio após conclusão;
- `GET /driver/deliveries/{id}/proof/{proof_id}` — download só pelo dono.

Não há homologação em aparelho: isto valida contrato e persistência no backend.
"""

from __future__ import annotations

import io
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image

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


@pytest.fixture(autouse=True)
def proof_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GASFLOW_PROOF_DIR", str(tmp_path / "proofs"))
    return tmp_path / "proofs"


def _new_driver(client, admin_headers, tag: str):
    res = client.post(
        "/admin/drivers",
        headers=admin_headers,
        json={
            "name": f"Entregador F3 {tag}",
            "phone": "91999990000",
            "document": "111.111.111-11",
            "username": f"f3_{tag}_{uuid.uuid4().hex[:6]}",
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


def _delivery(driver: str, *, status: str = "ARRIVED", tenant: str = "default") -> str:
    from sqlalchemy.orm import Session as DBSession

    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    delivery_id = f"dlv-{uuid.uuid4().hex[:12]}"
    db = DBSession(bind=engine)
    try:
        db.add(
            DeliveryRecord(
                delivery_id=delivery_id,
                tenant_id=tenant,
                order_id=f"ord-{uuid.uuid4().hex[:8]}",
                status=status,
                version=1,
                driver_id=driver,
                customer_name="Cliente Histórico",
                address_street="Rua Itabaiana",
                address_number="120",
                address_city="Aracaju",
                address_lat=-10.9472,
                address_lng=-37.0731,
            )
        )
        db.commit()
    finally:
        db.close()
    return delivery_id


def _png(color=(200, 40, 40), size=(64, 64)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _upload(client, headers, delivery_id: str, *, kind="PHOTO", content=None, name="p.png"):
    return client.post(
        f"/driver/deliveries/{delivery_id}/proof",
        headers=headers,
        data={"kind": kind, "notes": "porta azul"},
        files={"file": (name, content if content is not None else _png(), "image/png")},
    )


def test_history_and_proof_require_authentication(client):
    assert client.get("/driver/history").status_code == 401
    response = client.post(
        "/driver/deliveries/dl-qualquer/proof",
        data={"kind": "PHOTO"},
        files={"file": ("p.png", _png(), "image/png")},
    )
    assert response.status_code == 401


def test_history_only_terminal_and_scoped_to_driver(client, admin_headers):
    driver_a, headers_a = _new_driver(client, admin_headers, "hist")
    driver_b, headers_b = _new_driver(client, admin_headers, "outro")

    delivered_a = _delivery(driver_a, status="DELIVERED")
    _delivery(driver_a, status="ASSIGNED")
    delivered_b = _delivery(driver_b, status="DELIVERED")

    res = client.get("/driver/history", headers=headers_a)
    assert res.status_code == 200, res.text
    body = res.json()
    ids = [d["id"] for d in body["deliveries"]]
    assert delivered_a in ids
    assert delivered_b not in ids, "histórico vazou entrega de outro entregador"
    assert body["has_more"] is False
    assert all(d["status"] in ("DELIVERED", "FAILED") for d in body["deliveries"])

    res_b = client.get("/driver/history", headers=headers_b)
    ids_b = [d["id"] for d in res_b.json()["deliveries"]]
    assert delivered_b in ids_b and delivered_a not in ids_b


def test_history_pagination_has_more(client, admin_headers):
    driver, headers = _new_driver(client, admin_headers, "page")
    first = _delivery(driver, status="DELIVERED")
    second = _delivery(driver, status="FAILED")

    page1 = client.get("/driver/history", headers=headers, params={"limit": 1}).json()
    assert page1["has_more"] is True
    assert len(page1["deliveries"]) == 1

    page2 = client.get("/driver/history", headers=headers, params={"limit": 1, "offset": 1}).json()
    assert page2["has_more"] is False
    assert {page1["deliveries"][0]["id"], page2["deliveries"][0]["id"]} == {first, second}

    invalid = client.get("/driver/history", headers=headers, params={"status": "ARRIVED"})
    assert invalid.status_code == 400


def test_proof_upload_validates_stores_hash_and_downloads(client, admin_headers, proof_dir):
    driver, headers = _new_driver(client, admin_headers, "proof")
    delivery_id = _delivery(driver)

    res = _upload(client, headers, delivery_id)
    assert res.status_code == 200, res.text
    proof = res.json()["proof"]
    assert proof["kind"] == "PHOTO"
    assert proof["media_type"] == "image/jpeg"
    assert len(proof["sha256"]) == 64
    assert proof["width"] == 64 and proof["height"] == 64
    assert (proof_dir / proof["stored_name"]).is_file(), "arquivo não foi gravado no diretório configurado"

    from sqlalchemy.orm import Session as DBSession

    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    db = DBSession(bind=engine)
    try:
        record = db.query(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery_id).first()
        media = (record.proof_data or {})["media"]
        assert media[0]["sha256"] == proof["sha256"]
        assert media[0]["uploaded_by"] == driver
    finally:
        db.close()

    download = client.get(f"/driver/deliveries/{delivery_id}/proof/{proof['proof_id']}", headers=headers)
    assert download.status_code == 200
    assert download.headers["content-type"] == "image/jpeg"
    assert download.content.startswith(b"\xff\xd8"), "não é JPEG normalizado"


def test_proof_rejects_non_image_and_oversize(client, admin_headers, monkeypatch):
    driver, headers = _new_driver(client, admin_headers, "bad")
    delivery_id = _delivery(driver)

    not_image = _upload(client, headers, delivery_id, content=b"<html>nao e imagem</html>")
    assert not_image.status_code == 400
    assert "PROOF_INVALID" in not_image.text

    from app.application.delivery import proof_storage

    monkeypatch.setattr(proof_storage, "MAX_UPLOAD_BYTES", 10)
    too_big = _upload(client, headers, delivery_id)
    assert too_big.status_code == 413


def test_proof_scoped_and_locked_after_completion(client, admin_headers):
    driver, headers = _new_driver(client, admin_headers, "lock")
    other, _ = _new_driver(client, admin_headers, "dono")
    _delivery(driver)  # side effect: entrega vinculada ao entregador

    foreign = _upload(client, headers, _delivery(other))
    assert foreign.status_code == 404

    done = _delivery(driver, status="DELIVERED")
    locked = _upload(client, headers, done)
    assert locked.status_code == 409


def test_proof_media_limits(client, admin_headers):
    driver, headers = _new_driver(client, admin_headers, "limit")
    delivery_id = _delivery(driver)

    assert _upload(client, headers, delivery_id).status_code == 200
    first_sig = _upload(client, headers, delivery_id, kind="SIGNATURE", name="sig.png")
    assert first_sig.status_code == 200
    second_sig = _upload(client, headers, delivery_id, kind="SIGNATURE", name="sig2.png")
    assert second_sig.status_code == 409

    for _ in range(2):
        assert _upload(client, headers, delivery_id).status_code == 200
    assert _upload(client, headers, delivery_id).status_code == 409
