"""Factory de providers de áudio — resolve o provider ativo pelas settings.

Defaults são mock (dev/testes). Produção local:
- ``STT_PROVIDER=faster_whisper`` → Faster-Whisper local (CPU, sem nuvem).
- ``TTS_PROVIDER=piper_local`` → Piper in-process (voz pt_BR-faber-medium).
- ``TTS_PROVIDER=kokoro`` → Kokoro-82M ONNX local (Apache-2.0).
- ``STT_PROVIDER=whisper`` / ``TTS_PROVIDER=piper`` continuam sendo os CLIs.

Voz S2S em nuvem (sandbox): ``GEMINI_LIVE_ENABLED=true`` **e**
``GEMINI_LIVE_ALLOW_SANDBOX=true`` + ``GEMINI_API_KEY``. Sem os dois opt-ins
explícitos o provider é negado (fail-closed): o nível gratuito do Gemini é
``FREE_SANDBOX_ONLY`` e não pode receber áudio real de cliente.
"""

from __future__ import annotations

import logging
from typing import Optional

from app.core.config import settings
from app.domain.audio.provider import SpeechToTextProvider, TextToSpeechProvider
from app.infrastructure.audio.faster_whisper_provider import FasterWhisperSTTProvider
from app.infrastructure.audio.gemini_live_provider import GeminiLivePolicyError, GeminiLiveProvider
from app.infrastructure.audio.gemini_tools import build_voice_system_instruction, build_voice_tool_declarations
from app.infrastructure.audio.kokoro_provider import KokoroTTSProvider
from app.infrastructure.audio.mock_providers import MockSTTProvider, MockTTSProvider
from app.infrastructure.audio.piper_local_provider import PiperLocalTTSProvider
from app.infrastructure.audio.piper_provider import PiperTTSProvider
from app.infrastructure.audio.whisper_provider import WhisperSTTProvider

logger = logging.getLogger("gasflow.voice.factory")


def get_stt_provider() -> SpeechToTextProvider:
    if settings.stt_provider == "whisper":
        return WhisperSTTProvider(model=settings.whisper_model)
    if settings.stt_provider in ("faster_whisper", "faster-whisper"):
        return FasterWhisperSTTProvider(
            model=settings.faster_whisper_model,
            compute_type=settings.faster_whisper_compute_type,
            cpu_threads=settings.faster_whisper_cpu_threads,
            ffmpeg=settings.faster_whisper_ffmpeg,
        )
    return MockSTTProvider()


def get_tts_provider() -> TextToSpeechProvider:
    if settings.tts_provider == "piper":
        return PiperTTSProvider(
            voice=settings.piper_voice,
            executable=settings.piper_executable,
            models_dir=settings.piper_models_dir,
        )
    if settings.tts_provider == "piper_local":
        return PiperLocalTTSProvider(voice=settings.piper_voice, models_dir=settings.piper_models_dir)
    if settings.tts_provider == "kokoro":
        return KokoroTTSProvider(
            model_path=settings.kokoro_model_path,
            voices_path=settings.kokoro_voices_path,
            voice=settings.kokoro_voice,
            speed=settings.kokoro_speed,
        )
    return MockTTSProvider()


def get_realtime_voice_provider() -> Optional[GeminiLiveProvider]:
    """Resolve o provider S2S de voz — somente sandbox com opt-in duplo."""
    if not settings.gemini_live_enabled:
        return None
    if not settings.gemini_live_allow_sandbox:
        logger.warning("voice.realtime.blocked reason=SANDBOX_OPT_IN_REQUIRED")
        return None
    if not settings.gemini_api_key:
        logger.warning("voice.realtime.blocked reason=MISSING_API_KEY")
        return None
    try:
        declarations = build_voice_tool_declarations()
        tools = [{"functionDeclarations": declarations}] if declarations else None
        return GeminiLiveProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_live_model,
            voice=settings.gemini_live_voice,
            language_code=settings.gemini_live_language_code,
            system_instruction=build_voice_system_instruction(),
            tools=tools,
            allow_sandbox=settings.gemini_live_allow_sandbox,
            ws_url=settings.gemini_live_ws_url,
            timeout_seconds=settings.gemini_live_timeout_seconds,
            manual_activity=settings.gemini_live_manual_activity,
        )
    except GeminiLivePolicyError as exc:
        logger.warning("voice.realtime.blocked reason=%s", exc.code)
        return None
