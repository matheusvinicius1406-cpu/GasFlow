"""Gemini Live API (BidiGenerateContent) — provider de voz S2S via WebSocket.

Classificação de política: ``FREE_SANDBOX_ONLY``. O nível gratuito do Gemini
pode usar entradas/saídas para melhorar produtos (com possível revisão humana).
Por isso o provider é **fail-closed**: só é construído com
``allow_sandbox=True`` explícito e nunca deve receber áudio real de cliente.

Capacidades implementadas (protocolo oficial v1beta BidiGenerateContent):
- setup com modelo, voz, instrução de sistema, transcrições e ferramentas;
- envio de áudio PCM16 16 kHz em chunks (``realtimeInput.audio``) + fim de fluxo;
- recepção de áudio PCM16 24 kHz, transcrições de entrada/saída;
- function calling síncrono (``toolCall`` → executa handler → ``toolResponse``),
  com allowlist de ferramentas e limite de rodadas;
- evento ``interrupted`` e ``error`` mapeados para códigos internos;
- latência até o primeiro chunk de áudio medida a partir do fim do envio.

A chave de API nunca é logada nem incluída em exceções (mensagens passam por
``_redact``).
"""

from __future__ import annotations

import asyncio
import base64
import inspect
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

logger = logging.getLogger("gasflow.voice.gemini_live")

DEFAULT_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

MAX_TOOL_ROUNDS = 4


class GeminiLivePolicyError(Exception):
    """Violação do guard fail-closed (sandbox-only/chave ausente)."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class GeminiLiveError(Exception):
    """Erro de protocolo/transporte do Gemini Live."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}:{detail}" if detail else code)


@dataclass
class RealtimeTurnResult:
    transcription: str = ""
    reply_text: str = ""
    audio_pcm_24k: bytes = b""
    interrupted: bool = False
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    first_audio_latency_ms: Optional[float] = None
    error: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.error is None and (bool(self.audio_pcm_24k) or bool(self.reply_text))


ToolHandler = Callable[[str, Dict[str, Any]], Any]


class GeminiLiveProvider:
    """Cliente WebSocket do Gemini Live BidiGenerateContent (sandbox-only)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-live-1",
        voice: str = "Kore",
        language_code: str = "pt-BR",
        system_instruction: str = "",
        tools: Optional[List[Dict[str, Any]]] = None,
        allow_sandbox: bool = False,
        ws_url: str = DEFAULT_WS_URL,
        timeout_seconds: float = 30.0,
        manual_activity: bool = True,
        connect_fn: Optional[Callable[..., Awaitable[Any]]] = None,
    ) -> None:
        if not allow_sandbox:
            raise GeminiLivePolicyError("GEMINI_LIVE_SANDBOX_ONLY")
        if not api_key:
            raise GeminiLivePolicyError("GEMINI_LIVE_MISSING_KEY")
        if not model:
            raise GeminiLivePolicyError("GEMINI_LIVE_MISSING_MODEL")
        self._api_key = api_key
        self._model = model
        self._voice = voice
        self._language_code = (language_code or "").strip()
        self._system_instruction = system_instruction
        # run_audio_turn recebe uma fala completa (turno fechado): VAD manual
        # (activityStart/activityEnd) evita que pausas naturais do usuário
        # dividam a fala em vários turnos e interrompam a resposta no meio.
        # Para streaming contínuo/barge-in, use manual_activity=False (VAD auto).
        self._manual_activity = bool(manual_activity)
        self._tools = tools or []
        self._ws_url = ws_url
        self._timeout = max(1.0, float(timeout_seconds))
        self._connect_fn = connect_fn
        self._ws: Any = None
        self._connected = False
        self._turn_mark: Optional[float] = None
        self._allowed_tools: set[str] = self._collect_allowed_tools(self._tools)

    # ── introspecção ─────────────────────────────────────────

    @property
    def provider_name(self) -> str:
        return f"gemini-live-{self._model}"

    @property
    def model(self) -> str:
        return self._model

    @property
    def allowed_tools(self) -> frozenset[str]:
        return frozenset(self._allowed_tools)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @staticmethod
    def _collect_allowed_tools(tools: List[Dict[str, Any]]) -> set[str]:
        names: set[str] = set()
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            declarations = tool.get("functionDeclarations") or tool.get("function_declarations") or []
            for decl in declarations:
                if isinstance(decl, dict) and isinstance(decl.get("name"), str) and decl["name"]:
                    names.add(decl["name"])
        return names

    def _redact(self, value: str) -> str:
        if self._api_key:
            value = value.replace(self._api_key, "***")
        return value

    # ── setup / conexão ──────────────────────────────────────

    def _supports_language_code(self) -> bool:
        """Modelos que aceitam ``speechConfig.languageCode`` (doc oficial)."""
        return any(
            self._model.startswith(prefix)
            for prefix in ("gemini-live-1", "gemini-4-live", "gemini-3.8-live")
        )

    def build_setup_message(self) -> Dict[str, Any]:
        speech_config: Dict[str, Any] = {
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self._voice}}
        }
        if self._language_code and self._supports_language_code():
            speech_config["languageCode"] = self._language_code
        generation_config: Dict[str, Any] = {
            "responseModalities": ["AUDIO"],
            "speechConfig": speech_config,
        }
        setup: Dict[str, Any] = {
            "model": f"models/{self._model}",
            "generationConfig": generation_config,
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
        }
        if self._manual_activity:
            setup["realtimeInputConfig"] = {"automaticActivityDetection": {"disabled": True}}
        if self._system_instruction:
            setup["systemInstruction"] = {"parts": [{"text": self._system_instruction}]}
        if self._tools:
            setup["tools"] = self._tools
        return {"setup": setup}

    async def connect(self) -> None:
        """Abre o WebSocket e conclui o setup (``setupComplete``)."""
        if self._connected and self._ws is not None:
            return
        url = f"{self._ws_url}?key={self._api_key}"
        connector = self._connect_fn
        try:
            if connector is None:
                import websockets

                connector = websockets.connect
            ws = await connector(url, open_timeout=self._timeout, close_timeout=5, max_size=16 * 1024 * 1024)
        except Exception as exc:
            raise GeminiLiveError("REALTIME_CONNECT_FAILED", type(exc).__name__) from None
        self._ws = ws
        try:
            await ws.send(json.dumps(self.build_setup_message()))
            deadline = time.monotonic() + self._timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise GeminiLiveError("REALTIME_TIMEOUT")
                msg = await self._recv_message(remaining)
                if "setupComplete" in msg:
                    break
                if "error" in msg:
                    raise GeminiLiveError(self._map_error_code(msg.get("error")))
        except GeminiLiveError:
            await self.close()
            raise
        except Exception as exc:
            await self.close()
            raise GeminiLiveError("REALTIME_SETUP_FAILED", type(exc).__name__) from None
        self._connected = True

    async def close(self) -> None:
        ws = self._ws
        self._ws = None
        self._connected = False
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                logger.debug("voice.realtime.close_failed", exc_info=True)

    # ── envio ────────────────────────────────────────────────

    async def _send_json(self, payload: Dict[str, Any]) -> None:
        if not self._connected or self._ws is None:
            raise GeminiLiveError("REALTIME_NOT_CONNECTED")
        try:
            await self._ws.send(json.dumps(payload))
        except Exception as exc:
            self._connected = False
            raise GeminiLiveError("REALTIME_DISCONNECTED", type(exc).__name__) from None

    async def send_audio(self, pcm16_16k: bytes) -> None:
        """Envia um chunk PCM16 mono 16 kHz (``realtimeInput.audio``)."""
        if not pcm16_16k:
            return
        payload = {
            "realtimeInput": {
                "audio": {
                    "data": base64.b64encode(pcm16_16k).decode("ascii"),
                    "mimeType": "audio/pcm;rate=16000",
                }
            }
        }
        await self._send_json(payload)

    async def send_audio_stream_end(self) -> None:
        await self._send_json({"realtimeInput": {"audioStreamEnd": True}})

    async def send_activity_start(self) -> None:
        """VAD manual: início da fala do usuário."""
        await self._send_json({"realtimeInput": {"activityStart": {}}})

    async def send_activity_end(self) -> None:
        """VAD manual: fim da fala do usuário (dispara a resposta)."""
        await self._send_json({"realtimeInput": {"activityEnd": {}}})

    async def send_tool_response(self, function_responses: List[Dict[str, Any]]) -> None:
        await self._send_json({"toolResponse": {"functionResponses": function_responses}})

    async def send_text(self, text: str) -> None:
        """Turno de texto (útil para testes determinísticos de ferramenta)."""
        payload = {
            "clientContent": {
                "turns": [{"role": "user", "parts": [{"text": text}]}],
                "turnComplete": True,
            }
        }
        await self._send_json(payload)

    # ── recepção ─────────────────────────────────────────────

    async def _recv_message(self, timeout: float) -> Dict[str, Any]:
        if self._ws is None:
            raise GeminiLiveError("REALTIME_NOT_CONNECTED")
        try:
            raw = await asyncio.wait_for(self._ws.recv(), timeout=max(0.05, timeout))
        except asyncio.TimeoutError:
            raise GeminiLiveError("REALTIME_TIMEOUT") from None
        except Exception as exc:
            self._connected = False
            raise GeminiLiveError("REALTIME_DISCONNECTED", type(exc).__name__) from None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            raise GeminiLiveError("REALTIME_INVALID_FRAME") from None
        if not isinstance(data, dict):
            raise GeminiLiveError("REALTIME_INVALID_FRAME")
        return data

    @staticmethod
    def _map_error_code(error: Any) -> str:
        code = 0
        if isinstance(error, dict):
            try:
                code = int(error.get("code") or 0)
            except (TypeError, ValueError):
                code = 0
        if code == 429:
            return "REALTIME_RATE_LIMITED"
        if code in (401, 403):
            return "REALTIME_AUTH_FAILED"
        return "REALTIME_PROVIDER_ERROR"

    @staticmethod
    def _consume_server_content(  # noqa: C901
        server: Dict[str, Any],
        result: RealtimeTurnResult,
        input_parts: List[str],
        output_parts: List[str],
        text_parts: List[str],
    ) -> None:
        inp = server.get("inputTranscription")
        if isinstance(inp, dict) and isinstance(inp.get("text"), str):
            input_parts.append(inp["text"])
        out = server.get("outputTranscription")
        if isinstance(out, dict) and isinstance(out.get("text"), str):
            output_parts.append(out["text"])
        if server.get("interrupted"):
            result.interrupted = True
        model_turn = server.get("modelTurn")
        if not isinstance(model_turn, dict):
            return
        parts = model_turn.get("parts") or []
        for part in parts:
            if not isinstance(part, dict):
                continue
            text = part.get("text")
            if isinstance(text, str) and text:
                text_parts.append(text)
            inline = part.get("inlineData") or part.get("inline_data")
            if not isinstance(inline, dict):
                continue
            data = inline.get("data")
            mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
            if not isinstance(data, str) or "audio" not in mime.lower():
                continue
            try:
                pcm = base64.b64decode(data)
            except Exception:
                continue
            result.audio_pcm_24k += pcm

    async def _execute_tool(
        self, name: str, args: Dict[str, Any], handler: Optional[ToolHandler]
    ) -> Dict[str, Any]:
        if name not in self._allowed_tools:
            return {"success": False, "error": "TOOL_NOT_ALLOWED"}
        if handler is None:
            return {"success": False, "error": "TOOL_UNAVAILABLE"}
        try:
            out: Any = handler(name, args)
            if inspect.isawaitable(out):
                out = await out
        except Exception as exc:
            logger.warning("voice.realtime.tool_failed tool=%s err=%s", name, type(exc).__name__)
            return {"success": False, "error": "TOOL_FAILED"}
        if isinstance(out, dict):
            try:
                json.dumps(out)
            except (TypeError, ValueError):
                return {"success": False, "error": "TOOL_RESULT_NOT_SERIALIZABLE"}
            return out
        return {"result": out}

    async def receive_turn(  # noqa: C901
        self, *, tool_handler: Optional[ToolHandler] = None, timeout: Optional[float] = None
    ) -> RealtimeTurnResult:
        """Lê frames até ``turnComplete``; executa e responde function calls."""
        result = RealtimeTurnResult()
        if self._ws is None or not self._connected:
            result.error = "REALTIME_NOT_CONNECTED"
            return result
        deadline = time.monotonic() + (timeout if timeout is not None else self._timeout)
        input_parts: List[str] = []
        output_parts: List[str] = []
        text_parts: List[str] = []
        tool_rounds = 0
        mark = self._turn_mark if self._turn_mark is not None else time.perf_counter()

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                result.error = "REALTIME_TIMEOUT"
                break
            try:
                msg = await self._recv_message(remaining)
            except GeminiLiveError as exc:
                result.error = exc.code
                if exc.code in ("REALTIME_DISCONNECTED", "REALTIME_TIMEOUT"):
                    await self.close()
                break
            if "error" in msg:
                result.error = self._map_error_code(msg.get("error"))
                break

            server = msg.get("serverContent")
            if isinstance(server, dict):
                before = len(result.audio_pcm_24k)
                self._consume_server_content(server, result, input_parts, output_parts, text_parts)
                if len(result.audio_pcm_24k) > before and result.first_audio_latency_ms is None:
                    result.first_audio_latency_ms = round((time.perf_counter() - mark) * 1000.0, 2)
                if bool(server.get("turnComplete")):
                    break
                continue

            tool_call = msg.get("toolCall")
            if isinstance(tool_call, dict):
                tool_rounds += 1
                if tool_rounds > MAX_TOOL_ROUNDS:
                    result.error = "REALTIME_TOOL_LOOP"
                    break
                calls = tool_call.get("functionCalls") or []
                responses: List[Dict[str, Any]] = []
                for call in calls:
                    if not isinstance(call, dict):
                        continue
                    name = str(call.get("name") or "")
                    call_id = str(call.get("id") or "")
                    raw_args = call.get("args")
                    args: Dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
                    result.tool_calls.append({"id": call_id, "name": name, "args": args})
                    response = await self._execute_tool(name, args, tool_handler)
                    entry: Dict[str, Any] = {"name": name, "response": response}
                    if call_id:
                        entry["id"] = call_id
                    responses.append(entry)
                try:
                    await self.send_tool_response(responses)
                except GeminiLiveError as exc:
                    result.error = exc.code
                    break
                continue

            if "toolCallCancellation" in msg:
                result.interrupted = True
                continue
            # setupComplete / sessionResumptionUpdate / voiceActivity / goAway: ignorados.

        if result.tool_calls:
            logger.info(
                "voice.realtime.tool_calls count=%d names=%s",
                len(result.tool_calls),
                [c["name"] for c in result.tool_calls],
            )
        result.transcription = "".join(input_parts).strip()
        result.reply_text = "".join(output_parts).strip() or "".join(text_parts).strip()
        return result

    async def run_audio_turn(
        self,
        pcm16_16k: bytes,
        *,
        tool_handler: Optional[ToolHandler] = None,
        chunk_bytes: int = 3200,
        chunk_delay_s: float = 0.0,
        timeout: Optional[float] = None,
        send_stream_end: bool = True,
    ) -> RealtimeTurnResult:
        """Envia uma fala completa em chunks e recebe o turno de resposta."""
        if not pcm16_16k:
            return RealtimeTurnResult(error="AUDIO_EMPTY")
        if not self._connected:
            try:
                await self.connect()
            except GeminiLiveError as exc:
                return RealtimeTurnResult(error=exc.code)
        size = max(2, int(chunk_bytes) - (int(chunk_bytes) % 2))
        try:
            if self._manual_activity:
                await self.send_activity_start()
            for offset in range(0, len(pcm16_16k), size):
                await self.send_audio(pcm16_16k[offset : offset + size])
                if chunk_delay_s > 0:
                    await asyncio.sleep(chunk_delay_s)
            if self._manual_activity:
                await self.send_activity_end()
            elif send_stream_end:
                await self.send_audio_stream_end()
        except GeminiLiveError as exc:
            return RealtimeTurnResult(error=exc.code)
        self._turn_mark = time.perf_counter()
        return await self.receive_turn(tool_handler=tool_handler, timeout=timeout)
