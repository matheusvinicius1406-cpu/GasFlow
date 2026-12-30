"""
Security Headers Middleware — FASE 16

Adds security headers to all responses:
- X-Content-Type-Options: nosniff
- X-Frame-Options: DENY
- X-XSS-Protection: 1; mode=block
- Strict-Transport-Security: max-age=31536000; includeSubDomains (production only)
- Referrer-Policy: strict-origin-when-cross-origin
- Content-Security-Policy: default-src 'self' (respostas de API)

Exceção documentada: quando o próprio backend serve o SPA (`FRONTEND_DIST`,
modo Desktop/Home Server), o `index.html` traz de propósito um splash com
`<style>` e um `<script>` inline (o splash precisa pintar antes do bundle).
Com `default-src 'self'` o navegador bloqueia ambos e o app nunca monta — a
tela fica presa no splash. Para HTML servido por este backend usamos a
política `SPA_CSP`, que continua fechada para `object`/`base`/`frame` mas
permite o inline do shell. As respostas de API mantêm `default-src 'self'`.

`apply_security_headers()` é reutilizado pelo fallback de navegação do SPA
(app/main.py): aquela resposta é devolvida por um middleware (mais externo
que este), então precisa aplicar os mesmos cabeçalhos explicitamente.
"""

import os

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

# Shell do SPA (index.html) — inline style/script do splash + estilos inline
# que o React aplica via atributo `style`.
SPA_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    # Tipografia oficial (Sora/Inter) vem do Google Fonts em index.html.
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "connect-src 'self' ws: wss:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

API_CSP = "default-src 'self'"


def _is_html_response(response: Response) -> bool:
    content_type = response.headers.get("content-type", "")
    return content_type.split(";")[0].strip().lower() == "text/html"


def apply_security_headers(response: Response) -> Response:
    """Aplica os cabeçalhos de segurança (idempotente)."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    # Desliga recursos de navegador que o produto nǜo usa; microfone e
    # geolocaliza��ǜo ficam restritos �� pr��pria origem (voz/entregas).
    response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=(self), payment=(), usb=()"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = SPA_CSP if _is_html_response(response) else API_CSP

    # HSTS only in production (requires HTTPS)
    if os.getenv("ENVIRONMENT") == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to all responses."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response: Response = await call_next(request)
        return apply_security_headers(response)
