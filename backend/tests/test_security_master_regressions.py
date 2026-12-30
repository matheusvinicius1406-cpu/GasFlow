"""Regressões da auditoria GASFLOW — SECURITY MASTER (achados GFS-SEC).

Cobrem correções locais aplicadas sem dados reais/segredos:
- GFS-SEC-001: fallback SPA não escapa do diretório dist por prefixo de irmão.
- GFS-SEC-002: WebSocket de voz usa permissões reais (`ai.use`), valida
  idioma/mime e impõe limites de mensagem/áudio.
- GFS-SEC-003: criação de usuário exige senha mínima de 8 chars com letra e
  dígito; listagens de auditoria têm limite superior.
- GFS-SEC-004: /ai/audit exige `ai.use` e limita `limit`.
- GFS-SEC-005: headers incluem Permissions-Policy.
- GFS-SEC-006: URL de integração valida esquema e bloqueia rede interna
  (anti-SSRF) sem opt-in explícito.
"""

import base64
import json
import os
import uuid
from types import SimpleNamespace

import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from app.core.outbound_url import (
    OutboundUrlError,
    assert_safe_outbound_url,
    validate_outbound_url_syntax,
)
from app.core.security_headers import apply_security_headers
from app.domain.security.models import SystemRole, TenantContext
from app.main import _resolve_spa_file, app
from app.presentation.api import voice_call_ws


# ── GFS-SEC-001: fallback SPA ────────────────────────────────────────────────


def test_spa_file_rejects_sibling_prefix_escape(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("ok", encoding="utf-8")
    (dist / "app.js").write_text("js", encoding="utf-8")
    sibling = tmp_path / "dist-backup"
    sibling.mkdir()
    (sibling / "secret.txt").write_text("secret", encoding="utf-8")

    assert _resolve_spa_file(dist, "app.js") == (dist / "app.js").resolve()
    assert _resolve_spa_file(dist, "../dist-backup/secret.txt") is None
    assert _resolve_spa_file(dist, "..\\dist-backup\\secret.txt") is None
    assert _resolve_spa_file(dist, "") is None


# ── GFS-SEC-005: headers ────────────────────────────────────────────────────


def test_security_headers_include_permissions_policy():
    resp = apply_security_headers(Response(content=b"{}", media_type="application/json"))
    policy = resp.headers.get("permissions-policy", "")
    assert "camera=()" in policy
    assert "microphone=(self)" in policy
    assert "geolocation=(self)" in policy
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"


# ── GFS-SEC-002: WebSocket de voz ───────────────────────────────────────────


def test_voice_verify_token_propagates_real_permissions(monkeypatch):
    ctx = TenantContext(
        user_id="u1",
        tenant_id="default",
        role=SystemRole.DRIVER,
        permissions={"order.read"},
        must_change_password=False,
    )
    fake_auth = SimpleNamespace(validate_token=lambda token: ctx)
    import app.presentation.dependencies as deps

    monkeypatch.setattr(deps, "get_auth_service", lambda: fake_auth)

    meta = voice_call_ws._verify_token("opaque-token")
    assert meta is not None
    assert meta["permissions"] == frozenset({"order.read"})
    assert voice_call_ws._has_ai_use(meta["permissions"]) is False
    assert voice_call_ws._has_ai_use(frozenset({"ai.use"})) is True
    assert voice_call_ws._has_ai_use(frozenset({"admin.*"})) is True


def test_voice_ws_rejects_user_without_ai_use(monkeypatch):
    monkeypatch.setattr(
        voice_call_ws,
        "_verify_token",
        lambda token: {
            "user_id": "d1",
            "tenant_id": "default",
            "role": "DRIVER",
            "permissions": frozenset({"delivery.read.assigned"}),
            "must_change_password": False,
        },
    )
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/audio/voice/call?token=x") as ws:
                ws.receive_text()
    assert exc.value.code == 4003


def _voice_meta_ai_use():
    return {
        "user_id": "u1",
        "tenant_id": "default",
        "role": "OPERATOR",
        "permissions": frozenset({"ai.use"}),
        "must_change_password": False,
    }


def test_voice_ws_rejects_invalid_language(monkeypatch):
    monkeypatch.setattr(voice_call_ws, "_verify_token", lambda token: _voice_meta_ai_use())
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/audio/voice/call?token=x&language=ptBR%0aX") as ws:
                ws.receive_text()
    assert exc.value.code == 4008


def test_voice_ws_enforces_message_and_audio_limits(monkeypatch):
    monkeypatch.setattr(voice_call_ws, "_verify_token", lambda token: _voice_meta_ai_use())
    monkeypatch.setattr(voice_call_ws, "get_realtime_voice_provider", lambda: None)
    monkeypatch.setattr(voice_call_ws, "get_stt_provider", lambda: SimpleNamespace())
    monkeypatch.setattr(voice_call_ws, "get_tts_provider", lambda: SimpleNamespace())
    monkeypatch.setattr(voice_call_ws, "MAX_AUDIO_BYTES", 4)

    with TestClient(app) as client:
        with client.websocket_connect("/audio/voice/call?token=x") as ws:
            hello = json.loads(ws.receive_text())
            assert hello["type"] == "connected"

            ws.send_text("x" * (voice_call_ws.MAX_WS_MESSAGE_CHARS + 1))
            err = json.loads(ws.receive_text())
            assert err == {"type": "error", "error": "MESSAGE_TOO_LARGE"}
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_text()
            assert exc.value.code == 1009

        with client.websocket_connect("/audio/voice/call?token=x") as ws:
            assert json.loads(ws.receive_text())["type"] == "connected"
            payload = base64.b64encode(b"12345").decode("ascii")
            ws.send_text(json.dumps({"type": "audio", "data": payload, "mime_type": "audio/ogg"}))
            err = json.loads(ws.receive_text())
            assert err == {"type": "error", "error": "AUDIO_TOO_LARGE"}
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_text()
            assert exc.value.code == 1009

        with client.websocket_connect("/audio/voice/call?token=x") as ws:
            assert json.loads(ws.receive_text())["type"] == "connected"
            ws.send_text(json.dumps({"type": "audio", "data": "AAAA", "mime_type": "audio/ogg\r\nX: 1"}))
            err = json.loads(ws.receive_text())
            assert err == {"type": "error", "error": "INVALID_MIME_TYPE"}


# ── GFS-SEC-003/004: senha, auditoria e /ai/audit ───────────────────────────


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client):
    from app.presentation.dependencies import get_auth_service

    try:
        get_auth_service()._rate_limiter._buckets.clear()
    except Exception:
        pass
    res = client.post(
        "/auth/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert res.status_code == 200, res.text
    return res.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_create_user_rejects_weak_password(client, admin_token):
    base = {
        "username": f"weak_{uuid.uuid4().hex[:8]}",
        "email": "weak@gasflow.local",
        "role": "OPERATOR",
    }
    for weak in ("abc123", "abcdefgh", "12345678"):
        res = client.post("/auth/users", headers=_auth(admin_token), json={**base, "password": weak})
        assert res.status_code == 422, (weak, res.text)


def test_audit_endpoints_bound_limit(client, admin_token):
    assert client.get("/auth/audit?limit=100000", headers=_auth(admin_token)).status_code == 422
    assert client.get("/auth/audit?limit=0", headers=_auth(admin_token)).status_code == 422
    assert client.get("/auth/audit?limit=10", headers=_auth(admin_token)).status_code == 200
    assert client.get("/ai/audit?limit=100000", headers=_auth(admin_token)).status_code == 422
    assert client.get("/ai/audit?limit=0", headers=_auth(admin_token)).status_code == 422
    assert client.get("/ai/audit", headers=_auth(admin_token)).status_code == 200
    assert client.get("/ai/audit").status_code == 401


def test_ai_audit_forbidden_for_role_without_ai_use(client, admin_token):
    uname = f"driver_{uuid.uuid4().hex[:8]}"
    # Senha sintética gerada por execução (sem segredo fixo no repositório).
    pw = f"Driver{uuid.uuid4().hex[:8]}1"
    res = client.post(
        "/auth/users",
        headers=_auth(admin_token),
        json={
            "username": uname,
            "email": f"{uname}@gasflow.local",
            "password": pw,
            "role": "DRIVER",
        },
    )
    assert res.status_code == 200, res.text
    login = client.post("/auth/login", json={"username": uname, "password": pw})
    assert login.status_code == 200, login.text
    res = client.get("/ai/audit", headers=_auth(login.json()["token"]))
    assert res.status_code == 403, res.text


# ── GFS-SEC-006: anti-SSRF em integrações ───────────────────────────────────


def test_outbound_url_validation_and_private_block():
    with pytest.raises(OutboundUrlError):
        validate_outbound_url_syntax("file:///etc/passwd")
    with pytest.raises(OutboundUrlError):
        validate_outbound_url_syntax("http://user:pass@example.com")
    with pytest.raises(OutboundUrlError):
        validate_outbound_url_syntax("ftp://example.com/x")

    with pytest.raises(OutboundUrlError):
        assert_safe_outbound_url("http://127.0.0.1:8000/pedidos", allow_private=False)
    with pytest.raises(OutboundUrlError):
        assert_safe_outbound_url("http://169.254.169.254/latest/meta-data/", allow_private=False)
    assert assert_safe_outbound_url("http://127.0.0.1:8000/pedidos", allow_private=True) == (
        "http://127.0.0.1:8000/pedidos"
    )


def test_integration_schema_rejects_non_http_base_url():
    from app.presentation.api.integrations import (
        IntegrationCreateRequest,
        IntegrationUpdateRequest,
    )

    with pytest.raises(ValidationError):
        IntegrationCreateRequest(name="x", base_url="file:///etc/passwd")
    with pytest.raises(ValidationError):
        IntegrationCreateRequest(name="x", base_url="http://user:pass@revenda.com")
    with pytest.raises(ValidationError):
        IntegrationUpdateRequest(base_url="gopher://127.0.0.1:70/")
    ok = IntegrationCreateRequest(name="x", base_url="https://revenda.example.com/pedidos")
    assert ok.base_url == "https://revenda.example.com/pedidos"
