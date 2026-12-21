"""Entrega segura de credenciais ao agente de integrações.

Cobre a lacuna encontrada na auditoria: GET /integrations continua sem
`auth_config`, mas o agente (identidade de serviço própria, escopo
`integration.agent`, header X-GasFlow-Key) recebe as credenciais decifradas
por uma rota dedicada com lease curto e `Cache-Control: no-store`.

Casos negativos: sem credencial, credencial errada, escopo insuficiente,
JWT de usuário (não é aceito na rota de segredo), tenant isolado, chave de
cifra ausente (503), integração inativa fora da entrega e segredo ausente
de logs.
"""

import base64
import logging

import pytest
from fastapi.testclient import TestClient

from app.domain.security.service_credential import (
    SCOPE_INTEGRATION_AGENT,
    SCOPE_PRINTER_AGENT,
)
from app.main import app
from tests.service_credentials_helper import ensure_service_credential

AGENT_KEY = "agent-service-key-credential-test"
PRINTER_KEY = "printer-service-key-credential-test"
OTHER_TENANT_AGENT_KEY = "agent-service-key-other-tenant-test"
CIPHER_KEY = base64.b64encode(b"k" * 32).decode()
SECRET = "senha-unica-agente-456"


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


@pytest.fixture(scope="module", autouse=True)
def service_credentials():
    ensure_service_credential("agent-test", AGENT_KEY, [SCOPE_INTEGRATION_AGENT])
    ensure_service_credential("printer-test", PRINTER_KEY, [SCOPE_PRINTER_AGENT])
    ensure_service_credential(
        "agent-other-tenant",
        OTHER_TENANT_AGENT_KEY,
        [SCOPE_INTEGRATION_AGENT],
        tenant_id="tenant_other",
    )


def _cleanup_integration(integration_id: str) -> None:
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.integration_model import IntegrationModel

    db = SessionLocal()
    try:
        db.query(IntegrationModel).filter(IntegrationModel.id == integration_id).delete()
        db.commit()
    finally:
        db.close()


@pytest.fixture()
def encrypted_integration(client, admin_token, monkeypatch):
    monkeypatch.setenv("INTEGRATION_AUTH_CONFIG_KEY", CIPHER_KEY)
    res = client.post(
        "/integrations",
        headers=_auth(admin_token),
        json={
            "name": "Site Agente Seguro",
            "base_url": "https://revenda.example",
            "orders_path": "/pedidos",
            "auth_type": "basic",
            "auth_config": {"username": "operador", "password": SECRET},
            "sync_interval_minutes": 5,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    yield body
    _cleanup_integration(body["id"])


def test_rota_de_credenciais_exige_credencial_de_servico(client, admin_token, encrypted_integration):
    # sem credencial alguma
    assert client.get("/integrations/agent/credentials").status_code == 401
    # JWT de usuário (mesmo admin) NÃO recebe segredo do agente
    res = client.get("/integrations/agent/credentials", headers=_auth(admin_token))
    assert res.status_code == 401
    # chave desconhecida
    res = client.get("/integrations/agent/credentials", headers={"X-GasFlow-Key": "invalida"})
    assert res.status_code == 401
    # credencial válida de outro escopo → 403 (não 401)
    res = client.get("/integrations/agent/credentials", headers={"X-GasFlow-Key": PRINTER_KEY})
    assert res.status_code == 403
    # chave vazia com header presente não cai para Bearer
    res = client.get(
        "/integrations/agent/credentials",
        headers={"X-GasFlow-Key": "", "Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == 401


def test_rota_de_credenciais_entrega_auth_config_decifrado_com_lease(
    client, admin_token, encrypted_integration, caplog, monkeypatch
):
    monkeypatch.setenv("INTEGRATION_AGENT_LEASE_SECONDS", "30")
    with caplog.at_level(logging.DEBUG):
        res = client.get("/integrations/agent/credentials", headers={"X-GasFlow-Key": AGENT_KEY})
    assert res.status_code == 200, res.text
    assert res.headers.get("cache-control") == "no-store"
    body = res.json()
    assert body["lease_seconds"] == 30
    assert body["issued_at"] and body["expires_at"]
    item = next(i for i in body["integrations"] if i["id"] == encrypted_integration["id"])
    assert item["auth_config"] == {"username": "operador", "password": SECRET}
    assert "import_token" not in item
    assert "import_token_hash" not in item
    # a listagem administrativa continua redigida
    listed = client.get("/integrations", headers=_auth(admin_token))
    assert listed.status_code == 200
    raw = listed.text
    assert SECRET not in raw
    assert "auth_config" not in raw
    # segredo nunca em log
    assert SECRET not in caplog.text


def test_rota_de_credenciais_exclui_integracao_inativa(client, admin_token, encrypted_integration):
    res = client.put(
        f"/integrations/{encrypted_integration['id']}",
        headers=_auth(admin_token),
        json={"is_active": False},
    )
    assert res.status_code == 200
    res = client.get("/integrations/agent/credentials", headers={"X-GasFlow-Key": AGENT_KEY})
    assert res.status_code == 200
    ids = [i["id"] for i in res.json()["integrations"]]
    assert encrypted_integration["id"] not in ids


def test_rota_de_credenciais_isola_tenant(client, encrypted_integration):
    res = client.get(
        "/integrations/agent/credentials", headers={"X-GasFlow-Key": OTHER_TENANT_AGENT_KEY}
    )
    assert res.status_code == 200
    ids = [i["id"] for i in res.json()["integrations"]]
    assert encrypted_integration["id"] not in ids


def test_rota_de_credenciais_falha_fechado_sem_chave_de_cifra(
    client, encrypted_integration, monkeypatch
):
    monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_KEY", raising=False)
    res = client.get("/integrations/agent/credentials", headers={"X-GasFlow-Key": AGENT_KEY})
    assert res.status_code == 503
    assert SECRET not in res.text


def test_rota_de_credenciais_sem_auth_config_nao_exige_chave(client, admin_token):
    res = client.post(
        "/integrations",
        headers=_auth(admin_token),
        json={
            "name": "Site Sem Credencial",
            "base_url": "https://semcredencial.example",
            "auth_type": "none",
        },
    )
    assert res.status_code == 201, res.text
    integ_id = res.json()["id"]
    try:
        res = client.get("/integrations/agent/credentials", headers={"X-GasFlow-Key": AGENT_KEY})
        assert res.status_code == 200
        item = next(i for i in res.json()["integrations"] if i["id"] == integ_id)
        assert item["auth_config"] is None
    finally:
        _cleanup_integration(integ_id)


def test_agente_pode_listar_redigido_e_enviar_sync_run_com_credencial_propria(
    client, encrypted_integration
):
    headers = {"X-GasFlow-Key": AGENT_KEY}
    listed = client.get("/integrations", headers=headers)
    assert listed.status_code == 200, listed.text
    assert "auth_config" not in listed.text
    assert SECRET not in listed.text

    res = client.post(
        f"/integrations/{encrypted_integration['id']}/sync-run",
        headers=headers,
        json={"orders": [], "errors": [], "trigger": "agent"},
    )
    assert res.status_code == 201, res.text
    # credencial de outro escopo não envia sync-run
    res = client.post(
        f"/integrations/{encrypted_integration['id']}/sync-run",
        headers={"X-GasFlow-Key": PRINTER_KEY},
        json={"orders": [], "errors": [], "trigger": "agent"},
    )
    assert res.status_code == 403


def test_alias_api_v1_da_rota_do_agente(client, encrypted_integration):
    res = client.get(
        "/api/v1/integrations/agent/credentials", headers={"X-GasFlow-Key": AGENT_KEY}
    )
    assert res.status_code == 200, res.text
    ids = [i["id"] for i in res.json()["integrations"]]
    assert encrypted_integration["id"] in ids
