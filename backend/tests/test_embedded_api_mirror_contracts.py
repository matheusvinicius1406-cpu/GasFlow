"""Contrato do espelho `/api` no modo embutido (FRONTEND_DIST).

Quando `FRONTEND_DIST` aponta para o build do React (Desktop/backend
embutido), o backend espelha os routers de módulo da raiz sob `/api`.
O frontend embutido chama caminhos absolutos como
`/api/public/tracking/{token}` e `/api/ops/backup/...`; se o espelho ficar
defasado em relação à raiz, essas rotas respondem 404.

A montagem do espelho usa a mesma lista `_root_api_routers` da raiz.
Como `FRONTEND_DIST` é lido no import do módulo, o teste roda em um
subprocesso com um dist temporário e valida rotas e contratos reais.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
MARKER = "CONTRACT_JSON:"

_PROBE_SCRIPT = r"""
import json
from fastapi.testclient import TestClient
from app.main import app

paths = sorted(app.openapi()["paths"].keys())
client = TestClient(app)

result = {
    "paths": paths,
    "public_tracking_bad_token": client.get("/api/public/tracking/token-invalido").status_code,
    "ops_guardian_status": client.get("/api/ops/guardian/status").status_code,
    "ops_backup_retention_policy": client.get("/api/ops/backup/retention-policy").status_code,
    "whatsapp_retention_preview": client.get("/api/ops/whatsapp/retention/preview").status_code,
    "driver_mobile_login": client.post("/api/auth/mobile/login", json={}).status_code,
    "public_catalog": client.get("/api/public/catalog/products").status_code,
    "public_contact_info": client.get("/api/public/contact/info").status_code,
    "public_orders_track_invalid": client.post(
        "/api/public/orders/track",
        json={"orderCodigo": "000000", "telefone": "11999999999"},
    ).status_code,
}
print("CONTRACT_JSON:" + json.dumps(result))
"""


def _probe_embedded_app(tmp_path: Path) -> dict:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><html><body></body></html>", encoding="utf-8")

    env = dict(os.environ)
    env["FRONTEND_DIST"] = str(dist)

    completed = subprocess.run(
        [sys.executable, "-c", _PROBE_SCRIPT],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, (
        f"sondagem embutida falhou (rc={completed.returncode})\n"
        f"stdout tail:\n{completed.stdout[-2000:]}\nstderr tail:\n{completed.stderr[-2000:]}"
    )
    line = next(
        (ln for ln in reversed(completed.stdout.splitlines()) if ln.startswith(MARKER)),
        None,
    )
    assert line is not None, f"marcador {MARKER} ausente na saída do subprocesso"
    return json.loads(line[len(MARKER):])


def test_embedded_api_mirror_has_module_routes_missing_before(tmp_path: Path) -> None:
    result = _probe_embedded_app(tmp_path)
    paths = set(result["paths"])

    expected = {
        "/api/public/tracking/{token}",  # PublicTracking.tsx (Desktop embutido)
        "/api/public/tracking/link",
        "/api/ops/guardian/status",
        "/api/ops/backup/retention-policy",  # BackupPage.tsx
        "/api/ops/whatsapp/retention/preview",  # BackupPage.tsx
        "/api/auth/mobile/login",
        "/api/public/catalog/products",
        "/api/public/orders",
        "/api/public/orders/track",
        "/api/public/orders/track-by-token",
        "/api/public/contact/info",
        "/api/public/contact",
    }
    missing = sorted(expected - paths)
    assert not missing, f"rotas ausentes no espelho /api: {missing}"


def test_embedded_api_mirror_routes_answer_instead_of_404(tmp_path: Path) -> None:
    result = _probe_embedded_app(tmp_path)

    # Rota pública existe no espelho e mantém o contrato 401 para token inválido.
    assert result["public_tracking_bad_token"] == 401

    # Superfícies autenticadas respondem auth (401/403), nunca 404 de rota ausente.
    assert result["ops_guardian_status"] in (401, 403), result["ops_guardian_status"]
    assert result["ops_backup_retention_policy"] in (401, 403), result["ops_backup_retention_policy"]
    assert result["whatsapp_retention_preview"] in (401, 403), result["whatsapp_retention_preview"]

    # Login mobile valida corpo (422), não some do espelho.
    assert result["driver_mobile_login"] == 422, result["driver_mobile_login"]

    # APIs públicas novas (Sprint 2.1) respondem no espelho sem auth.
    assert result["public_catalog"] == 200, result["public_catalog"]
    assert result["public_contact_info"] == 200, result["public_contact_info"]
    assert result["public_orders_track_invalid"] in (404, 429), result["public_orders_track_invalid"]
