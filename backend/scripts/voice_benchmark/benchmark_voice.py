"""Benchmark de voz do GasFlow (pt-BR) — dados sintéticos apenas.

Modos:
  local         Faster-Whisper (CPU) + Piper in-process (e Kokoro opcional)
                sobre os fixtures sintéticos de tests/fixtures/audio/pt_br.
  gemini        Gemini Live API (BidiGenerateContent) com streaming PACED
                (tempo real) de um fixture sintético; mede setup, latência até
                o primeiro áudio, RTF, transcrições. Exige GEMINI_API_KEY.
  gemini-tool   Gemini Live com functionDeclarations reais do VOICE_AGENT e
                handler que registra a chamada; mede tool calling real.
  gemini-interrupt  Gemini Live: inicia resposta longa e envia áudio sintético
                durante a fala para verificar evento ``interrupted`` real.

Uso (dependências locais em venv separado):
  python scripts/voice_benchmark/benchmark_voice.py local \
      --piper-models-dir C:/.../piper-voices \
      --output results/local_benchmark.json
  python scripts/voice_benchmark/benchmark_voice.py gemini \
      --model gemini-live-1 --fixture preco_botijao --paced \
      --output results/gemini_live_benchmark.json
  python scripts/voice_benchmark/benchmark_voice.py gemini-tool ...

O script NUNCA imprime nem grava a chave de API. Usa somente áudio sintético.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

FIXTURES_DIR = BACKEND / "tests" / "fixtures" / "audio" / "pt_br"


def load_env_file(path: Path) -> None:
    """Carrega .env sem sobrescrever variáveis já definidas no ambiente."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def read_wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return float(w.getnframes()) / float(w.getframerate())


def read_wav_pcm16(path: Path) -> Tuple[bytes, int]:
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1, "fixture deve ser PCM16 mono"
        return w.readframes(w.getnframes()), w.getframerate()


def normalize_words(text: str) -> List[str]:
    text = text.lower()
    text = re.sub(r"[^a-zà-öø-ÿ0-9\s]", " ", text)
    return [w for w in text.split() if w]


def word_error_rate(reference: str, hypothesis: str) -> Dict[str, Any]:
    ref = normalize_words(reference)
    hyp = normalize_words(hypothesis)
    n, m = len(ref), len(hyp)
    if n == 0:
        return {"wer": 0.0 if m == 0 else 1.0, "ref_words": 0, "hyp_words": m, "edits": m}
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        cur = [i] + [0] * m
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    edits = prev[m]
    return {
        "wer": round(edits / n, 4),
        "ref_words": n,
        "hyp_words": m,
        "edits": edits,
    }


def _safe_result_path(raw: Optional[str]) -> Optional[Path]:
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write_json(path: Optional[Path], payload: Dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if path is not None:
        path.write_text(text + "\n", encoding="utf-8")
    print(text)


# ── Local: Faster-Whisper + Piper + Kokoro ────────────────────────────────


def run_local(args: argparse.Namespace) -> Dict[str, Any]:  # noqa: C901
    from app.infrastructure.audio.faster_whisper_provider import FasterWhisperSTTProvider
    from app.infrastructure.audio.piper_local_provider import PiperLocalTTSProvider

    fixtures = json.loads((FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
    result: Dict[str, Any] = {
        "mode": "local",
        "engine": "cpu",
        "synthetic_only": True,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "whisper_model": args.whisper_model,
        "piper_voice": args.piper_voice,
    }

    # ── STT ──
    stt = FasterWhisperSTTProvider(
        model=args.whisper_model,
        compute_type=args.compute_type,
        cpu_threads=args.cpu_threads,
    )
    stt_available = stt.health_check()
    result["stt"] = {"provider": stt.provider_name, "available": stt_available, "fixtures": []}
    if stt_available:
        t0 = time.perf_counter()
        stt._load_model()  # noqa: SLF001 — medição explícita de cold load
        stt_cold_load = time.perf_counter() - t0
        result["stt"]["model_load_s"] = round(stt_cold_load, 3)
        # warm-up (primeira inferência inicializa kernels)
        first = fixtures[0]
        wav_bytes = (FIXTURES_DIR / first["file"]).read_bytes()
        t_warm = time.perf_counter()
        stt.transcribe(wav_bytes, mime_type="audio/wav", language="pt-BR")
        result["stt"]["warmup_s"] = round(time.perf_counter() - t_warm, 3)

        latencies: List[float] = []
        rtfs: List[float] = []
        total_audio = 0.0
        for fx in fixtures:
            path = FIXTURES_DIR / fx["file"]
            wav_bytes = path.read_bytes()
            duration = read_wav_duration(path)
            t0 = time.perf_counter()
            res = stt.transcribe(wav_bytes, mime_type="audio/wav", language="pt-BR")
            latency = time.perf_counter() - t0
            rtf = latency / duration if duration > 0 else 0.0
            latencies.append(latency)
            rtfs.append(rtf)
            total_audio += duration
            entry = {
                "id": fx["id"],
                "audio_seconds": round(duration, 3),
                "latency_s": round(latency, 3),
                "rtf": round(rtf, 3),
                "transcript": res.text,
                "reference": fx["text"],
                "error": res.error,
                "confidence": round(float(res.confidence), 4) if res.confidence is not None else None,
                **word_error_rate(fx["text"], res.text),
            }
            result["stt"]["fixtures"].append(entry)
        result["stt"]["summary"] = {
            "fixtures": len(fixtures),
            "total_audio_seconds": round(total_audio, 3),
            "avg_latency_s": round(sum(latencies) / len(latencies), 3),
            "max_latency_s": round(max(latencies), 3),
            "avg_rtf": round(sum(rtfs) / len(rtfs), 3),
            "avg_wer": round(sum(e["wer"] for e in result["stt"]["fixtures"]) / len(fixtures), 4),
        }

    # ── Piper in-process ──
    piper = PiperLocalTTSProvider(
        voice=args.piper_voice,
        models_dir=args.piper_models_dir,
        model_path=args.piper_model_path,
    )
    piper_available = piper.health_check()
    result["tts_piper_local"] = {"provider": piper.provider_name, "available": piper_available, "texts": []}
    piper_outputs: List[Tuple[str, bytes, float]] = []
    if piper_available:
        t0 = time.perf_counter()
        piper._load_engine()  # noqa: SLF001
        result["tts_piper_local"]["model_load_s"] = round(time.perf_counter() - t0, 3)
        # warm-up
        t_warm = time.perf_counter()
        piper.synthesize("Olá, aqui é do GasFlow.")
        result["tts_piper_local"]["warmup_s"] = round(time.perf_counter() - t_warm, 3)

        texts = [
            ("curto", "Olá! Aqui é o atendimento do GasFlow."),
            (
                "medio",
                "O botijão de treze quilos custa cem reais, e a entrega é grátis até dois quilômetros do depósito.",
            ),
            (
                "longo",
                "Entendi o seu pedido: um botijão de gás de treze quilos para a rua das flores, número cento e vinte, "
                "no bairro centro. Posso confirmar o endereço e o horário de entrega antes de registrar a solicitação?",
            ),
        ]
        latencies = []
        rtfs = []
        for name, text in texts:
            t0 = time.perf_counter()
            res = piper.synthesize(text, language="pt-BR")
            latency = time.perf_counter() - t0
            result["tts_piper_local"]["texts"].append(
                {
                    "name": name,
                    "chars": len(text),
                    "latency_s": round(latency, 3),
                    "audio_seconds": round(float(res.duration_seconds or 0.0), 3),
                    "rtf": round(latency / float(res.duration_seconds), 3) if res.duration_seconds else None,
                    "audio_bytes": len(res.audio_bytes or b""),
                    "error": res.error,
                }
            )
            if res.audio_bytes:
                latencies.append(latency)
                rtfs.append(latency / float(res.duration_seconds))
                piper_outputs.append((text, res.audio_bytes, float(res.duration_seconds)))
        result["tts_piper_local"]["summary"] = {
            "texts": len(texts),
            "avg_latency_s": round(sum(latencies) / len(latencies), 3) if latencies else None,
            "avg_rtf": round(sum(rtfs) / len(rtfs), 3) if rtfs else None,
        }

    # ── Roundtrip Piper → Faster-Whisper ──
    result["roundtrip"] = {"tts_provider": piper.provider_name, "stt_provider": stt.provider_name, "cases": []}
    if piper_available and stt_available and piper_outputs:
        rt_tts_rtf = []
        rt_stt_rtf = []
        for text, wav, duration in piper_outputs:
            t0 = time.perf_counter()
            piper.synthesize(text, language="pt-BR")
            tts_s = time.perf_counter() - t0
            t1 = time.perf_counter()
            stt_res = stt.transcribe(wav, mime_type="audio/wav", language="pt-BR")
            stt_s = time.perf_counter() - t1
            entry = {
                "reference": text,
                "synthesized_audio_seconds": round(duration, 3),
                "tts_latency_s": round(tts_s, 3),
                "stt_latency_s": round(stt_s, 3),
                "total_s": round(tts_s + stt_s, 3),
                "pipeline_rtf": round((tts_s + stt_s) / duration, 3) if duration else None,
                "transcript": stt_res.text,
                "error": stt_res.error,
                **word_error_rate(text, stt_res.text),
            }
            rt_tts_rtf.append(tts_s / duration)
            rt_stt_rtf.append(stt_s / duration)
            result["roundtrip"]["cases"].append(entry)
        result["roundtrip"]["summary"] = {
            "cases": len(result["roundtrip"]["cases"]),
            "avg_tts_rtf": round(sum(rt_tts_rtf) / len(rt_tts_rtf), 3),
            "avg_stt_rtf": round(sum(rt_stt_rtf) / len(rt_stt_rtf), 3),
            "avg_total_rtf": round(
                sum(c["total_s"] / c["synthesized_audio_seconds"] for c in result["roundtrip"]["cases"])
                / len(result["roundtrip"]["cases"]),
                3,
            ),
            "avg_wer": round(
                sum(c["wer"] for c in result["roundtrip"]["cases"]) / len(result["roundtrip"]["cases"]), 4
            ),
        }

    # ── Kokoro (opcional) ──
    if args.include_kokoro:
        from app.infrastructure.audio.kokoro_provider import KokoroTTSProvider

        kokoro = KokoroTTSProvider(
            model_path=args.kokoro_model,
            voices_path=args.kokoro_voices,
            voice=args.kokoro_voice,
        )
        k_avail = kokoro.health_check()
        result["tts_kokoro"] = {"provider": kokoro.provider_name, "available": k_avail, "texts": []}
        if k_avail:
            t0 = time.perf_counter()
            kokoro._load_engine()  # noqa: SLF001
            result["tts_kokoro"]["model_load_s"] = round(time.perf_counter() - t0, 3)
            t_warm = time.perf_counter()
            kokoro.synthesize("Olá, aqui é do GasFlow.")
            result["tts_kokoro"]["warmup_s"] = round(time.perf_counter() - t_warm, 3)
            k_texts = [
                ("curto", "Olá! Aqui é o atendimento do GasFlow."),
                (
                    "medio",
                    "O botijão de treze quilos custa cem reais, e a entrega é grátis até dois quilômetros do depósito.",
                ),
                (
                    "longo",
                    "Entendi o seu pedido: um botijão de gás de treze quilos para a rua das flores, número cento e vinte, "
                    "no bairro centro. Posso confirmar o endereço e o horário de entrega antes de registrar a solicitação?",
                ),
            ]
            k_lat = []
            k_rtf = []
            for name, text in k_texts:
                t0 = time.perf_counter()
                res = kokoro.synthesize(text, language="pt-BR")
                latency = time.perf_counter() - t0
                entry = {
                    "name": name,
                    "chars": len(text),
                    "latency_s": round(latency, 3),
                    "audio_seconds": round(float(res.duration_seconds or 0.0), 3),
                    "rtf": round(latency / float(res.duration_seconds), 3) if res.duration_seconds else None,
                    "error": res.error,
                }
                result["tts_kokoro"]["texts"].append(entry)
                if res.audio_bytes and res.duration_seconds:
                    k_lat.append(latency)
                    k_rtf.append(latency / float(res.duration_seconds))
            result["tts_kokoro"]["summary"] = {
                "texts": len(k_texts),
                "avg_latency_s": round(sum(k_lat) / len(k_lat), 3) if k_lat else None,
                "avg_rtf": round(sum(k_rtf) / len(k_rtf), 3) if k_rtf else None,
            }

    return result


# ── Gemini Live ───────────────────────────────────────────────────────────


def _gemini_key() -> str:
    load_env_file(ROOT / ".env")
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _redact_url(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"


def _make_provider(args: argparse.Namespace, *, with_tools: bool, manual_activity: bool = True) -> Any:
    from app.infrastructure.audio.gemini_live_provider import GeminiLiveProvider

    key = _gemini_key()
    if not key:
        raise SystemExit("GEMINI_API_KEY ausente; modo Gemini não executado.")
    system_instruction = (
        "Você é a atendente de voz do GasFlow, um depósito de gás no Brasil. "
        "Responda em português do Brasil, de forma curta, natural e objetiva."
    )
    tools = None
    if with_tools:
        from app.infrastructure.audio.gemini_tools import (
            build_voice_system_instruction,
            build_voice_tool_declarations,
        )

        system_instruction = build_voice_system_instruction()
        decls = build_voice_tool_declarations()
        tools = [{"functionDeclarations": decls}]
    return GeminiLiveProvider(
        api_key=key,
        model=args.model,
        voice=args.voice,
        language_code=args.language_code,
        system_instruction=system_instruction,
        tools=tools,
        allow_sandbox=True,
        timeout_seconds=args.timeout,
        ws_url=args.ws_url,
        manual_activity=manual_activity,
    )


async def _run_gemini_turn(args: argparse.Namespace, with_tools: bool) -> Dict[str, Any]:
    fixtures_dir = FIXTURES_DIR
    manifest = {x["id"]: x for x in json.loads((fixtures_dir / "manifest.json").read_text(encoding="utf-8"))}
    fixture_meta = manifest[args.fixture]
    fixture_path = fixtures_dir / fixture_meta["file"]
    pcm, rate = read_wav_pcm16(fixture_path)
    if rate != 16000:
        raise SystemExit(f"fixture deve ter 16 kHz, encontrado {rate}")
    duration = len(pcm) / 2.0 / 16000.0

    provider = _make_provider(
        args, with_tools=with_tools, manual_activity=not getattr(args, "auto_vad", False)
    )
    tool_calls: List[Dict[str, Any]] = []

    async def tool_handler(name: str, tool_args: Dict[str, Any]) -> Dict[str, Any]:
        tool_calls.append({"name": name, "args": tool_args})
        if name == "get_delivery_rules":
            return {
                "success": True,
                "data": {
                    "free_until_km": 2,
                    "delivery_fee": 10.0,
                    "same_day": True,
                    "cutoff": "18:00",
                    "source": "benchmark_stub",
                },
            }
        return {"success": True, "data": {"source": "benchmark_stub", "tool": name}, "echo_args": tool_args}

    setup_started = time.perf_counter()
    try:
        await provider.connect()
    finally:
        setup_elapsed = time.perf_counter() - setup_started

    chunk_bytes = 3200  # 100 ms @ 16 kHz PCM16
    delay = 0.1 if args.paced else 0.0
    send_started = time.perf_counter()
    for offset in range(0, len(pcm), chunk_bytes):
        await provider.send_audio(pcm[offset : offset + chunk_bytes])
        if delay:
            await asyncio.sleep(delay)
    await provider.send_audio_stream_end()
    send_elapsed = time.perf_counter() - send_started
    mark = time.perf_counter()
    result = await provider.receive_turn(tool_handler=tool_handler if with_tools else None, timeout=args.timeout)
    receive_elapsed = time.perf_counter() - mark
    await provider.close()

    entry: Dict[str, Any] = {
        "fixture": args.fixture,
        "reference": fixture_meta["text"],
        "model": args.model,
        "voice": args.voice,
        "paced": bool(args.paced),
        "vad_mode": "manual_activity" if provider._manual_activity else "automatic",  # noqa: SLF001
        "chunk_bytes": chunk_bytes,
        "chunk_delay_s": delay,
        "input_audio_seconds": round(duration, 3),
        "setup_s": round(setup_elapsed, 3),
        "send_s": round(send_elapsed, 3),
        "receive_s": round(receive_elapsed, 3),
        "first_audio_after_input_ms": result.first_audio_latency_ms,
        "total_turn_s": round(send_elapsed + receive_elapsed, 3),
        "total_latency_from_send_start_s": round(time.perf_counter() - setup_started, 3),
        "output_audio_bytes": len(result.audio_pcm_24k),
        "output_audio_seconds": round(len(result.audio_pcm_24k) / 2.0 / 24000.0, 3),
        "output_rtf": round(receive_elapsed / (len(result.audio_pcm_24k) / 2.0 / 24000.0), 3)
        if result.audio_pcm_24k
        else None,
        "input_transcription": result.transcription,
        "input_wer": word_error_rate(fixture_meta["text"], result.transcription),
        "reply_text": result.reply_text,
        "interrupted": result.interrupted,
        "tool_calls": result.tool_calls,
        "tool_results": tool_calls,
        "error": result.error,
    }

    if with_tools and not tool_calls and not result.error and args.tool_fallback:
        # Uma segunda tentativa via turno de texto (mais determinístico) para
        # verificar o protocolo de function calling real.
        await provider.connect()
        await provider.send_text(
            "Consulte as regras de entrega usando a ferramenta get_delivery_rules e responda se a entrega é grátis."
        )
        mark = time.perf_counter()
        text_result = await provider.receive_turn(tool_handler=tool_handler, timeout=args.timeout)
        receive_elapsed = time.perf_counter() - mark
        await provider.close()
        entry["text_fallback"] = {
            "receive_s": round(receive_elapsed, 3),
            "output_audio_bytes": len(text_result.audio_pcm_24k),
            "output_audio_seconds": round(len(text_result.audio_pcm_24k) / 2.0 / 24000.0, 3),
            "reply_text": text_result.reply_text,
            "interrupted": text_result.interrupted,
            "tool_calls": text_result.tool_calls,
            "tool_results": tool_calls,
            "error": text_result.error,
        }
    return entry


def run_gemini(args: argparse.Namespace) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "mode": "gemini-live",
        "provider": "Google Gemini Live API (BidiGenerateContent v1beta)",
        "classification": "FREE_SANDBOX_ONLY",
        "synthetic_only": True,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": args.model,
        "ws_endpoint": _redact_url(args.ws_url),
        "turns": [],
    }
    for idx, fixture in enumerate(args.fixture):
        if idx > 0:
            # respeita o limite de 5 RPM do nível gratuito
            time.sleep(args.between_turns)
        turn_args = argparse.Namespace(**vars(args))
        turn_args.fixture = fixture
        payload["turns"].append(asyncio.run(_run_gemini_turn(turn_args, with_tools=False)))
    return payload


def run_gemini_tool(args: argparse.Namespace) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "mode": "gemini-live-tool",
        "provider": "Google Gemini Live API (BidiGenerateContent v1beta)",
        "classification": "FREE_SANDBOX_ONLY",
        "synthetic_only": True,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": args.model,
        "note": "Handler de ferramenta é stub determinístico; allowlist/policy reais são cobertas por testes com AIOrchestrator.",
        "turn": asyncio.run(_run_gemini_turn(args, with_tools=True)),
    }
    return payload


async def _run_interrupt(args: argparse.Namespace) -> Dict[str, Any]:
    fixture_path = FIXTURES_DIR / "atendente_humano.wav"
    pcm, _rate = read_wav_pcm16(fixture_path)
    # Para testar barge-in real, usa VAD automático do servidor (streaming contínuo).
    provider = _make_provider(args, with_tools=False, manual_activity=False)
    t0 = time.perf_counter()
    await provider.connect()
    setup_s = time.perf_counter() - t0
    await provider.send_text(
        "Explique em detalhes, em pelo menos doze frases, como funciona a entrega de botijões de gás "
        "em uma cidade grande, incluindo horários, taxas e regiões atendidas."
    )
    turn_task = asyncio.create_task(provider.receive_turn(timeout=args.timeout))
    # envia fala sintética durante a resposta para tentar barge-in real
    await asyncio.sleep(args.interrupt_delay)
    send_started = time.perf_counter()
    for offset in range(0, len(pcm), 3200):
        await provider.send_audio(pcm[offset : offset + 3200])
        await asyncio.sleep(0.05)
    await provider.send_audio_stream_end()
    send_s = time.perf_counter() - send_started
    result = await turn_task
    await provider.close()
    return {
        "setup_s": round(setup_s, 3),
        "barge_in_send_s": round(send_s, 3),
        "interrupt_delay_s": args.interrupt_delay,
        "interrupted_event_received": bool(result.interrupted),
        "reply_text": result.reply_text,
        "input_transcription": result.transcription,
        "output_audio_bytes": len(result.audio_pcm_24k),
        "error": result.error,
        "note": "Evento interrupted depende de VAD do servidor; resultado reportado como medido.",
    }


def run_gemini_interrupt(args: argparse.Namespace) -> Dict[str, Any]:
    return {
        "mode": "gemini-live-interrupt",
        "provider": "Google Gemini Live API (BidiGenerateContent v1beta)",
        "classification": "FREE_SANDBOX_ONLY",
        "synthetic_only": True,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": args.model,
        "result": asyncio.run(_run_interrupt(args)),
    }


# ── CLI ───────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Benchmark de voz pt-BR do GasFlow (dados sintéticos)")
    sub = parser.add_subparsers(dest="mode", required=True)

    p_local = sub.add_parser("local", help="Faster-Whisper + Piper (+ Kokoro opcional)")
    p_local.add_argument("--whisper-model", default="base")
    p_local.add_argument("--compute-type", default="int8")
    p_local.add_argument("--cpu-threads", type=int, default=2)
    p_local.add_argument("--piper-voice", default="pt_BR-faber-medium")
    p_local.add_argument("--piper-models-dir", default=r"C:\Users\mathe\AppData\Local\Temp\opencode\piper-voices")
    p_local.add_argument("--piper-model-path", default=None)
    p_local.add_argument("--include-kokoro", action="store_true")
    p_local.add_argument("--kokoro-voice", default="pf_dora")
    p_local.add_argument(
        "--kokoro-model", default=r"C:\Users\mathe\AppData\Local\Temp\opencode\kokoro-models\kokoro-v1.0.onnx"
    )
    p_local.add_argument(
        "--kokoro-voices", default=r"C:\Users\mathe\AppData\Local\Temp\opencode\kokoro-models\voices-v1.0.bin"
    )
    p_local.add_argument("--output", default=None)

    for name in ("gemini", "gemini-tool", "gemini-interrupt"):
        subp = sub.add_parser(name)
        subp.add_argument("--model", default="gemini-live-1")
        subp.add_argument("--voice", default="Kore")
        subp.add_argument("--language-code", default="pt-BR")
        subp.add_argument("--auto-vad", action="store_true", help="usa VAD automático (streaming contínuo)")
        subp.add_argument("--timeout", type=float, default=30.0)
        subp.add_argument(
            "--ws-url",
            default="wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent",
        )
        subp.add_argument("--output", default=None)
        if name == "gemini":
            subp.add_argument(
                "--fixture",
                nargs="+",
                default=["preco_botijao", "pedido_botijao", "entrega_hoje"],
                help="ids do manifest",
            )
            subp.add_argument("--paced", action="store_true", help="envia em tempo real (100 ms chunks + sleep)")
            subp.add_argument("--between-turns", type=float, default=12.0)
        elif name == "gemini-tool":
            subp.add_argument("--fixture", default="entrega_hoje")
            subp.add_argument("--paced", action="store_true")
            subp.add_argument("--tool-fallback", action="store_true", default=True)
            subp.add_argument("--no-tool-fallback", dest="tool_fallback", action="store_false")
        else:
            subp.add_argument("--interrupt-delay", type=float, default=1.2)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.mode == "local":
        payload = run_local(args)
    elif args.mode == "gemini":
        payload = run_gemini(args)
    elif args.mode == "gemini-tool":
        payload = run_gemini_tool(args)
    else:
        payload = run_gemini_interrupt(args)
    _write_json(_safe_result_path(args.output), payload)


if __name__ == "__main__":
    main()
