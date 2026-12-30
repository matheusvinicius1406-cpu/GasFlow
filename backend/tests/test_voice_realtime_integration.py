"""Integração voz: VoiceCallSession + provider S2S (fake) + AIOrchestrator
(policy/allowlist reais) + TelephonyBridge. Sem rede."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import wave
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.application.ai.orchestrator.agents import default_agent_registry
from app.application.ai.orchestrator.policy_gate import PolicyGate
from app.application.ai.orchestrator.tool_executor import AgentToolExecutor
from app.application.ai.tool_executor import ToolExecutionResult
from app.application.ai.tool_registry import AIToolRegistry
from app.application.ai.tool_runtime import ToolIdentity
from app.application.audio.voice_call import VoiceCallSession
from app.application.telephony.bridge import TelephonyBridge
from app.infrastructure.audio.gemini_live_provider import RealtimeTurnResult
from app.infrastructure.audio.pcm import wav_from_pcm16


@dataclass
class _FakeTurn:
    result: RealtimeTurnResult
    recorded_tool_results: List[Dict[str, Any]]


class FakeRealtimeProvider:
    """Substitui o GeminiLiveProvider exercitando o tool_handler do VoiceCallSession."""

    def __init__(self, result: Optional[RealtimeTurnResult] = None, tool_call: Optional[tuple] = None):
        self._result = result or RealtimeTurnResult(
            transcription="Qual é o preço do botijão?",
            reply_text="O botijão de treze quilos custa cem reais.",
            audio_pcm_24k=b"\x01\x00\x02\x00" * 2400,
        )
        self._tool_call = tool_call
        self.recorded_tool_results: List[Dict[str, Any]] = []
        self.closed = False
        self.received_pcm: Optional[bytes] = None

    async def run_audio_turn(self, pcm16_16k: bytes, *, tool_handler=None, **kwargs: Any) -> RealtimeTurnResult:
        self.received_pcm = pcm16_16k
        if self._tool_call is not None:
            name, args = self._tool_call
            assert tool_handler is not None
            out = await tool_handler(name, args)
            self.recorded_tool_results.append(out)
            self._result.reply_text = "Consulta concluída."
            self._result.tool_calls = [{"id": "fc-1", "name": name, "args": args}]
        return self._result

    async def close(self) -> None:
        self.closed = True


class StubToolExecutor:
    def __init__(self, registry: AIToolRegistry) -> None:
        self.registry = registry
        self.actions = None
        self.calls: List[Dict[str, Any]] = []

    def execute(self, identity, name, arguments, *, conversation_id=None, approval_id=None, idempotency_key=None):
        self.calls.append(
            {
                "identity": identity,
                "name": name,
                "arguments": arguments,
                "conversation_id": conversation_id,
            }
        )
        if name == "create_sales_order":
            return ToolExecutionResult(
                success=False,
                tool=name,
                status="pending_approval",
                risk_level=2,
                approval_id="apr-1",
                message="Aguardando aprovação humana",
            )
        return ToolExecutionResult(
            success=True,
            tool=name,
            status="ok",
            risk_level=0,
            data={"products": [{"codigo": "P13", "preco": 100.0}]},
            message="ok",
        )


class FakeOrchestrator:
    def __init__(self, registry: Optional[AIToolRegistry] = None) -> None:
        self.registry = registry or AIToolRegistry()
        self._stub = StubToolExecutor(self.registry)
        self.agent_registry = default_agent_registry()
        self.tool_executor = AgentToolExecutor(self._stub, PolicyGate())


def _identity(permissions: Optional[frozenset] = None) -> ToolIdentity:
    perms = permissions or frozenset(
        {"ai.use", "product.read", "order.read", "customer.read", "order.create", "inventory.write"}
    )
    return ToolIdentity(user_id="u1", tenant_id="t1", role="OPERATOR", permissions=perms)


def _wav_bytes() -> bytes:
    return wav_from_pcm16(b"\x10\x00" * 1600, 16000)


def _session(
    *,
    realtime: Any,
    orchestrator: Optional[FakeOrchestrator] = None,
    identity: Optional[ToolIdentity] = None,
) -> tuple[VoiceCallSession, FakeOrchestrator]:
    orch = orchestrator or FakeOrchestrator()
    session = VoiceCallSession(
        stt_provider=None,  # type: ignore[arg-type]  # caminho realtime não usa STT
        tts_provider=None,  # type: ignore[arg-type]
        orchestrator_factory=lambda: orch,
        identity=identity or _identity(),
        tenant_id="t1",
        user_id="u1",
        language="pt-BR",
        realtime_provider=realtime,
    )
    return session, orch


def test_voice_call_session_realtime_turn_returns_wav_and_text():
    async def run():
        provider = FakeRealtimeProvider()
        session, _orch = _session(realtime=provider)
        result = await session.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert result["error"] is None
        assert result["transcription"] == "Qual é o preço do botijão?"
        assert result["reply_text"].startswith("O botijão de treze quilos")
        assert result["interrupted"] is False
        assert provider.received_pcm == b"\x10\x00" * 1600
        raw = base64.b64decode(result["audio_base64"])
        with wave.open(io.BytesIO(raw), "rb") as w:
            assert w.getframerate() == 24000
            assert w.getnchannels() == 1
            assert w.getnframes() == 4800
        assert session.state.turn_count == 1
        assert session.state.last_transcription == result["transcription"]
        await session.close()
        assert provider.closed is True

    asyncio.run(run())


def test_realtime_tool_call_runs_through_orchestrator_policy_gate():
    async def run():
        provider = FakeRealtimeProvider(tool_call=("get_delivery_rules", {}))
        session, orch = _session(realtime=provider)
        result = await session.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert result["error"] is None
        assert len(orch._stub.calls) == 1
        call = orch._stub.calls[0]
        assert call["name"] == "get_delivery_rules"
        assert call["conversation_id"] == session.conversation_id
        assert provider.recorded_tool_results[0]["success"] is True
        assert provider.recorded_tool_results[0]["data"]["products"][0]["codigo"] == "P13"
        assert result["tool_calls"][0]["name"] == "get_delivery_rules"

    asyncio.run(run())


def test_realtime_write_tool_requires_human_approval_and_does_not_mutate():
    async def run():
        provider = FakeRealtimeProvider(tool_call=("create_sales_order", {"client_codigo": "C1", "items": []}))
        session, orch = _session(realtime=provider)
        result = await session.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert result["error"] is None
        tool_result = provider.recorded_tool_results[0]
        assert tool_result["success"] is False
        assert tool_result["status"] == "pending_approval"
        assert tool_result["approval_id"] == "apr-1"
        # executor real foi chamado uma vez, mas retornou pendente de aprovação
        assert orch._stub.calls[0]["name"] == "create_sales_order"

    asyncio.run(run())


def test_realtime_disallowed_tool_is_denied_by_policy_gate_before_executor():
    async def run():
        provider = FakeRealtimeProvider(tool_call=("get_sales_summary", {}))
        session, orch = _session(realtime=provider)
        result = await session.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert result["error"] is None
        t = provider.recorded_tool_results[0]
        assert t["success"] is False
        assert t["status"] == "denied"
        assert t["error"] == "AI_TOOL_NOT_ALLOWED"
        assert orch._stub.calls == []  # bloqueado antes do executor

    asyncio.run(run())


def test_realtime_tool_without_permission_is_denied():
    async def run():
        provider = FakeRealtimeProvider(tool_call=("get_delivery_rules", {}))
        session, orch = _session(realtime=provider, identity=_identity(frozenset({"ai.use"})))
        result = await session.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert result["error"] is None
        t = provider.recorded_tool_results[0]
        assert t["success"] is False
        assert t["status"] == "denied"
        assert t["error"] == "AI_PERMISSION_DENIED"
        assert orch._stub.calls == []

    asyncio.run(run())


def test_realtime_error_and_interruption_and_decode_failure():
    async def run():
        provider = FakeRealtimeProvider(result=RealtimeTurnResult(error="REALTIME_TIMEOUT"))
        session, _ = _session(realtime=provider)
        res = await session.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert res["error"] == "REALTIME_TIMEOUT"
        assert res["audio_base64"] is None
        assert res["reply_text"]

        provider2 = FakeRealtimeProvider(
            result=RealtimeTurnResult(transcription="oi", reply_text="olá", audio_pcm_24k=b"\x00\x00", interrupted=True)
        )
        session2, _ = _session(realtime=provider2)
        res2 = await session2.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert res2["interrupted"] is True
        assert res2["audio_base64"] is None
        assert session2.state.interrupted is True

        provider3 = FakeRealtimeProvider()
        session3, _ = _session(realtime=provider3)
        res3 = await session3.process_turn(b"", mime_type="audio/wav")
        assert res3["error"] == "AUDIO_DECODE_FAILED"
        assert res3["audio_base64"] is None
        assert provider3.received_pcm is None

    asyncio.run(run())


def test_busy_guard_in_realtime_mode():
    async def run():
        gate = asyncio.Event()
        started = asyncio.Event()

        class SlowRealtime(FakeRealtimeProvider):
            async def run_audio_turn(self, pcm16_16k, *, tool_handler=None, **kwargs):
                started.set()
                await gate.wait()
                return await super().run_audio_turn(pcm16_16k, tool_handler=tool_handler, **kwargs)

        session, _ = _session(realtime=SlowRealtime())
        task = asyncio.create_task(session.process_turn(_wav_bytes(), mime_type="audio/wav"))
        await started.wait()
        busy = await session.process_turn(_wav_bytes(), mime_type="audio/wav")
        assert busy["error"] == "SESSION_BUSY"
        gate.set()
        done = await task
        assert done["error"] is None
        assert session.state.turn_count == 1

    asyncio.run(run())


def test_telephony_bridge_with_realtime_voice_session():
    async def run():
        holder: Dict[str, VoiceCallSession] = {}

        def factory(call_id: str) -> VoiceCallSession:
            provider = FakeRealtimeProvider()
            session, _ = _session(realtime=provider)
            holder[call_id] = session
            return session

        bridge = TelephonyBridge(session_factory=factory)
        out = await bridge.handle_event({"event": "call.started", "call_id": "c1", "from": "+55"})
        assert [e["event"] for e in out] == ["call.answered", "call.say"]
        audio_b64 = base64.b64encode(_wav_bytes()).decode()
        out2 = await bridge.handle_event({"event": "call.audio", "call_id": "c1", "payload": audio_b64})
        kinds = [e["event"] for e in out2]
        assert "call.transcript" in kinds and "call.say" in kinds
        say = next(e for e in out2 if e["event"] == "call.say")
        assert say["audio"] is not None
        assert say["interrupted"] is False
        rec = bridge.get_call("c1")
        assert rec is not None and rec.turns == 1
        assert rec.history[-1]["transcription"] == "Qual é o preço do botijão?"
        out3 = await bridge.handle_event({"event": "call.dtmf", "call_id": "c1", "digit": "0"})
        assert out3[0]["event"] == "call.transferred"
        out4 = await bridge.handle_event({"event": "call.ended", "call_id": "c1"})
        assert out4[0]["event"] == "call.ended"
        assert bridge.active_calls() == 0
        # payloads do bridge são JSON-serializáveis
        json.dumps(out2)

    asyncio.run(run())
