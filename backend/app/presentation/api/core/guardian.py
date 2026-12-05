"""Guardian API — observabilidade autorregulada (Missão C).

Somente leitura: nada aqui reinicia serviço nem altera dado. ``refresh=true``
executa um ciclo agora (coleta + diagnóstico + registro); sem ele devolve o
último estado medido. Exige a permissão ``audit.view``.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Query

from app.application.guardian.service import get_guardian
from app.domain.security.models import TenantContext
from app.presentation.dependencies import require_permission

router = APIRouter(prefix="/ops/guardian", tags=["ops"])


@router.get("/status")
def guardian_status(
    refresh: bool = Query(False, description="Executa um ciclo de diagnóstico agora (somente leitura)"),
    _ctx: TenantContext = Depends(require_permission("audit.view")),
) -> Dict[str, Any]:
    """Severidade atual, recursos, sondas, decisão e últimos incidentes."""
    service = get_guardian()
    if refresh or not service.has_run:
        return service.run_cycle()
    return service.status()


@router.get("/incidents")
def guardian_incidents(
    limit: int = Query(20, ge=1, le=50),
    _ctx: TenantContext = Depends(require_permission("audit.view")),
) -> Dict[str, Any]:
    """Incidentes registrados, mais recentes primeiro."""
    return {"incidents": get_guardian().incidents(limit=limit)}
