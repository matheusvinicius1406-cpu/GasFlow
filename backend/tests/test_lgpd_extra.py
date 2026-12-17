"""LGPD — direitos de titulares não-clientes: leads do site e entregadores."""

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
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _db():
    from sqlalchemy.orm import Session

    from app.infrastructure.database.init_db import engine

    return Session(bind=engine)


class TestLeadLgpd:
    def _create_lead(self, client) -> str:
        email = f"lead-{uuid.uuid4().hex[:8]}@exemplo.test"
        res = client.post(
            "/demo-request",
            json={"email": email, "name": "Lead Titular", "phone": "11988887777", "message": "quero demo"},
        )
        assert res.status_code == 201, res.text
        from app.infrastructure.repositories.lead_model import LeadModel

        session = _db()
        try:
            lead = session.query(LeadModel).filter(LeadModel.email == email).first()
            assert lead is not None
            return lead.id
        finally:
            session.close()

    def test_export_requires_auth(self, client):
        assert client.get(f"/lgpd/leads/{uuid.uuid4()}/export").status_code == 401

    def test_export_returns_lead_data(self, client, admin_headers):
        lead_id = self._create_lead(client)
        res = client.get(f"/lgpd/leads/{lead_id}/export", headers=admin_headers)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["titular"]["tipo"] == "lead"
        assert body["lead"]["name"] == "Lead Titular"
        assert body["lead"]["phone"] == "11988887777"
        assert "password" not in str(body).lower()

    def test_erase_anonymizes_and_is_idempotent(self, client, admin_headers):
        lead_id = self._create_lead(client)
        first = client.delete(f"/lgpd/leads/{lead_id}/data", headers=admin_headers)
        assert first.status_code == 200, first.text
        second = client.delete(f"/lgpd/leads/{lead_id}/data", headers=admin_headers)
        assert second.status_code == 200

        from app.infrastructure.repositories.lead_model import LeadModel

        session = _db()
        try:
            lead = session.query(LeadModel).filter(LeadModel.id == lead_id).first()
            assert lead.name is None
            assert lead.phone is None
            assert lead.message is None
            assert lead.email == f"lgpd-{lead.id}@removido.invalid"
        finally:
            session.close()

    def test_unknown_lead_returns_404(self, client, admin_headers):
        assert client.get(f"/lgpd/leads/{uuid.uuid4()}/export", headers=admin_headers).status_code == 404
        assert client.delete(f"/lgpd/leads/{uuid.uuid4()}/data", headers=admin_headers).status_code == 404


class TestDriverLgpd:
    def _create_driver(self, client, admin_headers) -> str:
        res = client.post(
            "/delivery/drivers",
            headers=admin_headers,
            json={"name": "Entregador Titular", "phone": "11977776666", "license_number": "12345678900"},
        )
        assert res.status_code == 201, res.text
        return res.json()["driver_id"]

    def _seed_driver_aux(self, codigo: str) -> None:
        from app.infrastructure.repositories.delivery_persistence_model import (
            DriverLocationHistoryRecord,
            DriverLocationRecord,
            DriverRefreshTokenRecord,
            DriverSessionRecord,
        )

        session = _db()
        try:
            session.add(
                DriverLocationRecord(
                    tenant_id="default",
                    driver_id=codigo,
                    latitude=-23.55,
                    longitude=-46.63,
                )
            )
            session.add(
                DriverLocationHistoryRecord(tenant_id="default", driver_id=codigo, latitude=-23.55, longitude=-46.63)
            )
            session.add(
                DriverSessionRecord(
                    token=f"sess-{uuid.uuid4().hex}",
                    driver_id=codigo,
                    tenant_id="default",
                    status="ACTIVE",
                )
            )
            session.add(
                DriverRefreshTokenRecord(
                    token=uuid.uuid4().hex * 2,
                    family_id=str(uuid.uuid4()),
                    driver_id=codigo,
                    tenant_id="default",
                    status="ACTIVE",
                    expires_at=__import__("datetime").datetime.utcnow() + __import__("datetime").timedelta(days=7),
                )
            )
            session.commit()
        finally:
            session.close()

    def test_export_does_not_leak_password_hash_or_customer_pii(self, client, admin_headers):
        codigo = self._create_driver(client, admin_headers)
        self._seed_driver_aux(codigo)
        res = client.get(f"/lgpd/drivers/{codigo}/export", headers=admin_headers)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["titular"]["tipo"] == "entregador"
        assert body["entregador"]["nome"] == "Entregador Titular"
        assert "password_hash" not in body["entregador"]
        assert len(body["localizacoes"]) == 1
        assert len(body["historico_localizacao"]) == 1
        assert body["sessoes"][0]["status"] == "ACTIVE"

    def test_erase_anonymizes_revokes_sessions_and_deletes_locations(self, client, admin_headers):
        codigo = self._create_driver(client, admin_headers)
        self._seed_driver_aux(codigo)
        res = client.delete(f"/lgpd/drivers/{codigo}/data", headers=admin_headers)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["registros_afetados"]["entregadores"] == 1
        assert body["registros_afetados"]["sessoes_revogadas"] == 1
        assert body["registros_afetados"]["refresh_tokens_revogados"] == 1
        assert body["registros_afetados"]["localizacoes_removidas"] == 1
        assert body["registros_afetados"]["historico_localizacao_removido"] == 1

        from app.infrastructure.repositories.delivery_model import DeliveryDriverModel
        from app.infrastructure.repositories.delivery_persistence_model import (
            DriverLocationHistoryRecord,
            DriverLocationRecord,
            DriverRefreshTokenRecord,
            DriverSessionRecord,
        )

        session = _db()
        try:
            driver = (
                session.query(DeliveryDriverModel)
                .filter(DeliveryDriverModel.tenant_id == "default", DeliveryDriverModel.codigo == codigo)
                .first()
            )
            assert driver.nome == "Entregador removido (LGPD)"
            assert driver.document is None
            assert driver.username is None
            assert driver.password_hash is None
            assert driver.ativo is False
            assert session.query(DriverLocationRecord).filter(DriverLocationRecord.driver_id == codigo).count() == 0
            assert (
                session.query(DriverLocationHistoryRecord)
                .filter(DriverLocationHistoryRecord.driver_id == codigo)
                .count()
                == 0
            )
            assert (
                session.query(DriverSessionRecord)
                .filter(DriverSessionRecord.driver_id == codigo, DriverSessionRecord.status == "ACTIVE")
                .count()
                == 0
            )
            assert (
                session.query(DriverRefreshTokenRecord)
                .filter(DriverRefreshTokenRecord.driver_id == codigo, DriverRefreshTokenRecord.status == "ACTIVE")
                .count()
                == 0
            )
        finally:
            session.close()

        # Idempotente: segunda chamada continua encontrando o mesmo codigo.
        again = client.delete(f"/lgpd/drivers/{codigo}/data", headers=admin_headers)
        assert again.status_code == 200

    def test_unknown_driver_returns_404(self, client, admin_headers):
        assert client.get("/lgpd/drivers/nao-existe/export", headers=admin_headers).status_code == 404
