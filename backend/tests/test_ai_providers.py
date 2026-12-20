"""Testes determinísticos das fábricas de IA/áudio (sem Ollama).

Não dependem de Ollama/Whisper/Piper reais: transporte HTTP e subprocess
são stubados. Validam o contrato de domínio (LLMProvider/STT/TTS) e a
resolução por settings (AI_PROVIDER / STT_PROVIDER / TTS_PROVIDER).

Ollama foi removido da operação: a factory LLM só conhece multi/openrouter/
openai/hf/mock e degrada para NullProvider em qualquer valor desconhecido.
"""

from app.core.config import settings
from app.domain.ai.provider import LLMMessage, LLMRole
from app.infrastructure.ai.factory import get_llm_provider
from app.infrastructure.ai.null_provider import NullProvider
from app.infrastructure.ai.openai_provider import OpenAIProvider
from app.infrastructure.audio.factory import get_stt_provider, get_tts_provider
from app.infrastructure.audio.mock_providers import MockSTTProvider, MockTTSProvider
from app.infrastructure.audio.piper_provider import PiperTTSProvider
from app.infrastructure.audio.whisper_provider import WhisperSTTProvider


# ── Factory LLM ─────────────────────────────────────────────


def test_factory_default_is_multi_and_fails_closed_without_keys():
    """Default seguro: sem chave elegível, responde AI_NO_FREE_PROVIDER sem rede."""
    from app.application.ai.multi_provider import MultiProviderOrchestrator

    assert settings.ai_provider == "multi"
    provider = get_llm_provider()
    assert isinstance(provider, MultiProviderOrchestrator)
    result = provider.generate([LLMMessage(role=LLMRole.USER, content="oi")])
    assert result.error == "AI_NO_FREE_PROVIDER"


def test_factory_legacy_ollama_is_not_available(monkeypatch):
    """Ollama foi removido: o valor legado não monta provider algum."""
    monkeypatch.setattr(settings, "ai_provider", "ollama")
    assert isinstance(get_llm_provider(), NullProvider)


def test_factory_openai(monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "openai")
    # OpenAI só é construído com opt-in explícito para providers pagos.
    monkeypatch.setattr(settings, "ai_zero_cost_only", False)
    monkeypatch.setattr(settings, "ai_allow_paid_models", True)
    provider = get_llm_provider()
    assert isinstance(provider, OpenAIProvider)


def test_factory_unknown_falls_back_to_null(monkeypatch):
    """Item 3/cenário B: provider desconhecido degrada (fail-safe), não
    cai no mock — mock é dev/testes explícitos, nunca default silencioso
    em produção."""
    monkeypatch.setattr(settings, "ai_provider", "xpto")
    assert isinstance(get_llm_provider(), NullProvider)


# ── Factory áudio ───────────────────────────────────────────


def test_audio_factories_default_are_mock():
    assert isinstance(get_stt_provider(), MockSTTProvider)
    assert isinstance(get_tts_provider(), MockTTSProvider)


def test_audio_factories_select_real(monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "whisper")
    monkeypatch.setattr(settings, "tts_provider", "piper")
    stt = get_stt_provider()
    tts = get_tts_provider()
    assert isinstance(stt, WhisperSTTProvider)
    assert isinstance(tts, PiperTTSProvider)
    assert stt._model == settings.whisper_model
    assert tts._voice == settings.piper_voice


# ── Whisper / Piper (health e caminhos de erro, subprocess stubado) ──


def test_whisper_health_check_false_when_binary_missing(monkeypatch):
    import subprocess

    def _raise(*args, **kwargs):
        raise FileNotFoundError("whisper not found")

    monkeypatch.setattr(subprocess, "run", _raise)
    provider = WhisperSTTProvider()
    assert provider.health_check() is False
    # transcribe com provider indisponível → erro controlado, sem exceção
    result = provider.transcribe(b"fake-audio", language="pt-BR")
    assert result.error == "STT_UNAVAILABLE"


def test_whisper_transcribe_empty_audio(monkeypatch):
    monkeypatch.setattr(settings, "stt_provider", "mock")  # não toca binário
    provider = WhisperSTTProvider()
    provider._available = False  # garante short-circuit no health
    result = provider.transcribe(b"", language="pt-BR")
    assert result.error == "AUDIO_EMPTY"


def test_piper_synthesize_empty_text():
    provider = PiperTTSProvider()
    result = provider.synthesize("")
    assert result.error == "TTS_EMPTY_TEXT"
    assert not result.is_valid


def test_piper_health_check_false_when_binary_missing(monkeypatch):
    import subprocess

    def _raise(*args, **kwargs):
        raise FileNotFoundError("piper not found")

    monkeypatch.setattr(subprocess, "run", _raise)
    provider = PiperTTSProvider()
    assert provider.health_check() is False


def test_piper_synthesize_error_path(monkeypatch):
    import subprocess

    class _Result:
        returncode = 1
        stderr = b"piper exploded"

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Result())
    provider = PiperTTSProvider()
    provider._available = True  # simula binário presente
    result = provider.synthesize("Olá")
    assert result.error == "TTS_ERROR:nonzero_exit"
    assert not result.is_valid
