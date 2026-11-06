"""Resolução central do IP do cliente — fonte única para rate limit e auditoria.

Cadeia de proxy do Home Server::

    cliente → [Cloudflare] → cloudflared → Caddy → nginx → backend
    cliente LAN          →                 Caddy → nginx → backend

Regra de ouro: só o endereço do *peer* do socket é informação que o cliente não
consegue escrever. Qualquer header de IP (``X-Forwarded-For``, ``X-Real-IP``,
``CF-Connecting-IP``) é texto livre até que a conexão venha de um proxy
explicitamente autorizado.

O Caddy grava **sempre** ``X-GasFlow-Client-IP`` (sobrescrevendo o que o cliente
mandou) e o nginx apenas repassa esse valor. O backend aceita o header **se e
somente se** o peer pertencer a ``CLIENT_IP_TRUSTED_PROXIES`` (CIDRs separados
por vírgula — no Home Server, a sub-rede interna do Compose).

Sem peer confiável o header é ignorado: o pior caso é o cliente compartilhar o
bucket do proxy, nunca escolher o próprio IP.

Este módulo não importa FastAPI além do tipo do request: `HTTPConnection` é a
base comum de `Request` e `WebSocket`, então o mesmo código serve para HTTP e
para o handshake do WebSocket.
"""

from __future__ import annotations

import ipaddress
import logging
import os
from functools import lru_cache
from typing import Optional, Tuple

from starlette.requests import HTTPConnection

logger = logging.getLogger("gasflow.client_ip")

#: Header gravado pelo Caddy (nunca pelo cliente) com o IP já resolvido.
CLIENT_IP_HEADER = "x-gasflow-client-ip"

#: CIDRs de proxies autorizados. Vazio = nenhum header de IP é aceito.
TRUSTED_PROXIES_ENV = "CLIENT_IP_TRUSTED_PROXIES"

UNKNOWN_IP = "unknown"

_IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
_IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@lru_cache(maxsize=8)
def _networks_from(raw: str) -> Tuple[_IPNetwork, ...]:
    """Converte a lista de CIDRs em redes. Entrada inválida é descartada.

    Cacheado pela string crua (barato e seguro: só há uma configuração por
    processo, e o cache é invalidado quando a variável muda em teste).
    """
    networks: list[_IPNetwork] = []
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            networks.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            logger.warning("CLIENT_IP_TRUSTED_PROXIES: CIDR inválido ignorado: %r", part)
    return tuple(networks)


def trusted_proxy_networks() -> Tuple[_IPNetwork, ...]:
    return _networks_from(os.getenv(TRUSTED_PROXIES_ENV, "").strip())


def parse_ip(value: str) -> Optional[_IPAddress]:
    """Normaliza um endereço IP textual. Devolve ``None`` se for inválido.

    Aceita as formas que aparecem de fato nos headers/peers:
    ``1.2.3.4``, ``1.2.3.4:5678``, ``[::1]:5678``, ``::1`` e o IPv4 mapeado em
    IPv6 (``::ffff:1.2.3.4``), que é devolvido como IPv4 para o mesmo cliente
    não cair em dois buckets diferentes conforme o caminho da conexão.
    """
    if not value:
        return None
    text = value.strip().strip('"').strip()
    if not text:
        return None
    if text.startswith("["):  # [ipv6]:port
        end = text.find("]")
        if end == -1:
            return None
        text = text[1:end]
    elif text.count(":") == 1 and "." in text:  # ipv4:port
        text = text.split(":", 1)[0]
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


def is_trusted_proxy(addr: Optional[_IPAddress]) -> bool:
    if addr is None:
        return False
    return any(addr in network for network in trusted_proxy_networks())


def client_ip(connection: HTTPConnection) -> str:
    """IP do cliente para segurança: rate limit, auditoria e análise.

    Ordem:
      1. peer do socket (``connection.client``);
      2. se — e só se — o peer for um proxy autorizado, o valor de
         ``X-GasFlow-Client-IP`` escrito por ele;
      3. senão, o próprio peer.

    O header é descartado quando ausente, malformado ou quando vem de um peer
    não autorizado. Nunca há propagação de cadeia: aceitar uma lista de IPs
    vinda de fora é justamente como um cliente escolhe a própria identidade.
    """
    peer = parse_ip(connection.client.host) if connection.client else None
    if peer is None:
        return UNKNOWN_IP

    if not is_trusted_proxy(peer):
        return str(peer)

    forwarded = connection.headers.get(CLIENT_IP_HEADER, "")
    if forwarded:
        candidate = parse_ip(forwarded.split(",")[0])
        if candidate is not None:
            return str(candidate)
        logger.warning("Header %s malformado descartado (peer confiável)", CLIENT_IP_HEADER)

    return str(peer)
