"""Atendimento público (Sprint 2.1) — formulário, LGPD auditável e WhatsApp configurável."""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.whatsapp_limits import reset_whatsapp_limit_store
from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.lead_model import LeadModel
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _isolated_limit_store():
    reset_whatsapp_limit_store()
    yield
    reset_whatsapp_limit_store()


def _email() -> str:
    return f"contato-{uuid.uuid4().hex[:10]}@example.com"


def _payload(**overrides) -> dict:
    data = {
        "name": "João Cliente",
        "email": _email(),
        "phone": "(11) 98765-4321",
        "message": "Gostaria de saber sobre entrega de gás no meu bairro.",
        "lgpdConsent": True,
    }
    data.update(overrides)
    return data


class TestPublicContact:
    def test_info_sem_link_configurado_nao_inventa_numero(self, client, monkeypatch):
        monkeypatch.setattr(settings, "public_contact_whatsapp_url", "")
        res = client.get("/public/contact/info")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["whatsapp_url"] is None
        assert body["privacy_notice_version"] == "1.0"

    def test_info_expoe_link_https_configurado(self, client, monkeypatch):
        url = "https://wa.me/5500000000000?text=Ola"
        monkeypatch.setattr(settings, "public_contact_whatsapp_url", url)
        res = client.get("/public/contact/info")
        assert res.status_code == 200
        assert res.json()["whatsapp_url"] == url

        monkeypatch.setattr(
            settings, "public_contact_whatsapp_url", "javascript:alert(1)"
        )
        assert client.get("/public/contact/info").json()["whatsapp_url"] is None

    def test_cria_lead_e_auditoria_lgpd_sem_pii(self, client):
        payload = _payload()
        res = client.post("/public/contact", json=payload)
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["success"] is True
        assert payload["email"] not in res.text

        db = SessionLocal()
        try:
            lead = (
                db.query(LeadModel)
                .filter(LeadModel.email == payload["email"].lower())
                .one()
            )
            assert lead.type == "CONTACT"
            assert lead.name == "João Cliente"
            assert lead.phone == "11987654321"
            assert lead.source == "site_atendimento"
            assert lead.message == payload["message"]

            audit = (
                db.query(AuthAuditModel)
                .filter(
                    AuthAuditModel.action == "LGPD_PRIVACY_NOTICE_ACK",
                    AuthAuditModel.resource == "site_lead",
                    AuthAuditModel.resource_id == lead.id,
                )
                .one()
            )
            assert audit.actor_type == "CUSTOMER"
            assert audit.tenant_id == "default"
            assert audit.result == "SUCCESS"
            assert audit.details == {
                "notice_version": "1.0",
                "channel": "public_contact",
            }
            details_text = json.dumps(audit.details, ensure_ascii=False)
            assert payload["email"] not in details_text
            assert "João" not in details_text
            assert payload["phone"] not in details_text
        finally:
            db.close()

    def test_sem_consentimento_lgpd_422_sem_persistir(self, client):
        payload = _payload(lgpdConsent=False)
        res = client.post("/public/contact", json=payload)
        assert res.status_code == 422
        db = SessionLocal()
        try:
            assert (
                db.query(LeadModel)
                .filter(LeadModel.email == payload["email"].lower())
                .count()
                == 0
            )
        finally:
            db.close()

    def test_honeypot_rejeita_400_sem_persistir(self, client):
        payload = _payload(website="http://spam.example")
        res = client.post("/public/contact", json=payload)
        assert res.status_code == 400
        db = SessionLocal()
        try:
            assert (
                db.query(LeadModel)
                .filter(LeadModel.email == payload["email"].lower())
                .count()
                == 0
            )
        finally:
            db.close()

    def test_email_invalido_422(self, client):
        payload = _payload(email="nao-e-email")
        assert client.post("/public/contact", json=payload).status_code == 422

    def test_campos_extras_proibidos_422(self, client):
        payload = _payload()
        payload["admin"] = True
        assert client.post("/public/contact", json=payload).status_code == 422

    def test_rate_limit_por_email_e_ip(self, client, monkeypatch):
        from app.presentation.api import public_contact

        monkeypatch.setattr(public_contact, "CONTACT_EMAIL_LIMIT", 2)
        monkeypatch.setattr(public_contact, "CONTACT_IP_LIMIT", 4)
        reset_whatsapp_limit_store()

        email = _email()
        for _ in range(2):
            res = client.post("/public/contact", json=_payload(email=email))
            assert res.status_code == 201, res.text
        third = client.post("/public/contact", json=_payload(email=email))
        assert third.status_code == 429

        # Outro e-mail ainda passa no limite de e-mail, mas o IP acumula.
        for _ in range(2):
            res = client.post("/public/contact", json=_payload())
            assert res.status_code == 201, res.text
        ip_third = client.post("/public/contact", json=_payload())
        assert ip_third.status_code == 429

    def test_espelho_v1_disponivel(self, client):
        assert client.get("/api/v1/public/contact/info").status_code == 200
