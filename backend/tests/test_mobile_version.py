"""Auto-update do APK — ``GET /mobile/version``.



Rota publica (sem auth) que o app do entregador consulta no boot. Cobre:



- contrato em ``/api/v1/mobile/version`` (o path que o mobile usa) e na raiz

  (compat do desktop embutido);

- paridade com a fonte unica ``mobile/version.json``: o endpoint nunca anuncia

  uma versao diferente da que o app tem (a divergencia 1.2.1 x 1.2.3 existiu

  porque o container nao enxergava o espelho e caia nos defaults);

- espelho embutido na imagem (``app/presentation/api/mobile_version.json``),

  que e o arquivo que o container realmente le;

- override por ``MOBILE_VERSION_FILE`` e contrato de integridade

  (versionCode/SHA-256/tamanho/canal/runtime).

"""

from __future__ import annotations


import json

from pathlib import Path


import pytest

from fastapi.testclient import TestClient


from app.main import app


LEGACY_FIELDS = {
    "latest_version",
    "download_url",
    "changelog",
    "min_required",
    "release_date",
}


INTEGRITY_FIELDS = {
    "schema_version",
    "application_id",
    "version_code",
    "minimum_supported_version_code",
    "channel",
    "runtime_version",
    "mandatory",
    "apk_sha256",
    "apk_size_bytes",
}


# backend/tests/test_mobile_version.py → raiz do repo (GasFlow)

REPO_ROOT = Path(__file__).resolve().parents[2]

ROOT_MIRROR = REPO_ROOT / "mobile_version.json"

SHIPPED_MIRROR = REPO_ROOT / "backend" / "app" / "presentation" / "api" / "mobile_version.json"

CANONICAL_VERSION = REPO_ROOT / "mobile" / "version.json"


@pytest.fixture(scope="module")
def client():

    with TestClient(app) as c:
        yield c


def _canonical() -> dict:

    return json.loads(CANONICAL_VERSION.read_text(encoding="utf-8"))


def test_payload_cobre_o_contrato_legado_e_o_de_integridade(client):

    data = client.get("/api/v1/mobile/version").json()

    assert LEGACY_FIELDS <= set(data), "campos legados sumiram do payload"

    assert INTEGRITY_FIELDS <= set(data), "campos de integridade ausentes"

    # Vazio = APK ainda não publicado; nunca uma URL que resultaria em 404.

    if data["download_url"]:
        assert data["download_url"].startswith("https://")

    assert data["apk_size_bytes"] is None or data["apk_size_bytes"] > 0


def test_payload_nunca_anuncia_versao_diferente_do_app(client):
    """O contrato unico: backend e app nao podem divergir."""

    data = client.get("/api/v1/mobile/version").json()

    version = _canonical()

    assert data["latest_version"] == version["versionName"]

    assert data["version_code"] == version["versionCode"]

    assert data["min_required"] == version["minimumSupportedVersionName"]

    assert data["minimum_supported_version_code"] == version["minimumSupportedVersionCode"]

    assert data["channel"] == version["releaseChannel"]

    assert data["runtime_version"] == version["runtimeVersion"]

    assert data["application_id"] == "com.gasflowdriver"


def test_espelho_embutido_na_imagem_existe_e_casa_com_a_raiz(client):
    """O container so le o espelho de `backend/`: ele precisa existir e casar."""

    assert SHIPPED_MIRROR.is_file(), "espelho do backend sumiu: rode `npm run version:sync` em mobile/"

    shipped = json.loads(SHIPPED_MIRROR.read_text(encoding="utf-8"))

    root = json.loads(ROOT_MIRROR.read_text(encoding="utf-8"))

    assert shipped["latest_version"] == root["latest_version"]

    assert shipped["version_code"] == root["version_code"]

    # O endpoint le o arquivo embutido, entao ele precisa descrever este release.

    data = client.get("/api/v1/mobile/version").json()

    assert data["latest_version"] == shipped["latest_version"]

    assert data["version_code"] == shipped["version_code"]


def test_raiz_compat_desktop_serve_o_mesmo_payload(client):

    raiz = client.get("/mobile/version")

    v1 = client.get("/api/v1/mobile/version")

    assert raiz.status_code == 200

    assert raiz.json() == v1.json()


def test_mobile_version_file_override(client, tmp_path, monkeypatch):

    custom = tmp_path / "custom_version.json"

    custom.write_text(
        json.dumps(
            {
                "latest_version": "9.9.9",
                "version_code": 99,
                "download_url": "https://example.test/GasFlowDriver-9.9.9.apk",
                "changelog": "build de teste",
                "min_required": "9.0.0",
                "minimum_supported_version_code": 90,
                "channel": "beta",
                "runtime_version": "gasflow-test",
                "mandatory": True,
                "apk_sha256": "a" * 64,
                "apk_size_bytes": 42_000_000,
                "release_date": "2030-01-01",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("MOBILE_VERSION_FILE", str(custom))

    data = client.get("/api/v1/mobile/version").json()

    assert data["latest_version"] == "9.9.9"

    assert data["version_code"] == 99

    assert data["minimum_supported_version_code"] == 90

    assert data["channel"] == "beta"

    assert data["mandatory"] is True

    assert data["apk_sha256"] == "a" * 64

    assert data["apk_size_bytes"] == 42_000_000

    assert data["download_url"] == "https://example.test/GasFlowDriver-9.9.9.apk"


def test_arquivo_override_ausente_nao_cai_em_defaults_obsoletos(client, tmp_path, monkeypatch):
    """Override quebrado nao pode fazer o endpoint anunciar a versao antiga."""

    monkeypatch.setenv("MOBILE_VERSION_FILE", str(tmp_path / "nao-existe.json"))

    data = client.get("/api/v1/mobile/version").json()

    assert data["latest_version"] == _canonical()["versionName"]

    assert data["latest_version"] != "1.2.1" or _canonical()["versionName"] == "1.2.1"


def test_payload_legado_de_cinco_campos_continua_valido(client, tmp_path, monkeypatch):
    """Um arquivo so com os cinco campos antigos precisa continuar servindo."""

    legacy = tmp_path / "legacy.json"

    legacy.write_text(
        json.dumps(
            {
                "latest_version": "1.4.0",
                "download_url": "https://example.test/GasFlowDriver-1.4.0.apk",
                "changelog": "formato antigo",
                "min_required": "1.0.0",
                "release_date": "2030-02-02",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("MOBILE_VERSION_FILE", str(legacy))

    data = client.get("/api/v1/mobile/version").json()

    assert data["latest_version"] == "1.4.0"

    # Campos de integridade ficam neutros, nunca preenchidos com dados de outro release.

    assert data["version_code"] == 0

    assert data["apk_sha256"] is None
