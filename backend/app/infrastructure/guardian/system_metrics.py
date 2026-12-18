"""Coletores determinísticos de recursos do host (stdlib pura, sem psutil).

Lê ``/proc`` no Linux/WSL (produção) e devolve ``None`` quando a leitura não
existe — o Guardian classifica apenas o que foi medido de verdade.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Dict, Optional, Tuple

PROC = Path("/proc")


def _read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _meminfo_kb() -> Optional[Dict[str, float]]:
    text = _read_text(PROC / "meminfo")
    if not text:
        return None
    values: Dict[str, float] = {}
    for line in text.splitlines():
        key, sep, rest = line.partition(":")
        if not sep:
            continue
        parts = rest.split()
        if not parts:
            continue
        try:
            values[key.strip()] = float(parts[0])
        except ValueError:
            continue
    return values


def _percent(used: float, total: float) -> Optional[float]:
    if total <= 0:
        return None
    return max(0.0, min(100.0, used / total * 100.0))


def read_memory_percent() -> Optional[float]:
    """RAM em uso (%) via MemTotal/MemAvailable — ``None`` sem /proc."""
    info = _meminfo_kb()
    if not info:
        return None
    total = info.get("MemTotal")
    available = info.get("MemAvailable")
    if not total or available is None:
        return None
    return _percent(total - available, total)


def read_swap_percent() -> Optional[float]:
    """Swap em uso (%) via SwapTotal/SwapFree."""
    info = _meminfo_kb()
    if not info:
        return None
    total = info.get("SwapTotal")
    free = info.get("SwapFree")
    if not total or free is None or total <= 0:
        return None
    return _percent(total - free, total)


def read_disk_percent(path: str = "/") -> Optional[float]:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return _percent(usage.used, usage.total)


def read_load_per_core() -> Optional[float]:
    """Load average de 1 minuto normalizado pelo número de núcleos."""
    getloadavg = getattr(os, "getloadavg", None)
    if getloadavg is None:
        return None
    try:
        load1 = getloadavg()[0]
    except OSError:
        return None
    cores = os.cpu_count() or 1
    return load1 / cores


def read_cpu_times() -> Optional[Tuple[float, float]]:
    """(idle+iowait, total) da primeira linha de /proc/stat."""
    text = _read_text(PROC / "stat")
    if not text:
        return None
    first_line = text.splitlines()[0] if text.splitlines() else ""
    parts = first_line.split()
    if len(parts) < 5 or parts[0] != "cpu":
        return None
    try:
        fields = [float(value) for value in parts[1:]]
    except ValueError:
        return None
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0.0)
    return idle, sum(fields)


class CpuSampler:
    """Percentual de CPU por delta entre duas leituras de /proc/stat.

    A primeira chamada apenas guarda a amostra (devolve ``None``): não há
    janela para calcular o delta, e inventar 0% esconderia uma CPU quente.
    """

    def __init__(self) -> None:
        self._previous: Optional[Tuple[float, float]] = None

    def sample(self) -> Optional[float]:
        current = read_cpu_times()
        if current is None:
            return None
        previous, self._previous = self._previous, current
        if previous is None:
            return None
        delta_total = current[1] - previous[1]
        if delta_total <= 0:
            return None
        delta_idle = current[0] - previous[0]
        busy_ratio = 1.0 - (delta_idle / delta_total)
        return max(0.0, min(100.0, busy_ratio * 100.0))


_cpu_sampler = CpuSampler()


def collect_resources() -> Dict[str, Optional[float]]:
    """Snapshot dos recursos; valores ausentes ficam ``None`` (nunca zero)."""
    return {
        "cpu_percent": _cpu_sampler.sample(),
        "memory_percent": read_memory_percent(),
        "swap_percent": read_swap_percent(),
        "disk_percent": read_disk_percent(),
        "load_per_core": read_load_per_core(),
    }
