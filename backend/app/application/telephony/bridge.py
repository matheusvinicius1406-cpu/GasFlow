"""Ponte de telefonia — protocolo agnóstico de provedor.

Modelo de eventos (JSON), compatível com um adaptador Asterisk `chan_websocket`
ou gateway SIP/WebSocket:

  entrada:
    {"event": "call.started", "call_id": "...", "from": "+55..."}
    {"event": "call.audio", "call_id": "...", "payload": "<base64>", "codec": "pcm16/8000"}
    {"event": "call.dtmf", "call_id": "...", "digit": "1"}
    {"event": "call.ended", "call_id": "..."}

  saída:
    {"event": "call.audio", "call_id": "...", "payload": "<base64>"}
    {"event": "call.transferred", "call_id": "...", "reason": "human_requested"}
    {"event": "call.ended", "call_id": "...", "reason": "..."}

A ponte não grava áudio e não contrata serviços. Sem infraestrutura SIP/PBX
disponível, permanece como adapter + máquina de estados testável.
"""

import base64
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional




class CallState(str, Enum):
    RINGING = "RINGING"
    ACTIVE = "ACTIVE"
    TRANSFERRED = "TRANSFERRED"
    ENDED = "ENDED"


@dataclass
class CallRecord:
    call_id: str
    caller: str = ""
    state: CallState = CallState.RINGING
    turns: int = 0
    history: List[Dict[str, Any]] = field(default_factory=list)
    reason: Optional[str] = None


class TelephonyBridge:
    def __init__(self, session_factory) -> None:
        self._session_factory = session_factory
        self._calls: Dict[str, CallRecord] = {}

    def get_call(self, call_id: str) -> Optional[CallRecord]:
        return self._calls.get(call_id)

    async def handle_event(self, event: Dict[str, Any]) -> List[Dict[str, Any]]:  # noqa: C901
        """Processa um evento e devolve eventos de saída."""
        etype = event.get("event")
        call_id = str(event.get("call_id") or "")
        if not call_id:
            return [{"event": "call.error", "error": "MISSING_CALL_ID"}]

        if etype == "call.started":
            created = CallRecord(call_id=call_id, caller=str(event.get("from") or ""), state=CallState.ACTIVE)
            self._calls[call_id] = created
            session = self._session_factory(call_id)
            greeting = "Olá! Aqui é o atendimento do depósito. Como posso ajudar?"
            return [
                {"event": "call.answered", "call_id": call_id},
                {"event": "call.say", "call_id": call_id, "text": greeting, "session_id": session.state.session_id},
            ]

        record: Optional[CallRecord] = self._calls.get(call_id)
        if record is None:
            return [{"event": "call.error", "call_id": call_id, "error": "UNKNOWN_CALL"}]

        if etype == "call.ended":
            record.state = CallState.ENDED
            record.reason = str(event.get("reason") or "hangup")
            return [{"event": "call.ended", "call_id": call_id, "reason": record.reason}]

        if etype == "call.dtmf":
            digit = str(event.get("digit") or "")
            if digit in ("0", "9"):
                record.state = CallState.TRANSFERRED
                record.reason = "human_requested"
                return [{"event": "call.transferred", "call_id": call_id, "reason": "human_requested"}]
            return [{"event": "call.dtmf_ignored", "call_id": call_id, "digit": digit}]

        if etype == "call.audio":
            if record.state != CallState.ACTIVE:
                return [{"event": "call.error", "call_id": call_id, "error": "CALL_NOT_ACTIVE"}]
            payload = event.get("payload") or ""
            try:
                audio_bytes = base64.b64decode(payload)
            except Exception:
                return [{"event": "call.error", "call_id": call_id, "error": "INVALID_BASE64"}]
            session = self._session_factory(call_id)
            result = await session.process_turn(audio_bytes, mime_type="audio/wav")
            record.turns += 1
            record.history.append({
                "transcription": result.get("transcription"),
                "reply": result.get("reply_text"),
                "interrupted": result.get("interrupted", False),
                "error": result.get("error"),
            })
            out: List[Dict[str, Any]] = []
            if result.get("transcription"):
                out.append({"event": "call.transcript", "call_id": call_id, "text": result["transcription"]})
            if result.get("reply_text"):
                out.append({
                    "event": "call.say",
                    "call_id": call_id,
                    "text": result["reply_text"],
                    "audio": result.get("audio_base64"),
                    "interrupted": result.get("interrupted", False),
                })
            if result.get("error"):
                out.append({"event": "call.error", "call_id": call_id, "error": result["error"]})
            return out

        return [{"event": "call.error", "call_id": call_id, "error": "UNKNOWN_EVENT"}]

    def active_calls(self) -> int:
        return sum(1 for c in self._calls.values() if c.state == CallState.ACTIVE)
