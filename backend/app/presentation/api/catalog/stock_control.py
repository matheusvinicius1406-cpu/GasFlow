"""FASE 5/6 — Conferência de estoque e devoluções pendentes de inspeção.

Regras:
- Conferência de abertura/fechamento é distinta do snapshot diário: coleta
  contagens físicas, compara registrado × físico × reservado × trânsito,
  exige motivo na divergência e só altera saldo na CONFIRMAÇÃO autorizada,
  gravando movimento CONFERENCE e auditoria (ator, data/hora, antes/depois).
- Devolução nunca volta automática ao vendável: fica PENDING_INSPECTION
  (`inventory.pending_inspection_quantity`, fora do disponível do catálogo).
  Aprovação (admin ou `inventory.return_inspect`) devolve ao vendável;
  rejeição registra destinação e não recoloca no saldo.

Permissões individuais: `inventory.conference` (criar/confirmar conferência)
e `inventory.return_inspect` (listar/inspecionar devoluções e registrar).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.inventory.stock_movement import MovementType
from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockConferenceItemModel,
    StockConferenceModel,
    StockMovementModel,
    StockReservationModel,
    StockReturnModel,
)
from app.presentation.dependencies import TenantContext, require_permission

router = APIRouter(prefix="/inventory", tags=["Inventory Control"])


# ── Schemas ──────────────────────────────────────────────


class ConferenceItemIn(BaseModel):
    product_codigo: str
    physical_quantity: int = Field(ge=0)
    reason: Optional[str] = None


class ConferenceCreate(BaseModel):
    kind: str
    notes: Optional[str] = None
    items: List[ConferenceItemIn] = Field(min_length=1)


class ConferenceConfirm(BaseModel):
    item_reasons: Dict[str, str] = Field(default_factory=dict)


class ReturnCreate(BaseModel):
    product_codigo: str
    quantity: int = Field(gt=0)
    order_codigo: Optional[str] = None
    delivery_id: Optional[str] = None
    reason: Optional[str] = None


class ReturnInspect(BaseModel):
    decision: str  # APPROVED | REJECTED
    reason: Optional[str] = None
    destination: Optional[str] = None


# ── Helpers ──────────────────────────────────────────────


def _audit(
    db: Session,
    ctx: TenantContext,
    action: str,
    resource: str,
    resource_id: str,
    before: Optional[Dict[str, Any]] = None,
    after: Optional[Dict[str, Any]] = None,
) -> None:
    SQLAlchemyAuditRepository(db).create(
        actor_id=str(ctx.user_id or ""),
        tenant_id=ctx.tenant_id,
        action=action,
        resource=resource,
        resource_id=str(resource_id),
        before_json=before,
        after_json=after,
        commit=False,
    )


def _inventory(db: Session, tenant: str, product_codigo: str) -> Optional[InventoryModel]:
    return (
        db.query(InventoryModel)
        .filter(
            InventoryModel.tenant_id == tenant,
            InventoryModel.product_codigo == product_codigo,
        )
        .with_for_update()
        .first()
    )


def _conference_dict(db: Session, model: StockConferenceModel) -> Dict[str, Any]:
    items = (
        db.query(StockConferenceItemModel)
        .filter(StockConferenceItemModel.conference_id == model.id)
        .order_by(StockConferenceItemModel.id.asc())
        .all()
    )
    return {
        "id": model.id,
        "kind": model.kind,
        "status": model.status,
        "notes": model.notes,
        "created_by": model.created_by,
        "created_at": model.created_at.isoformat() if model.created_at else None,
        "confirmed_by": model.confirmed_by,
        "confirmed_at": model.confirmed_at.isoformat() if model.confirmed_at else None,
        "items": [
            {
                "product_codigo": i.product_codigo,
                "registered_quantity": i.registered_quantity,
                "physical_quantity": i.physical_quantity,
                "reserved_quantity": i.reserved_quantity,
                "in_transit_quantity": i.in_transit_quantity,
                "divergence": i.divergence,
                "reason": i.reason,
            }
            for i in items
        ],
    }


def _return_dict(model: StockReturnModel) -> Dict[str, Any]:
    return {
        "id": model.id,
        "order_codigo": model.order_codigo,
        "delivery_id": model.delivery_id,
        "product_codigo": model.product_codigo,
        "quantity": model.quantity,
        "status": model.status,
        "reason": model.reason,
        "destination": model.destination,
        "created_by": model.created_by,
        "created_at": model.created_at.isoformat() if model.created_at else None,
        "inspected_by": model.inspected_by,
        "inspected_at": model.inspected_at.isoformat() if model.inspected_at else None,
    }


# ── Conferência ──────────────────────────────────────────


@router.post("/conferences", status_code=201)
def create_conference(
    data: ConferenceCreate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("inventory.conference")),
) -> Dict[str, Any]:
    kind = data.kind.strip().upper()
    if kind not in ("OPENING", "CLOSING"):
        raise HTTPException(status_code=422, detail="kind deve ser OPENING ou CLOSING")
    seen: set = set()
    rows: List[StockConferenceItemModel] = []
    for item in data.items:
        code = item.product_codigo.strip()
        if not code:
            raise HTTPException(status_code=422, detail="product_codigo obrigatório")
        if code in seen:
            raise HTTPException(status_code=422, detail=f"Produto duplicado na conferência: {code}")
        seen.add(code)
        inv = _inventory(db, ctx.tenant_id, code)
        if inv is None:
            raise HTTPException(status_code=404, detail=f"Inventário não encontrado para {code}")
        registered = int(inv.quantity or 0)
        divergence = int(item.physical_quantity) - registered
        rows.append(
            StockConferenceItemModel(
                tenant_id=ctx.tenant_id,
                product_codigo=code,
                registered_quantity=registered,
                physical_quantity=int(item.physical_quantity),
                reserved_quantity=int(inv.reserved_quantity or 0),
                in_transit_quantity=int(inv.in_transit_quantity or 0),
                divergence=divergence,
                reason=(item.reason or "").strip() or None,
            )
        )
    model = StockConferenceModel(
        tenant_id=ctx.tenant_id,
        kind=kind,
        status="DRAFT",
        notes=(data.notes or "").strip() or None,
        created_by=str(ctx.user_id or ""),
        created_at=datetime.utcnow(),
    )
    db.add(model)
    db.flush()
    for row in rows:
        row.conference_id = model.id
        db.add(row)
    _audit(
        db,
        ctx,
        "STOCK_CONFERENCE_CREATED",
        "stock_conference",
        str(model.id),
        after={"kind": kind, "items": len(rows)},
    )
    db.commit()
    return _conference_dict(db, model)


@router.get("/conferences")
def list_conferences(
    kind: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("inventory.conference")),
) -> Dict[str, Any]:
    query = db.query(StockConferenceModel).filter(
        StockConferenceModel.tenant_id == ctx.tenant_id
    )
    if kind:
        query = query.filter(StockConferenceModel.kind == kind.upper())
    if status:
        query = query.filter(StockConferenceModel.status == status.upper())
    models = query.order_by(StockConferenceModel.id.desc()).limit(200).all()
    return {"items": [_conference_dict(db, m) for m in models], "total": len(models)}


@router.get("/conferences/{conference_id}")
def get_conference(
    conference_id: int,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("inventory.conference")),
) -> Dict[str, Any]:
    model = (
        db.query(StockConferenceModel)
        .filter(
            StockConferenceModel.tenant_id == ctx.tenant_id,
            StockConferenceModel.id == conference_id,
        )
        .first()
    )
    if model is None:
        raise HTTPException(status_code=404, detail="Conferência não encontrada")
    return _conference_dict(db, model)


@router.post("/conferences/{conference_id}/confirm")
def confirm_conference(  # noqa: C901
    conference_id: int,
    data: ConferenceConfirm,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("inventory.conference")),
) -> Dict[str, Any]:
    model = (
        db.query(StockConferenceModel)
        .filter(
            StockConferenceModel.tenant_id == ctx.tenant_id,
            StockConferenceModel.id == conference_id,
        )
        .first()
    )
    if model is None:
        raise HTTPException(status_code=404, detail="Conferência não encontrada")
    if model.status == "CONFIRMED":
        # Idempotente: repetir a confirmação devolve o mesmo estado.
        return _conference_dict(db, model)

    items = (
        db.query(StockConferenceItemModel)
        .filter(StockConferenceItemModel.conference_id == model.id)
        .order_by(StockConferenceItemModel.id.asc())
        .all()
    )
    now = datetime.utcnow()
    actor = str(ctx.user_id or "")
    try:
        for item in items:
            if item.divergence != 0:
                reason = (data.item_reasons.get(item.product_codigo) or item.reason or "").strip()
                if not reason:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Divergência de {item.divergence} em {item.product_codigo} "
                            "exige motivo para confirmar"
                        ),
                    )
                item.reason = reason
            inv = _inventory(db, ctx.tenant_id, item.product_codigo)
            if inv is None:
                raise HTTPException(status_code=404, detail=f"Inventário não encontrado para {item.product_codigo}")
            # Recalcula contra o saldo atual (evita confirmação obsoleta).
            if int(inv.quantity or 0) != int(item.registered_quantity):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Saldo de {item.product_codigo} mudou após a coleta "
                        f"(registrado: {item.registered_quantity}, atual: {inv.quantity})"
                    ),
                )
            before = {
                "quantity": inv.quantity,
                "quantity_full": inv.quantity_full,
                "reserved_quantity": inv.reserved_quantity,
                "in_transit_quantity": inv.in_transit_quantity,
            }
            target = int(item.physical_quantity)
            if target != int(inv.quantity or 0):
                delta = target - int(inv.quantity or 0)
                # Conferência conta cilindros operáveis (cheios): ajusta
                # quantity e quantity_full juntos; preserva quantity_empty.
                result = db.execute(
                    text(
                        "UPDATE inventory SET quantity = :target, "
                        "quantity_full = quantity_full + :delta, updated_at = :now "
                        "WHERE tenant_id = :tenant AND product_codigo = :code"
                    ),
                    {
                        "target": target,
                        "delta": delta,
                        "now": now,
                        "tenant": ctx.tenant_id,
                        "code": item.product_codigo,
                    },
                )
                if getattr(result, "rowcount", 0) == 0:
                    raise HTTPException(status_code=404, detail=f"Inventário não encontrado para {item.product_codigo}")
                db.add(
                    StockMovementModel(
                        product_codigo=item.product_codigo,
                        type=MovementType.CONFERENCE.value,
                        quantity=abs(delta),
                        quantity_full_delta=delta,
                        quantity_empty_delta=0,
                        reason=item.reason
                        or f"Conferência {model.kind} #{model.id} sem divergência",
                        reference_type="STOCK_CONFERENCE",
                        reference_id=str(model.id),
                        balance_before=int(before["quantity"]),
                        balance_after=target,
                        created_at=now,
                        created_by=actor,
                    )
                )
                _audit(
                    db,
                    ctx,
                    "STOCK_CONFERENCE_CONFIRMED",
                    "stock_conference",
                    str(model.id),
                    before=before,
                    after={"quantity": target, "product_codigo": item.product_codigo},
                )
        model.status = "CONFIRMED"
        model.confirmed_by = actor
        model.confirmed_at = now
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return _conference_dict(db, model)


# ── Devoluções pendentes de inspeção ─────────────────────


@router.post("/returns", status_code=201)
def create_return(  # noqa: C901
    data: ReturnCreate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("inventory.return_inspect")),
) -> Dict[str, Any]:
    """Registra devolução/retorno físico pendente de inspeção.

    Com `delivery_id` o retorno é o retorno físico de uma entrega FAILED ou
    CANCELLED que está em trânsito: `in_transit_quantity` cai e
    `pending_inspection_quantity` sobe (nunca vai para o vendável).
    Sem `delivery_id`, registra uma devolução manual que entra direto na
    pendência de inspeção.
    """
    from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord

    code = data.product_codigo.strip()
    inv = _inventory(db, ctx.tenant_id, code)
    if inv is None:
        raise HTTPException(status_code=404, detail=f"Inventário não encontrado para {code}")
    qty = int(data.quantity)
    delivery_id = (data.delivery_id or "").strip() or None
    order_codigo = (data.order_codigo or "").strip() or None
    now = datetime.utcnow()
    actor = str(ctx.user_id or "")
    transit_return = False
    try:
        if delivery_id:
            delivery = (
                db.query(DeliveryRecord)
                .filter(
                    DeliveryRecord.tenant_id == ctx.tenant_id,
                    DeliveryRecord.delivery_id == delivery_id,
                )
                .with_for_update()
                .first()
            )
            if delivery is None:
                raise HTTPException(status_code=404, detail="Entrega não encontrada")
            if (delivery.status or "").upper() not in ("FAILED", "CANCELLED"):
                raise HTTPException(
                    status_code=409,
                    detail="Retorno físico só pode ser registrado para entrega FAILED ou CANCELLED",
                )
            order_codigo = order_codigo or delivery.order_id
            dispatched_rows = (
                db.query(StockMovementModel)
                .filter(
                    StockMovementModel.reference_type == "DELIVERY",
                    StockMovementModel.reference_id.like(f"{delivery_id}:dispatch:%"),
                    StockMovementModel.product_codigo == code,
                    StockMovementModel.type == MovementType.DISPATCH.value,
                )
                .all()
            )
            dispatched = sum(int(m.quantity or 0) for m in dispatched_rows)
            if dispatched <= 0:
                raise HTTPException(
                    status_code=409,
                    detail="Não há saída em trânsito para esta entrega e produto",
                )
            already_rows = (
                db.query(StockReturnModel)
                .filter(
                    StockReturnModel.tenant_id == ctx.tenant_id,
                    StockReturnModel.delivery_id == delivery_id,
                    StockReturnModel.product_codigo == code,
                )
                .all()
            )
            already_qty = sum(int(r.quantity or 0) for r in already_rows)
            if already_qty + qty > dispatched:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Retorno excede o trânsito da entrega (despachado: {dispatched}, "
                        f"já registrado: {already_qty})"
                    ),
                )
            result = db.execute(
                text(
                    "UPDATE inventory SET in_transit_quantity = in_transit_quantity - :qty, "
                    "pending_inspection_quantity = pending_inspection_quantity + :qty, updated_at = :now "
                    "WHERE tenant_id = :tenant AND product_codigo = :code "
                    "AND in_transit_quantity >= :qty"
                ),
                {"qty": qty, "now": now, "tenant": ctx.tenant_id, "code": code},
            )
            if getattr(result, "rowcount", 0) == 0:
                raise HTTPException(status_code=409, detail="Trânsito inconsistente no inventário")
            # Produto voltou ao depósito: encerra a reserva DISPATCHED do pedido.
            reservation = (
                db.query(StockReservationModel)
                .filter(
                    StockReservationModel.tenant_id == ctx.tenant_id,
                    StockReservationModel.order_codigo == order_codigo,
                    StockReservationModel.product_codigo == code,
                    StockReservationModel.status == "DISPATCHED",
                )
                .first()
            )
            if reservation is not None:
                reservation.status = "RELEASED"
                reservation.updated_at = now
            transit_return = True

        model = StockReturnModel(
            tenant_id=ctx.tenant_id,
            order_codigo=order_codigo,
            delivery_id=delivery_id,
            product_codigo=code,
            quantity=qty,
            status="PENDING_INSPECTION",
            reason=(data.reason or "").strip() or None,
            created_by=actor,
            created_at=now,
        )
        db.add(model)
        db.flush()
        if not transit_return:
            # Nunca volta ao vendável: fica separado em pending_inspection_quantity.
            db.execute(
                text(
                    "UPDATE inventory SET pending_inspection_quantity = "
                    "pending_inspection_quantity + :qty, updated_at = :now "
                    "WHERE tenant_id = :tenant AND product_codigo = :code"
                ),
                {"qty": qty, "now": now, "tenant": ctx.tenant_id, "code": code},
            )
        db.add(
            StockMovementModel(
                product_codigo=code,
                type=MovementType.RETURN_PENDING.value,
                quantity=qty,
                quantity_full_delta=0,
                quantity_empty_delta=0,
                reason=(
                    f"Retorno físico de trânsito pendente de inspeção #{model.id}"
                    if transit_return
                    else f"Devolução pendente de inspeção #{model.id}"
                )
                + (f" — {model.reason}" if model.reason else ""),
                reference_type="STOCK_RETURN",
                reference_id=str(model.id),
                balance_before=int(inv.quantity or 0),
                balance_after=int(inv.quantity or 0),
                created_at=now,
                created_by=actor,
            )
        )
        _audit(
            db,
            ctx,
            "STOCK_RETURN_CREATED",
            "stock_return",
            str(model.id),
            after={
                "product_codigo": code,
                "quantity": qty,
                "status": model.status,
                "delivery_id": delivery_id,
                "order_codigo": order_codigo,
                "source": "TRANSIT" if transit_return else "MANUAL",
            },
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return _return_dict(model)



@router.get("/returns")
def list_returns(
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("inventory.return_inspect")),
) -> Dict[str, Any]:
    query = db.query(StockReturnModel).filter(StockReturnModel.tenant_id == ctx.tenant_id)
    if status:
        query = query.filter(StockReturnModel.status == status.upper())
    models = query.order_by(StockReturnModel.id.desc()).limit(200).all()
    return {"items": [_return_dict(m) for m in models], "total": len(models)}


@router.post("/returns/{return_id}/inspect")
def inspect_return(  # noqa: C901
    return_id: int,
    data: ReturnInspect,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("inventory.return_inspect")),
) -> Dict[str, Any]:
    decision = data.decision.strip().upper()
    if decision not in ("APPROVED", "REJECTED"):
        raise HTTPException(status_code=422, detail="decision deve ser APPROVED ou REJECTED")
    model = (
        db.query(StockReturnModel)
        .filter(
            StockReturnModel.tenant_id == ctx.tenant_id,
            StockReturnModel.id == return_id,
        )
        .with_for_update()
        .first()
    )
    if model is None:
        raise HTTPException(status_code=404, detail="Devolução não encontrada")
    if model.status != "PENDING_INSPECTION":
        if model.status == decision:
            return _return_dict(model)  # idempotente
        raise HTTPException(
            status_code=409,
            detail=f"Devolução #{return_id} já inspecionada como {model.status}",
        )
    if decision == "REJECTED" and not (data.reason or "").strip():
        raise HTTPException(status_code=422, detail="Rejeição exige motivo")
    inv = _inventory(db, ctx.tenant_id, model.product_codigo)
    if inv is None:
        raise HTTPException(status_code=404, detail=f"Inventário não encontrado para {model.product_codigo}")
    now = datetime.utcnow()
    actor = str(ctx.user_id or "")
    qty = int(model.quantity or 0)
    try:
        if int(inv.pending_inspection_quantity or 0) < qty:
            raise HTTPException(
                status_code=409,
                detail="Pendência de inspeção inconsistente no inventário",
            )
        if decision == "APPROVED":
            res = db.execute(
                text(
                    "UPDATE inventory SET pending_inspection_quantity = "
                    "pending_inspection_quantity - :qty, quantity = quantity + :qty, "
                    "quantity_full = quantity_full + :qty, updated_at = :now "
                    "WHERE tenant_id = :tenant AND product_codigo = :code "
                    "AND pending_inspection_quantity >= :qty"
                ),
                {"qty": qty, "now": now, "tenant": ctx.tenant_id, "code": model.product_codigo},
            )
            if getattr(res, "rowcount", 0) == 0:
                raise HTTPException(
                    status_code=409,
                    detail="Pendência de inspeção inconsistente no inventário",
                )
            movement_type = MovementType.RETURN_APPROVED.value
            reason = data.reason or f"Devolução #{model.id} aprovada na inspeção"
            balance_after = int(inv.quantity or 0) + qty
        else:
            res = db.execute(
                text(
                    "UPDATE inventory SET pending_inspection_quantity = "
                    "pending_inspection_quantity - :qty, updated_at = :now "
                    "WHERE tenant_id = :tenant AND product_codigo = :code "
                    "AND pending_inspection_quantity >= :qty"
                ),
                {"qty": qty, "now": now, "tenant": ctx.tenant_id, "code": model.product_codigo},
            )
            if getattr(res, "rowcount", 0) == 0:
                raise HTTPException(
                    status_code=409,
                    detail="Pendência de inspeção inconsistente no inventário",
                )
            movement_type = MovementType.RETURN_REJECTED.value
            reason = f"Devolução #{model.id} rejeitada: {data.reason}"
            balance_after = int(inv.quantity or 0)
        model.status = decision
        model.inspected_by = actor
        model.inspected_at = now
        if data.reason:
            model.reason = data.reason.strip()
        if data.destination:
            model.destination = data.destination.strip()
        db.add(
            StockMovementModel(
                product_codigo=model.product_codigo,
                type=movement_type,
                quantity=qty,
                quantity_full_delta=qty if decision == "APPROVED" else 0,
                quantity_empty_delta=0,
                reason=reason,
                reference_type="STOCK_RETURN",
                reference_id=str(model.id),
                balance_before=int(inv.quantity or 0),
                balance_after=balance_after,
                created_at=now,
                created_by=actor,
            )
        )
        _audit(
            db,
            ctx,
            "STOCK_RETURN_APPROVED" if decision == "APPROVED" else "STOCK_RETURN_REJECTED",
            "stock_return",
            str(model.id),
            before={"status": "PENDING_INSPECTION"},
            after={
                "status": decision,
                "product_codigo": model.product_codigo,
                "quantity": qty,
                "destination": model.destination,
            },
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return _return_dict(model)
