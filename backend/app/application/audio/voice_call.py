"""VoiceCallSession — conversação por voz em pt-BR integrada ao AIOrchestrator.

Fluxo por turno:
    áudio (cliente) → STT → texto → AIOrchestrator (agente `voice`) → resposta
    → TTS → áudio (cliente).

Interrupção efetiva: chunks de áudio em andamento são descartados e a síntese
anterior é marcada como interrompida. Sem gravação por padrão.
"""

import asyncio
import base64
import json
import logging
import math
import struct
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from app.infrastructure.audio.pcm import AudioDecodeError, decode_audio_to_pcm16, wav_from_pcm16

logger = logging.getLogger("gasflow.voice.call")


@dataclass
class VoiceCallState:
    session_id: str
    tenant_id: str
    user_id: str
    conversation_id: str
    language: str = "pt-BR"
    interrupted: bool = False
    turn_count: int = 0
    last_transcription: str = ""
    last_reply_text: str = ""
    started_at: float = field(default_factory=time.time)


class VoiceCallSession:
    def __init__(
        self,
        *,
        stt_provider,
        tts_provider,
        orchestrator_factory: Callable[[], Any],
        identity,
        tenant_id: str,
        user_id: str,
        conversation_id: Optional[str] = None,
        language: str = "pt-BR",
        realtime_provider: Optional[Any] = None,
    ) -> None:
        self.stt = stt_provider
        self.tts = tts_provider
        self.realtime = realtime_provider
        self._orch_factory = orchestrator_factory
        self.identity = identity
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.conversation_id = conversation_id or str(uuid.uuid4())
        self.state = VoiceCallState(
            session_id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=self.conversation_id,
            language=language,
        )
        self._interrupt = asyncio.Event()
        self._speaking = False
        self._busy = False
        self._audio_buffer = bytearray()
        self._chunk_count = 0

    def request_interrupt(self) -> None:
        self._interrupt.set()
        if self._speaking:
            self.state.interrupted = True

    def cancel_inflight(self) -> None:
        """Cancela síntese/envio em andamento (interrupção efetiva do lado servidor)."""
        self._interrupt.set()
        self._speaking = False
        self.state.interrupted = True
        self._audio_buffer.clear()

    def detect_speech(self, audio_bytes: bytes, threshold: float = 0.02) -> bool:
        if not audio_bytes or len(audio_bytes) < 2:
            return False
        try:
            if len(audio_bytes) % 2 != 0:
                audio_bytes = audio_bytes[:-1]
            samples = struct.unpack("<%dh" % (len(audio_bytes) // 2), audio_bytes)
        except struct.error:
            samples = tuple(audio_bytes)
        if not samples:
            return False
        rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
        return rms >= threshold

    def accumulate_chunk(self, audio_bytes: bytes) -> None:
        self._audio_buffer.extend(audio_bytes)
        self._chunk_count += 1

    def has_pending_audio(self) -> bool:
        return len(self._audio_buffer) > 0

    def flush_buffer(self) -> bytes:
        data = bytes(self._audio_buffer)
        self._audio_buffer.clear()
        self._chunk_count = 0
        return data

    async def process_stream(self, send) -> None:
        if not self.has_pending_audio():
            return
        audio_bytes = self.flush_buffer()
        if not self.detect_speech(audio_bytes):
            return
        result = await self.process_turn(audio_bytes)
        if result.get("transcription"):
            await send({"type": "transcription", "text": result["transcription"]})
        reply = result.get("reply_text") or ""
        audio_b64 = result.get("audio_base64")
        interrupted = result.get("interrupted", False)
        if not interrupted:
            await send({"type": "reply", "text": reply, "audio": audio_b64, "interrupted": False})
        else:
            await send({"type": "reply", "text": reply, "audio": None, "interrupted": True})

    async def process_turn(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/ogg",
        send: Optional[Callable[[Dict[str, Any]], Any]] = None,  # noqa: ARG002
    ) -> Dict[str, Any]:
        if self._busy:
            return {"transcription": "", "reply_text": "", "audio_base64": None, "error": "SESSION_BUSY"}
        self._busy = True
        try:
            if self.realtime is not None:
                return await self._process_realtime_turn(audio_bytes, mime_type=mime_type)
            self._interrupt.clear()
            self.state.interrupted = False
            self.state.turn_count += 1

            loop = asyncio.get_event_loop()

            # 1. STT
            try:
                transcription = await loop.run_in_executor(
                    None, lambda: self.stt.transcribe(audio_bytes, mime_type=mime_type, language=self.state.language)
                )
            except Exception:
                logger.debug("voice.stt_failed", exc_info=True)
                transcription = None

            if transcription is None or getattr(transcription, "error", None) or not getattr(transcription, "text", "").strip():
                reply_text = "Não consegui entender o áudio. Pode repetir?"
                return {"transcription": "", "reply_text": reply_text, "audio_base64": None, "error": "STT_FAILED"}

            text = transcription.text.strip()
            self.state.last_transcription = text

            # 2. Orquestrador (agente de voz)
            try:
                orchestrator = self._orch_factory()
                result = await loop.run_in_executor(
                    None,
                    lambda: orchestrator.handle(
                        self.identity,
                        text,
                        conversation_id=self.conversation_id,
                        agent_name="voice",
                    ),
                )
                reply_text = getattr(result, "message", None) or "Posso ajudar com mais alguma coisa?"
            except Exception:
                logger.debug("voice.orchestrator_failed", exc_info=True)
                reply_text = "Tive um problema para processar sua solicitação. Tente novamente."

            self.state.last_reply_text = reply_text

            # 3. TTS (com suporte a interrupção efetiva)
            audio_b64 = None
            self._speaking = True
            try:
                speech = await loop.run_in_executor(
                    None, lambda: self.tts.synthesize(reply_text, language=self.state.language)
                )
                if self._interrupt.is_set():
                    self.state.interrupted = True
                    return {"transcription": text, "reply_text": reply_text, "audio_base64": None, "interrupted": True, "error": None}
                if speech is not None and getattr(speech, "is_valid", False):
                    audio_b64 = base64.b64encode(speech.audio_bytes).decode("ascii")
            except Exception:
                logger.debug("voice.tts_failed", exc_info=True)
            finally:
                self._speaking = False

            if self._interrupt.is_set():
                self.state.interrupted = True
                return {"transcription": text, "reply_text": reply_text, "audio_base64": None, "interrupted": True, "error": None}

            return {
                "transcription": text,
                "reply_text": reply_text,
                "audio_base64": audio_b64,
                "interrupted": False,
                "error": None,
            }
        finally:
            self._busy = False

    async def _handle_realtime_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Executa ferramenta do modelo pela allowlist/policy do orquestrador."""
        loop = asyncio.get_running_loop()

        def _run() -> Dict[str, Any]:
            orch = self._orch_factory()
            spec = orch.agent_registry.get("voice")
            result = orch.tool_executor.execute(
                self.identity,
                spec,
                name,
                args or {},
                conversation_id=self.conversation_id,
            )
            payload = result.to_dict() if hasattr(result, "to_dict") else {"success": False, "error": "TOOL_RESULT_INVALID"}
            return json.loads(json.dumps(payload, default=str))

        try:
            return await loop.run_in_executor(None, _run)
        except Exception:
            logger.warning("voice.realtime.tool_failed tool=%s", name, exc_info=True)
            return {"success": False, "error": "TOOL_FAILED"}

    async def _process_realtime_turn(self, audio_bytes: bytes, mime_type: str = "audio/ogg") -> Dict[str, Any]:
        """Turno via provider S2S (ex.: Gemini Live sandbox) reutilizando o orquestrador."""
        self._interrupt.clear()
        self.state.interrupted = False
        self.state.turn_count += 1
        loop = asyncio.get_running_loop()
        try:
            pcm16 = await loop.run_in_executor(
                None, lambda: decode_audio_to_pcm16(audio_bytes, mime_type=mime_type, sample_rate=16000)
            )
        except AudioDecodeError:
            logger.debug("voice.realtime.decode_failed")
            return {
                "transcription": "",
                "reply_text": "Não consegui entender o áudio. Pode repetir?",
                "audio_base64": None,
                "interrupted": False,
                "error": "AUDIO_DECODE_FAILED",
            }
        realtime = self.realtime
        if realtime is None:
            return {
                "transcription": "",
                "reply_text": "Tive um problema para processar sua solicitação. Tente novamente.",
                "audio_base64": None,
                "interrupted": False,
                "error": "REALTIME_UNAVAILABLE",
            }
        result = await realtime.run_audio_turn(pcm16, tool_handler=self._handle_realtime_tool)
        if result.error:
            logger.warning("voice.realtime.failed error=%s", result.error)
            return {
                "transcription": result.transcription,
                "reply_text": result.reply_text or "Tive um problema para processar sua solicitação. Tente novamente.",
                "audio_base64": None,
                "interrupted": result.interrupted,
                "error": result.error,
            }
        text = (result.transcription or "").strip()
        reply = (result.reply_text or "").strip() or "Posso ajudar com mais alguma coisa?"
        self.state.last_transcription = text
        self.state.last_reply_text = reply
        if result.interrupted or self._interrupt.is_set():
            self.state.interrupted = True
            return {
                "transcription": text,
                "reply_text": reply,
                "audio_base64": None,
                "interrupted": True,
                "error": None,
            }
        audio_b64 = (
            base64.b64encode(wav_from_pcm16(result.audio_pcm_24k, 24000)).decode("ascii")
            if result.audio_pcm_24k
            else None
        )
        return {
            "transcription": text,
            "reply_text": reply,
            "audio_base64": audio_b64,
            "interrupted": False,
            "error": None,
            "tool_calls": list(result.tool_calls),
            "first_audio_latency_ms": result.first_audio_latency_ms,
        }

    async def close(self) -> None:
        if self.realtime is not None and hasattr(self.realtime, "close"):
            await self.realtime.close()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.state.session_id,
            "conversation_id": self.state.conversation_id,
            "turn_count": self.state.turn_count,
            "language": self.state.language,
            "last_transcription": self.state.last_transcription,
            "last_reply_text": self.state.last_reply_text,
            "interrupted": self.state.interrupted,
        }
