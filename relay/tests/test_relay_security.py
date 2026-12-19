"""Testes de segurança de borda do relay (health + auth).

Arquivo NOVO (não substitui tests/test_relay.py): cobre o que o patch de
segurança mudou — /health sem tenant_ids, token errado rejeitado em HTTP
e WS, e token do WS fora da query string (header), mantendo o legado.

Rodar a partir de relay/:  python -m pytest tests/test_relay_security.py
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as relay_main  # noqa: E402

TOKEN = "test-relay-token-0123456789"
WRONG = "test-relay-token-9999999999"  # mesmo tamanho, conteúdo errado
BATCH = {
    "driver_id": "driver-test",
    "tenant_id": "tenant-test-security",
    "positions": [{"lat": -1.4558, "lng": -48.4902}],
}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(relay_main, "RELAY_TOKEN", TOKEN)
    monkeypatch.setattr(relay_main, "RELAY_TOKEN_PREVIOUS", "")
    return TestClient(relay_main.app)


def test_health_nao_lista_tenant_ids(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "desktops_online" not in body
    assert set(body) <= {"status", "time"}


def test_health_nao_vaza_tenant_conectado(client):
    with client.websocket_connect(
        "/relay/ws?tenant=tenant-secreto",
        headers={"x-relay-token": TOKEN},
    ):
        resp = client.get("/health")
        assert "tenant-secreto" not in resp.text


def test_post_location_token_errado_401(client):
    resp = client.post(
        "/driver/location", json=BATCH, headers={"x-relay-token": WRONG}
    )
    assert resp.status_code == 401


def test_post_location_sem_token_401(client):
    assert client.post("/driver/location", json=BATCH).status_code == 401


def test_driver_last_token_errado_401(client):
    resp = client.get(
        "/driver/last?tenant=tenant-test-security",
        headers={"x-relay-token": WRONG},
    )
    assert resp.status_code == 401


def test_post_location_token_certo_aceita(client):
    resp = client.post(
        "/driver/location", json=BATCH, headers={"x-relay-token": TOKEN}
    )
    assert resp.status_code == 200
    assert resp.json()["accepted"] == 1


def test_ws_token_errado_rejeitado(client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(
            "/relay/ws?tenant=tenant-ws", headers={"x-relay-token": WRONG}
        ):
            pass
    assert exc.value.code == 4401


def test_ws_token_no_header_aceito(client):
    with client.websocket_connect(
        "/relay/ws?tenant=tenant-ws-header", headers={"x-relay-token": TOKEN}
    ):
        pass


def test_ws_token_query_legado_ainda_aceito(client):
    # Compatibilidade com o desktop atual; remover junto com o fallback
    # de query string em app/main.py quando o cliente enviar o header.
    with client.websocket_connect(
        f"/relay/ws?tenant=tenant-ws-legado&token={TOKEN}"
    ):
        pass


def test_token_anterior_aceito_na_janela_de_rotacao(client, monkeypatch):
    monkeypatch.setattr(relay_main, "RELAY_TOKEN_PREVIOUS", "token-antigo-0123456789")
    resp = client.post(
        "/driver/location",
        json=BATCH,
        headers={"x-relay-token": "token-antigo-0123456789"},
    )
    assert resp.status_code == 200


def test_ws_legado_query_valida_com_subprotocol_generico_aceito(client):
    # Cliente legado: ?token= válido + subprotocol genérico (não é o token).
    # O subprotocol genérico não pode rejeitar a conexão.
    with client.websocket_connect(
        f"/relay/ws?tenant=tenant-ws-legado-sub&token={TOKEN}",
        subprotocols=["gasflow-relay"],
    ):
        pass


def test_ws_token_como_segundo_subprotocol_aceito(client):
    # Cada subprotocol oferecido é tentado como token, não só o primeiro.
    with client.websocket_connect(
        "/relay/ws?tenant=tenant-ws-sub2",
        subprotocols=["gasflow-relay", TOKEN],
    ):
        pass


def test_ws_subprotocol_generico_e_query_errada_rejeitado(client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(
            f"/relay/ws?tenant=tenant-ws-sub-errado&token={WRONG}",
            subprotocols=["gasflow-relay"],
        ):
            pass
    assert exc.value.code == 4401


def test_previous_sozinho_autentica_sem_503(client, monkeypatch):
    # Janela de rotação com só RELAY_TOKEN_PREVIOUS configurado.
    monkeypatch.setattr(relay_main, "RELAY_TOKEN", "")
    monkeypatch.setattr(relay_main, "RELAY_TOKEN_PREVIOUS", "token-antigo-0123456789")
    resp = client.post(
        "/driver/location",
        json=BATCH,
        headers={"x-relay-token": "token-antigo-0123456789"},
    )
    assert resp.status_code == 200
    resp = client.post(
        "/driver/location", json=BATCH, headers={"x-relay-token": WRONG}
    )
    assert resp.status_code == 401


def test_sem_nenhum_token_configurado_503(client, monkeypatch):
    monkeypatch.setattr(relay_main, "RELAY_TOKEN", "")
    monkeypatch.setattr(relay_main, "RELAY_TOKEN_PREVIOUS", "")
    resp = client.post(
        "/driver/location", json=BATCH, headers={"x-relay-token": TOKEN}
    )
    assert resp.status_code == 503
