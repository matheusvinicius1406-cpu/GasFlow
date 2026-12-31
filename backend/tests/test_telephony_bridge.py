import asyncio
import base64

from app.application.telephony.bridge import TelephonyBridge


class FakeSession:
    def __init__(self, session_id="s1"):
        self.state = type("S", (), {"session_id": session_id})()

    async def process_turn(self, audio_bytes, mime_type="audio/wav"):
        return {"transcription": "Quero 1 P13", "reply_text": "Posso ajudar.", "audio_base64": "AAAA", "interrupted": False, "error": None}


def test_call_lifecycle():
    async def run():
        bridge = TelephonyBridge(session_factory=lambda cid: FakeSession())
        out = await bridge.handle_event({"event": "call.started", "call_id": "c1", "from": "+55"})
        assert any(e["event"] == "call.answered" for e in out)
        audio = base64.b64encode(b"audio").decode()
        out2 = await bridge.handle_event({"event": "call.audio", "call_id": "c1", "payload": audio})
        assert any(e["event"] == "call.transcript" for e in out2)
        assert any(e["event"] == "call.say" for e in out2)
        out3 = await bridge.handle_event({"event": "call.dtmf", "call_id": "c1", "digit": "0"})
        assert any(e["event"] == "call.transferred" for e in out3)
        out4 = await bridge.handle_event({"event": "call.ended", "call_id": "c1", "reason": "hangup"})
        assert any(e["event"] == "call.ended" for e in out4)
        assert bridge.active_calls() == 0

    asyncio.run(run())


def test_unknown_call():
    async def run():
        bridge = TelephonyBridge(session_factory=lambda cid: FakeSession())
        out = await bridge.handle_event({"event": "call.audio", "call_id": "x", "payload": ""})
        assert out[0]["error"] == "UNKNOWN_CALL"

    asyncio.run(run())
