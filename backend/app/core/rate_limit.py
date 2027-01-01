"""
Rate Limiting Middleware — FastAPI

Configurable rate limiting per endpoint category.
Backends:
- memory (default): thread-safe sliding window — adequate for single worker
- redis: shared sliding window via RATE_LIMIT_MODE=redis — required for
  multiple workers/instances (production)

Categories:
- LOGIN: 5 requests / 5 minutes (brute force protection)
- MUTATION: 60 requests / minute (create/update/delete)
- READ: 120 requests / minute (list/get)
- ADMIN: 30 requests / minute (admin operations)
- DRIVER: 30 requests / minute (driver app)
- PUBLIC: 120 requests / minute (health, root)
- PUBLIC_WRITE: 20 requests / minute (public order/contact/signup)
- PUBLIC_TRACK: 30 requests / minute (tracking / lookup público)
- INTEGRATION_IMPORT: 120 requests / minute (agente, por token)
"""

import hashlib
import logging
import time
import threading
from typing import Dict, Optional, Tuple
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.core.client_ip import client_ip
from app.core.config import settings
from app.core.rate_limit_redis import RedisSlidingWindowRateLimiter

logger = logging.getLogger("app.core.rate_limit")


class SlidingWindowRateLimiter:
    """Thread-safe sliding window rate limiter."""

    def __init__(self):
        self._buckets: Dict[str, list] = {}
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        """Contrato comum ao backend Redis: o in-memory nunca fica indisponível.

        Sem esta propriedade o `not _limiter.available` do middleware só
        tipava para o backend Redis (união dos dois backends) e o gate mypy
        acusava union-attr.
        """
        return True

    def check(self, key: str, max_requests: int, window_seconds: int) -> Tuple[bool, Dict]:
        """Check rate limit. Returns (allowed, info_dict)."""
        now = time.time()
        with self._lock:
            bucket = self._buckets.get(key, [])
            cutoff = now - window_seconds
            bucket = [t for t in bucket if t > cutoff]

            if len(bucket) >= max_requests:
                retry_after = int(bucket[0] - cutoff) + 1
                self._buckets[key] = bucket
                return False, {
                    "X-RateLimit-Limit": str(max_requests),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(cutoff + window_seconds)),
                    "Retry-After": str(retry_after),
                }

            bucket.append(now)
            self._buckets[key] = bucket
            remaining = max_requests - len(bucket)
            return True, {
                "X-RateLimit-Limit": str(max_requests),
                "X-RateLimit-Remaining": str(remaining),
                "X-RateLimit-Reset": str(int(cutoff + window_seconds)),
            }


# Global rate limiter instance.
# Backend escolhido por RATE_LIMIT_MODE: memory (default, single worker) ou
# redis (compartilhado entre workers/instâncias — produção).
_limiter = (
    RedisSlidingWindowRateLimiter(url=settings.rate_limit_redis_url)
    if settings.rate_limit_mode == "redis"
    else SlidingWindowRateLimiter()
)
_limiter_backend = "redis" if settings.rate_limit_mode == "redis" else "memory"
# Fallback in-memory quando o Redis está indisponível (degrada, não quebra).
_fallback_limiter = SlidingWindowRateLimiter()

# Políticas que nunca podem degradar para "sem limite" quando o backend de
# contagem falha: login, escrita pública, consulta pública e importação de
# integração são superfícies exploráveis (brute force, spam, enumeração).
FAIL_CLOSED_POLICIES = frozenset({"login", "public_write", "public_track", "integration_import"})

# Rate limit policies: (max_requests, window_seconds)
#
# `login` = 5 falhas por (IP + conta) em 5 min. O balde é por par, não por IP
# puro: um entregador atrás de CGNAT divide o IP público com dezenas de outros,
# e um balde só por IP derrubaria a frota inteira (era o bug do `172.x:auth`).
RATE_LIMIT_POLICIES = {
    "login": (5, 300),  # 5 per 5 minutes
    "mutation": (60, 60),  # 60 per minute
    "read": (120, 60),  # 120 per minute
    "admin": (30, 60),  # 30 per minute
    "driver": (30, 60),  # 30 per minute
    "public": (120, 60),  # 120 per minute
    "public_write": (20, 60),  # 20 per minute (pedido/contato/cadastro público)
    "public_track": (30, 60),  # 30 per minute (acompanhamento/lookup público)
    "integration_import": (120, 60),  # 120 per minute por token de integração
}

# Path → policy mapping
PATH_POLICIES = {
    "/auth/login": "login",
    "/auth/logout": "mutation",
    "/auth/change-password": "mutation",
    "/auth/users": "admin",
    "/auth/tenants": "admin",
    "/auth/roles": "admin",
    "/auth/audit": "admin",
    # Superfícies públicas (Sprint 2.1/2.2): escrita e consulta têm política
    # própria e fail-closed; o prefixo mais longo vence em `_resolve_policy`.
    "/public/orders/track": "public_track",
    "/public/orders": "public_write",
    "/public/contact/info": "read",
    "/public/contact": "public_write",
    "/public/referral/invite": "read",
    "/public/referral/signup": "public_write",
    "/public/referral": "public_write",
    "/public/tracking/link": "admin",
    "/public/tracking/revoke": "admin",
    "/public/tracking": "public_track",
    "/public/catalog": "read",
    # Importação de integração: identidade derivada do hash do
    # X-Integration-Token (nunca o token cru), fail-closed.
    "/integrations/import": "integration_import",
    "/integrations": "mutation",
    "/webhooks": "mutation",
    "/payment": "mutation",
    "/delivery": "mutation",
    "/dispatch": "admin",
    "/driver": "driver",
    "/whatsapp": "mutation",
    "/ai": "mutation",
    "/audio": "mutation",
    "/inventory": "mutation",
    "/finance": "read",
    "/reports": "read",
    "/products": "read",
    "/clients": "read",
    "/orders": "read",
    # Famílias reais que antes caíam no default `read` (120/min), inclusive
    # rotas de escrita administrativa/operacional. Prefixo mais longo vence.
    "/admin": "admin",
    "/settings": "admin",
    "/ops": "admin",
    "/dashboard": "read",
    "/crm": "mutation",
    "/purchase-notes": "mutation",
    "/segments": "mutation",
    "/reorder": "mutation",
    "/communication": "mutation",
    "/automation": "mutation",
    "/printer": "mutation",
    "/internal": "mutation",
    "/lgpd": "mutation",
    "/leads": "mutation",
    "/mobile": "read",
    "/system": "public",
    "/updates": "public",
    "/metrics": "read",
    "/health": "public",
    "/ready": "public",
}


#: Prefixos que o SPA/nginx adicionam e o backend não vê. A política é a
#: mesma para `/auth/login`, `/api/auth/login` e `/api/v1/auth/login`; sem
#: normalizar, o mais longo (`/api/v1`) venceria e tudo cairia em `read`.
_API_PREFIXES = ("/api/v1", "/api")


def _normalize_path(path: str) -> str:
    """Remove o prefixo público `/api/v1` ou `/api` antes de casar política."""
    for prefix in _API_PREFIXES:
        if path == prefix:
            return "/"
        if path.startswith(prefix + "/"):
            return path[len(prefix) :]
    return path


def _resolve_policy(path: str) -> Tuple[str, str, int, int]:
    """Política e *grupo* da rota: (policy_name, group, max_requests, window).

    `group` é o prefixo que casou (ou o primeiro segmento do path). É o que
    impede colisão entre operações da mesma família: `/auth/me` (leitura, 120/min)
    e `/auth/login` (5/5min) não podem dividir o mesmo balde, senão refresh de
    sessão consome o orçamento do login e vice-versa.
    """
    path = _normalize_path(path)
    for prefix, policy_name in sorted(PATH_POLICIES.items(), key=lambda x: -len(x[0])):
        if path.startswith(prefix):
            policy = RATE_LIMIT_POLICIES.get(policy_name, RATE_LIMIT_POLICIES["read"])
            return policy_name, (prefix.strip("/") or "root"), policy[0], policy[1]
    policy = RATE_LIMIT_POLICIES["read"]
    segment = path.split("/")[1] if path.count("/") >= 1 else "root"
    return "read", (segment or "root"), policy[0], policy[1]


def _get_policy(path: str) -> Tuple[int, int]:
    """Determine rate limit policy for a path (compat: só os limites)."""
    _, _, max_requests, window = _resolve_policy(path)
    return max_requests, window


def _bucket_key(policy_name: str, group: str, identity: str) -> str:
    """Chave do Redis com namespace de aplicação, ambiente, política e grupo.

    Sem o namespace, chaves de ambientes diferentes no mesmo Redis se somam;
    sem a política e o grupo, endpoints distintos compartilham orçamento.
    """
    environment = (settings.environment or "unknown").strip() or "unknown"
    return f"gasflow:{environment}:{policy_name}:{group}:{identity}"


def _client_id(request: Request) -> str:
    """Identidade do cliente para o bucket de rate limit.

    - Bearer token → hash (SHA-256 truncado), nunca o token cru: a chave vira
      chave de Redis e pode aparecer em log/exceção; prefixo de credencial
      vazando é vazamento. Hash preserva a propriedade desejada (mesmo token
      = mesmo bucket, tokens diferentes = buckets diferentes).
    - Sem token → IP resolvido por :func:`client_ip`. Nenhum header de IP é
      lido diretamente: ``X-Forwarded-For`` é ignorado em todos os casos, e
      ``X-GasFlow-Client-IP`` só vale quando o peer é proxy autorizado.
    """
    # Importação de integração: o agente se autentica por token dedicado no
    # header `X-Integration-Token`. O bucket é por hash do token (cada
    # integração tem seu próprio orçamento) e o header só é honrado nessa
    # rota — em qualquer outra, variar o header não muda a identidade.
    if _normalize_path(request.url.path) == "/integrations/import":
        integration_token = request.headers.get("x-integration-token", "").strip()
        if integration_token:
            digest = hashlib.sha256(integration_token.encode("utf-8")).hexdigest()[:24]
            return "inttok:" + digest
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip().encode()
        return "tok:" + hashlib.sha256(token).hexdigest()[:24]
    # IP resolvido por `client_ip`: header só vale quando o peer é um proxy
    # autorizado (`CLIENT_IP_TRUSTED_PROXIES`). `X-Forwarded-For` nunca é lido
    # aqui — aceitar cadeia de fora é entregar o bucket ao cliente.
    return client_ip(request)


def _consume(key: str, policy_name: str, max_requests: int, window: int) -> Optional[Tuple[bool, Dict]]:
    """Executa o check aplicando a política de falha da categoria.

    - ``None`` → política sensível e nem o limiter local respondeu: o
      chamador deve negar (503). Nunca "libera por omissão".
    - ``(allowed, info)`` nos demais casos.
    """
    try:
        if _limiter_backend == "redis" and not _limiter.available:
            return _fallback_limiter.check(key, max_requests, window)
        return _limiter.check(key, max_requests, window)
    except Exception:
        logger.exception("Rate limiter failed (policy=%s)", policy_name)
        # Qualquer política (inclusive endpoints públicos) tenta o limiter
        # local antes de degradar: proteção por worker ainda conta pedidos e
        # evita que a falha do contador vire desproteção silenciosa.
        try:
            return _fallback_limiter.check(key, max_requests, window)
        except Exception:
            logger.exception("Fallback limiter failed (policy=%s)", policy_name)
            if policy_name in FAIL_CLOSED_POLICIES:
                return None
            # Só quando os dois contadores falham: endpoint não sensível não
            # derruba a API inteira (decisão documentada).
            return True, {}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware for rate limiting."""

    async def dispatch(self, request: Request, call_next):
        # Skip rate limiting for docs and OpenAPI
        path = request.url.path
        if path.startswith("/docs") or path.startswith("/openapi") or path == "/":
            return await call_next(request)

        # Get client identifier (hashed token or trusted IP) and policy
        client_id = _client_id(request)
        policy_name, group, max_requests, window = _resolve_policy(path)
        key = _bucket_key(policy_name, group, client_id)

        # Redis backend: se o Redis estiver fora, degrada para in-memory
        # (rate limit local ainda vale) em vez de derrubar a API. Políticas
        # sensíveis nunca liberam por omissão (ver `_consume`).
        result = _consume(key, policy_name, max_requests, window)
        if result is None:
            return Response(
                content='{"error": "Service temporarily unavailable"}',
                status_code=503,
                media_type="application/json",
                headers={"Retry-After": str(window)},
            )
        allowed, info = result

        if not allowed:
            return Response(
                content='{"error": "Too many requests. Please try again later."}',
                status_code=429,
                media_type="application/json",
                headers=info,
            )

        response = await call_next(request)
        for header, value in info.items():
            response.headers[header] = value
        return response
