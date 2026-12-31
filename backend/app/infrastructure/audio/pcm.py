"""Utilitários de áudio PCM/WAV compartilhados pelos providers de voz.

Formatos canônicos:
- ``pcm16``: signed 16-bit little-endian, mono, 16 kHz (entrada dos modelos
  Whisper/Gemini Live e do pipeline local).
- ``wav``: container RIFF com cabeçalho padrão, sem compressão.

A decodificação de formatos arbitrários (ogg/opus/mp3/aac/wav em outra taxa)
usa o binário ``ffmpeg`` via pipe — sem dependência Python nativa e sem enviar
áudio para fora da máquina.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import wave

TARGET_SAMPLE_RATE = 16000

_FFMPEG_ERROR = "AUDIO_DECODE_FAILED"


class AudioDecodeError(Exception):
    """Falha controlada ao decodificar/converter áudio."""


def wav_from_pcm16(pcm: bytes, sample_rate: int) -> bytes:
    """Empacota PCM16 mono em um WAV canônico."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _try_parse_wav_pcm16(audio_bytes: bytes) -> tuple[int, bytes] | None:
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as w:
            if w.getcomptype() != "NONE" or w.getsampwidth() != 2:
                return None
            channels = w.getnchannels()
            rate = w.getframerate()
            frames = w.readframes(w.getnframes())
            if channels == 1:
                return rate, frames
            # downmix simples para mono (média dos canais)
            import numpy as np

            arr = np.frombuffer(frames, dtype="<i2").astype(np.int32)
            if len(arr) % channels:
                arr = arr[: len(arr) - (len(arr) % channels)]
            mono = (arr.reshape(-1, channels).mean(axis=1)).astype("<i2")
            return rate, mono.tobytes()
    except (wave.Error, EOFError, ValueError):
        return None


def decode_audio_to_pcm16(  # noqa: C901
    audio_bytes: bytes,
    *,
    mime_type: str = "audio/wav",
    sample_rate: int = TARGET_SAMPLE_RATE,
    ffmpeg: str = "ffmpeg",
    timeout: float = 30.0,
) -> bytes:
    """Converte áudio (wav/ogg/mp3/aac ou PCM cru) em PCM16 mono na taxa alvo.

    Levanta ``AudioDecodeError`` em qualquer falha, sem fallback para serviços
    externos.
    """
    if not audio_bytes:
        raise AudioDecodeError("AUDIO_EMPTY")

    lower_mime = (mime_type or "").lower()
    # WAV já no formato canônico: caminho rápido sem subprocesso.
    if audio_bytes[:4] == b"RIFF":
        parsed = _try_parse_wav_pcm16(audio_bytes)
        if parsed is not None:
            rate, frames = parsed
            if rate == sample_rate:
                return frames
        # WAV em outra taxa/formato: segue para o ffmpeg.

    # PCM cru já na taxa alvo (ex.: stream do navegador/telefonia).
    if "pcm" in lower_mime and ("rate=16000" in lower_mime or f"rate={sample_rate}" in lower_mime):
        if len(audio_bytes) % 2:
            audio_bytes = audio_bytes[:-1]
        return audio_bytes

    exe = shutil.which(ffmpeg)
    if not exe:
        raise AudioDecodeError(_FFMPEG_ERROR)
    cmd = [
        exe,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        "pipe:0",
        "-f",
        "s16le",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "pipe:1",
    ]
    try:
        result = subprocess.run(cmd, input=audio_bytes, capture_output=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise AudioDecodeError(f"{_FFMPEG_ERROR}:{type(exc).__name__}") from exc
    if result.returncode != 0 or not result.stdout:
        raise AudioDecodeError(_FFMPEG_ERROR)
    out = result.stdout
    if len(out) % 2:
        out = out[:-1]
    return out
