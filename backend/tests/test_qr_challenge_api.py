"""Contrato HTTP do fluxo QR (D2) — endpoints /auth/challenge/*.

Exercita a fiação real: dependências do FastAPI, autorização administrativa,
sessão de banco por requisição e emissão de sessão do entregador.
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


@pytest.fixture(autouse=True)
def _reset_qr_limiter():
    from app.application.qr.challenge_service import QrChallengeService

    QrChallengeService._consume_limiter._buckets.clear()
    yield
    QrChallengeService._consume_limiter._buckets.clear()


def _ensure_driver(codigo: str, tenant_id: str = "default") -> str:
    """Entregador + conta DRIVER no banco isolado da sessão de testes."""
    from sqlalchemy.orm import Session

    from app.application.security.auth_service import AuthService
    from app.infrastructure.database.init_db import engine
    from app.infrastructure.repositories.auth_model import AuthMembershipModel, AuthRoleModel
    from app.infrastructure.repositories.auth_repository import (
        SQLAlchemyMembershipRepository,
        SQLAlchemyRoleRepository,
        SQLAlchemyUserRepository,
    )
    from app.infrastructure.repositories.delivery_model import DeliveryDriverModel

    db = Session(bind=engine)
    try:
        AuthService(db=db)  # garante tenant/roles/admin semeados

        if not db.query(DeliveryDriverModel).filter_by(tenant_id=tenant_id, codigo=codigo).first():
            db.add(
                DeliveryDriverModel(
                    tenant_id=tenant_id,
                    codigo=codigo,
                    nome=f"Entregador {codigo}",
                    telefone="11999999999",
                    ativo=True,
                )
            )
            db.commit()

        user_id = f"api-user-{codigo}"
        users = SQLAlchemyUserRepository(db)
        if not users.get_by_id(user_id):
            users.create(
                user_id=user_id,
                username=f"api_{codigo}".lower().replace("-", "_"),
                password_hash="",
            )
            users.update(user_id, driver_id=codigo, status="ACTIVE")
            role = SQLAlchemyRoleRepository(db).get_by_name("DRIVER")
            assert role is not None
            SQLAlchemyMembershipRepository(db).create(user_id, tenant_id, role.id)
        return codigo
    finally:
        db.close()


class TestChallengeAuth:
    def test_generate_requires_authentication(self, client):
        res = client.post("/auth/challenge/generate", json={"driver_id": "QUALQUER"})
        assert res.status_code in (401, 403)

    def test_unknown_driver_returns_400(self, client, admin_headers):
        res = client.post(
            "/auth/challenge/generate",
            json={"driver_id": "NAO-EXISTE-" + uuid.uuid4().hex[:6]},
            headers=admin_headers,
        )
        assert res.status_code == 400
        assert "Driver not found" in res.json()["detail"]


class TestChallengeLifecycle:
    def test_generate_status_consume(self, client, admin_headers):
        driver = _ensure_driver("API-DRV-1")

        gen = client.post(
            "/auth/challenge/generate",
            json={"driver_id": driver},
            headers=admin_headers,
        )
        assert gen.status_code == 200, gen.text
        body = gen.json()
        assert body["ok"] is True
        assert body["expires_in_seconds"] == 120
        assert body["qr_payload"].startswith("GASFLOW_DRIVER_PAIR_V1:")
        challenge_id = body["challenge_id"]

        status = client.get(f"/auth/challenge/{challenge_id}/status", headers=admin_headers)
        assert status.status_code == 200
        assert status.json()["status"] == "PENDING"
        assert status.json()["device_linked"] is False

        consume = client.post(
            "/auth/challenge/consume",
            json={
                "qr_payload": body["qr_payload"],
                "device_name": "Galaxy S10",
                "app_installation_id": "api-install-1",
            },
        )
        assert consume.status_code == 200, consume.text
        session = consume.json()
        assert session["ok"] is True
        assert session["role"] == "DRIVER"
        assert session["user"]["driver_id"] == driver
        assert session["tenant_id"] == "default"
        assert session["access_token"]

        # O access token emitido autentica de fato.
        me = client.get("/auth/me", headers={"Authorization": f"Bearer {session['access_token']}"})
        assert me.status_code == 200, me.text

        linked = client.get(f"/auth/challenge/{challenge_id}/status", headers=admin_headers)
        assert linked.json()["status"] == "CONSUMED"
        assert linked.json()["device_linked"] is True

        # Uso único: repetir o mesmo QR devolve 401 genérico.
        again = client.post(
            "/auth/challenge/consume",
            json={
                "qr_payload": body["qr_payload"],
                "device_name": "Galaxy S10",
                "app_installation_id": "api-install-1",
            },
        )
        assert again.status_code == 401
        assert again.json()["detail"] == "Invalid or expired challenge"

    def test_revoke_prevents_consumption(self, client, admin_headers):
        driver = _ensure_driver("API-DRV-2")

        gen = client.post(
            "/auth/challenge/generate",
            json={"driver_id": driver},
            headers=admin_headers,
        ).json()

        revoke = client.post(
            f"/auth/challenge/{gen['challenge_id']}/revoke",
            headers=admin_headers,
        )
        assert revoke.status_code == 200
        assert revoke.json()["ok"] is True

        status = client.get(f"/auth/challenge/{gen['challenge_id']}/status", headers=admin_headers)
        assert status.json()["status"] == "REVOKED"

        consume = client.post(
            "/auth/challenge/consume",
            json={
                "qr_payload": gen["qr_payload"],
                "device_name": "Galaxy S10",
                "app_installation_id": "api-install-2",
            },
        )
        assert consume.status_code == 401

    def test_unknown_challenge_status_returns_404(self, client, admin_headers):
        res = client.get("/auth/challenge/inexistente/status", headers=admin_headers)
        assert res.status_code == 404

    def test_bad_payload_is_generic_401(self, client):
        res = client.post(
            "/auth/challenge/consume",
            json={
                "qr_payload": "GASFLOW_DRIVER_PAIR_V1:x:" + "0" * 64,
                "device_name": "Galaxy S10",
                "app_installation_id": "api-install-3",
            },
        )
        assert res.status_code == 401
        assert res.json()["detail"] == "Invalid or expired challenge"
