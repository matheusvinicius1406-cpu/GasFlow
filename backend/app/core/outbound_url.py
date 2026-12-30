"""Validação de URLs de saída do backend (proteção anti-SSRF).

Usada sobretudo na integração de revendas (`POST /integrations/{id}/test-connection`),
onde o backend faz uma requisição HTTP para uma `base_url` configurada por um
administrador/gerente. A validação em duas camadas:

1. ``validate_outbound_url_syntax`` — formato: http/https, host presente,
   sem credenciais embutidas (userinfo), porta válida. Pode ser usado em
   schemas Pydantic (não faz DNS).
2. ``assert_safe_outbound_url`` — além do formato, resolve o host e bloqueia
   endereços internos/reservados (loopback, RFC1918, link-local, metadata).
   Permitido apenas com opt-in explícito para laboratório/testes via
   ``INTEGRATION_ALLOW_PRIVATE_NETWORK=1`` (ou argumento ``allow_private``).
"""

from __future__ import annotations

import ipaddress
import os
import socket
from typing import Union
from urllib.parse import urlsplit

ALLOW_PRIVATE_ENV = "INTEGRATION_ALLOW_PRIVATE_NETWORK"

_IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]


class OutboundUrlError(ValueError):
    """URL de saída rejeitada (formato inválido ou destino interno)."""


def validate_outbound_url_syntax(url: str) -> str:
    raw = (url or "").strip()
    if not raw or len(raw) > 500:
        raise OutboundUrlError("URL inválida")
    parts = urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https"):
        raise OutboundUrlError("URL deve usar http ou https")
    if not parts.hostname:
        raise OutboundUrlError("URL sem host")
    if parts.username or parts.password:
        raise OutboundUrlError("URL não pode conter credenciais embutidas")
    try:
        _ = parts.port
    except ValueError as exc:
        raise OutboundUrlError("Porta inválida") from exc
    return raw


def allow_private_network() -> bool:
    return os.getenv(ALLOW_PRIVATE_ENV, "").strip().lower() in ("1", "true", "yes")


def _is_blocked_address(addr: _IPAddress) -> bool:
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def assert_safe_outbound_url(url: str, *, allow_private: bool | None = None) -> str:
    """Valida formato + destino resolvido; devolve a URL normalizada (trim).

    Levanta ``OutboundUrlError`` sem expor detalhes de DNS/endereço interno
    além de uma mensagem genérica.
    """
    raw = validate_outbound_url_syntax(url)
    if allow_private is None:
        allow_private = allow_private_network()
    if allow_private:
        return raw

    parts = urlsplit(raw)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise OutboundUrlError("Não foi possível resolver o host da URL") from exc
    if not infos:
        raise OutboundUrlError("Host da URL não resolve")
    for info in infos:
        ip_text = str(info[4][0]).split("%")[0]
        try:
            addr = ipaddress.ip_address(ip_text)
        except ValueError as exc:
            raise OutboundUrlError("Endereço de destino inválido") from exc
        if _is_blocked_address(addr):
            raise OutboundUrlError("URL aponta para rede interna ou reservada")
    return raw
