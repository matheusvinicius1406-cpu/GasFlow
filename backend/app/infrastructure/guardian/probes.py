"""Sondas determinísticas dos serviços do Home Server (Missão C).

Cada sonda tem timeout curto e NUNCA lança: falha vira ``{"ok": False}``.
Database e Redis são essenciais (a política trata como CRITICAL); HTTP
externo (WhatsApp, Caddy, Zrok) é informativo (WARN) — a queda de um
serviço externo não pode derrubar o caminho de pedidos.
"""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Dict, Optional

import httpx

from app.core.config import settings

# Timeout das sondas HTTP (curto: o Guardian roda no mesmo processo).
HTTP_PROBE_TIMEOUT_SECONDS = 2.0


def _timed(run: Callable[[], Optional[int]]) -> Dict[str, Any]:
    """Executa ``run`` medindo latência; erro vira dado, nunca exceção."""
    started = time.perf_counter()
    status: Optional[int] = None
    error: Optional[str] = None
    try:
        status = run()
    except Exception as exc:  # noqa: BLE001 — sonda nunca derruba o Guardian
        error = (str(exc) or exc.__class__.__name__)[:120]
    latency_ms = (time.perf_counter() - started) * 1000.0
    ok = error is None and (status is None or 200 <= status < 400)
    return {
        "ok": ok,
        "latency_ms": round(latency_ms, 1),
        "status": status,
        "error": error,
    }


def probe_database() -> Dict[str, Any]:
    """SELECT 1 no engine real — mede a latência do banco."""
    from sqlalchemy import text

    from app.infrastructure.database.connection import engine

    def run() -> None:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return None

    return _timed(run)


def probe_redis() -> Dict[str, Any]:
    """Ping no Redis quando ele é o backend ativo do rate limit."""
    if getattr(settings, "rate_limit_mode", "memory") != "redis":
        return {
            "ok": True,
            "latency_ms": None,
            "status": None,
            "error": None,
            "skipped": True,
        }

    from app.core.rate_limit_redis import RedisSlidingWindowRateLimiter

    def run() -> None:
        limiter = RedisSlidingWindowRateLimiter(url=settings.rate_limit_redis_url)
        if not limiter.available:
            raise RuntimeError("redis indisponível")
        return None

    return _timed(run)


def probe_http(url: str, timeout: float = HTTP_PROBE_TIMEOUT_SECONDS) -> Dict[str, Any]:
    """GET com timeout curto; 2xx/3xx = ok, o resto = erro HTTP."""

    def run() -> int:
        return httpx.get(url, timeout=timeout).status_code

    return _timed(run)


def probe_whatsapp() -> Dict[str, Any]:
    base = (getattr(settings, "whatsapp_service_url", "") or "").rstrip("/")
    if not base:
        return {
            "ok": False,
            "latency_ms": None,
            "status": None,
            "error": "WHATSAPP_SERVICE_URL vazia",
        }
    return probe_http(f"{base}/api/health")


def extra_http_probes() -> Dict[str, Dict[str, Any]]:
    """Sondas HTTP adicionais via ``GUARDIAN_HTTP_PROBES`` (``nome=url``, vírgula).

    Ex.: ``GUARDIAN_HTTP_PROBES="caddy=http://caddy/health,zrok=https://.../health"``.
    """
    raw = os.getenv("GUARDIAN_HTTP_PROBES", "").strip()
    probes: Dict[str, Dict[str, Any]] = {}
    if not raw:
        return probes
    for item in raw.split(","):
        name, sep, url = item.partition("=")
        name, url = name.strip(), url.strip()
        if not sep or not name or not url.startswith(("http://", "https://")):
            continue
        probes[name] = probe_http(url)
    return probes


def collect_probes() -> Dict[str, Dict[str, Any]]:
    """Todas as sondas do ciclo; qualquer falha já vem como dicionário."""
    probes = {
        "database": probe_database(),
        "redis": probe_redis(),
        "whatsapp": probe_whatsapp(),
    }
    probes.update(extra_http_probes())
    return probes
