"""Testes da visão operacional do Home Server (F3.4).

Cobrem autorização, resposta válida, dados parciais, falha das fontes,
ausência de serviços/backups, sanitização e ausência de escrita.

As fontes externas (Prometheus e HTTP interno) são substituídas por fixtures
determinísticas; o banco usa o engine hermético do conftest.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.presentation.api.core import server_overview

NOW = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)


def _point(value: float, labels: dict[str, str] | None = None) -> server_overview.PromPoint:
    return server_overview.PromPoint(
        value=value,
        measured_at=NOW,
        labels=labels or {},
    )


def _fake_prom(expr: str) -> list[server_overview.PromPoint]:
    if "node_cpu_seconds_total{mode" in expr:
        return [_point(12.5)]
    if "count by (cpu)" in expr:
        return [_point(4)]
    if "MemTotal" in expr:
        return [_point(8_000_000_000)]
    if "MemAvailable" in expr:
        return [_point(6_000_000_000)]
    if "node_filesystem_size_bytes" in expr:
        return [_point(100_000_000_000, {"device": "/dev/sdd"})]
    if "node_filesystem_avail_bytes" in expr:
        return [_point(40_000_000_000, {"device": "/dev/sdd"})]
    if expr.strip() == "up":
        return [
            _point(1, {"job": "gasflow-backend"}),
            _point(1, {"job": "gasflow-whatsapp"}),
            _point(1, {"job": "postgres"}),
            _point(1, {"job": "node"}),
        ]
    return []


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
    username = f"viewer_{uuid.uuid4().hex[:8]}"
    created = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "username": username,
            "email": f"{username}@gasflow.local",
            "password": "InitialPass1!",
            "role": "OPERATOR",
        },
    )
    assert created.status_code == 201, created.text
    login = client.post("/auth/login", json={"username": username, "password": "InitialPass1!"})
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    changed = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "InitialPass1!", "new_password": "OperatorPass1!"},
    )
    assert changed.status_code == 200, changed.text
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def sources(monkeypatch, tmp_path):
    monkeypatch.setattr(server_overview, "_prom_vector", _fake_prom)
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    monkeypatch.setattr(server_overview, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(server_overview, "_http_ok", lambda _url: True)
    return backup_dir


@pytest.fixture()
def all_metrics_down(monkeypatch):
    monkeypatch.setattr(server_overview, "_prom_vector", lambda _expr: [])


def test_autorizado_devolve_metricas_reais_com_origem_e_escopo(client, admin_headers):
    res = client.get("/admin/server/overview", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["backend"]["status"] == "healthy"
    assert body["backend"]["version"]

    cpu = body["monitoring"]["cpu"]
    assert cpu["percent"] == 12.5
    assert cpu["cores"] == 4
    assert cpu["scope"] == "wsl2"
    assert cpu["source"].startswith("prometheus/")
    assert cpu["measured_at"]

    memory = body["monitoring"]["memory"]
    assert memory["total_bytes"] == 8_000_000_000
    assert memory["used_bytes"] == 2_000_000_000
    assert memory["percent"] == 25.0

    storage = body["monitoring"]["storage"]
    assert storage["volume"] == "/dev/sdd"
    assert storage["percent"] == 60.0
    assert storage["free_bytes"] == 40_000_000_000
    assert storage["scope"] == "wsl2"

    assert body["database"]["status"] == "healthy"
    assert body["database"]["latency_ms"] is not None
    assert len(body["services"]) == 4
    assert {s["id"] for s in body["services"]} >= {"gasflow-backend", "gasflow-whatsapp"}
    assert body["whatsapp"]["status"] == "healthy"
    assert body["network"]["local_ok"] is True
    assert body["containers"]["available"] is False
    assert "socket Docker" in body["containers"]["reason"]
    assert body["monitoring"]["alerts"] == []


def test_sem_token_responde_401(client):
    assert client.get("/admin/server/overview").status_code == 401


def test_token_invalido_responde_401(client):
    res = client.get(
        "/admin/server/overview",
        headers={"Authorization": "Bearer token-que-nao-existe"},
    )
    assert res.status_code == 401


def test_usuario_sem_papel_admin_responde_403(client, operator_headers):
    res = client.get("/admin/server/overview", headers=operator_headers)
    assert res.status_code == 403, res.text


def test_metricas_parcialmente_indisponiveis_mantem_200(client, admin_headers, monkeypatch):
    def only_cpu(expr: str):
        if "node_cpu_seconds_total{mode" in expr:
            return [_point(30.0)]
        if "count by (cpu)" in expr:
            return [_point(2)]
        if expr.strip() == "up":
            return [_point(1, {"job": "gasflow-backend"})]
        return []

    monkeypatch.setattr(server_overview, "_prom_vector", only_cpu)
    res = client.get("/admin/server/overview", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["monitoring"]["cpu"]["percent"] == 30.0
    assert body["monitoring"]["memory"]["percent"] is None
    assert body["monitoring"]["memory"]["reason"]
    assert body["monitoring"]["storage"]["percent"] is None
    assert body["monitoring"]["storage"]["reason"]
    # Com CPU disponível não há alerta de "todas as métricas ausentes":
    # a resposta é parcial, não uma falha total da fonte.
    assert not any(alert["id"] == "metrics-unavailable" for alert in body["monitoring"]["alerts"])


def test_fonte_de_metricas_fora_nao_vaza_detalhe(client, admin_headers, all_metrics_down):
    res = client.get("/admin/server/overview", headers=admin_headers)
    assert res.status_code == 200
    text = res.text
    assert "prometheus:9090" not in text
    assert "http://" not in text.lower() or "trycloudflare" not in text.lower()
    body = res.json()
    assert body["monitoring"]["cpu"]["percent"] is None
    assert body["monitoring"]["cpu"]["reason"] == "Fonte de métricas não respondeu (Prometheus)."
    assert any(alert["id"] == "metrics-unavailable" for alert in body["monitoring"]["alerts"])


def test_ausencia_de_servicos_nao_inventa_linhas(client, admin_headers, monkeypatch):
    def no_up(expr: str):
        if expr.strip() == "up":
            return []
        return _fake_prom(expr)

    monkeypatch.setattr(server_overview, "_prom_vector", no_up)
    res = client.get("/admin/server/overview", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["services"] == []
    assert body["whatsapp"]["status"] == "unknown"
    assert body["whatsapp"]["last_seen_at"] is None
    assert body["containers"]["available"] is False


def test_sem_backup_registrado_estado_desconhecido_e_sem_destinos(client, admin_headers):
    res = client.get("/admin/server/overview", headers=admin_headers)
    assert res.status_code == 200
    backups = res.json()["backups"]
    assert backups["status"] == "unknown"
    assert backups["destinations"] == []
    assert backups["history"] == []
    assert backups["last_run_at"] is None
    assert "status.json" in backups["reason"]


def test_backup_com_metadado_real_e_sanitizado(client, admin_headers, sources):
    (sources / "status.json").write_text(
        json.dumps(
            {
                "last_run_at": "2026-11-28T10:00:00-03:00",
                "last_result": "ok",
                "last_success_at": "2026-11-28T10:00:00-03:00",
                "destinations": [
                    {
                        "id": "local",
                        "label": "Volume local do servidor",
                        "status": "healthy",
                        "last_result": "ok",
                        "free_bytes": 123456789,
                        "integrity": "ok",
                        "note": "postgres://gasflow:segredo@db/gasflow token=abc",
                    },
                    {
                        "id": "ssd",
                        "label": "C:\\Users\\mathe\\backup",
                        "status": "healthy",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    res = client.get("/admin/server/overview", headers=admin_headers)
    assert res.status_code == 200
    text = res.text
    assert "segredo" not in text
    assert "token=abc" not in text
    assert "C:\\\\Users" not in text
    assert "mathe" not in text

    backups = res.json()["backups"]
    assert backups["status"] == "healthy"
    assert backups["last_result"] == "ok"
    assert len(backups["destinations"]) == 1
    assert backups["destinations"][0]["label"] == "Volume local do servidor"
    assert backups["destinations"][0]["note"] is None


def test_backup_com_json_invalido_nao_quebra(client, admin_headers, sources):
    (sources / "status.json").write_text("{nao-e-json", encoding="utf-8")
    res = client.get("/admin/server/overview", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["backups"]["status"] == "unknown"
    assert "status.json" in res.json()["backups"]["reason"]


def test_endpoint_e_somente_leitura(client, admin_headers):
    for method in ("post", "put", "patch", "delete"):
        res = getattr(client, method)("/admin/server/overview", headers=admin_headers)
        assert res.status_code == 405, f"{method} deveria ser recusado"


def test_resposta_nao_contem_credenciais(client, admin_headers):
    text = client.get("/admin/server/overview", headers=admin_headers).text
    assert "test_password_123" not in text
    assert "Bearer" not in text
    assert "password" not in text.lower()
