"""Transporte HTTP mínimo compartilhado pelos provedores externos.

Separado dos adaptadores para que os testes possam injetar uma função pura e
verificar o parsing/mapeamento de erro sem abrir socket. Nenhuma credencial é
logada: os headers só existem dentro da chamada.
"""

from typing import Any, Dict, Optional, Tuple

import httpx


class ProviderTransportError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        super().__init__(message or code)


def post_json(
    url: str,
    *,
    headers: Dict[str, str],
    payload: Dict[str, Any],
    timeout: float,
) -> Tuple[int, Dict[str, Any]]:
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise ProviderTransportError("AI_TIMEOUT", "timeout do provedor") from exc
    except (httpx.HTTPError, OSError) as exc:
        raise ProviderTransportError("AI_PROVIDER_UNAVAILABLE", type(exc).__name__) from exc

    try:
        data = response.json()
    except ValueError as exc:
        # Num erro HTTP o status é a informação confiável para o adaptador
        # classificar (401/402/403/429/5xx); corpo vazio/não-JSON não pode
        # virar AI_INVALID_RESPONSE e esconder o código real.
        if response.status_code >= 400:
            return response.status_code, {}
        raise ProviderTransportError("AI_INVALID_RESPONSE", f"HTTP {response.status_code} sem JSON") from exc
    return response.status_code, data if isinstance(data, dict) else {"data": data}


def classify_http_status(status: int) -> Optional[str]:
    """Códigos comuns a todos os provedores; ``None`` quando é sucesso/4xx local."""
    if status == 429:
        return "AI_RATE_LIMITED"
    if status == 401:
        return "AI_AUTH_FAILED"
    if status == 402:
        return "AI_PAYMENT_REQUIRED"
    if status in (403, 451):
        return "AI_PROVIDER_REFUSED"
    if status >= 500:
        return "AI_PROVIDER_UNAVAILABLE"
    if status >= 400:
        return f"AI_HTTP_ERROR:{status}"
    return None
