"""Serviço do Guardian — ciclo determinístico e histórico de incidentes.

DETECTAR → DIAGNOSTICAR → DECIDIR → EXECUTAR → VALIDAR → REGISTRAR.

O ciclo é somente leitura: nunca reinicia serviço, nunca roda migration e
nunca apaga dado. "EXECUTAR" = registrar incidente, publicar métrica e
sinalizar shedding/backpressure para o NÃO essencial (ver ``is_shedding``).
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, List, Optional

from app.application.guardian import metrics as guardian_metrics
from app.application.guardian.policy import (
    CRITICAL_PATHS,
    FORBIDDEN_ACTIONS,
    NON_CRITICAL_PATHS,
    Diagnosis,
    Severity,
    Thresholds,
    evaluate,
)

logger = logging.getLogger("gasflow.guardian")

DEFAULT_COOLDOWN_SECONDS = 300.0
DEFAULT_INCIDENTS = 50


def _default_resources() -> Dict[str, Any]:
    from app.infrastructure.guardian.system_metrics import collect_resources

    return collect_resources()


def _default_probes() -> Dict[str, Any]:
    from app.infrastructure.guardian.probes import collect_probes

    return collect_probes()


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(timespec="seconds")


class GuardianService:
    """Ciclo e histórico. Coletores são injetáveis (testes sem infra)."""

    def __init__(
        self,
        resource_collector: Optional[Callable[[], Dict[str, Any]]] = None,
        probe_collector: Optional[Callable[[], Dict[str, Any]]] = None,
        thresholds: Optional[Thresholds] = None,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
        max_incidents: int = DEFAULT_INCIDENTS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._collect_resources = resource_collector or _default_resources
        self._collect_probes = probe_collector or _default_probes
        self._thresholds = thresholds or Thresholds()
        self._cooldown = float(cooldown_seconds)
        self._clock = clock
        self._incidents: Deque[Dict[str, Any]] = deque(maxlen=max_incidents)
        self._lock = threading.Lock()
        self._last_at: Dict[str, float] = {}
        self._last_level: Dict[str, int] = {}
        self._started_at = clock()
        self._cycles = 0
        self._shedding = False
        self._last_severity = Severity.OK
        self._last_diagnosis = Diagnosis()
        self._last_resources: Dict[str, Any] = {}
        self._last_probes: Dict[str, Any] = {}
        self._last_cycle_at: Optional[float] = None

    # ── Estado ───────────────────────────────────────────

    @property
    def has_run(self) -> bool:
        return self._cycles > 0

    @property
    def shedding(self) -> bool:
        """1 quando o essencial está em risco e o não essencial deve ceder."""
        return self._shedding

    # ── Ciclo ────────────────────────────────────────────

    def run_cycle(self) -> Dict[str, Any]:
        """Executa um ciclo completo e devolve o status resultante."""
        with self._lock:
            now = self._clock()
            try:
                resources = self._collect_resources() or {}
            except Exception as exc:  # noqa: BLE001 — coleta nunca derruba
                logger.warning("guardian: coleta de recursos falhou: %s", exc)
                resources = {}
            try:
                probes = self._collect_probes() or {}
            except Exception as exc:  # noqa: BLE001 — sonda nunca derruba
                logger.warning("guardian: coleta de sondas falhou: %s", exc)
                probes = {}

            diagnosis = evaluate(
                {"resources": resources, "probes": probes},
                self._thresholds,
            )
            # Programação defensiva: a política não pode emitir ação proibida.
            forbidden = [a for a in diagnosis.actions if a in FORBIDDEN_ACTIONS]
            if forbidden:  # pragma: no cover — invariante da política
                raise RuntimeError(f"guardian: ação proibida na decisão: {forbidden}")

            self._registrar(diagnosis, now)

            self._last_resources = dict(resources)
            self._last_probes = dict(probes)
            self._last_diagnosis = diagnosis
            self._last_cycle_at = now
            self._cycles += 1
            self._shedding = diagnosis.shedding
            self._last_severity = diagnosis.severity

            guardian_metrics.publish_resources(resources)
            guardian_metrics.publish_probes(probes)
            guardian_metrics.publish_severity(int(diagnosis.severity), diagnosis.shedding)

            if diagnosis.severity is Severity.CRITICAL:
                logger.warning(
                    "guardian: CRITICAL — %s",
                    "; ".join(f.message for f in diagnosis.findings),
                )
            elif diagnosis.severity is Severity.WARN:
                logger.info(
                    "guardian: warn — %s",
                    "; ".join(f.message for f in diagnosis.findings),
                )

            return self._status_unlocked()

    def _registrar(self, diagnosis: Diagnosis, now: float) -> None:
        """Registra findings novos/escalados (cooldown evita spam) e a recuperação."""
        for finding in diagnosis.findings:
            fingerprint = finding.fingerprint or finding.metric
            level = int(finding.severity)
            previous_level = self._last_level.get(fingerprint, -1)
            last_at = self._last_at.get(fingerprint)
            escalated = level > previous_level
            within_cooldown = last_at is not None and (now - last_at) < self._cooldown
            if within_cooldown and not escalated:
                continue
            self._last_at[fingerprint] = now
            self._last_level[fingerprint] = level
            self._append_incident(
                {
                    "kind": "finding",
                    "severity": finding.severity.label,
                    "metric": finding.metric,
                    "message": finding.message,
                    "value": finding.value,
                    "essential": finding.essential,
                    "actions": list(diagnosis.actions),
                    "at": _iso(now),
                }
            )

        if self._last_severity is Severity.CRITICAL and diagnosis.severity is Severity.OK:
            self._last_at.clear()
            self._last_level.clear()
            self._append_incident(
                {
                    "kind": "recovered",
                    "severity": "ok",
                    "metric": "overall",
                    "message": "servidor voltou ao normal",
                    "value": None,
                    "essential": True,
                    "actions": [],
                    "at": _iso(now),
                }
            )

    def _append_incident(self, incident: Dict[str, Any]) -> None:
        self._incidents.append(incident)
        try:
            guardian_metrics.record_incident(str(incident.get("severity", "ok")))
        except Exception:  # pragma: no cover — métrica nunca derruba
            logger.debug("guardian: métrica de incidente falhou", exc_info=True)

    # ── Leitura ──────────────────────────────────────────

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return self._status_unlocked()

    def incidents(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Incidentes mais recentes primeiro."""
        with self._lock:
            return self._incidents_snapshot(limit)

    def _incidents_snapshot(self, limit: int) -> List[Dict[str, Any]]:
        """Cópia sem lock — só para uso dentro do ciclo (evita deadlock)."""
        items = list(self._incidents)
        return list(reversed(items[-limit:]))

    def _status_unlocked(self) -> Dict[str, Any]:
        now = self._clock()
        diagnosis = self._last_diagnosis
        return {
            "service": "gasflow-guardian",
            "severity": diagnosis.severity.label,
            "shedding": self._shedding,
            "actions": list(diagnosis.actions),
            "protected": list(diagnosis.protected),
            "findings": [f.as_dict() for f in diagnosis.findings],
            "resources": dict(self._last_resources),
            "probes": dict(self._last_probes),
            "cycles": self._cycles,
            "uptime_seconds": round(now - self._started_at, 1),
            "last_cycle_at": (_iso(self._last_cycle_at) if self._last_cycle_at is not None else None),
            "incidents": self._incidents_snapshot(20),
            "policy": {
                "critical_paths": list(CRITICAL_PATHS),
                "non_critical_paths": list(NON_CRITICAL_PATHS),
                "forbidden_actions": list(FORBIDDEN_ACTIONS),
                "incident_cooldown_seconds": self._cooldown,
            },
        }


# ── Singleton do processo ───────────────────────────────

_singleton: Optional[GuardianService] = None
_singleton_lock = threading.Lock()


def get_guardian() -> GuardianService:
    global _singleton
    if _singleton is None:
        with _singleton_lock:
            if _singleton is None:
                cooldown = float(os.getenv("GUARDIAN_INCIDENT_COOLDOWN_SECONDS", "300") or 300)
                _singleton = GuardianService(cooldown_seconds=cooldown)
    return _singleton


def reset_guardian() -> None:
    """Descarta o singleton (testes e reconfiguração)."""
    global _singleton
    with _singleton_lock:
        _singleton = None


def is_shedding() -> bool:
    """Consulta barata: o não essencial deve pausar agora?"""
    try:
        return get_guardian().shedding
    except Exception:  # pragma: no cover — nunca derruba quem consulta
        return False


async def run_forever(interval_seconds: float, service: Optional[GuardianService] = None) -> None:
    """Loop do Guardian: ciclo em thread, intervalo entre ciclos.

    Um ciclo por vez (sem sobreposição) e nenhuma exceção escapa — o loop
    nunca reinicia o processo nem entra em loop de restart.
    """
    guardian = service or get_guardian()
    while True:
        try:
            await asyncio.to_thread(guardian.run_cycle)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover — loop nunca morre
            logger.warning("guardian: ciclo falhou: %s", exc)
        await asyncio.sleep(interval_seconds)
