"""
Structured Logging Configuration — FASE 16

Provides JSON-structured logs for production observability.
Never logs: passwords, tokens, secrets.
"""

import logging
import json
import re
import sys
import time
import uuid
from datetime import datetime
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.client_ip import client_ip


class StructuredFormatter(logging.Formatter):
    """JSON structured log formatter."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "service": "gasflow-backend",
            "message": record.getMessage(),
        }

        if hasattr(record, "endpoint"):
            log_entry["endpoint"] = record.endpoint
        if hasattr(record, "status_code"):
            log_entry["status_code"] = record.status_code
        if hasattr(record, "duration_ms"):
            log_entry["duration_ms"] = record.duration_ms
        if hasattr(record, "request_id"):
            log_entry["request_id"] = record.request_id
        if hasattr(record, "client_ip"):
            log_entry["client_ip"] = record.client_ip

        if record.exc_info and record.exc_info[1]:
            log_entry["exception"] = _redact_text(str(record.exc_info[1]))

        return json.dumps(log_entry, default=str)


# ── Sanitização de log ───────────────────────────────────────
# Token nunca pode chegar a disco/stdout: log é o vetor de vazamento mais
# fácil de passar despercebido — fica para sempre, vai para backup e é lido
# por quem não deveria ter a sessão.

#: Rotas cujo último segmento É a credencial (link de rastreamento público,
#: convite de indicação). O valor é substituído antes de qualquer log.
_SENSITIVE_PATH_PREFIXES = (
    "/public/tracking/",
    "/public/referral/invite/",
)
_REDACTED = "<redacted>"

#: Segmento com cara de token (longo e sem separador de path).
_TOKEN_SEGMENT = re.compile(r"^[A-Za-z0-9._~-]{20,}$")
#: UUID é identificador de recurso, não credencial — mantém o log útil.
_UUID_SEGMENT = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
#: Pares credencial=valor em qualquer texto (query, mensagem, args de log).
_SECRET_PAIR = re.compile(
    r"(?i)\b(access_token|refresh_token|pix_key|api_key|apikey|token|secret|password|pwd|signature|key)="
    r"([^&\s\"']+)"
)
#: Cabeçalho Authorization/X-GasFlow-Key em texto de log/erro.
_AUTH_HEADER = re.compile(r"(?i)\b(authorization|x-gasflow-key)\s*[:=]\s*(?:bearer\s+)?([^\s,;\"']+)")
#: PII em texto livre: CPF, telefone brasileiro, e-mail e coordenadas rotuladas.
_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_PHONE = re.compile(r"(?<!\d)(?:\+?55[\s-]?)?(?:\(?\d{2}\)?[\s-]?)?9?\d{4}[\s-]?\d{4}(?!\d)")
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_COORD_PAIR = re.compile(r"(?i)\b(lat|lng|latitude|longitude)\s*[:=]\s*-?\d{1,2}\.\d{3,}")


def _mask_phone(match: re.Match) -> str:
    """Mantém apenas os 2 últimos dígitos (diagnóstico sem identificar o titular)."""
    digits = re.sub(r"\D", "", match.group(0))
    return f"<telefone:**{digits[-2:]}>"


def _redact_text(text: str) -> str:
    """Redige credenciais e PII excessiva em mensagens de log.

    Não substitui a revisão de chamadas de log: é a última barreira para
    credenciais e para PII que escape em mensagem/exceção.
    """
    if not text:
        return text
    out = _SECRET_PAIR.sub(lambda m: f"{m.group(1)}={_REDACTED}", text)
    out = _AUTH_HEADER.sub(lambda m: f"{m.group(1)}={_REDACTED}", out)
    out = _CPF.sub("<cpf>", out)
    out = _EMAIL.sub("<email>", out)
    out = _COORD_PAIR.sub(lambda m: f"{m.group(1)}=<redacted>", out)
    out = _PHONE.sub(_mask_phone, out)
    return out


def sanitize_path(path: str) -> str:
    """Path seguro para log: remove credencial embutida na URL.

    `request.url.path` não traz query string, mas o token pode estar no
    próprio caminho (`/public/tracking/<token>`, `/public/referral/invite/<token>`).
    """
    for prefix in _SENSITIVE_PATH_PREFIXES:
        if path.startswith(prefix):
            head, sep, tail = path[len(prefix) :].partition("/")
            return prefix + _REDACTED + (sep + tail if sep else "")
    parts = path.split("/")
    return "/".join(_REDACTED if (_TOKEN_SEGMENT.match(p) and not _UUID_SEGMENT.match(p)) else p for p in parts)


class RedactingFilter(logging.Filter):
    """Última barreira: redige credencial em QUALQUER registro que escapar.

    Instalado no handler estruturado e nos loggers do Uvicorn/websockets —
    é neles que o handshake `/ws?token=...` aparece quando algum nível sobe
    para INFO. Filtrar só no nosso middleware não bastaria.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if record.args:
                rendered = record.getMessage()
                redacted = _redact_text(rendered)
                if redacted != rendered:
                    record.msg = redacted
                    record.args = ()
            elif isinstance(record.msg, str):
                record.msg = _redact_text(record.msg)
        except Exception:  # log nunca pode derrubar a requisição
            return True
        return True


#: Loggers de terceiros que imprimem a URL da requisição (com query).
_REDACTED_LOGGERS = (
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "uvicorn.protocols.websockets.websockets_impl",
    "websockets",
    "websockets.server",
)

_LOGGING_CONFIGURED = False


def setup_logging(level: str = "INFO"):
    """Configure structured logging (idempotente).

    É chamada em múltiplos módulos (main, executor, whatsapp_bridge) e no
    import deste arquivo; sem o guard, cada chamada re-adiciona um handler
    ao mesmo logger e toda linha aparece N vezes no stdout.
    """
    global _LOGGING_CONFIGURED
    root_logger = logging.getLogger("gasflow")
    if _LOGGING_CONFIGURED:
        # Apenas reajusta o nível se a chamada pedir algo mais verboso.
        level_no = getattr(logging, level.upper(), logging.INFO)
        if level_no < root_logger.getEffectiveLevel():
            root_logger.setLevel(level_no)
        return root_logger

    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Console handler with structured format
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredFormatter())
    redactor = RedactingFilter()
    handler.addFilter(redactor)
    root_logger.addHandler(handler)

    for name in _REDACTED_LOGGERS:
        logging.getLogger(name).addFilter(redactor)

    # Quiet noisy libraries
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    _LOGGING_CONFIGURED = True
    return root_logger


logger = setup_logging()


class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware that logs every request with structured data."""

    # Paths to exclude from logging (health checks, etc.)
    EXCLUDE_PATHS = {"/health", "/ready", "/docs", "/openapi.json", "/redoc"}

    async def dispatch(self, request: Request, call_next):
        # Skip logging for health/readiness probes
        if request.url.path in self.EXCLUDE_PATHS:
            return await call_next(request)

        request_id = str(uuid.uuid4())[:8]
        start_time = time.time()
        # IP confiável (só header de proxy autorizado) e path já sanitizado:
        # o log é a última chance de não gravar credencial em disco.
        client_addr = client_ip(request)
        safe_path = sanitize_path(request.url.path)

        # Attach request_id to request state
        request.state.request_id = request_id

        try:
            response: Response = await call_next(request)
        except Exception:
            duration_ms = round((time.time() - start_time) * 1000, 1)
            logger.error(
                f"Request failed: {request.method} {safe_path}",
                extra={
                    "endpoint": f"{request.method} {safe_path}",
                    "status_code": 500,
                    "duration_ms": duration_ms,
                    "request_id": request_id,
                    "client_ip": client_addr,
                },
                exc_info=True,
            )
            raise

        duration_ms = round((time.time() - start_time) * 1000, 1)

        # Log level based on status code
        log_fn = logger.info
        if response.status_code >= 500:
            log_fn = logger.error
        elif response.status_code >= 400:
            log_fn = logger.warning

        log_fn(
            f"{request.method} {safe_path} -> {response.status_code}",
            extra={
                "endpoint": f"{request.method} {safe_path}",
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "request_id": request_id,
                "client_ip": client_addr,
            },
        )

        # Add request ID to response headers
        response.headers["X-Request-ID"] = request_id
        return response
