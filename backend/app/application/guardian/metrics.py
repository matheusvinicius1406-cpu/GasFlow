"""Métricas Prometheus do Guardian (Missão C).

Registro tolerante: se o módulo for recarregado (testes/REPL), o
prometheus_client recusa registrar o mesmo nome duas vezes — nesse caso as
métricas viram no-op em vez de derrubar a API.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from prometheus_client import Counter, Gauge

logger = logging.getLogger("gasflow.guardian.metrics")


class _NullMetric:
    """Substituto no-op quando a métrica já existe no registry."""

    def set(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def inc(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def labels(self, *_args: Any, **_kwargs: Any) -> "_NullMetric":
        return self


def _make(factory, name: str, doc: str, labels=None):
    try:
        return factory(name, doc, labels) if labels else factory(name, doc)
    except ValueError:
        logger.debug("guardian: métrica %s já registrada — segue sem métrica", name)
        return _NullMetric()


GUARDIAN_SEVERITY = _make(
    Gauge,
    "gasflow_guardian_severity",
    "Severidade atual do Guardian (0=ok, 1=warn, 2=critical)",
)

GUARDIAN_SHEDDING = _make(
    Gauge,
    "gasflow_guardian_shedding",
    "1 quando o Guardian está aliviando atividades não essenciais",
)

GUARDIAN_CPU_PERCENT = _make(Gauge, "gasflow_guardian_cpu_percent", "CPU do host medida pelo Guardian")

GUARDIAN_MEMORY_PERCENT = _make(Gauge, "gasflow_guardian_memory_percent", "Memória RAM do host medida pelo Guardian")

GUARDIAN_DISK_PERCENT = _make(Gauge, "gasflow_guardian_disk_percent", "Uso de disco medido pelo Guardian")

GUARDIAN_PROBE_LATENCY = _make(
    Gauge,
    "gasflow_guardian_probe_latency_ms",
    "Latência das sondas do Guardian em milissegundos",
    ("probe",),
)

GUARDIAN_INCIDENTS = _make(
    Counter,
    "gasflow_guardian_incidents_total",
    "Incidentes registrados pelo Guardian",
    ("severity",),
)

_RESOURCE_GAUGES = {
    "cpu_percent": GUARDIAN_CPU_PERCENT,
    "memory_percent": GUARDIAN_MEMORY_PERCENT,
    "disk_percent": GUARDIAN_DISK_PERCENT,
}


def publish_resources(resources: Dict[str, Any]) -> None:
    """Espelha os recursos medidos (valores ausentes não viram número)."""
    for key, gauge in _RESOURCE_GAUGES.items():
        value = resources.get(key)
        if value is None:
            continue
        try:
            gauge.set(float(value))
        except (TypeError, ValueError):
            continue


def publish_probes(probes: Dict[str, Any]) -> None:
    """Espelha a latência de cada sonda que respondeu."""
    for name, probe in (probes or {}).items():
        if not isinstance(probe, dict) or probe.get("skipped"):
            continue
        latency = probe.get("latency_ms")
        if latency is None:
            continue
        try:
            GUARDIAN_PROBE_LATENCY.labels(probe=name).set(float(latency))
        except (TypeError, ValueError):
            continue


def publish_severity(severity: int, shedding: bool) -> None:
    GUARDIAN_SEVERITY.set(int(severity))
    GUARDIAN_SHEDDING.set(1 if shedding else 0)


def record_incident(severity_label: str) -> None:
    GUARDIAN_INCIDENTS.labels(severity=severity_label).inc()
