"""WebSocket de chamada de voz em tempo real (pt-BR).

Endpoint: /audio/voice/call?token=...&language=pt-BR

Autenticação: token de sessão do operador (Bearer/access JWT ou token opaco)
via query string — o WebSocket do navegador não permite header Authorization.
O token NUNCA é logado (o Caddy remove a query string dos logs de acesso) e
é validado contra a sessão no banco a cada conexão.

Autorização: exige a permissão real `ai.use` (ou `admin.*`) do contexto
carregado do banco — papéis sem essa permissão (ex.: DRIVER/VIEWER) recebem
close 4003 antes do accept.

Limites: mensagem JSON <= MAX_WS_MESSAGE_CHARS, áudio decodificado <=
MAX_AUDIO_BYTES, `mime_type`/`language` validados por allowlist/regex.

Protocolo (JSON):
  cliente -> servidor:
    {"type":"audio","data":"<base64>","mime_type":"audio/ogg"}
    {"type":"interrupt"}
    {"type":"end"}
  servidor -> cliente:
    {"type":"transcription","text":"..."}
    {"type":"reply","text":"...","audio":"<base64|null>","interrupted":bool}
    {"type":"error","error":"..."}
    {"type":"ended"}
"""

import base64
import json
import logging
import re
from typing import FrozenSet, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from app.application.ai.orchestrator import AIOrchestrator
from app.application.ai.tool_runtime import ToolIdentity
from app.application.audio.voice_call import VoiceCallSession
from app.infrastructure.audio.factory import get_realtime_voice_provider, get_stt_provider, get_tts_provider
from app.infrastructure.database.connection import SessionLocal

logger = logging.getLogger("gasflow.voice.ws")

router = APIRouter(tags=["voice"])

MAX_WS_MESSAGE_CHARS = 1_500_000
MAX_AUDIO_BYTES = 1_000_000
MAX_MIME_LENGTH = 100
_LANGUAGE_RE = re.compile(r"^[a-zA-Z]{2,3}(?:-[a-zA-Z]{2,4})?$")
_MIME_RE = re.compile(r"^[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+(?:\s*;\s*[a-zA-Z0-9.+-]+=[a-zA-Z0-9._+-]+)*$")


def _has_ai_use(permissions: FrozenSet[str]) -> bool:
    """Mesma semântica de TenantContext.has_permission para `ai.use`."""
    if "admin.*" in permissions or "ai.use" in permissions:
        return True
    prefix = "ai"
    while prefix:
        if f"{prefix}.*" in permissions:
            return True
        prefix = prefix.rsplit(".", 1)[0] if "." in prefix else ""
    return False


def _verify_token(token: str) -> Optional[dict]:
    if not token:
        return None
    try:
        from app.presentation.dependencies import get_auth_service

        auth = get_auth_service()
        ctx = auth.validate_token(token)
        if ctx and ctx.is_authenticated:
            return {
                "user_id": ctx.user_id,
                "tenant_id": ctx.tenant_id,
                "role": ctx.role.value if hasattr(ctx.role, "value") else str(ctx.role),
                "permissions": frozenset(ctx.permissions or ()),
                "must_change_password": bool(getattr(ctx, "must_change_password", False)),
            }
    except Exception:
        logger.debug("voice.ws.token_auth_failed", exc_info=True)
    return None


def _build_orchestrator():
    from app.application.ai.tool_registry import AIToolRegistry
    from app.application.ai.tool_executor import AIToolExecutor
    from app.application.ai.action_service import AIActionApprovalService

    registry = AIToolRegistry()
    actions = AIActionApprovalService(SessionLocal, registry=registry)
    executor = AIToolExecutor(registry=registry, session_factory=SessionLocal, actions=actions)
    from app.application.ai.provider_factory import get_llm_provider

    return AIOrchestrator(get_llm_provider(), registry=registry, executor=executor, session_factory=SessionLocal)


@router.websocket("/audio/voice/call")
async def voice_call_endpoint(  # noqa: C901
    websocket: WebSocket,
    token: str = Query(...),
    language: str = Query("pt-BR"),
):
    meta = _verify_token(token)
    raw_permissions = meta.get("permissions") if meta else ()
    permissions: FrozenSet[str] = frozenset(str(p) for p in (raw_permissions or ()))
    if (
        not meta
        or meta.get("must_change_password")
        or not _has_ai_use(permissions)
    ):
        await websocket.close(code=4003, reason="Forbidden")
        return

    if not isinstance(language, str) or len(language) > 16 or not _LANGUAGE_RE.match(language):
        await websocket.close(code=4008, reason="Invalid language")
        return

    await websocket.accept()

    identity = ToolIdentity(
        user_id=meta["user_id"],
        tenant_id=meta["tenant_id"],
        role=meta["role"],
        permissions=permissions,
    )

    session = VoiceCallSession(
        stt_provider=get_stt_provider(),
        tts_provider=get_tts_provider(),
        orchestrator_factory=_build_orchestrator,
        identity=identity,
        tenant_id=meta["tenant_id"],
        user_id=meta["user_id"],
        language=language,
        realtime_provider=get_realtime_voice_provider(),
    )

    await websocket.send_text(json.dumps({"type": "connected", "session_id": session.state.session_id, "language": language}))

    try:
        while True:
            raw = await websocket.receive_text()
            if len(raw) > MAX_WS_MESSAGE_CHARS:
                await websocket.send_text(json.dumps({"type": "error", "error": "MESSAGE_TOO_LARGE"}))
                await websocket.close(code=1009, reason="Message too large")
                break
            try:
                msg = json.loads(raw)
            except (ValueError, TypeError):
                await websocket.send_text(json.dumps({"type": "error", "error": "INVALID_JSON"}))
                continue
            if not isinstance(msg, dict):
                await websocket.send_text(json.dumps({"type": "error", "error": "INVALID_JSON"}))
                continue

            mtype = msg.get("type")
            if mtype in ("interrupt", "cancel"):
                session.cancel_inflight()
                await websocket.send_text(json.dumps({"type": "cancelled"}))
                continue
            if mtype == "end":
                await websocket.send_text(json.dumps({"type": "ended", "session": session.to_dict()}))
                break
            if mtype != "audio":
                await websocket.send_text(json.dumps({"type": "error", "error": "UNKNOWN_MESSAGE_TYPE"}))
                continue

            data_b64 = msg.get("data") or ""
            if not isinstance(data_b64, str):
                await websocket.send_text(json.dumps({"type": "error", "error": "INVALID_AUDIO"}))
                continue
            mime_type = msg.get("mime_type") or "audio/ogg"
            if (
                not isinstance(mime_type, str)
                or len(mime_type) > MAX_MIME_LENGTH
                or not _MIME_RE.match(mime_type)
            ):
                await websocket.send_text(json.dumps({"type": "error", "error": "INVALID_MIME_TYPE"}))
                continue
            try:
                audio_bytes = base64.b64decode(data_b64, validate=True)
            except Exception:
                await websocket.send_text(json.dumps({"type": "error", "error": "INVALID_BASE64"}))
                continue
            if len(audio_bytes) > MAX_AUDIO_BYTES:
                await websocket.send_text(json.dumps({"type": "error", "error": "AUDIO_TOO_LARGE"}))
                await websocket.close(code=1009, reason="Audio too large")
                break

            result = await session.process_turn(audio_bytes, mime_type=mime_type, send=None)
            # transcription
            if result.get("transcription"):
                await websocket.send_text(json.dumps({"type": "transcription", "text": result["transcription"]}))
            # reply
            await websocket.send_text(json.dumps({
                "type": "reply",
                "text": result.get("reply_text"),
                "audio": result.get("audio_base64"),
                "interrupted": result.get("interrupted", False),
                "error": result.get("error"),
            }))
    except WebSocketDisconnect:
        logger.info("voice.ws.disconnect session=%s", session.state.session_id)
    except Exception:
        logger.debug("voice.ws.error", exc_info=True)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        await session.close()
