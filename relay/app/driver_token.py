"""Verificação da credencial por entregador/dispositivo do relay.

Espelho de `backend/app/application/security/relay_driver_token.py`
(formato v1, HMAC-SHA256, stdlib apenas): o backend emite no login do
entregador, o relay verifica de forma stateless e exige que o
`driver_id` do corpo seja o do token. O segredo
(`RELAY_DRIVER_SIGNING_SECRET`) vive só no backend e no relay — nunca no
app. Sem segredo configurado, este caminho fica desligado (fail-closed:
token assinado não é aceito "no escuro").
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional

TOKEN_VERSION = "v1"
SCOPE_DRIVER_LOCATION = "driver.location"
# Espelho do backend: segredo com menos disto desliga o caminho assinado
# (fail-closed). Rotacionar para >= 32 chars antes do deploy se o env
# atual for menor — token assinado com segredo curto não é aceito.
MIN_SECRET_LENGTH = 32


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def verify_driver_token(
    token: str,
    *,
    secret: str,
    now: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Devolve o payload se assinatura, escopo e expiração conferem."""
    if not token or not secret or len(secret) < MIN_SECRET_LENGTH:
        return None
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != TOKEN_VERSION:
        return None
    signing_input = f"{parts[0]}.{parts[1]}"
    expected = hmac.new(
        secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        presented = _b64url_decode(parts[2])
        payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    except Exception:
        return None
    if not hmac.compare_digest(expected, presented):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("scope") != SCOPE_DRIVER_LOCATION:
        return None
    if not payload.get("driver_id"):
        return None
    current = int(time.time()) if now is None else int(now)
    try:
        exp = int(payload.get("exp") or 0)
    except (TypeError, ValueError):
        return None
    if exp <= current:
        return None
    return payload
