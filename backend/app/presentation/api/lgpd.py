"""LGPD — direitos dos titulares para leads e entregadores.

Endpoints administrativos (exigem permissão de cliente; nunca públicos),
com auditoria em `auth_audit_log` sem PII. Os clientes continuam em
`/clients/{codigo}/export` e `/clients/{codigo}/data`.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.domain.security.models import TenantContext
from app.infrastructure.database.dependencies import get_db
from app.presentation.dependencies import require_permission

router = APIRouter(prefix="/lgpd", tags=["LGPD"])


def _audit(db: Session, ctx: TenantContext, action: str, resource: str, resource_id: str, details: dict) -> None:
    from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository

    SQLAlchemyAuditRepository(db).create(
        actor_id=ctx.user_id,
        tenant_id=ctx.tenant_id,
        action=action,
        resource=resource,
        resource_id=resource_id,
        details=details,
        platform="backend",
    )


@router.get("/leads/{lead_id}/export")
def export_lead(
    lead_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    from app.application.lgpd.use_cases import ExportLeadDataUseCase

    result = ExportLeadDataUseCase(db, ctx.tenant_id).execute(lead_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    _audit(db, ctx, "LGPD_EXPORTED", "lead", lead_id, {"secoes": {"lead": 1}})
    return result


@router.delete("/leads/{lead_id}/data")
def erase_lead(
    lead_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.*")),
):
    from app.application.lgpd.use_cases import EraseLeadDataUseCase

    result = EraseLeadDataUseCase(db, ctx.tenant_id).execute(lead_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    _audit(db, ctx, "LGPD_ERASED", "lead", lead_id, {"registros_afetados": result["registros_afetados"]})
    return result


@router.get("/drivers/{codigo}/export")
def export_driver(
    codigo: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    from app.application.lgpd.use_cases import ExportDriverDataUseCase

    result = ExportDriverDataUseCase(db, ctx.tenant_id).execute(codigo)
    if result is None:
        raise HTTPException(status_code=404, detail="Entregador não encontrado")
    counts = {k: len(v) for k, v in result.items() if isinstance(v, list)}
    _audit(db, ctx, "LGPD_EXPORTED", "driver", codigo, {"secoes": counts})
    return result


@router.delete("/drivers/{codigo}/data")
def erase_driver(
    codigo: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.*")),
):
    from app.application.lgpd.use_cases import EraseDriverDataUseCase

    result = EraseDriverDataUseCase(db, ctx.tenant_id).execute(codigo)
    if result is None:
        raise HTTPException(status_code=404, detail="Entregador não encontrado")
    _audit(db, ctx, "LGPD_ERASED", "driver", codigo, {"registros_afetados": result["registros_afetados"]})
    return result
