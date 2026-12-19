"""Credencial por entregador/dispositivo do relay (token assinado v1).

Dual-accept de transição: assinado (novo) e token compartilhado (legado,
desligável). Assinado não abre WS nem /driver/last; token do desktop,
quando configurado, separa o stream do token que esteve no APK.

Rodar a partir de relay/:  python -m pytest tests/test_relay_driver_credential.py
"""

import base64
import hashlib
import hmac
import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as relay_main  # noqa: E402
from app.driver_token import verify_driver_token  # noqa: E402

LEGACY = "legacy-shared-token-00000001"
DESKTOP = "desktop-only-token-000000001"
SECRET = "test-signing-secret-0123456789abcdef"  # >= 32 chars (minimo fail-closed)

# Vetor comum backend<->relay: mint_driver_relay_token("drv-1",
# secret=SECRET, device_id="dev-1", ttl=3600, now=1700000000).
VECTOR_TOKEN = (
    "v1.eyJkZXZpY2VfaWQiOiJkZXYtMSIsImRyaXZlcl9pZCI6ImRydi0xIiwiZXhwIjoxNzAwMDAzNjAw"
    "LCJzY29wZSI6ImRyaXZlci5sb2NhdGlvbiJ9.cTqKn-O7-j54oK50pAupk6gFavtigsOTacE613Aw0Xg"
)


def _mint(driver_id="drv-1", secret=SECRET, exp=None, scope="driver.location"):
    payload = {"driver_id": driver_id, "device_id": "dev-1",
               "exp": exp if exp is not None else int(time.time()) + 3600,
               "scope": scope}
    b64 = base64.urlsafe_b64encode(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).rstrip(b"=").decode()
    sig = hmac.new(secret.encode(), f"v1.{b64}".encode(), hashlib.sha256).digest()
    return f"v1.{b64}." + base64.urlsafe_b64encode(sig).rstrip(b"=").decode()


def _batch(driver_id="drv-1", tenant_id="default"):
    return {"driver_id": driver_id, "tenant_id": tenant_id,
            "positions": [{"lat": -1.4558, "lng": -48.4902}]}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(relay_main, "RELAY_TOKEN", LEGACY)
    monkeypatch.setattr(relay_main, "RELAY_TOKEN_PREVIOUS", "")
    monkeypatch.setattr(relay_main, "RELAY_DRIVER_SIGNING_SECRET", SECRET)
    monkeypatch.setattr(relay_main, "RELAY_LEGACY_DRIVER_TOKEN", True)
    monkeypatch.setattr(relay_main, "RELAY_DESKTOP_TOKEN", "")
    monkeypatch.setattr(relay_main, "RELAY_COMPANY_TENANT_ID", "default")
    return TestClient(relay_main.app)


def test_vetor_comum_backend_relay():
    payload = verify_driver_token(VECTOR_TOKEN, secret=SECRET, now=1700000100)
    # Segredo curto desliga o caminho assinado (fail-closed):
    assert verify_driver_token(_mint(secret="curto"), secret="curto") is None
    assert payload["driver_id"] == "drv-1"
    assert verify_driver_token(VECTOR_TOKEN, secret="errado", now=1700000100) is None
    assert verify_driver_token(VECTOR_TOKEN, secret=SECRET, now=1700003601) is None


def test_assinado_do_proprio_entregador_aceito(client):
    resp = client.post("/driver/location", json=_batch(),
                       headers={"x-relay-token": _mint()})
    assert resp.status_code == 200


def test_assinado_nao_posta_como_outro_entregador(client):
    resp = client.post("/driver/location", json=_batch(driver_id="drv-2"),
                       headers={"x-relay-token": _mint("drv-1")})
    assert resp.status_code == 403


def test_assinado_tenant_fora_do_canonico_recusado(client):
    resp = client.post("/driver/location", json=_batch(tenant_id="outra"),
                       headers={"x-relay-token": _mint()})
    assert resp.status_code == 403


def test_assinado_expirado_e_adulterado_recusados(client):
    expired = _mint(exp=int(time.time()) - 10)
    assert client.post("/driver/location", json=_batch(),
                       headers={"x-relay-token": expired}).status_code == 401
    tampered = _mint()[:-2] + "aa"
    assert client.post("/driver/location", json=_batch(),
                       headers={"x-relay-token": tampered}).status_code == 401


def test_legado_dual_accept_e_desligavel(client, monkeypatch):
    assert client.post("/driver/location", json=_batch(),
                       headers={"x-relay-token": LEGACY}).status_code == 200
    monkeypatch.setattr(relay_main, "RELAY_LEGACY_DRIVER_TOKEN", False)
    assert client.post("/driver/location", json=_batch(),
                       headers={"x-relay-token": LEGACY}).status_code == 401
    # Assinado continua funcionando com o legado desligado:
    assert client.post("/driver/location", json=_batch(),
                       headers={"x-relay-token": _mint()}).status_code == 200


def test_assinado_nao_abre_last_nem_ws(client):
    token = _mint()
    assert client.get("/driver/last?tenant=default",
                      headers={"x-relay-token": token}).status_code == 401
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/relay/ws?tenant=default",
                                      headers={"x-relay-token": token}):
            pass


def test_desktop_token_separado(client, monkeypatch):
    monkeypatch.setattr(relay_main, "RELAY_DESKTOP_TOKEN", DESKTOP)
    # Token legado (que esteve no APK) não lê mais a última posição:
    assert client.get("/driver/last?tenant=default",
                      headers={"x-relay-token": LEGACY}).status_code == 401
    assert client.get("/driver/last?tenant=default",
                      headers={"x-relay-token": DESKTOP}).status_code == 200
