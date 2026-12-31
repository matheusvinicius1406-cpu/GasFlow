"""Testes do GeminiLiveProvider com WebSocket falso (sem rede)."""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any, List

import pytest

from app.infrastructure.audio.gemini_live_provider import (
    GeminiLivePolicyError,
    GeminiLiveProvider,
    RealtimeTurnResult,
)


class FakeWS:
    def __init__(self) -> None:
        self.sent: List[dict] = []
        self.incoming: List[Any] = []
        self.closed = False
        self.recv_timeout = False

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))

    async def recv(self) -> str:
        if self.recv_timeout:
            await asyncio.Event().wait()
        if not self.incoming:
            await asyncio.Event().wait()
        item = self.incoming.pop(0)
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, str) else json.dumps(item)

    async def close(self) -> None:
        self.closed = True


def _audio_frames() -> List[dict]:
    return [
        {"setupComplete": {}},
        {"serverContent": {"inputTranscription": {"text": "Qual é o preço do botijão?"}}},
        {"serverContent": {"outputTranscription": {"text": "O botijão de treze"}}},
        {
            "serverContent": {
                "modelTurn": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "audio/pcm;rate=24000",
                                "data": base64.b64encode(b"\x01\x00\x02\x00").decode(),
                            }
                        }
                    ]
                }
            }
        },
        {"serverContent": {"outputTranscription": {"text": " quilos custa dez reais."}}},
        {
            "serverContent": {
                "modelTurn": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "audio/pcm;rate=24000",
                                "data": base64.b64encode(b"\x03\x00").decode(),
                            }
                        }
                    ]
                },
                "turnComplete": True,
            }
        },
    ]


def _make_provider(ws: FakeWS, **overrides: Any) -> GeminiLiveProvider:
    captured: dict = {}

    async def connect_fn(url: str, **kwargs: Any) -> FakeWS:
        captured["url"] = url
        captured["kwargs"] = kwargs
        return ws

    base = dict(
        api_key="test-secret-key",
        model="gemini-live-1",
        voice="Kore",
        system_instruction="Você é a atendente do GasFlow.",
        tools=[
            {
                "functionDeclarations": [
                    {"name": "get_delivery_rules", "description": "Regras", "parameters": {"type": "OBJECT"}},
                    {"name": "create_sales_order", "description": "Pedido", "parameters": {"type": "OBJECT"}},
                ]
            }
        ],
        allow_sandbox=True,
        timeout_seconds=2.0,
        connect_fn=connect_fn,
    )
    base.update(overrides)
    provider = GeminiLiveProvider(**base)
    provider._test_captured = captured  # type: ignore[attr-defined]
    return provider


# ── guard fail-closed ───────────────────────────────────────


def test_requires_explicit_sandbox_opt_in():
    with pytest.raises(GeminiLivePolicyError) as exc:
        GeminiLiveProvider(api_key="k", allow_sandbox=False)
    assert exc.value.code == "GEMINI_LIVE_SANDBOX_ONLY"


def test_requires_api_key_and_model():
    with pytest.raises(GeminiLivePolicyError) as exc:
        GeminiLiveProvider(api_key="", allow_sandbox=True)
    assert exc.value.code == "GEMINI_LIVE_MISSING_KEY"
    with pytest.raises(GeminiLivePolicyError) as exc2:
        GeminiLiveProvider(api_key="k", model="", allow_sandbox=True)
    assert exc2.value.code == "GEMINI_LIVE_MISSING_MODEL"


def test_setup_message_contains_model_voice_and_tools():
    ws = FakeWS()
    provider = _make_provider(ws)
    setup = provider.build_setup_message()["setup"]
    assert setup["model"] == "models/gemini-live-1"
    assert setup["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert setup["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"
    assert setup["generationConfig"]["speechConfig"]["languageCode"] == "pt-BR"
    assert setup["realtimeInputConfig"] == {"automaticActivityDetection": {"disabled": True}}
    assert setup["inputAudioTranscription"] == {}
    assert setup["outputAudioTranscription"] == {}
    assert setup["systemInstruction"]["parts"][0]["text"].startswith("Você é")
    assert setup["tools"][0]["functionDeclarations"][0]["name"] == "get_delivery_rules"
    assert provider.allowed_tools == frozenset({"get_delivery_rules", "create_sales_order"})


# ── turno completo ──────────────────────────────────────────


def test_run_audio_turn_collects_transcripts_and_audio():
    async def run():
        ws = FakeWS()
        ws.incoming = _audio_frames()
        provider = _make_provider(ws)
        result = await provider.run_audio_turn(b"\x10\x00" * 3200, chunk_bytes=3200)
        assert result.error is None
        assert result.transcription == "Qual é o preço do botijão?"
        assert result.reply_text == "O botijão de treze quilos custa dez reais."
        assert result.audio_pcm_24k == b"\x01\x00\x02\x00\x03\x00"
        assert result.first_audio_latency_ms is not None
        assert result.interrupted is False
        assert provider.is_connected is True
        # URL recebeu a chave, sem log; setup + activityStart + 2 chunks + activityEnd
        assert provider._test_captured["url"].endswith("?key=test-secret-key")  # type: ignore[attr-defined]
        assert ws.sent[0]["setup"]["model"] == "models/gemini-live-1"
        audio_msgs = [m for m in ws.sent if "realtimeInput" in m]
        assert audio_msgs[0]["realtimeInput"] == {"activityStart": {}}
        assert audio_msgs[-1]["realtimeInput"] == {"activityEnd": {}}
        audio_chunks = [m for m in audio_msgs if "audio" in m["realtimeInput"]]
        assert len(audio_chunks) == 2
        first = audio_chunks[0]["realtimeInput"]["audio"]
        assert first["mimeType"] == "audio/pcm;rate=16000"
        assert base64.b64decode(first["data"]) == b"\x10\x00" * 1600
        assert not any("audioStreamEnd" in m["realtimeInput"] for m in audio_msgs)
        await provider.close()
        assert ws.closed is True
        assert provider.is_connected is False

    asyncio.run(run())


def test_tool_call_is_executed_and_responded():
    async def run():
        ws = FakeWS()
        ws.incoming = [
            {"setupComplete": {}},
            {
                "serverContent": {
                    "inputTranscription": {"text": "Quais as regras de entrega?"}
                }
            },
            {
                "toolCall": {
                    "functionCalls": [
                        {"id": "fc-1", "name": "get_delivery_rules", "args": {}}
                    ]
                }
            },
            {"serverContent": {"outputTranscription": {"text": "A entrega é grátis até dois quilômetros."}}},
            {"serverContent": {"turnComplete": True}},
        ]
        provider = _make_provider(ws)
        calls = []

        async def handler(name: str, args: dict) -> dict:
            calls.append((name, args))
            return {"success": True, "delivery_fee": 10.0, "free_until_km": 2}

        result = await provider.run_audio_turn(b"\x00\x00" * 320, tool_handler=handler)
        assert result.error is None
        assert result.tool_calls == [{"id": "fc-1", "name": "get_delivery_rules", "args": {}}]
        assert calls == [("get_delivery_rules", {})]
        tool_msgs = [m for m in ws.sent if "toolResponse" in m]
        assert len(tool_msgs) == 1
        responses = tool_msgs[0]["toolResponse"]["functionResponses"]
        assert responses == [
            {
                "name": "get_delivery_rules",
                "id": "fc-1",
                "response": {"success": True, "delivery_fee": 10.0, "free_until_km": 2},
            }
        ]
        assert result.reply_text.startswith("A entrega é grátis")
        await provider.close()

    asyncio.run(run())


def test_unknown_tool_is_blocked_without_calling_handler():
    async def run():
        ws = FakeWS()
        ws.incoming = [
            {"setupComplete": {}},
            {"toolCall": {"functionCalls": [{"id": "fc-x", "name": "drop_database", "args": {}}]}},
            {"serverContent": {"turnComplete": True}},
        ]
        provider = _make_provider(ws)
        called = []

        def handler(name: str, args: dict) -> dict:
            called.append(name)
            return {"success": True}

        result = await provider.run_audio_turn(b"\x00\x00", tool_handler=handler)
        assert result.error is None
        assert called == []
        tool_msgs = [m for m in ws.sent if "toolResponse" in m]
        resp = tool_msgs[0]["toolResponse"]["functionResponses"][0]
        assert resp["response"] == {"success": False, "error": "TOOL_NOT_ALLOWED"}
        await provider.close()

    asyncio.run(run())


def test_tool_handler_failure_is_returned_as_error():
    async def run():
        ws = FakeWS()
        ws.incoming = [
            {"setupComplete": {}},
            {"toolCall": {"functionCalls": [{"id": "fc-2", "name": "get_delivery_rules", "args": {"x": 1}}]}},
            {"serverContent": {"turnComplete": True}},
        ]
        provider = _make_provider(ws)

        def handler(name: str, args: dict) -> dict:
            raise RuntimeError("db down")

        result = await provider.run_audio_turn(b"\x00\x00", tool_handler=handler)
        assert result.error is None
        tool_msgs = [m for m in ws.sent if "toolResponse" in m]
        resp = tool_msgs[0]["toolResponse"]["functionResponses"][0]
        assert resp["response"] == {"success": False, "error": "TOOL_FAILED"}
        await provider.close()

    asyncio.run(run())


def test_tool_loop_is_capped():
    async def run():
        ws = FakeWS()
        ws.incoming = [{"setupComplete": {}}] + [
            {"toolCall": {"functionCalls": [{"id": f"fc-{i}", "name": "get_delivery_rules", "args": {}}]}}
            for i in range(6)
        ]
        provider = _make_provider(ws)
        result = await provider.run_audio_turn(b"\x00\x00", tool_handler=lambda n, a: {"success": True})
        assert result.error == "REALTIME_TOOL_LOOP"
        assert len(result.tool_calls) == 4
        await provider.close()

    asyncio.run(run())


def test_interrupted_event_is_reported():
    async def run():
        ws = FakeWS()
        ws.incoming = [
            {"setupComplete": {}},
            {
                "serverContent": {
                    "interrupted": True,
                    "modelTurn": {
                        "parts": [
                            {"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(b"\x01\x00").decode()}}
                        ]
                    },
                }
            },
            {"serverContent": {"turnComplete": True}},
        ]
        provider = _make_provider(ws)
        result = await provider.run_audio_turn(b"\x00\x00")
        assert result.interrupted is True
        assert result.error is None
        await provider.close()

    asyncio.run(run())


# ── erros / resiliência ─────────────────────────────────────


def test_rate_limit_auth_and_provider_errors_are_mapped():
    async def run():
        for code, expected in ((429, "REALTIME_RATE_LIMITED"), (401, "REALTIME_AUTH_FAILED"), (500, "REALTIME_PROVIDER_ERROR")):
            ws = FakeWS()
            ws.incoming = [{"error": {"code": code, "message": "x"}}]
            provider = _make_provider(ws)
            result = await provider.run_audio_turn(b"\x00\x00")
            assert result.error == expected
            await provider.close()

    asyncio.run(run())


def test_disconnect_and_timeout_return_controlled_errors():
    async def run():
        ws = FakeWS()
        ws.incoming = [{"setupComplete": {}}, RuntimeError("socket closed")]
        provider = _make_provider(ws)
        result = await provider.run_audio_turn(b"\x00\x00")
        assert result.error == "REALTIME_DISCONNECTED"
        assert provider.is_connected is False

        ws2 = FakeWS()
        ws2.incoming = [{"setupComplete": {}}]
        ws2.recv_timeout = True
        provider2 = _make_provider(ws2, timeout_seconds=1.0)
        result2 = await provider2.run_audio_turn(b"\x00\x00")
        assert result2.error == "REALTIME_TIMEOUT"
        assert provider2.is_connected is False

    asyncio.run(run())


def test_invalid_frame_and_connect_failure():
    async def run():
        ws = FakeWS()
        ws.incoming = [{"setupComplete": {}}, "not-json"]
        provider = _make_provider(ws)
        result = await provider.run_audio_turn(b"\x00\x00")
        assert result.error == "REALTIME_INVALID_FRAME"

        async def failing_connect(url: str, **kwargs: Any) -> FakeWS:
            raise RuntimeError("network down key test-secret-key")

        provider2 = _make_provider(FakeWS(), connect_fn=failing_connect)
        res2 = await provider2.run_audio_turn(b"\x00\x00")
        assert res2.error == "REALTIME_CONNECT_FAILED"
        # nenhum detalhe sensível vaza no resultado
        assert "test-secret-key" not in repr(res2)

    asyncio.run(run())


def test_automatic_vad_mode_uses_stream_end_and_omits_manual_config():
    async def run():
        ws = FakeWS()
        ws.incoming = [
            {"setupComplete": {}},
            {"serverContent": {"inputTranscription": {"text": "oi"}}},
            {"serverContent": {"turnComplete": True}},
        ]
        provider = _make_provider(ws, manual_activity=False)
        setup = provider.build_setup_message()["setup"]
        assert "realtimeInputConfig" not in setup
        await provider.connect()
        await provider.send_audio_stream_end()
        assert ws.sent[-1] == {"realtimeInput": {"audioStreamEnd": True}}
        await provider.close()

    asyncio.run(run())


def test_language_code_is_omitted_for_models_that_do_not_support_it():
    provider = _make_provider(FakeWS(), model="gemini-2.5-flash-native-audio-preview-12-2025")
    speech = provider.build_setup_message()["setup"]["generationConfig"]["speechConfig"]
    assert "languageCode" not in speech
    provider2 = _make_provider(FakeWS(), language_code="")
    speech2 = provider2.build_setup_message()["setup"]["generationConfig"]["speechConfig"]
    assert "languageCode" not in speech2


def test_run_audio_turn_empty_audio():
    async def run():
        provider = _make_provider(FakeWS())
        result = await provider.run_audio_turn(b"")
        assert result == RealtimeTurnResult(error="AUDIO_EMPTY")

    asyncio.run(run())


def test_send_text_builds_client_content():
    async def run():
        ws = FakeWS()
        ws.incoming = [{"setupComplete": {}}]
        provider = _make_provider(ws)
        await provider.connect()
        await provider.send_text("olá")
        assert ws.sent[-1] == {
            "clientContent": {"turns": [{"role": "user", "parts": [{"text": "olá"}]}], "turnComplete": True}
        }
        await provider.close()

    asyncio.run(run())
