"""Token opaco de acompanhamento público de pedido (Sprint 2.1).

Stateless — **nenhuma tabela nova**. HMAC-SHA256 (base64url) sobre payload
mínimo: tenant + código do pedido + expiração + escopo dedicado.

Segurança:
- escopo próprio (`public_order_tracking`), **diferente** do token de
  rastreio de entregador (`public_tracking`) — um token nunca vale no outro;
- segredo dedicado (`PUBLIC_ORDER_TRACKING_SECRET` / `_FILE`), nunca a chave
  de operador/mobile/JWT nem o segredo do rastreador;
- TTL limitado (padrão 7 dias, teto 30 dias);
- o token só identifica o pedido: a resposta pública continua sendo montada
  pelo endpoint (sem PII), nunca transportada no próprio token.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Dict, Optional

from app.application.security.jwt_crypto import resolve_jwt_secret
from app.core.config import settings

logger = logging.getLogger("gasflow.order_tracking")

PUBLIC_ORDER_TRACKING_SCOPE = "public_order_tracking"
DEFAULT_TTL_S = 7 * 24 * 3600
MAX_TTL_S = 30 * 24 * 3600


def public_order_tracking_secret() -> str:
    """Segredo HS256 dedicado ao acompanhamento público de pedido."""
    return resolve_jwt_secret(
        env_var="PUBLIC_ORDER_TRACKING_SECRET",
        file_env_var="PUBLIC_ORDER_TRACKING_SECRET_FILE",
        settings_values=(),
        default_file_name="public_order_tracking_secret.key",
        environment=settings.environment,
    )


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(body: str) -> str:
    return _b64e(
        hmac.new(
            public_order_tracking_secret().encode(),
            body.encode(),
            hashlib.sha256,
        ).digest()
    )


def issue_public_order_tracking_token(
    *,
    tenant_id: str,
    order_codigo: str,
    ttl_seconds: int = DEFAULT_TTL_S,
) -> str:
    """Emite o token opaco de acompanhamento do pedido."""
    ttl = max(1, min(int(ttl_seconds), MAX_TTL_S))
    payload = {
        "t": tenant_id,
        "o": order_codigo,
        "exp": int(time.time()) + ttl,
        "scope": PUBLIC_ORDER_TRACKING_SCOPE,
    }
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
    return f"{body}.{_sign(body)}"


def verify_public_order_tracking_token(token: str) -> Optional[Dict[str, Any]]:
    """Valida assinatura, escopo e expiração. `None` para qualquer token ruim."""
    if not token or "." not in token:
        return None
    body, _, signature = token.partition(".")
    if not hmac.compare_digest(signature, _sign(body)):
        return None
    try:
        payload = json.loads(_b64d(body))
    except Exception:
        logger.debug("order_tracking.token_payload_invalid", exc_info=True)
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("scope") != PUBLIC_ORDER_TRACKING_SCOPE:
        return None
    try:
        expired = int(payload.get("exp", 0)) < int(time.time())
    except (TypeError, ValueError):
        return None
    if expired or not payload.get("t") or not payload.get("o"):
        return None
    return payload
