"""Testes dos providers locais de voz (Faster-Whisper, Piper in-process, Kokoro)
e do factory/guard do Gemini Live. Nenhum teste acessa rede ou modelo real."""

from __future__ import annotations

import io
import sys
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from app.core.config import settings
from app.domain.audio.provider import SpeechResult
from app.infrastructure.audio import factory
from app.infrastructure.audio.faster_whisper_provider import FasterWhisperSTTProvider
from app.infrastructure.audio.gemini_live_provider import GeminiLiveProvider
from app.infrastructure.audio.gemini_tools import (
    build_voice_system_instruction,
    build_voice_tool_declarations,
    json_schema_to_gemini,
)
from app.infrastructure.audio.kokoro_provider import KokoroTTSProvider
from app.infrastructure.audio.mock_providers import MockSTTProvider, MockTTSProvider
from app.infrastructure.audio.pcm import AudioDecodeError, decode_audio_to_pcm16, wav_from_pcm16
from app.infrastructure.audio.piper_local_provider import PiperLocalTTSProvider


# ── PCM/WAV ─────────────────────────────────────────────────


def test_pcm_wav_roundtrip_without_ffmpeg():
    pcm = np.array([0, 100, -100, 32767, -32768], dtype="<i2").tobytes()
    wav = wav_from_pcm16(pcm, 16000)
    assert wav[:4] == b"RIFF"
    with wave.open(io.BytesIO(wav), "rb") as w:
        assert w.getframerate() == 16000
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
    assert decode_audio_to_pcm16(wav, mime_type="audio/wav") == pcm


def test_pcm_raw_passthrough_and_odd_length_trim():
    raw = b"\x01\x00\x02\x00\x03"
    assert decode_audio_to_pcm16(raw, mime_type="audio/pcm;rate=16000") == b"\x01\x00\x02\x00"


def test_decode_errors():
    with pytest.raises(AudioDecodeError):
        decode_audio_to_pcm16(b"", mime_type="audio/wav")
    # bytes inválidos + sem ffmpeg disponível → erro controlado
    import shutil

    orig = shutil.which
    try:
        shutil.which = lambda _name: None  # type: ignore[assignment]
        with pytest.raises(AudioDecodeError) as exc:
            decode_audio_to_pcm16(b"not-a-wav", mime_type="audio/wav", ffmpeg="ffmpeg-inexistente")
        assert exc.value.args[0] == "AUDIO_DECODE_FAILED"
    finally:
        shutil.which = orig  # type: ignore[assignment]


# ── Factory ─────────────────────────────────────────────────


def test_factory_selects_new_providers(monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "faster_whisper")
    monkeypatch.setattr(settings, "faster_whisper_model", "small")
    stt = factory.get_stt_provider()
    assert isinstance(stt, FasterWhisperSTTProvider)
    assert stt.provider_name == "faster-whisper-small"

    monkeypatch.setattr(settings, "tts_provider", "piper_local")
    monkeypatch.setattr(settings, "piper_voice", "pt_BR-faber-medium")
    tts = factory.get_tts_provider()
    assert isinstance(tts, PiperLocalTTSProvider)
    assert tts.provider_name == "piper-local-pt_BR-faber-medium"

    monkeypatch.setattr(settings, "tts_provider", "kokoro")
    monkeypatch.setattr(settings, "kokoro_voice", "pm_alex")
    kokoro = factory.get_tts_provider()
    assert isinstance(kokoro, KokoroTTSProvider)
    assert kokoro.provider_name == "kokoro-pm_alex"

    monkeypatch.setattr(settings, "stt_provider", "desconhecido")
    monkeypatch.setattr(settings, "tts_provider", "desconhecido")
    assert isinstance(factory.get_stt_provider(), MockSTTProvider)
    assert isinstance(factory.get_tts_provider(), MockTTSProvider)


def test_realtime_factory_is_fail_closed(monkeypatch):
    monkeypatch.setattr(settings, "gemini_live_enabled", False)
    monkeypatch.setattr(settings, "gemini_live_allow_sandbox", True)
    monkeypatch.setattr(settings, "gemini_api_key", "k")
    assert factory.get_realtime_voice_provider() is None

    monkeypatch.setattr(settings, "gemini_live_enabled", True)
    monkeypatch.setattr(settings, "gemini_live_allow_sandbox", False)
    assert factory.get_realtime_voice_provider() is None

    monkeypatch.setattr(settings, "gemini_live_allow_sandbox", True)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert factory.get_realtime_voice_provider() is None

    monkeypatch.setattr(settings, "gemini_api_key", "dummy-key")
    monkeypatch.setattr(settings, "gemini_live_model", "gemini-live-1")
    provider = factory.get_realtime_voice_provider()
    assert isinstance(provider, GeminiLiveProvider)
    assert provider.provider_name == "gemini-live-gemini-live-1"
    setup = provider.build_setup_message()["setup"]
    tool_names = {d["name"] for d in setup["tools"][0]["functionDeclarations"]}
    assert "get_delivery_rules" in tool_names
    assert "create_sales_order" in tool_names


def test_tool_declarations_follow_voice_agent_allowlist():
    from app.application.ai.orchestrator.agents import VOICE_AGENT
    from app.application.ai.tool_registry import AIToolRegistry

    decls = build_voice_tool_declarations(AIToolRegistry())
    names = [d["name"] for d in decls]
    assert set(names) == set(VOICE_AGENT.allowed_tools)
    assert all(d["behavior"] == "BLOCKING" for d in decls)
    by_name = {d["name"]: d for d in decls}
    quote = by_name["prepare_sales_quote"]["parameters"]
    assert quote["type"] == "OBJECT"
    assert quote["properties"]["items"]["type"] == "ARRAY"
    assert quote["properties"]["items"]["items"]["type"] == "OBJECT"
    assert "additionalProperties" not in quote
    assert by_name["get_delivery_rules"]["parameters"]["type"] == "OBJECT"
    assert "create_sales_order" in build_voice_system_instruction().lower() or "pedido" in build_voice_system_instruction()


def test_json_schema_conversion_drops_unsupported_keys():
    schema = {
        "type": "object",
        "properties": {"n": {"type": "integer", "minimum": 1, "maximum": 5}, "x": {"type": "string"}},
        "required": ["n"],
        "additionalProperties": False,
    }
    out = json_schema_to_gemini(schema)
    assert out == {
        "type": "OBJECT",
        "properties": {
            "n": {"type": "INTEGER", "minimum": 1, "maximum": 5},
            "x": {"type": "STRING"},
        },
        "required": ["n"],
    }


# ── Faster-Whisper ──────────────────────────────────────────


class _FakeWhisperModel:
    def __init__(self, segments=None, error=None):
        self._segments = segments or []
        self._error = error
        self.calls = []

    def transcribe(self, samples, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return iter(self._segments), SimpleNamespace(language="pt", language_probability=1.0)


def test_faster_whisper_transcribe_success():
    provider = FasterWhisperSTTProvider(model="base")
    provider._available = True
    provider._model = _FakeWhisperModel(
        segments=[SimpleNamespace(text=" Quero um botijão", avg_logprob=-0.1), SimpleNamespace(text=" de gás", avg_logprob=-0.2)]
    )
    pcm = np.zeros(16000, dtype="<i2").tobytes()
    res = provider.transcribe(wav_from_pcm16(pcm, 16000), mime_type="audio/wav", language="pt-BR")
    assert res.is_valid
    assert res.text == "Quero um botijão de gás"
    assert res.provider == "faster-whisper-base"
    assert res.confidence == pytest.approx(float(np.exp(-0.15)), rel=1e-3)
    assert res.duration_seconds == 1.0
    assert provider._model.calls[0]["language"] == "pt"
    assert provider._model.calls[0]["beam_size"] == 1


def test_faster_whisper_errors_are_controlled(monkeypatch):
    provider = FasterWhisperSTTProvider()
    assert provider.transcribe(b"").error == "AUDIO_EMPTY"

    monkeypatch.setattr("importlib.util.find_spec", lambda _name: None)
    provider._available = None
    assert provider.health_check() is False
    assert provider.transcribe(b"audio").error == "STT_UNAVAILABLE"

    pod = FasterWhisperSTTProvider()
    pod._available = True
    pod._model = _FakeWhisperModel(error=RuntimeError("boom"))
    res = pod.transcribe(wav_from_pcm16(b"\x00\x00" * 100, 16000), mime_type="audio/wav")
    assert res.error == "STT_ERROR:RuntimeError"

    empty = FasterWhisperSTTProvider()
    empty._available = True
    empty._model = _FakeWhisperModel(segments=[])
    res2 = empty.transcribe(wav_from_pcm16(b"\x00\x00" * 100, 16000), mime_type="audio/wav")
    assert res2.error == "STT_EMPTY_TRANSCRIPT"
    assert not res2.is_valid


# ── Piper local in-process ──────────────────────────────────


class _FakePiperChunk:
    def __init__(self, data: bytes):
        self.audio_int16_bytes = data


class _FakePiperVoice:
    def __init__(self, chunks):
        self._chunks = chunks
        self.texts = []

    def synthesize(self, text, syn_config=None):
        self.texts.append((text, syn_config))
        for c in self._chunks:
            yield _FakePiperChunk(c)


def test_piper_local_success_and_wav(monkeypatch):
    monkeypatch.setitem(sys.modules, "piper", SimpleNamespace(SynthesisConfig=lambda **kw: kw))
    provider = PiperLocalTTSProvider(voice="pt_BR-faber-medium", models_dir="/models")
    provider._available = True
    provider._sample_rate = 22050
    provider._engine = _FakePiperVoice([b"\x01\x00" * 11025, b"\x02\x00" * 11025])
    res = provider.synthesize("Olá, aqui é o GasFlow.")
    assert res.is_valid
    assert res.provider == "piper-local-pt_BR-faber-medium"
    assert res.mime_type == "audio/wav"
    assert res.duration_seconds == pytest.approx(1.0, rel=1e-3)
    with wave.open(io.BytesIO(res.audio_bytes), "rb") as w:
        assert w.getframerate() == 22050
        assert w.getnframes() == 22050


def test_piper_local_errors(monkeypatch):
    provider = PiperLocalTTSProvider(models_dir="/nao/existe")
    assert provider.synthesize("  ").error == "TTS_EMPTY_TEXT"
    monkeypatch.setattr("importlib.util.find_spec", lambda _name: None)
    provider._available = None
    assert provider.health_check() is False
    assert provider.synthesize("oi").error == "TTS_UNAVAILABLE"

    monkeypatch.setitem(sys.modules, "piper", SimpleNamespace(SynthesisConfig=lambda **kw: kw))
    bad = PiperLocalTTSProvider()
    bad._available = True

    class _Boom:
        def synthesize(self, text, syn_config=None):
            raise RuntimeError("onnx failure")

    bad._engine = _Boom()
    res = bad.synthesize("oi")
    assert res.error == "TTS_ERROR:RuntimeError"
    assert not res.is_valid

    empty = PiperLocalTTSProvider()
    empty._available = True
    empty._engine = _FakePiperVoice([])
    assert empty.synthesize("oi").error == "TTS_ERROR:no_audio"


# ── Kokoro ──────────────────────────────────────────────────


class _FakeKokoro:
    def __init__(self, samples=None, error=None):
        self._samples = samples
        self._error = error
        self.calls = []

    def create(self, text, **kwargs):
        self.calls.append((text, kwargs))
        if self._error:
            raise self._error
        return self._samples, 24000


def test_kokoro_success_ptbr_lang_and_wav():
    provider = KokoroTTSProvider(voice="pf_dora")
    provider._available = True
    provider._engine = _FakeKokoro(np.zeros(24000, dtype=np.float32))
    res = provider.synthesize("Olá, tudo bem?", language="pt-BR")
    assert res.is_valid
    assert res.provider == "kokoro-pf_dora"
    assert res.mime_type == "audio/wav"
    assert res.duration_seconds == pytest.approx(1.0, rel=1e-3)
    assert provider._engine.calls[0][1]["lang"] == "pt-br"
    assert provider._engine.calls[0][1]["voice"] == "pf_dora"
    with wave.open(io.BytesIO(res.audio_bytes), "rb") as w:
        assert w.getframerate() == 24000
    assert KokoroTTSProvider._lang_code("en-US") == "en-us"
    assert KokoroTTSProvider._lang_code("es-ES") == "es"


def test_kokoro_errors_and_health(monkeypatch):
    provider = KokoroTTSProvider(model_path="/nao/existe.onnx", voices_path="/nao/existe.bin")
    assert provider.synthesize("").error == "TTS_EMPTY_TEXT"
    assert provider.health_check() is False
    assert provider.synthesize("oi").error == "TTS_UNAVAILABLE"

    bad = KokoroTTSProvider()
    bad._available = True
    bad._engine = _FakeKokoro(error=RuntimeError("onnx"))
    res = bad.synthesize("oi")
    assert res.error == "TTS_ERROR:RuntimeError"

    empty = KokoroTTSProvider()
    empty._available = True
    empty._engine = _FakeKokoro(np.zeros(0, dtype=np.float32))
    res2 = empty.synthesize("oi")
    assert res2 == SpeechResult(error="TTS_ERROR:no_audio", provider="kokoro-pf_dora")
