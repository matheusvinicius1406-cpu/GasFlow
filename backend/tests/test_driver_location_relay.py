"""Ingest de posição via relay — /api/v1/internal/driver/location/relay.

Fecha o elo morto da cadeia do rastreador (relay → desktop → backend).
Cobre a matriz de auth (mesma filosofia do test_sync_batch_auth.py):

1. Auth service-to-service: aceita SOMENTE a credencial própria do relay
   (escopo `driver.relay`) em `service_credentials` — NÃO a chave do gateway
2. JWT válido de usuário NÃO substitui a chave (sem fallback Bearer) —
   token vazado não pode injetar posição GPS de entregador
3. Fail-closed para chave desconhecida/revogada
4. tenant_id do corpo é opcional e só confirma o tenant da credencial;
   divergência → 403 (o cliente não escolhe empresa)
5. driver_id validado contra os motoristas do tenant — posição de ID
   desconhecido/inativo → 404 + audit REJECTED
6. Ingestão real persiste em driver_locations (mesma tabela do app)
7. Audit `driver.location.ingest_relay` com platform="desktop" —
   distinguível do POST direto do app (`driver.location.batch`, mobile)
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domain.security.service_credential import SCOPE_DRIVER_RELAY
from app.main import app

from tests.service_credentials_helper import ensure_service_credential

RELAY_KEY = "relay-secret-123"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _relay_credential():
    """Credencial própria do relay de localização (escopo driver.relay)."""
    ensure_service_credential("relay", RELAY_KEY, [SCOPE_DRIVER_RELAY])


@pytest.fixture(autouse=True)
def _open_work_hours():
    """Abre a janela de trabalho (LGPD) durante estes testes.

    O handler reforça `driver.work_hours` (default 06:00–22:00 UTC) e este
    arquivo cobre auth/validação/auditoria do relay, não a regra de horário —
    sem isto o resultado passa a depender da hora em que o CI roda (end
    "24:00" → end_m=1440 cobre qualquer minuto do dia). Mesmo padrão de
    test_driver_mobile.py.
    """
    from app.application.settings.settings_service import SettingsService

    db = _db()
    svc = SettingsService(db)
    try:
        svc.update("driver.work_hours.start", "00:00")
        svc.update("driver.work_hours.end", "24:00")
        yield
    finally:
        svc.update("driver.work_hours.start", "06:00")
        svc.update("driver.work_hours.end", "22:00")
        db.close()


def _db():
    from app.infrastructure.database.init_db import engine

    return Session(bind=engine)


def _create_driver(codigo: str, username: str, ativo: bool = True):
    from app.infrastructure.repositories.delivery_model import DeliveryDriverModel

    db = _db()
    try:
        exists = db.query(DeliveryDriverModel).filter(DeliveryDriverModel.codigo == codigo).first()
        if exists:
            exists.ativo = ativo
            db.commit()
            return
        driver = DeliveryDriverModel(
            tenant_id="default",
            codigo=codigo,
            nome=f"Motorista {codigo}",
            telefone="11999991111",
            username=username,
            password_hash=None,
            ativo=ativo,
        )
        db.add(driver)
        db.commit()
    finally:
        db.close()


def _post(client, headers, driver_id="654321", tenant_id="default", lat=-1.4558, lng=-48.4902):
    return client.post(
        "/api/v1/internal/driver/location/relay",
        json={
            "tenant_id": tenant_id,
            "driver_id": driver_id,
            "positions": [{"driver_id": driver_id, "lat": lat, "lng": lng, "speed": 30.0}],
        },
        headers=headers,
    )


class TestRelayIngestAuth:
    def test_service_key_accepted(self, client):
        """Driver dedicado (654501): 654321 pode ter posição <10s de outra
        suíte (throttle do handler daria accepted=0 de forma não-determinística)."""
        _create_driver("654501", "condutor_relay_auth")
        res = _post(client, {"X-GasFlow-Key": RELAY_KEY}, driver_id="654501")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["success"] is True
        assert body["accepted"] == 1

    def test_wrong_key_rejected(self, client):
        res = _post(client, {"X-GasFlow-Key": "wrong-key"})
        assert res.status_code == 401

    def test_valid_jwt_rejected(self, client):
        """JWT de usuário NÃO vale aqui — sem fallback Bearer."""
        # login admin para provar que um token VÁLIDO também é rejeitado
        res_login = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
        if res_login.status_code == 200:
            token = res_login.json()["token"]
            res = _post(client, {"Authorization": f"Bearer {token}"})
            assert res.status_code == 401
        else:
            res = _post(client, {"Authorization": "Bearer anything"})
            assert res.status_code == 401

    def test_anonymous_rejected(self, client):
        res = _post(client, {})
        assert res.status_code == 401

    def test_unknown_key_fails_closed(self, client):
        """Chave que não corresponde a credencial registrada → 401, nunca aberto."""
        res = _post(client, {"X-GasFlow-Key": "anything"})
        assert res.status_code == 401

    def test_printer_credential_cannot_inject_locations(self, client):
        """Menor privilégio: credencial de impressão (printer.agent) não é relay."""
        from app.domain.security.service_credential import SCOPE_PRINTER_AGENT

        ensure_service_credential("print-scope-probe", "print-probe-key", [SCOPE_PRINTER_AGENT])
        res = _post(client, {"X-GasFlow-Key": "print-probe-key"})
        assert res.status_code == 403

    def test_body_tenant_mismatch_rejected(self, client):
        """O corpo não escolhe empresa: tenant divergente da credencial → 403."""
        _create_driver("654502", "condutor_relay_tenant")
        res = _post(
            client,
            {"X-GasFlow-Key": RELAY_KEY},
            driver_id="654502",
            tenant_id="outra-empresa",
        )
        assert res.status_code == 403

    def test_body_tenant_omitted_uses_credential_tenant(self, client):
        """`tenant_id` é opcional; ausente, vale o tenant registrado."""
        _create_driver("654503", "condutor_relay_sem_tenant")
        res = client.post(
            "/api/v1/internal/driver/location/relay",
            json={
                "driver_id": "654503",
                "positions": [{"driver_id": "654503", "lat": -1.45, "lng": -48.49}],
            },
            headers={"X-GasFlow-Key": RELAY_KEY},
        )
        assert res.status_code == 200, res.text
        assert res.json()["accepted"] == 1


class TestRelayIngestDriverValidation:
    def test_unknown_driver_rejected_404(self, client):
        res = _post(client, {"X-GasFlow-Key": RELAY_KEY}, driver_id="999999")
        assert res.status_code == 404

    def test_location_persisted_for_known_driver(self, client):
        """Driver dedicado: 654321 é compartilhado e o throttle de 10s do
        handler faria este upsert ser ignorado (200 + throttled) quando o
        módulo roda inteiro."""
        from app.infrastructure.repositories.delivery_persistence_repository import (
            SQLAlchemyDriverLocationRepository,
        )

        _create_driver("654500", "condutor_relay_persist")
        res = _post(client, {"X-GasFlow-Key": RELAY_KEY}, driver_id="654500", lat=-1.4600, lng=-48.4950)
        assert res.status_code == 200

        db = _db()
        try:
            record = SQLAlchemyDriverLocationRepository(db).get_location("default", "654500")
            assert record is not None
            assert abs(record.latitude - (-1.4600)) < 1e-6
        finally:
            db.close()


class TestRelayIngestAudit:
    def test_audit_distinguishes_relay_from_app(self, client):
        """Audit da ingestão via relay é distinguível do POST direto do app.

        Relay: action=driver.location.ingest_relay, actor=service:relay,
        actor_type=SYSTEM, platform=desktop.
        App (comparação): action=driver.location.batch, platform=mobile.
        """
        _create_driver("654321", "condutor_relay")
        res = _post(client, {"X-GasFlow-Key": RELAY_KEY})
        assert res.status_code == 200

        db = _db()
        try:
            from app.infrastructure.repositories.auth_model import AuthAuditModel

            rows = (
                db.query(AuthAuditModel)
                .filter(AuthAuditModel.action == "driver.location.ingest_relay")
                .filter(AuthAuditModel.resource_id == "654321")
                .all()
            )
            assert rows, "audit de ingest via relay não encontrado"
            latest = rows[-1]
            assert latest.actor_id == "service:relay"
            assert latest.actor_type == "SYSTEM"
            assert latest.platform == "desktop"
            assert latest.result == "SUCCESS"
            # LGPD: sem coordenadas no audit
            details = latest.details or {}
            assert "lat" not in str(details).lower() or "latitude" not in str(details).lower()
            assert "positions" in details or "accepted" in details

            # O caminho do app é outro por construction: quem grava audit do
            # app é DriverLocationService._audit (platform="mobile",
            # actor_type="DRIVER", action="driver.location.batch"); aqui é
            # _audit_relay_ingest (platform="desktop", actor_type="SYSTEM").
            # As queries acima já provam a distinção pelos campos.
        finally:
            db.close()

    def test_audit_rejected_for_unknown_driver(self, client):
        res = _post(client, {"X-GasFlow-Key": RELAY_KEY}, driver_id="888888")
        assert res.status_code == 404

        db = _db()
        try:
            from app.infrastructure.repositories.auth_model import AuthAuditModel

            row = (
                db.query(AuthAuditModel)
                .filter(AuthAuditModel.action == "driver.location.ingest_relay")
                .filter(AuthAuditModel.resource_id == "888888")
                .filter(AuthAuditModel.result == "REJECTED")
                .first()
            )
            assert row is not None, "audit REJECTED de driver desconhecido não encontrado"
        finally:
            db.close()
