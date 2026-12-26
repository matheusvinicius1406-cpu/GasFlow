"""Cabeçalhos de segurança no modo SPA (Desktop / Home Server).

O `index.html` do frontend tem splash com `<style>`/`<script>` inline de
propósito. Com `default-src 'self'` em toda resposta o navegador bloqueia o
shell e o app fica preso no splash — o defeito que este teste trava.
"""

from __future__ import annotations

from starlette.responses import JSONResponse, Response

from app.core.security_headers import API_CSP, SPA_CSP, apply_security_headers


def test_html_response_allows_inline_boot_splash():
    response = apply_security_headers(Response(content="<html></html>", media_type="text/html"))

    assert response.headers["Content-Security-Policy"] == SPA_CSP
    assert "'unsafe-inline'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "https://fonts.googleapis.com" in response.headers["Content-Security-Policy"]
    assert "https://fonts.gstatic.com" in response.headers["Content-Security-Policy"]


def test_api_response_keeps_strict_policy():
    response = apply_security_headers(JSONResponse({"ok": True}))

    assert response.headers["Content-Security-Policy"] == API_CSP
    assert "'unsafe-inline'" not in response.headers["Content-Security-Policy"]
