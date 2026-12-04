"""Circuit breaker por provedor do GasFlow AI.

O circuit breaker da camada de cota é global (protege a IA como um todo). Aqui
o escopo é por provedor: uma falha na Groq não pode derrubar a OpenRouter nem
o Gemini. Estado em memória, por processo — a mesma semântica documentada das
cotas de concorrência.
"""

import threading
import time
from typing import Dict, List, Optional


class ProviderHealthTracker:
    def __init__(self, failure_threshold: int = 3, cooldown_seconds: int = 120) -> None:
        self.failure_threshold = max(1, int(failure_threshold))
        self.cooldown_seconds = max(1, int(cooldown_seconds))
        self._lock = threading.Lock()
        self._state: Dict[str, Dict[str, object]] = {}

    def _entry(self, provider: str) -> Dict[str, object]:
        return self._state.setdefault(provider, {"failures": 0, "open_until": 0.0, "last_error": None})

    def is_open(self, provider: str) -> bool:
        with self._lock:
            return float(self._entry(provider)["open_until"]) > time.monotonic()

    def record_failure(self, provider: str, error_code: str) -> None:
        with self._lock:
            entry = self._entry(provider)
            entry["failures"] = int(entry["failures"]) + 1
            entry["last_error"] = error_code
            if int(entry["failures"]) >= self.failure_threshold:
                entry["open_until"] = time.monotonic() + self.cooldown_seconds

    def record_success(self, provider: str) -> None:
        with self._lock:
            entry = self._entry(provider)
            entry["failures"] = 0
            entry["open_until"] = 0.0
            entry["last_error"] = None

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
                }
                for provider, entry in sorted(self._state.items())
            ]

    def reset(self, provider: Optional[str] = None) -> None:
        with self._lock:
            if provider is None:
                self._state.clear()
            else:
                self._state.pop(provider, None)
