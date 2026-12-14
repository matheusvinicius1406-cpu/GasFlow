"""Identidade e descoberta do servidor (independência de IP).

Cobre: documento público sem segredo, `server_id` estável entre chamadas,
fingerprint SHA-256, override de endpoints LAN por ambiente e o endpoint
`/.well-known/gasflow-server.json`.
"""

import json
import re
import uuid

import pytest

from app.application.security import server_identity


@pytest.fixture()
def identity_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GASFLOW_IDENTITY_DIR", str(tmp_path))
    monkeypatch.delenv("GASFLOW_LAN_ENDPOINTS", raising=False)
    monkeypatch.delenv("GASFLOW_PUBLIC_BASE_URL", raising=False)
    server_identity._CACHE.clear()
    yield tmp_path
    server_identity._CACHE.clear()


def test_identidade_e_persistida_e_estavel(identity_dir):
    first = server_identity.public_identity()
    uuid.UUID(first["server_id"])  # server_id é UUID válido
    assert (identity_dir / "server_identity.json").is_file()

    # Nova leitura (cache limpo) devolve o MESMO servidor.
    server_identity._CACHE.clear()
    second = server_identity.public_identity()
    assert second["server_id"] == first["server_id"]
    assert second["fingerprint"] == first["fingerprint"]


def test_fingerprint_tem_formato_sha256(identity_dir):
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", server_identity.fingerprint())


def test_documento_publico_nao_expoe_segredo(identity_dir):
    document = server_identity.public_identity()
    blob = json.dumps(document)
    assert "private" not in blob
    assert "PRIVATE KEY" not in blob
    assert set(document) >= {
        "schema",
        "server_id",
        "public_endpoint",
        "lan_endpoints",
        "fingerprint",
        "api_version",
    }
    assert document["schema"] == server_identity.SCHEMA


def test_lan_endpoints_aceita_override_e_descarta_loopback(identity_dir, monkeypatch):
    monkeypatch.setenv(
        "GASFLOW_LAN_ENDPOINTS",
        "http://192.168.0.218:8090, http://127.0.0.1:8090, http://localhost:8090",
    )
    assert server_identity.lan_endpoints() == ["http://192.168.0.218:8090"]


def test_deteccao_descarta_adaptadores_virtuais():
    # Docker bridge, VirtualBox host-only e QEMU não são a LAN do depósito.
    assert server_identity._is_virtual("172.17.0.1")
    assert server_identity._is_virtual("192.168.56.1")
    assert server_identity._is_virtual("10.0.2.15")
    assert server_identity._is_virtual("169.254.10.10")
    assert not server_identity._is_virtual("192.168.0.218")
    assert not server_identity._is_virtual("10.0.0.50")


def test_interface_principal_dentro_de_172_entra_nos_endpoints(monkeypatch):
    """172.16/12 tem redes privadas legítimas: a rota default manda."""
    monkeypatch.delenv("GASFLOW_IN_CONTAINER", raising=False)
    monkeypatch.setattr(server_identity, "_inside_container", lambda: False)
    monkeypatch.setattr(server_identity, "_primary_outbound_ip", lambda: "172.20.10.5")
    monkeypatch.setattr(server_identity.socket, "getaddrinfo", lambda *a, **k: [])
    assert server_identity._private_ipv4_addresses() == ["172.20.10.5"]


def test_interface_principal_loopback_nao_vira_endpoint(monkeypatch):
    monkeypatch.setattr(server_identity, "_inside_container", lambda: False)
    monkeypatch.setattr(server_identity, "_primary_outbound_ip", lambda: "127.0.0.1")
    monkeypatch.setattr(server_identity.socket, "getaddrinfo", lambda *a, **k: [])
    assert server_identity._private_ipv4_addresses() == []


def test_dentro_de_container_nao_anuncia_ip_do_bridge(identity_dir, monkeypatch):
    """Dentro do container o IPv4 local é o bridge: nada é anunciado."""
    monkeypatch.setenv("GASFLOW_IN_CONTAINER", "true")
    monkeypatch.setattr(server_identity, "_primary_outbound_ip", lambda: "172.21.0.5")
    assert server_identity.lan_endpoints() == []


def test_public_endpoint_usa_ambiente(identity_dir, monkeypatch):
    monkeypatch.setenv("GASFLOW_PUBLIC_BASE_URL", "https://exemplo.test/")
    assert server_identity.public_endpoint() == "https://exemplo.test"


def test_well_known_responde_documento(identity_dir):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.presentation.api.core.discovery import router

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.get("/.well-known/gasflow-server.json")
    assert response.status_code == 200
    assert response.headers["cache-control"].startswith("public")
    body = response.json()
    assert body["server_id"] == server_identity.server_id()
    assert body["fingerprint"] == server_identity.fingerprint()


def test_assinatura_do_servidor_verifica_com_a_chave_publica(identity_dir):
    from cryptography.hazmat.primitives import serialization

    payload = b"gasflow-pair:teste"
    signature = bytes.fromhex(server_identity.sign_payload(payload))
    public_key = serialization.load_pem_public_key(server_identity.load_identity()["public_key_pem"].encode())
    public_key.verify(signature, payload)  # levanta se inválido
