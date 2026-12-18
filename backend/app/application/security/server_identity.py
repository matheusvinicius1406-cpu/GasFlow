"""Identidade estável do servidor GasFlow (independência de IP/rede).

O endereço IP **não** é a identidade do servidor. Este módulo cria uma
identidade persistente — `server_id` (UUID) + par de chaves Ed25519 — e publica
um documento público (sem segredos) que o app do entregador usa para descobrir
os endpoints atuais e confirmar que fala com o servidor autorizado.

Regras:
- o documento público NUNCA inclui chave privada, senha ou token;
- o `server_id` e as chaves são gerados uma única vez e persistidos em disco
  (``GASFLOW_IDENTITY_DIR``, default ``<tempdir>/gasflow``; no compose:
  ``/var/lib/gasflow-secrets``) para não mudar a cada reboot;
- ``fingerprint`` é o SHA-256 estável do `server_id` + chave pública, exibido
  no QR de pareamento e usado no pino do app (TOFU);
- endpoints LAN vêm de ``GASFLOW_LAN_ENDPOINTS`` (lista) ou, na falta dela, da
  detecção dos IPv4 privados do host, sempre com ``GASFLOW_LAN_PORT`` (8090).
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import socket
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

SCHEMA = "gasflow.server.v1"
DEFAULT_PUBLIC_ENDPOINT = "https://gasflow-server.shares.zrok.io"
DEFAULT_LAN_PORT = 8090
DEFAULT_SERVER_NAME = "GasFlow Home Server"

_LOCK = threading.Lock()
_CACHE: Dict[str, Dict[str, Any]] = {}


# ── paths ────────────────────────────────────────────────────


def identity_dir() -> str:
    return os.getenv("GASFLOW_IDENTITY_DIR") or os.path.join(tempfile.gettempdir(), "gasflow")


def identity_path() -> str:
    return os.path.join(identity_dir(), "server_identity.json")


def _atomic_write(path: str, data: Dict[str, Any]) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover — no-op no Windows
        pass


# ── criação/carga ────────────────────────────────────────────


def _generate() -> Dict[str, Any]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    public_pem = (
        key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("ascii")
    )
    return {
        "server_id": str(uuid.uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "private_key_pem": private_pem,
        "public_key_pem": public_pem,
    }


def load_identity() -> Dict[str, Any]:
    """Carrega (ou cria e persiste) a identidade. Nunca devolve segredo ao caller externo."""
    path = identity_path()
    with _LOCK:
        cached = _CACHE.get(path)
        if cached:
            return cached
        data: Optional[Dict[str, Any]] = None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = None
        if (
            not isinstance(data, dict)
            or not data.get("server_id")
            or not data.get("private_key_pem")
            or not data.get("public_key_pem")
        ):
            data = _generate()
            _atomic_write(path, data)
        _CACHE[path] = data
        return data


# ── derivados ────────────────────────────────────────────────


def server_id() -> str:
    return str(load_identity()["server_id"])


def fingerprint() -> str:
    """SHA-256 estável da identidade pública (prefixo ``sha256:``)."""
    data = load_identity()
    material = (
        b"gasflow-server-v1\0"
        + str(data["server_id"]).encode("utf-8")
        + b"\0"
        + str(data["public_key_pem"]).encode("utf-8")
    )
    return "sha256:" + hashlib.sha256(material).hexdigest()


def sign_payload(payload: bytes) -> str:
    """Assina bytes com a chave privada do servidor (hex) — usado no QR de pareamento."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = serialization.load_pem_private_key(str(load_identity()["private_key_pem"]).encode("utf-8"), password=None)
    assert isinstance(key, Ed25519PrivateKey)
    return key.sign(payload).hex()


#: Faixas de adaptadores virtuais que NUNCA são a LAN do depósito: Docker
#: bridge (172.16/12), VirtualBox host-only (192.168.56/24), QEMU (10.0.2/24)
#: e link-local. Anunciá-las faria o app tentar um IP que o celular não alcança.
_VIRTUAL_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in (
        "172.16.0.0/12",
        "192.168.56.0/24",
        "192.168.99.0/24",
        "10.0.2.0/24",
        "169.254.0.0/16",
    )
)


def _primary_outbound_ip() -> Optional[str]:
    """IP da interface de saída (rota default), sem enviar pacote.

    `connect` em UDP não faz handshake; só consulta a tabela de rotas. É o
    melhor sinal de "qual interface está na rede de verdade".
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()


def _is_virtual(raw: str) -> bool:
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return True
    return any(addr in net for net in _VIRTUAL_NETWORKS)


def _inside_container() -> bool:
    """Dentro de container o IPv4 local é o bridge do Docker, nunca a LAN do depósito."""
    if os.getenv("GASFLOW_IN_CONTAINER", "").strip().lower() in {"1", "true", "yes"}:
        return True
    return os.path.exists("/.dockerenv")


def _private_ipv4_addresses() -> List[str]:
    found: List[str] = []
    if _inside_container():
        # O app do entregador não alcança 172.x do bridge: quem sabe a LAN do
        # host é o operador, via GASFLOW_LAN_ENDPOINTS. Melhor anunciar nada
        # do que anunciar um IP inalcançável.
        return found
    primary = _primary_outbound_ip()
    if primary:
        try:
            primary_addr = ipaddress.ip_address(primary)
        except ValueError:
            primary_addr = None
        # A interface da rota default é a rede de verdade, mesmo dentro de uma
        # faixa que também abriga adaptadores virtuais (172.16/12 tem redes
        # privadas legítimas). Só loopback/link-local ficam de fora aqui.
        if (
            primary_addr is not None
            and primary_addr.is_private
            and not primary_addr.is_loopback
            and not primary_addr.is_link_local
        ):
            found.append(primary)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            raw = str(info[4][0])
            try:
                addr = ipaddress.ip_address(raw)
            except ValueError:
                continue
            if addr.is_loopback or addr.is_link_local or _is_virtual(raw):
                continue
            if addr.is_private and raw not in found:
                found.append(raw)
    except OSError:
        pass
    return found


def lan_endpoints() -> List[str]:
    """Endpoints LAN atuais (sem loopback, sem duplicata)."""
    raw = os.getenv("GASFLOW_LAN_ENDPOINTS", "").strip()
    if raw:
        items = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        return [item for item in items if item.startswith("http") and not _is_loopback(item)]
    try:
        port = int(os.getenv("GASFLOW_LAN_PORT", str(DEFAULT_LAN_PORT)))
    except ValueError:
        port = DEFAULT_LAN_PORT
    return [f"http://{addr}:{port}" for addr in _private_ipv4_addresses()]


def _is_loopback(url: str) -> bool:
    lowered = url.lower()
    return "://localhost" in lowered or "://127." in lowered or "://0.0.0.0" in lowered


def public_endpoint() -> str:
    return (os.getenv("GASFLOW_PUBLIC_BASE_URL") or DEFAULT_PUBLIC_ENDPOINT).rstrip("/")


def public_identity() -> Dict[str, Any]:
    """Documento público de descoberta — nenhum segredo."""
    from app.core.config import settings

    return {
        "schema": SCHEMA,
        "server_id": server_id(),
        "name": os.getenv("GASFLOW_SERVER_NAME", DEFAULT_SERVER_NAME),
        "api_version": "v1",
        "app_version": str(getattr(settings, "app_version", "") or ""),
        "environment": str(getattr(settings, "environment", "") or ""),
        "public_endpoint": public_endpoint(),
        "lan_endpoints": lan_endpoints(),
        "fingerprint": fingerprint(),
        "issued_at": datetime.now(timezone.utc).isoformat(),
    }
