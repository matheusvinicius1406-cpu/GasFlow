"""Sistema próprio de versão/atualizações (sem GitHub Releases).

Cobre o contrato público `/api/v1/system/*` e o store estático `/updates/*`:
manifesto ausente, já atualizado, atualização disponível, obrigatória,
incompatível, pacote inválido, rollout gradual, histórico, health e proteção
contra path traversal.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

SHA = "a" * 64


def _release(**overrides):
    data = {
        "component": "desktop",
        "channel": "stable",
        "version": "1.4.1",
        "build_id": "1.4.1+test",
        "release_date": "2027-01-01",
        "published_at": "2027-01-01T00:00:00+00:00",
        "status": "published",
        "mandatory": False,
        "minimum_supported_version": "1.4.0",
        "platforms": ["win32"],
        "sha256": SHA,
        "size_bytes": 1000,
        "url": "https://gasflow.example/updates/releases/stable/GasFlow-Desktop-Setup-1.4.1.exe",
        "notes": ["Correções"],
        "rollout": {"percentage": 100},
    }
    data.update(overrides)
    return data


def _write_store(root: Path, manifest: dict | None = None, versions: list | None = None) -> None:
    root.mkdir(parents=True, exist_ok=True)
    if manifest is not None:
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if versions is not None:
        (root / "versions.json").write_text(
            json.dumps({"schema_version": 1, "versions": versions}), encoding="utf-8"
        )


def _store_with(release: dict, **extra_components) -> dict:
    components = {"desktop": {"stable": release}, "mobile": {"stable": release}}
    components.update(extra_components)
    return {
        "schema_version": 1,
        "generated_at": "2027-01-01T00:00:00+00:00",
        "components": components,
    }


@pytest.fixture()
def client():
    return TestClient(app)


def test_health_e_version_publicos_sem_manifesto(client, tmp_path, monkeypatch):
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path / "missing"))
    health = client.get("/api/v1/system/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["updates"]["available"] is False
    assert body["updates"]["releases"] == 0

    version = client.get("/api/v1/system/version")
    assert version.status_code == 200
    assert version.json()["product"] == "GasFlow"
    assert version.json()["updates_manifest_available"] is False


def test_manifesto_inexistente_vira_unavailable_e_404_limpo(client, tmp_path, monkeypatch):
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path / "missing"))
    check = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "channel": "stable", "current_version": "1.4.0"},
    )
    assert check.status_code == 200
    assert check.json()["status"] == "unavailable"
    assert check.json()["reason"] == "manifest_not_found"

    manifest = client.get("/api/v1/system/updates/manifest", params={"component": "desktop"})
    assert manifest.status_code == 404

    history = client.get("/api/v1/system/updates/history")
    assert history.status_code == 200
    assert history.json()["available"] is False


def test_ja_atualizado_e_atualizacao_disponivel(client, tmp_path, monkeypatch):
    _write_store(tmp_path, _store_with(_release()))
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))

    up_to_date = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.1", "platform": "win32"},
    ).json()
    assert up_to_date["status"] == "up_to_date"
    assert up_to_date["release"] is None

    available = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0", "platform": "win32"},
    ).json()
    assert available["status"] == "update_available"
    assert available["latest_version"] == "1.4.1"
    assert available["release"]["sha256"] == SHA


def test_atualizacao_obrigatoria_por_flag_e_por_versao_minima(client, tmp_path, monkeypatch):
    _write_store(tmp_path, _store_with(_release(mandatory=True)))
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))
    body = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0"},
    ).json()
    assert body["status"] == "mandatory_update"
    assert body["mandatory"] is True

    _write_store(tmp_path, _store_with(_release(minimum_supported_version="1.4.1")))
    body = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0"},
    ).json()
    assert body["status"] == "mandatory_update"
    assert body["mandatory"] is True


def test_incompativel_por_plataforma_runtime_e_android(client, tmp_path, monkeypatch):
    mobile = _release(
        component="mobile",
        version="1.4.1",
        version_code=11,
        minimum_supported_version_code=4,
        minimum_supported_version="1.2.1",
        minimum_supported_android=24,
        runtime_version="gasflow-rn076-1",
        platforms=["android"],
        url="https://gasflow.example/updates/releases/stable/GasFlowDriver-1.4.1.apk",
    )
    _write_store(tmp_path, _store_with(_release(), mobile={"stable": mobile}))
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))

    platform = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0", "platform": "linux"},
    ).json()
    assert platform["status"] == "incompatible"
    assert platform["reason"] == "platform_unsupported"

    runtime = client.get(
        "/api/v1/system/updates/check",
        params={
            "component": "mobile",
            "current_version": "1.4.0",
            "current_version_code": 10,
            "runtime_version": "outro-runtime",
        },
    ).json()
    assert runtime["status"] == "incompatible"
    assert runtime["reason"] == "runtime_incompatible"

    android = client.get(
        "/api/v1/system/updates/check",
        params={
            "component": "mobile",
            "current_version": "1.4.0",
            "current_version_code": 10,
            "runtime_version": "gasflow-rn076-1",
            "android_sdk": 23,
        },
    ).json()
    assert android["status"] == "incompatible"
    assert android["reason"] == "android_unsupported"


def test_mobile_usa_version_code_como_autoridade(client, tmp_path, monkeypatch):
    mobile = _release(
        component="mobile",
        version="1.4.1",
        version_code=11,
        minimum_supported_version_code=4,
        minimum_supported_version="1.2.1",
        runtime_version="gasflow-rn076-1",
        url="https://gasflow.example/updates/releases/stable/GasFlowDriver-1.4.1.apk",
    )
    _write_store(tmp_path, _store_with(_release(), mobile={"stable": mobile}))
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))

    same = client.get(
        "/api/v1/system/updates/check",
        params={"component": "mobile", "current_version_code": 11, "current_version": "1.4.0"},
    ).json()
    assert same["status"] == "up_to_date"

    newer = client.get(
        "/api/v1/system/updates/check",
        params={"component": "mobile", "current_version_code": 10, "current_version": "1.4.0"},
    ).json()
    assert newer["status"] == "update_available"

    below_floor = client.get(
        "/api/v1/system/updates/check",
        params={"component": "mobile", "current_version_code": 3, "current_version": "1.2.0"},
    ).json()
    assert below_floor["status"] == "mandatory_update"


def test_pacote_invalido_nao_e_oferecido(client, tmp_path, monkeypatch):
    _write_store(tmp_path, _store_with(_release(sha256="not-a-sha")))
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))
    body = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0"},
    ).json()
    assert body["status"] == "invalid_package"
    assert body["reason"] == "package_invalid"


def test_release_nao_publicada_ou_canal_nao_suportado(client, tmp_path, monkeypatch):
    _write_store(tmp_path, _store_with(_release(status="draft")))
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))

    draft = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0"},
    ).json()
    assert draft["status"] == "unavailable"
    assert draft["reason"] == "release_not_published"

    channel = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "channel": "nightly", "current_version": "1.4.0"},
    ).json()
    assert channel["status"] == "incompatible"
    assert channel["reason"] == "channel_unsupported"

    component = client.get(
        "/api/v1/system/updates/check",
        params={"component": "web", "current_version": "1.0.0"},
    ).json()
    assert component["status"] == "incompatible"
    assert component["reason"] == "component_unsupported"


def test_rollout_gradual_respeita_coorte_e_obrigatoria_ignora(client, tmp_path, monkeypatch):
    _write_store(tmp_path, _store_with(_release(rollout={"percentage": 0})))
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))

    hidden = client.get(
        "/api/v1/system/updates/check",
        params={
            "component": "desktop",
            "current_version": "1.4.0",
            "client_id": "instalacao-1",
        },
    ).json()
    assert hidden["status"] == "up_to_date"
    assert hidden["reason"] == "rollout_pending"

    _write_store(tmp_path, _store_with(_release(rollout={"percentage": 0}, mandatory=True)))
    mandatory = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0", "client_id": "instalacao-1"},
    ).json()
    assert mandatory["status"] == "mandatory_update"

    # Coorte parcial determinística: 50% com client_id recebe um dos dois
    # estados; sem client_id nunca é elegível.
    _write_store(tmp_path, _store_with(_release(rollout={"percentage": 50})))
    no_client = client.get(
        "/api/v1/system/updates/check",
        params={"component": "desktop", "current_version": "1.4.0"},
    ).json()
    assert no_client["reason"] == "rollout_pending"


def test_manifest_e_historico(client, tmp_path, monkeypatch):
    release = _release()
    old = _release(version="1.4.0")
    _write_store(tmp_path, _store_with(release), versions=[old, release])
    monkeypatch.setenv("UPDATES_DIR", str(tmp_path))

    manifest = client.get(
        "/api/v1/system/updates/manifest",
        params={"component": "desktop", "channel": "stable"},
    )
    assert manifest.status_code == 200
    assert manifest.json()["release"]["version"] == "1.4.1"

    full = client.get("/api/v1/system/updates/manifest")
    assert full.status_code == 200
    assert "desktop" in full.json()["components"]

    missing = client.get(
        "/api/v1/system/updates/manifest",
        params={"component": "mobile", "channel": "beta"},
    )
    assert missing.status_code == 404

    history = client.get(
        "/api/v1/system/updates/history",
        params={"component": "desktop", "channel": "stable", "limit": 1},
    ).json()
    assert history["available"] is True
    assert history["count"] == 1
    assert history["versions"][0]["version"] == "1.4.1"


def test_store_estatico_serve_manifesto_e_bloqueia_traversal(client, tmp_path, monkeypatch):
    root = tmp_path / "updates"
    _write_store(root, _store_with(_release()))
    (root / "mobile").mkdir()
    (root / "mobile" / "stable.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    secret = tmp_path / "secret.txt"
    secret.write_text("nao-servir", encoding="utf-8")
    monkeypatch.setenv("UPDATES_DIR", str(root))

    manifest = client.get("/updates/manifest.json")
    assert manifest.status_code == 200
    assert manifest.json()["schema_version"] == 1
    assert manifest.headers["content-type"].startswith("application/json")

    mobile = client.get("/updates/mobile/stable.json")
    assert mobile.status_code == 200
    assert mobile.json() == {"ok": True}

    assert client.get("/updates/../secret.txt").status_code == 404
    assert client.get("/updates/%2e%2e/secret.txt").status_code == 404
    assert client.get("/updates/nao-existe.json").status_code == 404
