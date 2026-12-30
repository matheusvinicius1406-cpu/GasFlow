"""Kokoro-82M TTS local (ONNX) — implementa TextToSpeechProvider.

- Modelo Apache-2.0 (hexgrad/Kokoro-82M), executado localmente via
  ``kokoro-onnx`` + ONNX Runtime (CPU; sem GPU/CUDA).
- Vozes pt-BR: ``pf_dora`` (feminina), ``pm_alex`` e ``pm_santa`` (masculinas).
- Saída: PCM16 mono 24 kHz em WAV.
- Medido nesta máquina (i3-10110U, 2C/4T): RTF ~1,25–2,08 — mais lento que
  tempo real em CPU; adequado apenas se houver CPU mais forte/GPU. O provider
  permanece funcional e é avaliado no benchmark.
"""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from typing import Any, Optional

from app.domain.audio.provider import SpeechResult, TextToSpeechProvider
from app.infrastructure.audio.pcm import wav_from_pcm16


class KokoroTTSProvider(TextToSpeechProvider):
    def __init__(
        self,
        *,
        model_path: str = "/models/kokoro/kokoro-v1.0.onnx",
        voices_path: str = "/models/kokoro/voices-v1.0.bin",
        voice: str = "pf_dora",
        speed: float = 1.0,
    ) -> None:
        self._model_path = Path(model_path)
        self._voices_path = Path(voices_path)
        self._voice = voice
        self._speed = speed
        self._engine: Any = None
        self._lock = threading.Lock()
        self._available: Optional[bool] = None

    @property
    def provider_name(self) -> str:
        return f"kokoro-{self._voice}"

    def health_check(self) -> bool:
        if self._available is not None:
            return self._available
        self._available = (
            importlib.util.find_spec("kokoro_onnx") is not None
            and self._model_path.is_file()
            and self._voices_path.is_file()
        )
        return self._available

    def _load_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._lock:
            if self._engine is None:
                from kokoro_onnx import Kokoro

                self._engine = Kokoro(str(self._model_path), str(self._voices_path))
        return self._engine

    @staticmethod
    def _lang_code(language: str) -> str:
        low = (language or "pt-BR").lower()
        if low.startswith("pt"):
            return "pt-br"
        if low.startswith("en"):
            return "en-us"
        if low.startswith("es"):
            return "es"
        if low.startswith("fr"):
            return "fr-fr"
        return "en-us"

    def synthesize(self, text: str, language: str = "pt-BR") -> SpeechResult:
        if not text or not text.strip():
            return SpeechResult(error="TTS_EMPTY_TEXT", provider=self.provider_name)
        if not self.health_check():
            return SpeechResult(error="TTS_UNAVAILABLE", provider=self.provider_name)

        try:
            with self._lock:
                engine = self._load_engine()
                samples, sample_rate = engine.create(
                    text,
                    voice=self._voice,
                    speed=float(self._speed),
                    lang=self._lang_code(language),
                )
            import numpy as np

            pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        except Exception as exc:
            return SpeechResult(error=f"TTS_ERROR:{type(exc).__name__}", provider=self.provider_name)

        if not pcm:
            return SpeechResult(error="TTS_ERROR:no_audio", provider=self.provider_name)
        wav = wav_from_pcm16(pcm, int(sample_rate))
        return SpeechResult(
            audio_bytes=wav,
            mime_type="audio/wav",
            duration_seconds=float(len(pcm)) / 2.0 / float(sample_rate),
            provider=self.provider_name,
        )
