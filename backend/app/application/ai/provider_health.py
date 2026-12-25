"""Circuit breaker por provedor do GasFlow AI.

O circuit breaker da camada de cota é global (protege a IA como um todo). Aqui
o escopo é por provedor: uma falha na Groq não pode derrubar a OpenRouter nem
o Gemini. Estado em memória, por processo — a mesma semântica documentada das
cotas de concorrência.
"""

import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProviderHealthTracker:
    def __init__(self, failure_threshold: int = 3, cooldown_seconds: int = 120) -> None:
        self.failure_threshold = max(1, int(failure_threshold))
        self.cooldown_seconds = max(1, int(cooldown_seconds))
        self._lock = threading.Lock()
        self._state: Dict[str, Dict[str, Any]] = {}

    def _entry(self, provider: str) -> Dict[str, Any]:
        return self._state.setdefault(
            provider,
            {
                "failures": 0,
                "open_until": 0.0,
                "last_error": None,
                "last_http_status": None,
                "last_latency_ms": None,
                "last_attempt_at": None,
                "last_error_at": None,
                "last_success_at": None,
                "last_model": None,
                "total_failures": 0,
                "total_successes": 0,
            },
        )

    def is_open(self, provider: str) -> bool:
        with self._lock:
            return float(self._entry(provider)["open_until"]) > time.monotonic()

    def record_failure(
        self,
        provider: str,
        error_code: str,
        *,
        http_status: Optional[int] = None,
        latency_ms: Optional[float] = None,
        model: Optional[str] = None,
    ) -> None:
        with self._lock:
            entry = self._entry(provider)
            entry["failures"] = int(entry["failures"]) + 1
            entry["total_failures"] = int(entry["total_failures"]) + 1
            entry["last_error"] = error_code
            entry["last_error_at"] = _now_iso()
            entry["last_attempt_at"] = entry["last_error_at"]
            entry["last_http_status"] = http_status
            entry["last_latency_ms"] = round(float(latency_ms), 1) if latency_ms is not None else None
            if model:
                entry["last_model"] = model
            if int(entry["failures"]) >= self.failure_threshold:
                entry["open_until"] = time.monotonic() + self.cooldown_seconds

    def record_success(
        self,
        provider: str,
        *,
        http_status: Optional[int] = 200,
        latency_ms: Optional[float] = None,
        model: Optional[str] = None,
    ) -> None:
        with self._lock:
            entry = self._entry(provider)
            entry["failures"] = 0
            entry["open_until"] = 0.0
            entry["last_error"] = None
            entry["total_successes"] = int(entry["total_successes"]) + 1
            entry["last_success_at"] = _now_iso()
            entry["last_attempt_at"] = entry["last_success_at"]
            entry["last_http_status"] = http_status
            entry["last_latency_ms"] = round(float(latency_ms), 1) if latency_ms is not None else None
            if model:
                entry["last_model"] = model

    def snapshot(self) -> List[dict]:
        with self._lock:
            now = time.monotonic()
            return [
                {
                    "provider": provider,
                    "open": float(entry["open_until"]) > now,
                    "cooldown_remaining_seconds": round(max(0.0, float(entry["open_until"]) - now), 1),
                    "consecutive_failures": int(entry["failures"]),
                    "last_error": entry["last_error"],
                    "last_http_status": entry["last_http_status"],
                    "last_latency_ms": entry["last_latency_ms"],
                    "last_attempt_at": entry["last_attempt_at"],
                    "last_error_at": entry["last_error_at"],
                    "last_success_at": entry["last_success_at"],
                    "last_model": entry["last_model"],
                    "total_failures": int(entry["total_failures"]),
                    "total_successes": int(entry["total_successes"]),
                }
                for provider, entry in sorted(self._state.items())
            ]

    def reset(self, provider: Optional[str] = None) -> None:
        with self._lock:
            if provider is None:
                self._state.clear()
            else:
                self._state.pop(provider, None)
