"""Credenciais de serviço — ciclo de vida administrativo.

Cobre o que o gate de segurança exige além da autenticação básica:

- criação de credencial de DISPOSITIVO pelo administrador (chave devolvida
  uma única vez, sem hash na listagem);
- rotação explícita, com e sem janela de transição;
- revogação com efeito imediato (inclusive sobre a chave em transição);
- isolamento de tenant: admin de outra empresa não rotaciona/revoga;
- recuperação (rotação) de dispositivo, sem aceitar chave nova pelo boot;
- auditoria dos eventos sem material secreto.
"""

import logging
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domain.security.service_credential import (
    SCOPE_DRIVER_RELAY,
    SCOPE_PRINTER_AGENT,
    verify_service_key,
)
from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.service_credential_model import ServiceCredentialModel
from app.main import app

BASE = "/admin/service-credentials"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return res.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _db() -> Session:
    from app.infrastructure.database.init_db import engine

    return Session(bind=engine)


def _create_device(client, token, device_id: str):
    return client.post(
        f"{BASE}/devices",
        json={"device_id": device_id, "scopes": [SCOPE_PRINTER_AGENT, SCOPE_DRIVER_RELAY]},
        headers=_auth(token),
    )


def _cleanup(device_ids) -> None:
    """Remove as credenciais de teste (o banco é compartilhado pela suíte)."""
    db = _db()
    try:
        for device_id in device_ids:
            db.query(ServiceCredentialModel).filter(
                ServiceCredentialModel.name == f"device:{device_id}"
            ).delete()
        db.commit()
    finally:
        db.close()


class TestDeviceCredentialLifecycle:
    def test_create_returns_key_once_and_list_never_leaks_it(self, client, admin_token):
        device_id = "qa-device-create"
        try:
            res = _create_device(client, admin_token, device_id)
            assert res.status_code == 201, res.text
            body = res.json()
            key = body["service_key"]
            assert key and len(key) == 43, "chave base64url de 32 bytes"
            assert body["tenant_id"] == "default"
            assert body["kind"] == "device"
            assert set(body["scopes"]) == {SCOPE_PRINTER_AGENT, SCOPE_DRIVER_RELAY}

            listed = client.get(BASE, headers=_auth(admin_token))
            assert listed.status_code == 200
            raw = listed.text
            assert key not in raw, "a listagem não pode devolver a chave"
            # O prefixo (12 chars) é deliberado para auditoria; o restante não.
            assert key[12:] not in raw
            item = next(c for c in listed.json()["credentials"] if c["name"] == f"device:{device_id}")
            assert "key_hash" not in item and "previous_key_hash" not in item
            assert item["key_prefix"] == key[:12]
        finally:
            _cleanup([device_id])

    def test_created_device_authenticates_with_its_scopes(self, client, admin_token):
        device_id = "qa-device-auth"
        try:
            key = _create_device(client, admin_token, device_id).json()["service_key"]
            # printer.agent: rota autenticada pelo cabeçalho da credencial
            ok = client.get("/printer/agent/next", headers={"X-GasFlow-Key": key})
            assert ok.status_code == 200, ok.text
        finally:
            _cleanup([device_id])

    def test_duplicate_device_id_is_rejected(self, client, admin_token):
        device_id = "qa-device-dup"
        try:
            assert _create_device(client, admin_token, device_id).status_code == 201
            again = _create_device(client, admin_token, device_id)
            assert again.status_code == 409
            assert "service_key" not in again.json()
        finally:
            _cleanup([device_id])

    def test_invalid_device_id_is_422(self, client, admin_token):
        res = _create_device(client, admin_token, "Dispositivo com espaço")
        assert res.status_code == 422

    def test_rotation_without_grace_invalidates_old_key(self, client, admin_token):
        device_id = "qa-device-rotate"
        try:
            old_key = _create_device(client, admin_token, device_id).json()["service_key"]
            rotated = client.post(
                f"{BASE}/devices/{device_id}/rotate",
                json={"grace_minutes": 0},
                headers=_auth(admin_token),
            )
            assert rotated.status_code == 200, rotated.text
            new_key = rotated.json()["service_key"]
            assert new_key != old_key
            assert rotated.json()["previous_key_valid_until"] is None

            assert (
                client.get("/printer/agent/next", headers={"X-GasFlow-Key": old_key}).status_code
                == 401
            )
            assert (
                client.get("/printer/agent/next", headers={"X-GasFlow-Key": new_key}).status_code
                == 200
            )
        finally:
            _cleanup([device_id])

    def test_rotation_with_grace_keeps_old_key_only_until_expiry(self, client, admin_token):
        device_id = "qa-device-grace"
        try:
            old_key = _create_device(client, admin_token, device_id).json()["service_key"]
            rotated = client.post(
                f"{BASE}/devices/{device_id}/rotate",
                json={"grace_minutes": 10},
                headers=_auth(admin_token),
            )
            assert rotated.status_code == 200, rotated.text
            new_key = rotated.json()["service_key"]
            assert rotated.json()["previous_key_valid_until"] is not None

            # Dentro da janela: as duas chaves autenticam (transição).
            assert (
                client.get("/printer/agent/next", headers={"X-GasFlow-Key": old_key}).status_code
                == 200
            )
            assert (
                client.get("/printer/agent/next", headers={"X-GasFlow-Key": new_key}).status_code
                == 200
            )

            # Fora da janela (simula o relógio): a antiga cai, a nova continua.
            db = _db()
            try:
                model = (
                    db.query(ServiceCredentialModel)
                    .filter(ServiceCredentialModel.name == f"device:{device_id}")
                    .one()
                )
                model.previous_key_expires_at = datetime.utcnow() - timedelta(seconds=1)
                db.commit()
            finally:
                db.close()
            assert (
                client.get("/printer/agent/next", headers={"X-GasFlow-Key": old_key}).status_code
                == 401
            )
            assert (
                client.get("/printer/agent/next", headers={"X-GasFlow-Key": new_key}).status_code
                == 200
            )
        finally:
            _cleanup([device_id])

    def test_revoke_immediately_rejects_key_including_grace(self, client, admin_token):
        device_id = "qa-device-revoke"
        try:
            old_key = _create_device(client, admin_token, device_id).json()["service_key"]
            rotated = client.post(
                f"{BASE}/devices/{device_id}/rotate",
                json={"grace_minutes": 30},
                headers=_auth(admin_token),
            )
            new_key = rotated.json()["service_key"]

            revoked = client.post(f"{BASE}/devices/{device_id}/revoke", headers=_auth(admin_token))
            assert revoked.status_code == 200, revoked.text
            assert revoked.json()["status"] == "REVOKED"
            assert revoked.json()["previous_key_valid_until"] is None

            for key in (old_key, new_key):
                assert (
                    client.get("/printer/agent/next", headers={"X-GasFlow-Key": key}).status_code
                    == 401
                )
        finally:
            _cleanup([device_id])

    def test_scope_isolation_of_device_credential(self, client, admin_token):
        """Dispositivo com só `printer.agent` não injeta localização."""
        device_id = "qa-device-scope"
        try:
            created = client.post(
                f"{BASE}/devices",
                json={"device_id": device_id, "scopes": [SCOPE_PRINTER_AGENT]},
                headers=_auth(admin_token),
            )
            key = created.json()["service_key"]
            res = client.post(
                "/api/v1/internal/driver/location/relay",
                json={"driver_id": "x", "positions": [{"driver_id": "x", "lat": -1.4, "lng": -48.4}]},
                headers={"X-GasFlow-Key": key},
            )
            assert res.status_code == 403
        finally:
            _cleanup([device_id])


class TestTenantIsolation:
    def test_other_tenant_credential_is_invisible(self, client, admin_token):
        """Credencial de outra empresa: 404 na rotação e na listagem."""
        db = _db()
        try:
            db.add(
                ServiceCredentialModel(
                    name="device:qa-outra-empresa",
                    tenant_id="outra-empresa",
                    scopes=SCOPE_PRINTER_AGENT,
                    status="ACTIVE",
                    key_hash="0" * 64,
                    key_prefix="abcdefghijkl",
                )
            )
            db.commit()
        finally:
            db.close()
        try:
            rotate = client.post(
                f"{BASE}/devices/qa-outra-empresa/rotate",
                json={},
                headers=_auth(admin_token),
            )
            assert rotate.status_code == 404
            revoke = client.post(f"{BASE}/devices/qa-outra-empresa/revoke", headers=_auth(admin_token))
            # revoke é rota de SERVIÇO por nome; o nome completo também não vaza
            assert revoke.status_code in (404,)

            listed = client.get(BASE, headers=_auth(admin_token)).json()["credentials"]
            assert all(c["name"] != "device:qa-outra-empresa" for c in listed)
        finally:
            _cleanup(["qa-outra-empresa"])

    def test_requires_authentication(self, client):
        assert client.get(BASE).status_code == 401
        assert client.post(f"{BASE}/devices", json={"device_id": "x1"}).status_code == 401
        assert client.post(f"{BASE}/device:x1/rotate", json={}).status_code == 401


class TestAudit:
    def test_rotation_and_revocation_are_audited_without_secret(self, client, admin_token):
        device_id = "qa-device-audit"
        try:
            _create_device(client, admin_token, device_id)
            rotated = client.post(
                f"{BASE}/devices/{device_id}/rotate",
                json={"grace_minutes": 5},
                headers=_auth(admin_token),
            )
            key = rotated.json()["service_key"]
            client.post(f"{BASE}/devices/{device_id}/revoke", headers=_auth(admin_token))

            db = _db()
            try:
                rows = (
                    db.query(AuthAuditModel)
                    .filter(
                        AuthAuditModel.resource == "service_credential",
                        AuthAuditModel.resource_id == f"device:{device_id}",
                    )
                    .all()
                )
                actions = {r.action for r in rows}
                assert "SERVICE_CREDENTIAL_CREATED" in actions
                assert "SERVICE_CREDENTIAL_ROTATED" in actions
                assert "SERVICE_CREDENTIAL_REVOKED" in actions
                serialized = str([(r.before_json, r.after_json, r.details) for r in rows])
                assert key not in serialized
                assert "key_hash" not in serialized
            finally:
                db.close()
        finally:
            _cleanup([device_id])


class TestBootSeed:
    """O boot não é canal de recuperação: nunca aceita a chave nova sozinho."""

    def test_seed_does_not_overwrite_a_registered_key(self, monkeypatch, caplog):
        from app.infrastructure.database.init_db import _seed_service_credentials_if_needed
        from app.infrastructure.repositories.service_credential_repository import (
            SQLAlchemyServiceCredentialRepository,
        )

        original = "chave-registrada-antes-do-boot"
        from tests.service_credentials_helper import ensure_service_credential

        ensure_service_credential("print", original, [SCOPE_PRINTER_AGENT])

        monkeypatch.setenv("PRINTER_SERVICE_KEY", "chave-nova-do-desktop")
        monkeypatch.setenv("SERVICE_CREDENTIAL_TENANT", "default")
        monkeypatch.delenv("RELAY_SERVICE_KEY", raising=False)

        with caplog.at_level(logging.WARNING, logger="gasflow.init_db"):
            _seed_service_credentials_if_needed()

        db = _db()
        try:
            credential = SQLAlchemyServiceCredentialRepository(db).find_by_name("print")
            assert credential is not None
            # A credencial antiga continua válida; a chave inédita NÃO foi aceita.
            assert verify_service_key(original, credential.key_hash)
            assert not verify_service_key("chave-nova-do-desktop", credential.key_hash)
        finally:
            db.close()

        assert any(
            "seed.key_mismatch" in record.getMessage() for record in caplog.records
        ), "o operador precisa do diagnóstico sem o seed trocar a chave"

    def test_seed_without_env_keys_creates_nothing(self, monkeypatch):
        from app.infrastructure.database.init_db import _seed_service_credentials_if_needed
        from app.infrastructure.repositories.service_credential_model import ServiceCredentialModel

        monkeypatch.delenv("PRINTER_SERVICE_KEY", raising=False)
        monkeypatch.delenv("RELAY_SERVICE_KEY", raising=False)

        db = _db()
        try:
            before = db.query(ServiceCredentialModel).count()
        finally:
            db.close()

        _seed_service_credentials_if_needed()

        db = _db()
        try:
            assert db.query(ServiceCredentialModel).count() == before
        finally:
            db.close()
