"""Visão operacional do Home Server — GET /admin/server/overview.

Somente leitura. Todas as métricas vêm de fontes reais já instaladas:

- CPU, memória e disco: Prometheus + node-exporter do stack.
  IMPORTANTE: o node-exporter roda dentro do WSL2, então esses números são do
  ambiente WSL2 (VM Linux), não do Windows hospedeiro. O campo `scope` existe
  para que a UI nunca apresente um como o outro.
- Serviços: métrica `up` do Prometheus (resultado real do scrape).
- Banco: `SELECT 1` no engine da aplicação, com latência medida.
- Backups: metadados opcionais em BACKUP_DIR (status.json). Quando não há
  metadado, o estado é `unknown` com motivo — nunca um backup inventado.
- Containers: o socket Docker NÃO é exposto ao backend. O healthcheck por
  container fica explicitamente indisponível; não há proxy nem mount do socket.

Nenhuma exceção crua é devolvida: mensagens são fixas e sanitizadas.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.config import settings
from app.domain.security.models import TenantContext
from app.infrastructure.database.connection import engine
from app.presentation.api.core.health import _start_time
from app.presentation.dependencies import require_admin

router = APIRouter(prefix="/admin/server", tags=["admin-server"])

HealthState = Literal["healthy", "degraded", "down", "unknown"]

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://prometheus:9090").rstrip("/")
PROMETHEUS_TIMEOUT = float(os.getenv("PROMETHEUS_TIMEOUT_SECONDS", "1.5"))
BACKUP_DIR = Path(os.getenv("BACKUP_METADATA_DIR", "/app/backups"))
FRONTEND_URL = os.getenv("OVERVIEW_FRONTEND_URL", "http://frontend/")

_METRICS_REASON = "Fonte de métricas não respondeu (Prometheus)."
_WSL_SCOPE = "wsl2"


# ── Modelos de resposta ─────────────────────────────────


class CpuMetrics(BaseModel):
    percent: Optional[float] = None
    cores: Optional[int] = None
    measured_at: Optional[datetime] = None
    source: str = "prometheus/node-exporter"
    scope: str = _WSL_SCOPE
    reason: Optional[str] = None


class MemoryMetrics(BaseModel):
    total_bytes: Optional[int] = None
    used_bytes: Optional[int] = None
    available_bytes: Optional[int] = None
    percent: Optional[float] = None
    measured_at: Optional[datetime] = None
    source: str = "prometheus/node-exporter"
    scope: str = _WSL_SCOPE
    reason: Optional[str] = None


class StorageMetrics(BaseModel):
    volume: Optional[str] = None
    total_bytes: Optional[int] = None
    used_bytes: Optional[int] = None
    free_bytes: Optional[int] = None
    percent: Optional[float] = None
    measured_at: Optional[datetime] = None
    source: str = "prometheus/node-exporter"
    scope: str = _WSL_SCOPE
    reason: Optional[str] = None


class Alert(BaseModel):
    id: str
    severity: Literal["info", "warning", "critical"]
    message: str
    since: Optional[datetime] = None
    source: str = "derived"


class ServiceOverview(BaseModel):
    id: str
    name: str
    status: HealthState
    health: Optional[str] = None
    last_seen_at: Optional[datetime] = None
    reason: Optional[str] = None
    source: str = "prometheus/up"


class BackendOverview(BaseModel):
    status: HealthState
    version: Optional[str] = None
    uptime_seconds: Optional[float] = None
    source: str = "GET /health"


class DatabaseOverview(BaseModel):
    status: HealthState
    engine: Optional[str] = None
    latency_ms: Optional[float] = None
    measured_at: Optional[datetime] = None
    last_backup_at: Optional[datetime] = None
    source: str = "SELECT 1"
    reason: Optional[str] = None


class BackupDestination(BaseModel):
    id: str
    label: str
    status: HealthState = "unknown"
    last_run_at: Optional[datetime] = None
    last_result: Optional[Literal["ok", "failed", "unknown"]] = None
    free_bytes: Optional[int] = None
    integrity: Optional[Literal["ok", "failed", "unknown"]] = None
    note: Optional[str] = None


class BackupRun(BaseModel):
    id: str
    started_at: datetime
    result: Literal["ok", "failed", "unknown"] = "unknown"
    duration_seconds: Optional[float] = None
    size_bytes: Optional[int] = None


class BackupsOverview(BaseModel):
    status: HealthState = "unknown"
    last_run_at: Optional[datetime] = None
    last_result: Optional[Literal["ok", "failed", "unknown"]] = None
    last_success_at: Optional[datetime] = None
    destinations: list[BackupDestination] = Field(default_factory=list)
    history: list[BackupRun] = Field(default_factory=list)
    source: str = "BACKUP_DIR/status.json"
    reason: Optional[str] = None


class MonitoringOverview(BaseModel):
    cpu: CpuMetrics
    memory: MemoryMetrics
    storage: StorageMetrics
    alerts: list[Alert] = Field(default_factory=list)


class NetworkEdge(BaseModel):
    status: HealthState = "unknown"
    reason: Optional[str] = None


class TunnelOverview(BaseModel):
    status: HealthState = "unknown"
    public_url: Optional[str] = None
    last_check_at: Optional[datetime] = None
    reason: Optional[str] = None


class NetworkOverview(BaseModel):
    local_ok: Optional[bool] = None
    local_reason: Optional[str] = None
    caddy: NetworkEdge
    tunnel: TunnelOverview


class WhatsappOverview(BaseModel):
    status: HealthState = "unknown"
    last_seen_at: Optional[datetime] = None
    detail: Optional[str] = None
    source: str = "prometheus/up"


class ContainersOverview(BaseModel):
    available: bool = False
    source: Optional[str] = None
    reason: Optional[str] = None


class ServerOverviewResponse(BaseModel):
    generated_at: datetime
    backend: BackendOverview
    services: list[ServiceOverview] = Field(default_factory=list)
    database: DatabaseOverview
    backups: BackupsOverview
    monitoring: MonitoringOverview
    network: NetworkOverview
    whatsapp: WhatsappOverview
    containers: ContainersOverview
    logs: list[dict] = Field(default_factory=list)
    settings: list[dict] = Field(default_factory=list)


# ── Prometheus ──────────────────────────────────────────


@dataclass(frozen=True)
class PromPoint:
    value: float
    measured_at: datetime
    labels: dict[str, str]


def _prom_vector(expr: str) -> list[PromPoint]:
    """Executa uma query instantânea. Qualquer falha vira lista vazia.

    A exceção NUNCA é repassada: mensagem de httpx pode carregar URL privada.
    """
    try:
        response = httpx.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": expr},
            timeout=PROMETHEUS_TIMEOUT,
        )
        if response.status_code != 200:
            return []
        payload = response.json()
        if payload.get("status") != "success":
            return []
        points: list[PromPoint] = []
        for item in payload.get("data", {}).get("result", []):
            timestamp, raw = item["value"]
            points.append(
                PromPoint(
                    value=float(raw),
                    measured_at=datetime.fromtimestamp(float(timestamp), tz=timezone.utc),
                    labels={str(k): str(v) for k, v in (item.get("metric") or {}).items()},
                )
            )
        return points
    except Exception:
        return []


def _first(expr: str) -> Optional[PromPoint]:
    points = _prom_vector(expr)
    return points[0] if points else None


def _round(value: Optional[float], digits: int = 1) -> Optional[float]:
    return None if value is None else round(value, digits)


def _collect_cpu() -> CpuMetrics:
    percent = _first('100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100)')
    cores = _first("count(count by (cpu) (node_cpu_seconds_total))")
    measured = percent.measured_at if percent else (cores.measured_at if cores else None)
    reason = None if percent else _METRICS_REASON
    return CpuMetrics(
        percent=_round(percent.value if percent else None),
        cores=int(cores.value) if cores else None,
        measured_at=measured,
        reason=reason,
    )


def _collect_memory() -> MemoryMetrics:
    total = _first("node_memory_MemTotal_bytes")
    available = _first("node_memory_MemAvailable_bytes")
    if not total or not available or total.value <= 0:
        return MemoryMetrics(reason=_METRICS_REASON)
    used = max(total.value - available.value, 0.0)
    return MemoryMetrics(
        total_bytes=int(total.value),
        used_bytes=int(used),
        available_bytes=int(available.value),
        percent=_round(used / total.value * 100),
        measured_at=available.measured_at,
    )


def _collect_storage() -> StorageMetrics:
    # node-exporter roda em container sem bind do host: o único filesystem
    # visível é o disco ext4 do WSL2 (/dev/sdd).
    size = _first(
        'max by (device) (node_filesystem_size_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs"})'
    )
    free = _first(
        'max by (device) (node_filesystem_avail_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs"})'
    )
    if not size or not free or size.value <= 0:
        return StorageMetrics(reason=_METRICS_REASON)
    used = max(size.value - free.value, 0.0)
    device = size.labels.get("device") or None
    return StorageMetrics(
        volume=device,
        total_bytes=int(size.value),
        used_bytes=int(used),
        free_bytes=int(free.value),
        percent=_round(used / size.value * 100),
        measured_at=free.measured_at,
    )


_SERVICE_NAMES = {
    "gasflow-backend": "Backend",
    "gasflow-whatsapp": "Serviço WhatsApp",
    "postgres": "PostgreSQL (exporter)",
    "node": "Node exporter",
}
_SAFE_ID = re.compile(r"[^A-Za-z0-9._-]")


def _collect_services() -> list[ServiceOverview]:
    points = _prom_vector("up")
    if not points:
        return []

    # Um job pode ter mais de uma instância: o pior resultado representa o job.
    by_job: dict[str, PromPoint] = {}
    for point in points:
        job = point.labels.get("job", "")
        if not job:
            continue
        current = by_job.get(job)
        if current is None or point.value < current.value:
            by_job[job] = point

    services: list[ServiceOverview] = []
    for job, point in sorted(by_job.items()):
        up = point.value >= 1
        service_id = _SAFE_ID.sub("-", job)[:64] or "service"
        services.append(
            ServiceOverview(
                id=service_id,
                name=_SERVICE_NAMES.get(job, job[:64]),
                status="healthy" if up else "down",
                health="up" if up else "down",
                last_seen_at=point.measured_at,
                reason=None if up else "O monitoramento não conseguiu coletar métricas deste alvo.",
                source="prometheus/up",
            )
        )
    return services


# ── Banco e backups ─────────────────────────────────────


def _collect_database() -> DatabaseOverview:
    started = time.perf_counter()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        latency = round((time.perf_counter() - started) * 1000, 1)
        backend_name = engine.url.get_backend_name()
        return DatabaseOverview(
            status="healthy",
            engine=backend_name,
            latency_ms=latency,
            measured_at=datetime.now(timezone.utc),
        )
    except Exception:
        return DatabaseOverview(
            status="down",
            engine=engine.url.get_backend_name(),
            reason="A consulta de verificação ao banco falhou.",
            measured_at=datetime.now(timezone.utc),
        )


_UNSAFE_TEXT = re.compile(
    r"(://|\b(password|passwd|senha|secret|token|bearer|dsn|api[_-]?key)\b"
    r"|[A-Za-z]:\\|/(home|root|etc|var|opt|srv|mnt)/)",
    re.IGNORECASE,
)


def _safe_text(value: object, limit: int = 160) -> Optional[str]:
    """Texto curto e sem credenciais/caminhos — ou None."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or _UNSAFE_TEXT.search(text):
        return None
    return text[:limit]


def _safe_int(value: object) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = int(value)
    return number if number >= 0 else None


def _safe_dt(value: object) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _safe_result(value: object) -> Optional[Literal["ok", "failed", "unknown"]]:
    return value if value in ("ok", "failed", "unknown") else None


def _backup_metadata() -> Optional[dict]:
    path = BACKUP_DIR / "status.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _collect_backups() -> BackupsOverview:
    if not BACKUP_DIR.is_dir():
        return BackupsOverview(
            reason="Diretório de metadados de backup não está disponível neste backend."
        )

    data = _backup_metadata()
    if data is None:
        return BackupsOverview(
            reason="Nenhum metadado de backup (status.json) encontrado no diretório monitorado."
        )

    destinations: list[BackupDestination] = []
    raw_destinations = data.get("destinations")
    if isinstance(raw_destinations, list):
        for index, item in enumerate(raw_destinations[:10]):
            if not isinstance(item, dict):
                continue
            destination_id = _safe_text(item.get("id"), 40) or f"destination-{index + 1}"
            label = _safe_text(item.get("label"), 80)
            if label is None:
                continue
            status = item.get("status")
            destinations.append(
                BackupDestination(
                    id=destination_id,
                    label=label,
                    status=status if status in ("healthy", "degraded", "down", "unknown") else "unknown",
                    last_run_at=_safe_dt(item.get("last_run_at")),
                    last_result=_safe_result(item.get("last_result")),
                    free_bytes=_safe_int(item.get("free_bytes")),
                    integrity=_safe_result(item.get("integrity")),
                    note=_safe_text(item.get("note"), 140),
                )
            )

    last_result = _safe_result(data.get("last_result"))
    return BackupsOverview(
        status="healthy" if last_result == "ok" else ("down" if last_result == "failed" else "unknown"),
        last_run_at=_safe_dt(data.get("last_run_at")),
        last_result=last_result,
        last_success_at=_safe_dt(data.get("last_success_at")),
        destinations=destinations,
        history=[],
        reason=None,
    )


# ── Rede e alertas ──────────────────────────────────────


def _http_ok(url: str) -> bool:
    try:
        return httpx.get(url, timeout=1.0).status_code == 200
    except Exception:
        return False


def _collect_network() -> NetworkOverview:
    local_ok = _http_ok(FRONTEND_URL)
    return NetworkOverview(
        local_ok=local_ok,
        local_reason=None if local_ok else "A chamada interna ao frontend não respondeu.",
        caddy=NetworkEdge(
            status="unknown",
            reason="A API administrativa do Caddy não é acessível pela rede interna do backend.",
        ),
        tunnel=TunnelOverview(
            status="unknown",
            reason="O túnel público é gerenciado pelo compartilhamento Zrok; consulte o diagnóstico de Zrok.",
        ),
    )


def _build_alerts(
    database: DatabaseOverview,
    services: list[ServiceOverview],
    monitoring: MonitoringOverview,
    backups: BackupsOverview,
    generated_at: datetime,
) -> list[Alert]:
    alerts: list[Alert] = []

    if database.status == "down":
        alerts.append(
            Alert(
                id="database-down",
                severity="critical",
                message="A verificação do PostgreSQL falhou.",
                since=generated_at,
                source="database",
            )
        )

    for service in services:
        if service.status == "down":
            alerts.append(
                Alert(
                    id=f"service-down-{service.id}",
                    severity="critical",
                    message=f"{service.name} está sem resposta no monitoramento.",
                    since=service.last_seen_at,
                    source=service.source,
                )
            )

    if monitoring.storage.percent is not None and monitoring.storage.percent >= 85:
        alerts.append(
            Alert(
                id="storage-high",
                severity="warning",
                message=f"Armazenamento em {monitoring.storage.percent:.0f}% da capacidade.",
                since=monitoring.storage.measured_at,
                source=monitoring.storage.source,
            )
        )

    if monitoring.memory.percent is not None and monitoring.memory.percent >= 90:
        alerts.append(
            Alert(
                id="memory-high",
                severity="warning",
                message=f"Memória em {monitoring.memory.percent:.0f}% da capacidade.",
                since=monitoring.memory.measured_at,
                source=monitoring.memory.source,
            )
        )

    if backups.last_result == "failed":
        alerts.append(
            Alert(
                id="backup-failed",
                severity="warning",
                message="O último backup registrado falhou.",
                since=backups.last_run_at,
                source=backups.source,
            )
        )

    metrics_missing = (
        monitoring.cpu.percent is None
        and monitoring.memory.percent is None
        and monitoring.storage.percent is None
    )
    if metrics_missing:
        alerts.append(
            Alert(
                id="metrics-unavailable",
                severity="warning",
                message="Métricas de CPU, memória e disco indisponíveis.",
                since=generated_at,
                source="prometheus",
            )
        )

    return alerts


# ── Endpoint ────────────────────────────────────────────


@router.get("/overview", response_model=ServerOverviewResponse)
def server_overview(_ctx: TenantContext = Depends(require_admin)) -> ServerOverviewResponse:
    """Visão consolidada somente leitura do Home Server.

    Exige ADMIN/SYSTEM pela autorização existente (`require_admin`). Não há
    escrita, não há shell, não há Docker socket e nenhuma exceção crua sai.
    """
    generated_at = datetime.now(timezone.utc)

    services = _collect_services()
    database = _collect_database()
    backups = _collect_backups()
    monitoring = MonitoringOverview(
        cpu=_collect_cpu(),
        memory=_collect_memory(),
        storage=_collect_storage(),
    )
    database.last_backup_at = backups.last_success_at
    monitoring.alerts = _build_alerts(database, services, monitoring, backups, generated_at)

    whatsapp_service = next((s for s in services if s.id == "gasflow-whatsapp"), None)
    whatsapp = WhatsappOverview(
        status=whatsapp_service.status if whatsapp_service else "unknown",
        last_seen_at=whatsapp_service.last_seen_at if whatsapp_service else None,
        detail=(
            "Resultado do scrape do Prometheus."
            if whatsapp_service
            else "O Prometheus não reportou o alvo do serviço WhatsApp."
        ),
    )

    return ServerOverviewResponse(
        generated_at=generated_at,
        backend=BackendOverview(
            status="healthy",
            version=settings.app_version,
            uptime_seconds=round(time.time() - _start_time, 1),
        ),
        services=services,
        database=database,
        backups=backups,
        monitoring=monitoring,
        network=_collect_network(),
        whatsapp=whatsapp,
        containers=ContainersOverview(
            available=False,
            reason="O socket Docker não é exposto ao backend; o healthcheck por container não está disponível.",
        ),
    )
