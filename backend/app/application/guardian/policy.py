"""Guardian — política determinística de autorregulação (Missão C).

Entrada: snapshot de recursos e sondas. Saída: diagnóstico (severidade +
findings) e decisão (ações permitidas + shedding do NÃO essencial).

Regras fixas, sem IA e sem rede:

* Essencial (nunca aliviado): pedidos, rotas, entregas, comprovantes,
  autenticação e sincronização.
* Não essencial (cede primeiro): IA, analytics, automação de WhatsApp,
  renomeador e relatórios.
* Sobrecarga CRITICAL → alivia só o não essencial e sinaliza backpressure.
  Nunca reinicia serviço, nunca roda migration, nunca apaga dado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional, Tuple

# Serviços/rotas ESSENCIAIS: o Guardian nunca sinaliza alívio para eles.
CRITICAL_PATHS: Tuple[str, ...] = (
    "orders",
    "routes",
    "delivery",
    "proofs",
    "auth",
    "sync",
)

# Atividades NÃO essenciais: as primeiras a ceder em sobrecarga.
NON_CRITICAL_PATHS: Tuple[str, ...] = (
    "ai",
    "analytics",
    "whatsapp_automation",
    "renomeador",
    "reports",
)

# Ações que o Guardian JAMAIS executa (o ciclo é somente leitura + sinal).
FORBIDDEN_ACTIONS: Tuple[str, ...] = (
    "restart_service",
    "stop_service",
    "run_migration",
    "delete_data",
    "restore_backup",
    "force_push",
)


class Severity(IntEnum):
    """Severidade ordenável — comparar funciona como max()."""

    OK = 0
    WARN = 1
    CRITICAL = 2

    @property
    def label(self) -> str:
        if self is Severity.CRITICAL:
            return "critical"
        if self is Severity.WARN:
            return "warn"
        return "ok"


@dataclass(frozen=True)
class Thresholds:
    """Limites determinísticos (percentuais; carga por núcleo)."""

    cpu_warn: float = 80.0
    cpu_critical: float = 95.0
    memory_warn: float = 85.0
    memory_critical: float = 95.0
    swap_warn: float = 50.0
    swap_critical: float = 85.0
    disk_warn: float = 80.0
    disk_critical: float = 92.0
    load_warn: float = 1.0
    load_critical: float = 2.0
    probe_latency_warn_ms: float = 250.0
    probe_latency_critical_ms: float = 1000.0
    backlog_warn: int = 20
    backlog_critical: int = 100


@dataclass(frozen=True)
class Finding:
    """Um desvio medido — a menor unidade de diagnóstico."""

    metric: str
    severity: Severity
    value: Optional[float]
    message: str
    essential: bool = True
    fingerprint: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "metric": self.metric,
            "severity": self.severity.label,
            "value": self.value,
            "message": self.message,
            "essential": self.essential,
        }


@dataclass
class Diagnosis:
    """Resultado do ciclo de diagnóstico (sem executar nada)."""

    severity: Severity = Severity.OK
    findings: List[Finding] = field(default_factory=list)
    actions: List[str] = field(default_factory=list)
    shedding: bool = False
    protected: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity.label,
            "findings": [f.as_dict() for f in self.findings],
            "actions": list(self.actions),
            "shedding": self.shedding,
            "protected": list(self.protected),
        }


ACTIONS_BY_SEVERITY: Dict[Severity, Tuple[str, ...]] = {
    Severity.OK: (),
    Severity.WARN: ("log_incident", "alert"),
    Severity.CRITICAL: (
        "log_incident",
        "alert",
        "shed_non_critical",
        "signal_backpressure",
        "protect_critical_paths",
    ),
}


def _level(value: float, warn: float, critical: float) -> Severity:
    if value >= critical:
        return Severity.CRITICAL
    if value >= warn:
        return Severity.WARN
    return Severity.OK


def _resource_findings(resources: Dict[str, Any], thresholds: Thresholds) -> List[Finding]:
    rules = (
        ("cpu_percent", thresholds.cpu_warn, thresholds.cpu_critical, "%", "CPU"),
        (
            "memory_percent",
            thresholds.memory_warn,
            thresholds.memory_critical,
            "%",
            "Memória RAM",
        ),
        ("swap_percent", thresholds.swap_warn, thresholds.swap_critical, "%", "Swap"),
        (
            "disk_percent",
            thresholds.disk_warn,
            thresholds.disk_critical,
            "%",
            "Disco",
        ),
        (
            "load_per_core",
            thresholds.load_warn,
            thresholds.load_critical,
            " por núcleo",
            "Load average",
        ),
    )
    findings: List[Finding] = []
    for key, warn, critical, unit, label in rules:
        raw = resources.get(key)
        if raw is None:
            continue  # sem leitura (ex.: Windows) — não inventa número
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        severity = _level(value, warn, critical)
        if severity is Severity.OK:
            continue
        limit = critical if severity is Severity.CRITICAL else warn
        findings.append(
            Finding(
                metric=key,
                severity=severity,
                value=round(value, 2),
                message=(f"{label} em {value:.1f}{unit} (limite {severity.label} {limit:g}{unit})"),
                essential=True,
                fingerprint=f"resource:{key}",
            )
        )
    return findings


def _probe_findings(probes: Dict[str, Any], thresholds: Thresholds) -> List[Finding]:
    findings: List[Finding] = []
    for name, probe in (probes or {}).items():
        if not isinstance(probe, dict) or probe.get("skipped"):
            continue
        essential = name in ("database", "redis")
        fingerprint = f"probe:{name}"
        if not probe.get("ok"):
            error = probe.get("error") or "sem resposta"
            findings.append(
                Finding(
                    metric=f"probe.{name}",
                    severity=Severity.CRITICAL if essential else Severity.WARN,
                    value=None,
                    message=f"sonda {name} indisponível: {error}",
                    essential=essential,
                    fingerprint=fingerprint,
                )
            )
            continue
        latency = probe.get("latency_ms")
        if latency is None:
            continue
        try:
            latency_ms = float(latency)
        except (TypeError, ValueError):
            continue
        severity = _level(
            latency_ms,
            thresholds.probe_latency_warn_ms,
            thresholds.probe_latency_critical_ms,
        )
        if severity is Severity.OK:
            continue
        findings.append(
            Finding(
                metric=f"probe.{name}.latency_ms",
                severity=severity,
                value=round(latency_ms, 2),
                message=(f"sonda {name} lenta: {latency_ms:.0f} ms (limite {severity.label})"),
                essential=essential,
                fingerprint=fingerprint,
            )
        )
    return findings


def _queue_findings(queues: Dict[str, Any], thresholds: Thresholds) -> List[Finding]:
    findings: List[Finding] = []
    for name, raw in (queues or {}).items():
        if raw is None:
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        severity = _level(float(value), float(thresholds.backlog_warn), float(thresholds.backlog_critical))
        if severity is Severity.OK:
            continue
        findings.append(
            Finding(
                metric=f"queue.{name}",
                severity=severity,
                value=value,
                message=f"fila {name} com {value} itens pendentes",
                essential=False,
                fingerprint=f"queue:{name}",
            )
        )
    return findings


def evaluate(snapshot: Dict[str, Any], thresholds: Optional[Thresholds] = None) -> Diagnosis:
    """Classifica um snapshot e decide as ações (nunca executa nada)."""
    limits = thresholds or Thresholds()
    findings: List[Finding] = []
    findings.extend(_resource_findings(snapshot.get("resources") or {}, limits))
    findings.extend(_probe_findings(snapshot.get("probes") or {}, limits))
    findings.extend(_queue_findings(snapshot.get("queues") or {}, limits))

    overall = Severity.OK
    for finding in findings:
        overall = max(overall, finding.severity)

    actions = [a for a in ACTIONS_BY_SEVERITY[overall] if a not in FORBIDDEN_ACTIONS]
    return Diagnosis(
        severity=overall,
        findings=findings,
        actions=actions,
        shedding=overall is Severity.CRITICAL,
        protected=list(CRITICAL_PATHS) if overall is Severity.CRITICAL else [],
    )
