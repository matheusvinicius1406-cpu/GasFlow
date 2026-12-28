"""Versionamento unificado e manifesto de release (GasFlow 1.x).

Garante que `version.json` (raiz) é a fonte única de verdade e que todos os
componentes, o endpoint público e o manifesto embutido não divergem dela.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT_VERSION = REPO_ROOT / "version.json"
ROOT_MANIFEST = REPO_ROOT / "release-manifest.json"
SHIPPED_MANIFEST = (
    REPO_ROOT / "backend" / "app" / "presentation" / "api" / "release_manifest.json"
)

COMPONENT_PACKAGES = {
    "frontend": REPO_ROOT / "frontend" / "package.json",
    "desktop": REPO_ROOT / "desktop" / "package.json",
    "server-app": REPO_ROOT / "server-app" / "package.json",
    "whatsapp": REPO_ROOT / "whatsapp" / "package.json",
    "agent": REPO_ROOT / "agent" / "package.json",
    "mobile": REPO_ROOT / "mobile" / "package.json",
}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _root() -> dict:
    return json.loads(ROOT_VERSION.read_text(encoding="utf-8"))


def test_version_json_tem_todos_os_componentes_na_mesma_versao():
    root = _root()
    version = root["version"]
    assert isinstance(version, str) and version
    for name in [
        "backend",
        "frontend",
        "desktop",
        "mobile",
        "server-app",
        "whatsapp",
        "agent",
    ]:
        assert root["components"][name] == version, f"components.{name} divergente"


def test_backend_declara_a_mesma_versao_do_produto():
    assert settings.app_version == _root()["version"]


def test_packages_dos_componentes_estao_na_versao_do_produto():
    root = _root()
    for name, path in COMPONENT_PACKAGES.items():
        pkg = json.loads(path.read_text(encoding="utf-8"))
        assert pkg["version"] == root["components"][name], f"{name}/package.json divergente"


def test_mobile_esta_na_versao_e_no_version_code_do_produto():
    root = _root()
    mobile = json.loads((REPO_ROOT / "mobile" / "version.json").read_text(encoding="utf-8"))
    assert mobile["versionName"] == root["components"]["mobile"]
    assert mobile["versionCode"] == root["mobile"]["versionCode"]


def test_manifesto_embutido_casa_com_a_raiz_e_com_version_json():
    root = _root()
    root_manifest = json.loads(ROOT_MANIFEST.read_text(encoding="utf-8"))
    shipped = json.loads(SHIPPED_MANIFEST.read_text(encoding="utf-8"))
    assert shipped == root_manifest
    assert root_manifest["version"] == root["version"]
    assert root_manifest["components"] == root["components"]
    assert root_manifest["compatibility"] == root["compatibility"]
    assert root_manifest["required_migrations"]["alembic_head"]


def test_endpoint_publico_serve_o_manifesto_oficial(client):
    data = client.get("/api/v1/release/manifest").json()
    root = _root()
    assert data["product"] == root["product"]
    assert data["version"] == root["version"]
    assert data["components"] == root["components"]
    assert data["mobile"]["version_code"] == root["mobile"]["versionCode"]
