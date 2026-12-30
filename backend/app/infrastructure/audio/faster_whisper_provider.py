"""Faster-Whisper STT local (CPU) — implementa SpeechToTextProvider.

- 100% local: o áudio não sai da máquina.
- Dependência opcional (``pip install faster-whisper``). Ausente → o provider
  responde ``STT_UNAVAILABLE`` (fail-closed, nunca cai em provedor pago).
- Decodificação via ``ffmpeg`` (pipe) ou WAV PCM16 direto; evita o PyAV
  embutido do faster-whisper, que quebrou em versões recentes do PyAV.
- Modelo carregado uma única vez e reutilizado entre chamadas (thread-safe).
"""

from __future__ import annotations

import importlib.util
import math
import shutil
import threading
from typing import Any, Optional

import numpy as np

from app.domain.audio.provider import SpeechToTextProvider, TranscriptionResult
from app.infrastructure.audio.pcm import AudioDecodeError, decode_audio_to_pcm16

_TARGET_RATE = 16000


class FasterWhisperSTTProvider(SpeechToTextProvider):
    def __init__(
        self,
        model: str = "base",
        *,
        compute_type: str = "int8",
        cpu_threads: int = 2,
        ffmpeg: str = "ffmpeg",
    ) -> None:
        self._model_name = model
        self._compute_type = compute_type
        self._cpu_threads = max(1, int(cpu_threads))
        self._ffmpeg = ffmpeg
        self._model: Any = None
        self._lock = threading.Lock()
        self._available: Optional[bool] = None

    @property
    def provider_name(self) -> str:
        return f"faster-whisper-{self._model_name}"

    def health_check(self) -> bool:
        if self._available is not None:
            return self._available
        has_lib = importlib.util.find_spec("faster_whisper") is not None
        has_ffmpeg = shutil.which(self._ffmpeg) is not None
        self._available = has_lib and has_ffmpeg
        return self._available

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self._model_name,
                    device="cpu",
                    compute_type=self._compute_type,
                    cpu_threads=self._cpu_threads,
                )
        return self._model

    def transcribe(  # noqa: C901
        self, audio_bytes: bytes, mime_type: str = "audio/ogg", language: str = "pt-BR"
    ) -> TranscriptionResult:
        if not audio_bytes:
            return TranscriptionResult(text="", error="AUDIO_EMPTY", language=language, provider=self.provider_name)
        if not self.health_check():
            return TranscriptionResult(text="", error="STT_UNAVAILABLE", language=language, provider=self.provider_name)

        try:
            pcm16 = decode_audio_to_pcm16(audio_bytes, mime_type=mime_type, sample_rate=_TARGET_RATE, ffmpeg=self._ffmpeg)
        except AudioDecodeError:
            return TranscriptionResult(
                text="", error="STT_AUDIO_DECODE_FAILED", language=language, provider=self.provider_name
            )
        if not pcm16:
            return TranscriptionResult(text="", error="AUDIO_EMPTY", language=language, provider=self.provider_name)

        samples = np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0
        duration = float(len(samples)) / _TARGET_RATE
        lang = (language or "pt-BR").split("-")[0].lower() or "pt"

        try:
            model = self._load_model()
            segments, _info = model.transcribe(
                samples,
                language=lang,
                beam_size=1,
                vad_filter=False,
                condition_on_previous_text=False,
            )
            texts: list[str] = []
            logprobs: list[float] = []
            for seg in segments:
                text = (getattr(seg, "text", "") or "").strip()
                if text:
                    texts.append(text)
                avg_logprob = getattr(seg, "avg_logprob", None)
                if isinstance(avg_logprob, (int, float)):
                    logprobs.append(float(avg_logprob))
        except Exception as exc:  # biblioteca nativa pode lançar exceções variadas
            return TranscriptionResult(
                text="",
                error=f"STT_ERROR:{type(exc).__name__}",
                language=language,
                provider=self.provider_name,
            )

        full_text = " ".join(texts).strip()
        if not full_text:
            return TranscriptionResult(
                text="",
                confidence=0.0,
                language=language,
                duration_seconds=duration,
                provider=self.provider_name,
                error="STT_EMPTY_TRANSCRIPT",
            )
        confidence = 0.0
        if logprobs:
            mean_lp = sum(logprobs) / len(logprobs)
            confidence = max(0.0, min(1.0, math.exp(mean_lp)))
        return TranscriptionResult(
            text=full_text,
            confidence=confidence,
            language=language,
            duration_seconds=duration,
            provider=self.provider_name,
        )
