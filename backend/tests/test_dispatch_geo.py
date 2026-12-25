"""Testes da Onda 6 — status de roteamento/depósito da Central de Despacho.

Garante que o backend nunca apresenta estimativa em linha reta como rota
viária real, que o OSM é atribuído e que a coordenada do depósito só existe
quando configurada explicitamente com metadados de origem/verificação.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

BASE = "/api/v1/dispatch/routing-status"
COMMERCIAL = "/settings/commercial"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_headers(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture(autouse=True)
def _cleanup_depot(client, admin_headers):
    yield
    client.put(COMMERCIAL, headers=admin_headers, json={"clear_depot": True})


class TestRoutingStatus:
    def test_exige_autenticacao(self, client):
        assert client.get(BASE).status_code == 401

    def test_estado_explicito_sem_rota_real(self, client, admin_headers):
        res = client.get(BASE, headers=admin_headers)
        assert res.status_code == 200, res.text
        data = res.json()
        routing = data["routing"]
        assert routing["provider"] in ("haversine", "osrm")
        assert routing["label"]
        if not routing["real_routing"]:
            assert routing["estimated_only"] is True
            assert "Estimativa" in routing["label"]
            assert routing["reason"]
        else:
            assert routing["estimated_only"] is False
        assert data["map"]["tiles"] == "OpenStreetMap"
        assert "OpenStreetMap" in data["map"]["attribution"]
        assert data["generated_at"]

    def test_deposito_nao_existe_sem_configuracao(self, client, admin_headers):
        client.put(COMMERCIAL, headers=admin_headers, json={"clear_depot": True})
        data = client.get(BASE, headers=admin_headers).json()
        assert data["depot_configured"] is False
        assert data["depot"] is None

    def test_deposito_configurado_com_metadados_de_origem(self, client, admin_headers):
        res = client.put(
            COMMERCIAL,
            headers=admin_headers,
            json={
                "depot_latitude": -1.31,
                "depot_longitude": -48.49,
                "depot_label": "Depósito Icoaraci",
                "depot_address": "Endereço confirmado pelo proprietário",
                "depot_precision_m": 15,
                "depot_source": "confirmacao_proprietario",
                "depot_responsible": "proprietario",
                "depot_verified_at": "2026-12-25T12:00:00-03:00",
            },
        )
        assert res.status_code == 200, res.text
        depot = res.json()["delivery"]["depot"]
        assert depot["source"] == "settings"
        assert depot["latitude"] == -1.31 and depot["longitude"] == -48.49
        assert depot["label"] == "Depósito Icoaraci"
        assert depot["precision_m"] == 15
        assert depot["responsible"] == "proprietario"
        assert depot["verified_at"] == "2026-12-25T12:00:00-03:00"

        data = client.get(BASE, headers=admin_headers).json()
        assert data["depot_configured"] is True
        assert data["depot"]["label"] == "Depósito Icoaraci"
        assert data["depot"]["source"] == "settings"

    def test_metadados_invalidos_rejeitados(self, client, admin_headers):
        res = client.put(
            COMMERCIAL,
            headers=admin_headers,
            json={"depot_verified_at": "ontem"},
        )
        assert res.status_code == 422
        res = client.put(
            COMMERCIAL,
            headers=admin_headers,
            json={"depot_latitude": -1.3, "depot_longitude": -48.5, "depot_precision_m": -5},
        )
        assert res.status_code == 422


class TestRoutingModes:
    def test_osrm_sem_url_permanece_estimativa(self, client, admin_headers, monkeypatch):
        monkeypatch.setattr(settings, "routing_provider", "osrm")
        monkeypatch.setattr(settings, "osrm_base_url", "")
        data = client.get(BASE, headers=admin_headers).json()
        assert data["routing"]["real_routing"] is False
        assert data["routing"]["estimated_only"] is True
        assert "OSRM_BASE_URL" in data["routing"]["reason"]

    def test_osrm_com_url_declara_rota_real(self, client, admin_headers, monkeypatch):
        monkeypatch.setattr(settings, "routing_provider", "osrm")
        monkeypatch.setattr(settings, "osrm_base_url", "http://osrm.internal:5000")
        data = client.get(BASE, headers=admin_headers).json()
        assert data["routing"]["real_routing"] is True
        assert data["routing"]["estimated_only"] is False
        assert data["routing"]["osrm_configured"] is True
        assert "OSRM" in data["routing"]["label"]
        assert data["routing"]["reason"] is None

    def test_haversine_com_url_nao_promove_rota_real(self, client, admin_headers, monkeypatch):
        monkeypatch.setattr(settings, "routing_provider", "haversine")
        monkeypatch.setattr(settings, "osrm_base_url", "http://osrm.internal:5000")
        data = client.get(BASE, headers=admin_headers).json()
        assert data["routing"]["real_routing"] is False
        assert data["routing"]["estimated_only"] is True
        assert "ROUTING_PROVIDER" in data["routing"]["reason"]
