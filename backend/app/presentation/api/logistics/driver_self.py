"""Driver Self API — entregador autenticado pela auth principal (`/auth/login`).

Namespace `/driver/*`, protegido por `require_driver`. Reaproveita a sessão do
operador (access JWT + refresh), logo herda de graça o gate de
`must_change_password` no HTTP e no WebSocket — sem um segundo subsistema de
login.

Escopo: toda query filtra por `ctx.tenant_id` E `ctx.driver_id`. O `driver_id`
é o `delivery_drivers.codigo`, a identidade usada em `delivery_records`.

O login legado em `driver_api.py` (`/api/driver/v1/auth/login`) fica como
caminho antigo — ver `# LEGACY` lá. Não estenda aquele fluxo.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
import logging
import math

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from app.domain.security.models import SystemRole, TenantContext
from app.presentation.dependencies import require_driver, require_role

# Handlers compartilhados das ações de entrega — a nota completa está na seção
# "Ações de entrega" mais abaixo.
from app.presentation.api.logistics.driver_api import (
    ActionRequest,
    AvailabilityRequest,
    LocationUpdate,
    handle_accept_delivery,
    handle_arrive_delivery,
    handle_complete_delivery,
    handle_fail_delivery,
    handle_set_availability,
    handle_start_delivery,
    handle_update_location,
)

logger = logging.getLogger("gasflow.driver.self")

router = APIRouter(prefix="/driver", tags=["driver-self"])

# Fase 4 — ingestão em lote de posições
MAX_LOCATION_BATCH = 500

# Fase 3 — histórico e comprovantes
HISTORY_STATUSES = ("DELIVERED", "FAILED")
TERMINAL_STATUSES = frozenset(HISTORY_STATUSES)
MAX_PHOTOS_PER_DELIVERY = 3
MAX_SIGNATURES_PER_DELIVERY = 1


def _db() -> DBSession:
    from app.infrastructure.database.init_db import engine

    return DBSession(bind=engine)


def _safe_coordinate_pair(lat: Any, lng: Any) -> tuple[Optional[float], Optional[float]]:
    """Coordenada utilizável? Fora da faixa geográfica vira `None`.

    O app usa `address.lat/lng` para navegar. Um valor corrompido no banco
    (texto, NaN, 91°) não pode chegar ao celular como se fosse posição real:
    o contrato devolve `null`, que a UI trata como "coordenada ausente".
    """
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None, None
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        return None, None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        return None, None
    return lat_f, lng_f


def _customer_phones(db: DBSession, tenant_id: str, codigos) -> dict:
    """Telefone do cliente por código, sempre escopado no tenant.

    O app usa o telefone no botão "Ligar" da tela de entrega. `DeliveryRecord`
    só guarda o `customer_codigo`, então resolvemos no cadastro de clientes.
    Cadastro ausente não é erro: o campo fica vazio (o app esconde/ignora).
    """
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository

    wanted = {c for c in codigos if c}
    if not wanted:
        return {}
    repo = SQLAlchemyClientRepository(db, tenant_id)
    phones = {}
    for codigo in wanted:
        client = repo.buscar_por_codigo(codigo)
        if client and client.telefone:
            phones[codigo] = client.telefone
    return phones


@router.get("/deliveries")
async def list_my_deliveries(
    status: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    ctx: TenantContext = Depends(require_driver),
):
    """Lista apenas as entregas do próprio entregador, no próprio tenant."""
    if not ctx.driver_id:
        # Invariante: role=DRIVER ⟹ driver_id preenchido. Defensivo — o gate de
        # `require_driver` já restringe o acesso por role.
        raise HTTPException(status_code=403, detail="Driver not linked to a delivery_driver")

    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )

    db = _db()
    try:
        repo = SQLAlchemyDeliveryPersistenceRepository(db, tenant_id=ctx.tenant_id)
        records = repo.list_deliveries(status=status, driver_id=ctx.driver_id, limit=limit, offset=offset)
        phones = _customer_phones(db, ctx.tenant_id, [r.customer_codigo for r in records])
        deliveries = []
        for r in records:
            item = r.to_dict()
            item["phone"] = phones.get(r.customer_codigo or "")
            address = item.get("address") or {}
            lat, lng = _safe_coordinate_pair(address.get("lat"), address.get("lng"))
            address["lat"] = lat
            address["lng"] = lng
            # Origem declarada da coordenada (nunca inventada): o snapshot do
            # endereço da entrega. Sem par válido, origem é `None`.
            address["coordinate_source"] = "DELIVERY_ADDRESS" if lat is not None else None
            item["address"] = address
            deliveries.append(item)
        return {"deliveries": deliveries}
    finally:
        db.close()


@router.get("/history")
async def get_my_history(
    status: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    ctx: TenantContext = Depends(require_driver),
):
    """Histórico de entregas concluídas/falhas do próprio entregador.

    Só estados finais (`DELIVERED`/`FAILED`) entram no histórico: entrega em
    andamento continua na rota do dia. Escopo duplo por construção
    (`ctx.tenant_id` + `ctx.driver_id`); outro entregador nunca aparece.

    `has_more` é calculado buscando `limit + 1` linhas — não faz `count(*)`
    em toda a tabela a cada página.
    """
    if not ctx.driver_id:
        raise HTTPException(status_code=403, detail="Driver not linked to a delivery_driver")

    statuses: tuple[str, ...] = HISTORY_STATUSES
    if status:
        wanted = status.strip().upper()
        if wanted not in HISTORY_STATUSES:
            raise HTTPException(status_code=400, detail="HISTORY_STATUS_INVALID")
        statuses = (wanted,)

    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )

    db = _db()
    try:
        repo = SQLAlchemyDeliveryPersistenceRepository(db, tenant_id=ctx.tenant_id)
        records = repo.list_deliveries(
            statuses=list(statuses),
            driver_id=ctx.driver_id,
            limit=limit + 1,
            offset=offset,
        )
        has_more = len(records) > limit
        records = records[:limit]
        phones = _customer_phones(db, ctx.tenant_id, [r.customer_codigo for r in records])
        items = []
        for r in records:
            item = r.to_dict()
            item["phone"] = phones.get(r.customer_codigo or "")
            address = item.get("address") or {}
            lat, lng = _safe_coordinate_pair(address.get("lat"), address.get("lng"))
            address["lat"] = lat
            address["lng"] = lng
            address["coordinate_source"] = "DELIVERY_ADDRESS" if lat is not None else None
            item["address"] = address
            media = (r.proof_data or {}).get("media") if isinstance(r.proof_data, dict) else None
            item["proof"] = {
                "type": r.proof_type,
                "media_count": len(media) if isinstance(media, list) else 0,
                "has_signature": bool(
                    isinstance(media, list)
                    and any(isinstance(m, dict) and m.get("kind") == "SIGNATURE" for m in media)
                ),
            }
            items.append(item)
        return {"deliveries": items, "has_more": has_more}
    finally:
        db.close()


@router.get("/me")
async def get_my_profile(ctx: TenantContext = Depends(require_driver)):
    """Perfil do entregador autenticado (nome, janela LGPD e cadência).

    Espelha o contrato do `/api/v1/driver/me` legado, mas autenticado pela auth
    principal — é o que o app do entregador migrado consome.
    """
    if not ctx.driver_id:
        raise HTTPException(status_code=403, detail="Driver not linked to a delivery_driver")

    from app.infrastructure.repositories.delivery_repository import SQLAlchemyDeliveryDriverRepository

    db = _db()
    try:
        repo = SQLAlchemyDeliveryDriverRepository(db, tenant_id=ctx.tenant_id)
        model = repo.find_by_id_as_model(ctx.driver_id)
        if not model:
            raise HTTPException(status_code=404, detail="Driver not found")

        tracking_interval = 120
        work_hours: Optional[str] = None
        try:
            from app.application.settings.settings_service import SettingsService

            svc = SettingsService(db)
            tracking_interval = max(15, int(svc.get_value("driver.tracking.interval_seconds", 120)))
            start = str(svc.get_value("driver.work_hours.start", "06:00"))
            end = str(svc.get_value("driver.work_hours.end", "22:00"))
            if start and end:
                work_hours = f"{start}-{end}"
        except Exception:
            logger.debug("driver.settings_unavailable", exc_info=True)
            pass

        # Fase 3.3: distância do dia calculada do histórico (antes era sempre 0).
        from app.infrastructure.repositories.delivery_persistence_repository import (
            SQLAlchemyDriverLocationRepository,
        )

        today_distance_km = SQLAlchemyDriverLocationRepository(db).today_distance_km(ctx.tenant_id, model.codigo)

        return {
            "driver_id": model.codigo,
            "name": model.nome,
            "phone": model.telefone,
            "status": model.status or "AVAILABLE",
            "active": bool(model.ativo),
            "tenant_id": model.tenant_id or "default",
            "tracking_interval_seconds": tracking_interval,
            "work_hours": work_hours,
            "today_distance_km": today_distance_km,
        }
    finally:
        db.close()


# ── Ações de entrega — auth principal ─────────────────────────────────────
#
# As ações existiam só em `/api/v1/driver/*` (`driver_v1` → `_authenticate_driver`),
# que aceita **sessão de driver no banco** ou **JWT de escopo `mobile`**. O app
# loga em `/auth/login` (auth principal) e não tem nenhum dos dois → 401 em
# aceitar/iniciar/concluir/falhar. Aqui as mesmas ações ficam no namespace do
# app, atrás de `require_driver`, escopadas por `ctx.tenant_id` e `ctx.driver_id`.
#
# Os handlers de `driver_api.py` são reaproveitados: a lógica de transição de
# estado, a idempotência DB-backed e a publicação no barramento são as mesmas.
# O passo seguinte da migração move esses handlers para um módulo compartilhado
# e aposenta `driver_api`/`driver_v1` — junto da página web `/driver`, que ainda
# é o outro consumidor do namespace antigo.


def _shared_ctx(ctx: TenantContext) -> Dict[str, Any]:
    """Adapta o `TenantContext` ao dict que os handlers compartilhados esperam."""
    if not ctx.driver_id:
        raise HTTPException(status_code=403, detail="Driver not linked to a delivery_driver")
    return {"tenant_id": ctx.tenant_id, "driver_id": ctx.driver_id, "role": str(ctx.role)}


# ── Disponibilidade — auth principal ──────────────────────────────────────
#
# O toggle existia só em `/api/v1/driver/availability`, que aceita sessão de
# driver no banco ou JWT de escopo `mobile`. O app loga em `/auth/login` e por
# isso recebia 401. Aqui a mesma operação fica atrás de `require_driver`, sempre
# escopada por `ctx.tenant_id`/`ctx.driver_id` — o entregador só muda o próprio
# estado, nunca o de outro tenant.


@router.post("/availability")
async def set_my_availability(
    req: AvailabilityRequest,
    ctx: TenantContext = Depends(require_driver),
):
    """Entregador alterna o próprio estado (AVAILABLE, PAUSED, UNAVAILABLE)."""
    return await handle_set_availability(_shared_ctx(ctx), req)


@router.post("/deliveries/{delivery_id}/accept")
async def accept_my_delivery(
    delivery_id: str,
    req: ActionRequest = ActionRequest(),
    ctx: TenantContext = Depends(require_driver),
):
    """Aceita a entrega atribuída ao próprio entregador."""
    return await handle_accept_delivery(_shared_ctx(ctx), delivery_id, req)


@router.post("/deliveries/{delivery_id}/start")
async def start_my_delivery(
    delivery_id: str,
    req: ActionRequest = ActionRequest(),
    ctx: TenantContext = Depends(require_driver),
):
    """Inicia a rota da entrega do próprio entregador."""
    return await handle_start_delivery(_shared_ctx(ctx), delivery_id, req)


@router.post("/deliveries/{delivery_id}/arrive")
async def arrive_my_delivery(
    delivery_id: str,
    req: ActionRequest = ActionRequest(),
    ctx: TenantContext = Depends(require_driver),
):
    """Marca chegada ao destino."""
    return await handle_arrive_delivery(_shared_ctx(ctx), delivery_id, req)


@router.post("/deliveries/{delivery_id}/complete")
async def complete_my_delivery(
    delivery_id: str,
    req: ActionRequest = ActionRequest(),
    ctx: TenantContext = Depends(require_driver),
):
    """Conclui a entrega (com prova opcional)."""
    return await handle_complete_delivery(_shared_ctx(ctx), delivery_id, req)


@router.post("/deliveries/{delivery_id}/fail")
async def fail_my_delivery(
    delivery_id: str,
    req: ActionRequest,
    ctx: TenantContext = Depends(require_driver),
):
    """Reporta falha na entrega."""
    return await handle_fail_delivery(_shared_ctx(ctx), delivery_id, req)


# ── Fase 4: ingestão em lote + realtime ────────────────────────────────────


class DriverLocationPoint(BaseModel):
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    accuracy_m: Optional[float] = None
    speed_kmh: Optional[float] = None
    heading_deg: Optional[float] = None
    recorded_at: Optional[datetime] = None


class DriverLocationsBatch(BaseModel):
    points: List[DriverLocationPoint] = Field(default_factory=list)


@router.post("/locations")
async def ingest_locations(
    payload: DriverLocationsBatch,
    ctx: TenantContext = Depends(require_driver),
):
    """Recebe o lote de posições do próprio entregador (app/offline queue).

    - Escopo garantido por `require_driver` + `ctx.driver_id` (nunca aceita de
      outro entregador/tenant).
    - Work-hours (LGPD) e histórico append-only ficam em `DriverLocationService`.
    - Publica no barramento realtime existente (`driver.location_updated`),
      que já roteia para `tenant:{id}` / `driver:{id}` / `operations:{id}`.
    """
    if not ctx.driver_id:
        raise HTTPException(status_code=403, detail="Driver not linked to a delivery_driver")
    if len(payload.points) > MAX_LOCATION_BATCH:
        raise HTTPException(status_code=400, detail=f"batch too large (max {MAX_LOCATION_BATCH})")
    if not payload.points:
        return {"accepted": 0}

    from app.application.delivery.driver_location_service import (
        DriverLocationService,
        WorkHoursViolation,
    )

    db = _db()
    try:
        service = DriverLocationService(db, ctx.tenant_id, ctx.driver_id or "")
        try:
            result = service.ingest_batch([p.model_dump() for p in payload.points])
        except WorkHoursViolation as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"accepted": int(result.get("accepted", 0))}
    finally:
        db.close()


@router.post("/location")
async def update_my_location(
    req: LocationUpdate,
    ctx: TenantContext = Depends(require_driver),
):
    """Posição do próprio entregador — alias principal do ingest legado.

    Mesma semântica do handler compartilhado: janela LGPD (403 fora dela),
    throttle de 10 s e evento realtime. O caminho em lote
    (`POST /driver/locations`) segue sendo o preferido para o app offline.
    """
    return await handle_update_location(_shared_ctx(ctx), req)


@router.post("/deliveries/{delivery_id}/proof")
async def upload_my_delivery_proof(
    delivery_id: str,
    kind: str = Form(..., description="PHOTO ou SIGNATURE"),
    file: UploadFile = File(...),
    notes: str = Form(""),
    ctx: TenantContext = Depends(require_driver),
):
    """Anexa foto ou assinatura à entrega do próprio entregador.

    - autoria derivada do token (`ctx.driver_id`), nunca do corpo;
    - só a entrega atribuída a ele, no próprio tenant (404 caso contrário);
    - entrega já finalizada não aceita novo comprovante (409);
    - imagem é decodificada/re-codificada (Pillow) e o SHA-256 fica no banco;
    - limite de 3 fotos e 1 assinatura por entrega.
    """
    if not ctx.driver_id:
        raise HTTPException(status_code=403, detail="Driver not linked to a delivery_driver")

    from app.application.delivery.proof_storage import (
        MAX_UPLOAD_BYTES,
        ProofValidationError,
        store_image,
    )
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    normalized_kind = (kind or "").strip().upper()
    if normalized_kind not in ("PHOTO", "SIGNATURE"):
        raise HTTPException(status_code=400, detail="PROOF_KIND_INVALID")

    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="PROOF_TOO_LARGE")

    db = _db()
    try:
        record = (
            db.query(DeliveryRecord)
            .filter(
                DeliveryRecord.tenant_id == ctx.tenant_id,
                DeliveryRecord.delivery_id == delivery_id,
            )
            .first()
        )
        if not record or record.driver_id != ctx.driver_id:
            raise HTTPException(status_code=404, detail="DELIVERY_NOT_FOUND")
        if record.status in TERMINAL_STATUSES:
            raise HTTPException(status_code=409, detail="PROOF_LOCKED: delivery already finished")

        data = dict(record.proof_data or {}) if isinstance(record.proof_data, dict) else {}
        media = list(data.get("media") or [])
        same_kind = [m for m in media if isinstance(m, dict) and m.get("kind") == normalized_kind]
        limit = MAX_SIGNATURES_PER_DELIVERY if normalized_kind == "SIGNATURE" else MAX_PHOTOS_PER_DELIVERY
        if len(same_kind) >= limit:
            raise HTTPException(status_code=409, detail="PROOF_MEDIA_LIMIT")

        try:
            stored = store_image(
                kind=normalized_kind,
                tenant_id=ctx.tenant_id,
                delivery_id=delivery_id,
                raw=raw,
            )
        except ProofValidationError as exc:
            raise HTTPException(status_code=400, detail=f"PROOF_INVALID: {exc}") from exc

        if notes:
            stored["notes"] = notes[:280]
        stored["uploaded_by"] = ctx.driver_id
        media.append(stored)
        data["media"] = media
        record.proof_data = data
        if not record.proof_type:
            record.proof_type = normalized_kind
        db.add(record)
        db.commit()
        return {"success": True, "proof": stored}
    finally:
        db.close()


@router.get("/deliveries/{delivery_id}/proof/{proof_id}")
async def get_my_delivery_proof(
    delivery_id: str,
    proof_id: str,
    ctx: TenantContext = Depends(require_driver),
):
    """Baixa o comprovante — somente o entregador atribuído à entrega."""
    if not ctx.driver_id:
        raise HTTPException(status_code=403, detail="Driver not linked to a delivery_driver")

    from app.application.delivery.proof_storage import resolve_stored_path
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    db = _db()
    try:
        record = (
            db.query(DeliveryRecord)
            .filter(
                DeliveryRecord.tenant_id == ctx.tenant_id,
                DeliveryRecord.delivery_id == delivery_id,
            )
            .first()
        )
        if not record or record.driver_id != ctx.driver_id:
            raise HTTPException(status_code=404, detail="DELIVERY_NOT_FOUND")
        data = record.proof_data if isinstance(record.proof_data, dict) else {}
        entry = next(
            (
                m
                for m in (data.get("media") or [])
                if isinstance(m, dict) and m.get("proof_id") == proof_id
            ),
            None,
        )
        if not entry:
            raise HTTPException(status_code=404, detail="PROOF_NOT_FOUND")
        path = resolve_stored_path(str(entry.get("stored_name") or ""))
        if not path:
            raise HTTPException(status_code=410, detail="PROOF_FILE_MISSING")
        return FileResponse(
            path,
            media_type=str(entry.get("media_type") or "application/octet-stream"),
            filename=f"{proof_id}.{path.suffix.lstrip('.')}",
        )
    finally:
        db.close()


@router.get("/locations/history")
async def get_location_history(
    driver_id: str = Query(..., min_length=1),
    from_ts: Optional[datetime] = None,
    to_ts: Optional[datetime] = None,
    limit: int = Query(500, ge=1, le=5000),
    ctx: TenantContext = Depends(require_role(SystemRole.ADMIN, SystemRole.OPERATOR)),
):
    """Histórico de posições de um entregador (operador/admin), escopado por tenant."""
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDriverLocationRepository,
    )

    db = _db()
    try:
        repo = SQLAlchemyDriverLocationRepository(db)
        rows = repo.get_history(ctx.tenant_id, driver_id, from_ts=from_ts, to_ts=to_ts, limit=limit)
        return {
            "driver_id": driver_id,
            "count": len(rows),
            "points": [
                {
                    "latitude": r.latitude,
                    "longitude": r.longitude,
                    "accuracy_m": r.accuracy_m,
                    "speed_kmh": r.speed_kmh,
                    "heading_deg": r.heading_deg,
                    "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
                }
                for r in rows
            ],
        }
    finally:
        db.close()
