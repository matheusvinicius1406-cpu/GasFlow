"""Piper TTS local in-process — implementa TextToSpeechProvider.

Diferente do ``PiperTTSProvider`` (CLI por chamada), carrega o modelo ONNX uma
única vez e sintetiza no processo do backend: na medição em CPU de 2 núcleos
o RTF caiu de ~0,4–0,7 (CLI) para ~0,19 (in-process).

- Engine Piper: MIT. Voz ``pt_BR-faber-medium``: model card declara dataset CC0.
- Dependência opcional (``pip install piper-tts``) + arquivo ONNX da voz.
- Ausente → ``TTS_UNAVAILABLE`` (fail-closed, sem fallback pago).
"""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from typing import Any, Optional

from app.domain.audio.provider import SpeechResult, TextToSpeechProvider
from app.infrastructure.audio.pcm import wav_from_pcm16


class PiperLocalTTSProvider(TextToSpeechProvider):
    def __init__(
        self,
        voice: str = "pt_BR-faber-medium",
        *,
        models_dir: str = "/models",
        model_path: Optional[str] = None,
        length_scale: float = 1.0,
    ) -> None:
        self._voice = voice
        self._model_path = Path(model_path) if model_path else Path(models_dir.rstrip("/\\")) / f"{voice}.onnx"
        self._length_scale = length_scale
        self._engine: Any = None
        self._sample_rate: int = 22050
        self._lock = threading.Lock()
        self._available: Optional[bool] = None

    @property
    def provider_name(self) -> str:
        return f"piper-local-{self._voice}"

    def health_check(self) -> bool:
        if self._available is not None:
            return self._available
        self._available = importlib.util.find_spec("piper") is not None and self._model_path.is_file()
        return self._available

    def _load_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._lock:
            if self._engine is None:
                from piper import PiperVoice

                voice = PiperVoice.load(str(self._model_path))
                self._sample_rate = int(getattr(voice.config, "sample_rate", 22050))
                self._engine = voice
        return self._engine

    def synthesize(self, text: str, language: str = "pt-BR") -> SpeechResult:  # noqa: ARG002
        if not text or not text.strip():
            return SpeechResult(error="TTS_EMPTY_TEXT", provider=self.provider_name)
        if not self.health_check():
            return SpeechResult(error="TTS_UNAVAILABLE", provider=self.provider_name)

        try:
            with self._lock:
                engine = self._load_engine()
                from piper import SynthesisConfig

                cfg = SynthesisConfig(
                    volume=1.0,
                    length_scale=self._length_scale,
                    noise_scale=0.667,
                    noise_w_scale=0.8,
                    normalize_audio=True,
                )
                chunks = [chunk.audio_int16_bytes for chunk in engine.synthesize(text, syn_config=cfg)]
                sample_rate = self._sample_rate
        except Exception as exc:
            return SpeechResult(error=f"TTS_ERROR:{type(exc).__name__}", provider=self.provider_name)

        pcm = b"".join(chunks)
        if not pcm:
            return SpeechResult(error="TTS_ERROR:no_audio", provider=self.provider_name)
        wav = wav_from_pcm16(pcm, sample_rate)
        return SpeechResult(
            audio_bytes=wav,
            mime_type="audio/wav",
            duration_seconds=float(len(pcm)) / 2.0 / float(sample_rate),
            provider=self.provider_name,
        )
