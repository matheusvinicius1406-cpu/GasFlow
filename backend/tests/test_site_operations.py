"""Testes da Onda 5 — módulo "Site e Vendas Online" (API administrativa).

Cobrem: autorização (anônimo 401, operador 403, admin 200), visão operacional
sem dados fictícios, validação da URL de integração (SSRF/scheme), teste de
conexão real contra servidor HTTP local, inexistência de segredo no payload e
reprocessamento idempotente do catálogo.
"""

from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app.main import app


class _CatalogHandler(BaseHTTPRequestHandler):
    valid_contract = True

    def do_GET(self):  # noqa: N802
        if self.path == "/api/v1/public/catalog/config":
            payload = {"ordering_enabled": False} if self.valid_contract else {"unexpected": True}
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):  # noqa: A002
        return


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture(scope="module")
def operator_headers(client, admin_headers):
    username = f"site_{uuid.uuid4().hex[:8]}"
    res = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "username": username,
            "email": f"{username}@gasflow.local",
            "password": "InitialPass1!",
            "role": "OPERATOR",
        },
    )
    assert res.status_code == 201, res.text
    login = client.post("/auth/login", json={"username": username, "password": "InitialPass1!"})
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    changed = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "InitialPass1!", "new_password": "ChangedPass2!"},
    )
    assert changed.status_code == 200, changed.text
    login2 = client.post("/auth/login", json={"username": username, "password": "ChangedPass2!"})
    assert login2.status_code == 200, login2.text
    return {"Authorization": f"Bearer {login2.json()['token']}"}


@pytest.fixture(scope="module", autouse=True)
def _cleanup_site_settings():
    yield
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.settings_model import SystemSettingModel

    db = SessionLocal()
    try:
        for key in (
            "site.public_base_url",
            "site.enabled",
            "site.last_test_at",
            "site.last_test_status",
            "site.last_test_message",
            "site.last_test_latency_ms",
            "site.last_sync_at",
            "site.last_sync_version",
        ):
            row = db.get(SystemSettingModel, key)
            if row is not None:
                db.delete(row)
        db.commit()
    finally:
        db.close()


BASE = "/api/v1/site/operations"


class TestSiteOperationsAuthorization:
    def test_anonimo_recebe_401(self, client):
        assert client.get(f"{BASE}/overview").status_code == 401
        # Mesmo contrato na superfície /api (modo embutido/proxy Vite).
        assert client.get("/site/operations/overview").status_code == 401

    def test_operador_recebe_403_em_todas_rotas(self, client, operator_headers):
        assert client.get(f"{BASE}/overview", headers=operator_headers).status_code == 403
        assert client.get(f"{BASE}/integration", headers=operator_headers).status_code == 403
        assert (
            client.put(
                f"{BASE}/integration",
                headers=operator_headers,
                json={"public_base_url": "https://site.example"},
            ).status_code
            == 403
        )
        assert client.post(f"{BASE}/test-connection", headers=operator_headers).status_code == 403
        assert client.post(f"{BASE}/reprocess", headers=operator_headers).status_code == 403


class TestSiteOverview:
    def test_visao_operacional_sem_dados_ficticios(self, client, admin_headers):
        client.put(f"{BASE}/integration", headers=admin_headers, json={"clear_base_url": True})
        res = client.get(f"{BASE}/overview", headers=admin_headers)
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["schema_version"] == "site-integration/v1"
        assert "generated_at" in data
        catalog = data["catalog"]
        assert set(catalog) >= {
            "active_products",
            "public_products",
            "out_of_stock_public",
            "blocked_mention_products",
            "is_empty",
            "version",
            "ordering_enabled",
        }
        assert isinstance(catalog["version"], str) and len(catalog["version"]) == 32
        assert catalog["public_products"] <= catalog["active_products"]
        assert catalog["is_empty"] == (catalog["public_products"] == 0)
        orders = data["orders"]
        assert isinstance(orders["total_web_orders"], int)
        assert isinstance(orders["by_status"], dict)
        integration = data["integration"]
        assert integration["configured"] is False
        assert integration["status"] == "not_configured"
        # Nenhum campo de segredo/token é exposto pelo módulo.
        raw = json.dumps(data).lower()
        assert "secret" not in raw and "token" not in raw and "password" not in raw


class TestSiteIntegrationConfig:
    @pytest.mark.parametrize(
        "bad_url",
        [
            "ftp://site.example",
            "javascript:alert(1)",
            "https://user:pass@site.example",
            "https://site.example/?q=1",
            "http://169.254.169.254",
            "http://[::ffff:169.254.169.254]",
            "",
        ],
    )
    def test_url_invalida_rejeitada(self, client, admin_headers, bad_url):
        res = client.put(
            f"{BASE}/integration",
            headers=admin_headers,
            json={"public_base_url": bad_url},
        )
        assert res.status_code == 422, res.text

    def test_persistencia_e_limpeza(self, client, admin_headers):
        res = client.put(
            f"{BASE}/integration",
            headers=admin_headers,
            json={"public_base_url": "https://gasflow.example/", "enabled": True},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["public_base_url"] == "https://gasflow.example"
        assert data["configured"] is True
        assert data["enabled"] is True
        assert data["status"] == "unverified"

        cleared = client.put(
            f"{BASE}/integration", headers=admin_headers, json={"clear_base_url": True}
        )
        assert cleared.status_code == 200
        assert cleared.json()["configured"] is False
        assert cleared.json()["status"] == "not_configured"

    def test_update_vazio_rejeitado(self, client, admin_headers):
        res = client.put(f"{BASE}/integration", headers=admin_headers, json={})
        assert res.status_code == 422

    def test_test_connection_sem_url_rejeitado(self, client, admin_headers):
        client.put(f"{BASE}/integration", headers=admin_headers, json={"clear_base_url": True})
        res = client.post(f"{BASE}/test-connection", headers=admin_headers)
        assert res.status_code == 422

    def test_test_connection_contra_servidor_local(self, client, admin_headers):
        server = HTTPServer(("127.0.0.1", 0), _CatalogHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            client.put(
                f"{BASE}/integration",
                headers=admin_headers,
                json={"public_base_url": f"http://127.0.0.1:{port}"},
            )
            res = client.post(f"{BASE}/test-connection", headers=admin_headers)
            assert res.status_code == 200, res.text
            data = res.json()
            assert data["ok"] is True
            assert data["status_code"] == 200
            assert data["latency_ms"] >= 0

            integration = client.get(f"{BASE}/integration", headers=admin_headers).json()
            assert integration["status"] == "ok"
            assert integration["last_test_status"] == "ok"
            assert integration["last_test_at"] is not None
        finally:
            server.shutdown()
            server.server_close()

    def test_test_connection_contrato_invalido_falha(self, client, admin_headers):
        _CatalogHandler.valid_contract = False
        server = HTTPServer(("127.0.0.1", 0), _CatalogHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            client.put(
                f"{BASE}/integration",
                headers=admin_headers,
                json={"public_base_url": f"http://127.0.0.1:{port}"},
            )
            res = client.post(f"{BASE}/test-connection", headers=admin_headers)
            assert res.status_code == 200
            assert res.json()["ok"] is False
            integration = client.get(f"{BASE}/integration", headers=admin_headers).json()
            assert integration["status"] == "error"
        finally:
            _CatalogHandler.valid_contract = True
            server.shutdown()
            server.server_close()
            client.put(f"{BASE}/integration", headers=admin_headers, json={"clear_base_url": True})


class TestSiteReprocess:
    def test_reprocess_idempotente(self, client, admin_headers):
        first = client.post(f"{BASE}/reprocess", headers=admin_headers)
        assert first.status_code == 200, first.text
        first_data = first.json()
        assert first_data["ok"] is True
        assert len(first_data["version"]) == 32

        second = client.post(f"{BASE}/reprocess", headers=admin_headers)
        assert second.status_code == 200
        second_data = second.json()
        assert second_data["version"] == first_data["version"]
        assert second_data["changed"] is False

        overview = client.get(f"{BASE}/overview", headers=admin_headers).json()
        assert overview["last_sync_version"] == second_data["version"]
        assert overview["last_sync_at"] is not None
