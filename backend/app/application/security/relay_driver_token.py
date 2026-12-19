"""Credencial do entregador para o relay — token assinado por dispositivo.

Formato versionado (stdlib apenas, sem dependência nova):

    v1.<base64url(payload_json)>.<base64url(hmac_sha256)>

Payload: {"driver_id": ..., "device_id": ...|null, "exp": epoch, "scope":
"driver.location"}. Assinatura HMAC-SHA256 sobre "v1.<payload_b64>" com
segredo que vive SÓ no backend e no relay
(`GASFLOW_RELAY_DRIVER_SIGNING_SECRET` aqui, `RELAY_DRIVER_SIGNING_SECRET`
no relay) — nunca no app mobile. É o oposto do token compartilhado atual,
embutido no APK: extrair o app não entrega credencial nenhuma; cada
entregador recebe a sua no login, com expiração curta, e o relay exige
`driver_id` do corpo == `driver_id` do token.

A implementação gêmea de verificação vive em `relay/app/driver_token.py`
(deployables separados, mesmo formato v1, vetor de teste comum nos dois
lados). Revogação: expiração curta + não renovar no próximo login;
aparelho perdido não renova. Sem tabela no relay (stateless).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
from typing import Optional

logger = logging.getLogger("gasflow.relay_driver_token")

TOKEN_VERSION = "v1"
SCOPE_DRIVER_LOCATION = "driver.location"
# Segredo curto é força-bruta offline contra qualquer token capturado:
# abaixo disto o recurso fica DESLIGADO (fail-closed) nos dois lados.
# Se o env atual tiver menos, rotacionar para >= 32 chars ANTES do
# deploy, senão backend não emite e relay não aceita o assinado.
MIN_SECRET_LENGTH = 32
DEFAULT_TTL_SECONDS = 24 * 60 * 60
_SECRET_ENV = "GASFLOW_RELAY_DRIVER_SIGNING_SECRET"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def mint_driver_relay_token(
    driver_id: str,
    *,
    secret: Optional[str] = None,
    device_id: Optional[str] = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now: Optional[int] = None,
) -> Optional[str]:
    """Emite o token do entregador, ou None sem segredo configurado.

    Sem segredo (ou com menos de MIN_SECRET_LENGTH chars) = recurso
    desligado (o mobile segue no caminho legado até o dono configurar
    backend+relay e atualizar o app) — nunca assina com segredo fraco.
    """
    secret = secret if secret is not None else os.getenv(_SECRET_ENV, "")
    if not driver_id:
        return None
    if not secret or len(secret) < MIN_SECRET_LENGTH:
        if secret:
            logger.warning(
                "relay_driver_token.secret_too_short len=%d min=%d — "
                "credencial não emitida; rotacione o segredo.",
                len(secret), MIN_SECRET_LENGTH,
            )
        return None
    issued = int(time.time()) if now is None else int(now)
    payload = {
        "driver_id": driver_id,
        "device_id": device_id,
        "exp": issued + int(ttl_seconds),
        "scope": SCOPE_DRIVER_LOCATION,
    }
    payload_b64 = _b64url(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{TOKEN_VERSION}.{payload_b64}"
    signature = hmac.new(
        secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{signing_input}.{_b64url(signature)}"
