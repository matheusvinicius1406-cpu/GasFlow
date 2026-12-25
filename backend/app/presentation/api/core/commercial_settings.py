"""Configurações comerciais — API administrativa do Desktop.

Somente administrador lê e grava. Nenhum valor comercial é presumido:
campos pendentes de decisão comercial são expostos explicitamente e o
`ordering_enabled` não é alterado por esta API (permanece como está).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.application.commerce.config import (
    DEFAULT_TIMEZONE,
    DEFAULT_WEEKLY_SCHEDULE,
    load_commercial_config,
    now_in_timezone,
    product_matches_blocked_terms,
)
from app.application.commerce.rules import (
    ABOVE_4KM_FEE,
    FREE_DELIVERY_MAX_KM,
    MAX_INSTALLMENTS,
    WATER_MAX_KM,
    resolve_depot_coordinates,
)
from app.application.product.use_cases import UpdateProductUseCase
from app.application.settings.settings_service import SettingsService
from app.domain.money import money_to_json_number
from app.domain.security.models import TenantContext
from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.infrastructure.repositories.settings_model import SystemSettingModel
from app.presentation.dependencies import require_admin
from app.presentation.schemas.money import NonNegativeMoney

router = APIRouter(prefix="/settings/commercial", tags=["Commercial Settings"])

_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

_DAY_LABELS = {
    0: "Segunda-feira",
    1: "Terça-feira",
    2: "Quarta-feira",
    3: "Quinta-feira",
    4: "Sexta-feira",
    5: "Sábado",
    6: "Domingo",
}

# Decisões comerciais ainda não fornecidas pelo responsável. A interface
# apenas exibe; nada aqui vira valor presumido.
PENDING_COMMERCIAL_DECISIONS: List[Dict[str, str]] = [
    {
        "key": "authorized_employees",
        "title": "Funcionários autorizados",
        "detail": "Nenhum funcionário recebe permissão de estoque automaticamente; conceda individualmente.",
    },
    {
        "key": "depot_coordinates",
        "title": "Coordenadas oficiais do depósito",
        "detail": "Enquanto ausentes, o cálculo de frete/distância por rota real fica desabilitado.",
    },
    {
        "key": "maracuera_spelling",
        "title": "Grafia definitiva de Maracuera",
        "detail": "A lista mantém a grafia 'Maracuera' até confirmação do responsável.",
    },
    {
        "key": "minimum_order",
        "title": "Pedido mínimo",
        "detail": "Não definido; enquanto ausente o site bloqueia novos pedidos.",
    },
    {
        "key": "p13_max_distance",
        "title": "Distância máxima do P13",
        "detail": "Não definido; acima de 4 km aplica-se a taxa fixa de R$ 5,00.",
    },
    {
        "key": "debit_vs_credit_price",
        "title": "Preço diferenciado entre débito e crédito",
        "detail": "Hoje débito e crédito 1x usam o mesmo preço de cartão do produto.",
    },
    {
        "key": "mixed_installments",
        "title": "Parcelamento em compra mista",
        "detail": "Combinação de parcelamento em pedido misto ainda depende de decisão comercial.",
    },
    {
        "key": "rejected_destination",
        "title": "Destinação de produto reprovado",
        "detail": "Registrada como texto livre; não há fluxo automático de descarte/avariados.",
    },
]


# ── Schemas ──────────────────────────────────────────────


class DayScheduleIn(BaseModel):
    start: str
    end: str


class CommercialSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekly_schedule: Optional[Dict[str, Optional[DayScheduleIn]]] = None
    delivery_neighborhoods: Optional[List[str]] = None
    cancellation_policy: Optional[str] = None
    timezone: Optional[str] = None
    depot_latitude: Optional[float] = None
    depot_longitude: Optional[float] = None
    clear_depot: bool = False
    # Metadados da coordenada oficial (não são inferidos; preenchidos pelo responsável).
    depot_label: Optional[str] = None
    depot_address: Optional[str] = None
    depot_precision_m: Optional[float] = None
    depot_source: Optional[str] = None
    depot_responsible: Optional[str] = None
    depot_verified_at: Optional[str] = None


class ProductPriceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preco: Optional[NonNegativeMoney] = None
    cartao_habilitado: Optional[bool] = None
    preco_cartao_1x: Optional[NonNegativeMoney] = None
    preco_cartao_2x: Optional[NonNegativeMoney] = None
    clear_preco_cartao_2x: bool = False


# ── Helpers ──────────────────────────────────────────────


def _audit(
    db: Session,
    ctx: TenantContext,
    action: str,
    resource: str,
    resource_id: str,
    before: Dict[str, Any],
    after: Dict[str, Any],
) -> None:
    SQLAlchemyAuditRepository(db).create(
        actor_id=str(ctx.user_id or ""),
        tenant_id=ctx.tenant_id,
        action=action,
        resource=resource,
        resource_id=resource_id,
        before_json=before,
        after_json=after,
        platform="desktop",
        commit=False,
    )


def _ensure_setting(db: Session, key: str, category: str = "operations", description: str = "") -> SystemSettingModel:
    row = db.get(SystemSettingModel, key)
    if row is None:
        row = SystemSettingModel(
            id=key,
            category=category,
            value=None,
            description=description or key,
            is_editable=True,
            updated_by="system:seed",
        )
        db.add(row)
        db.flush()
    return row


def _product_dict(product: Any, blocked_terms: List[str]) -> Dict[str, Any]:
    return {
        "codigo": product.codigo,
        "nome": product.nome,
        "tipo": product.tipo,
        "ativo": bool(product.ativo),
        "bloqueado": product_matches_blocked_terms(product, blocked_terms),
        "preco": money_to_json_number(product.preco),
        "cartao_habilitado": bool(product.cartao_habilitado),
        "preco_cartao_1x": (
            money_to_json_number(product.preco_cartao_1x)
            if product.preco_cartao_1x is not None
            else None
        ),
        "preco_cartao_2x": (
            money_to_json_number(product.preco_cartao_2x)
            if product.preco_cartao_2x is not None
            else None
        ),
        "updated_at": product.updated_at.isoformat() if getattr(product, "updated_at", None) else None,
    }


def _weekly_schedule_dict(raw: Dict[int, Optional[Dict[str, str]]]) -> Dict[str, Any]:
    # Sem schedule configurado, exibe o padrão operacional decidido.
    source = raw if raw else DEFAULT_WEEKLY_SCHEDULE
    return {
        str(day): {
            "label": _DAY_LABELS[day],
            "enabled": source.get(day) is not None,
            "start": (source.get(day) or {}).get("start", ""),
            "end": (source.get(day) or {}).get("end", ""),
        }
        for day in range(7)
    }


# ── Endpoints ────────────────────────────────────────────


@router.get("")
def get_commercial_settings(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    SettingsService(db, ctx.tenant_id).ensure_seeded()
    config = load_commercial_config(db, ctx.tenant_id)
    now = now_in_timezone(config.timezone)

    product_repo = SQLAlchemyProductRepository(db, ctx.tenant_id)
    products = [
        _product_dict(product, config.blocked_product_terms)
        for product in product_repo.listar_todos()
    ]
    products.sort(key=lambda item: (item["bloqueado"], item["codigo"]))

    env_depot = resolve_depot_coordinates()
    settings_service = SettingsService(db, ctx.tenant_id)
    lat = settings_service.get_value("commerce.depot_latitude")
    lng = settings_service.get_value("commerce.depot_longitude")
    depot_meta = {
        "label": settings_service.get_value("commerce.depot_label"),
        "address": settings_service.get_value("commerce.depot_address"),
        "precision_m": settings_service.get_value("commerce.depot_precision_m"),
        "declared_source": settings_service.get_value("commerce.depot_source"),
        "responsible": settings_service.get_value("commerce.depot_responsible"),
        "verified_at": settings_service.get_value("commerce.depot_verified_at"),
    }
    depot = (
        {"latitude": env_depot[0], "longitude": env_depot[1], "source": "env", **{k: None for k in depot_meta}}
        if env_depot is not None
        else (
            {"latitude": float(lat), "longitude": float(lng), "source": "settings", **depot_meta}
            if lat is not None and lng is not None
            else None
        )
    )

    return {
        "products": products,
        "schedule": {
            "timezone": config.timezone,
            "weekly_schedule": _weekly_schedule_dict(config.weekly_schedule),
        },
        "neighborhoods": config.delivery_neighborhoods,
        "delivery": {
            "free_delivery_max_km": float(FREE_DELIVERY_MAX_KM),
            "above_free_km_fee": money_to_json_number(ABOVE_4KM_FEE),
            "water_max_km": float(WATER_MAX_KM),
            "delivery_fee_configured": config.delivery_fee,
            "minimum_order": config.minimum_order,
            "minimum_order_defined": config.minimum_order is not None,
            "p13_max_distance_defined": False,
            "depot": depot,
            "depot_configured": depot is not None,
            "route_provider": "OSRM (estrito, sem fallback Haversine)",
        },
        "payments": {
            "prepaid": ["PIX"],
            "on_delivery": ["PIX", "DINHEIRO", "DEBITO", "CREDITO"],
            "max_installments": MAX_INSTALLMENTS,
            "installments_note": "Crédito em até 2x; água não parcela; débito e crédito 1x usam o preço de cartão do produto.",
            "active_payment_methods": [
                {"code": option.code, "name": option.name} for option in config.payment_methods
            ],
            "debit_credit_price_defined": False,
            "mixed_installments_defined": False,
        },
        "cancellation_policy": config.cancellation_policy,
        "blocked_product_terms": config.blocked_product_terms,
        "ordering": {
            "orders_enabled_setting": config.ordering_enabled,
            "block_reason": config.block_reason(),
            "missing_config": config.missing_config,
            "is_open_now": config.is_open_at(now),
            "timezone": config.timezone,
        },
        "pending_decisions": PENDING_COMMERCIAL_DECISIONS,
    }


@router.put("")
def update_commercial_settings(  # noqa: C901
    data: CommercialSettingsUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    SettingsService(db, ctx.tenant_id).ensure_seeded()
    payload = data.model_dump(exclude_unset=True)
    updates: Dict[str, Any] = {}

    if "weekly_schedule" in payload and data.weekly_schedule is not None:
        schedule: Dict[str, Dict[str, str]] = {}
        for raw_day, cfg in data.weekly_schedule.items():
            if raw_day not in {str(d) for d in range(7)}:
                raise HTTPException(status_code=422, detail=f"Dia inválido: {raw_day}")
            if cfg is None:
                continue
            start, end = cfg.start.strip(), cfg.end.strip()
            if not (_HHMM_RE.match(start) and _HHMM_RE.match(end)):
                raise HTTPException(
                    status_code=422, detail=f"Horário inválido no dia {raw_day}: use HH:MM"
                )
            if start == end:
                raise HTTPException(
                    status_code=422, detail=f"Horário de abertura e fechamento iguais no dia {raw_day}"
                )
            schedule[raw_day] = {"start": start, "end": end}
        if len(schedule) == 0:
            raise HTTPException(status_code=422, detail="Ao menos um dia precisa estar habilitado")
        updates["commerce.weekly_schedule"] = schedule

    if "delivery_neighborhoods" in payload and data.delivery_neighborhoods is not None:
        seen: set[str] = set()
        neighborhoods: List[str] = []
        for raw in data.delivery_neighborhoods:
            name = str(raw or "").strip()
            if not name:
                continue
            if len(name) > 80:
                raise HTTPException(status_code=422, detail=f"Bairro muito longo: {name[:30]}...")
            key = name.upper()
            if key in seen:
                continue
            seen.add(key)
            neighborhoods.append(name)
        if not neighborhoods:
            raise HTTPException(status_code=422, detail="Informe ao menos um bairro atendido")
        updates["commerce.delivery_neighborhoods"] = neighborhoods

    if "cancellation_policy" in payload and data.cancellation_policy is not None:
        text = data.cancellation_policy.strip()
        if len(text) > 2000:
            raise HTTPException(status_code=422, detail="Política de cancelamento muito longa")
        updates["commerce.cancellation_policy"] = text

    if "timezone" in payload and data.timezone is not None:
        tz = data.timezone.strip() or DEFAULT_TIMEZONE
        try:
            ZoneInfo(tz)
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(status_code=422, detail=f"Fuso horário inválido: {tz}") from exc
        updates["timezone"] = tz

    if data.clear_depot:
        updates["commerce.depot_latitude"] = None
        updates["commerce.depot_longitude"] = None
        for meta_key in (
            "commerce.depot_label",
            "commerce.depot_address",
            "commerce.depot_precision_m",
            "commerce.depot_source",
            "commerce.depot_responsible",
            "commerce.depot_verified_at",
        ):
            updates[meta_key] = None
    else:
        lat_value = data.depot_latitude if "depot_latitude" in payload else None
        lng_value = data.depot_longitude if "depot_longitude" in payload else None
        current_lat = SettingsService(db, ctx.tenant_id).get_value("commerce.depot_latitude")
        current_lng = SettingsService(db, ctx.tenant_id).get_value("commerce.depot_longitude")
        lat_final = lat_value if "depot_latitude" in payload else current_lat
        lng_final = lng_value if "depot_longitude" in payload else current_lng
        if (lat_final is None) != (lng_final is None):
            raise HTTPException(
                status_code=422, detail="Informe latitude e longitude juntas (ou limpe ambas)"
            )
        if lat_final is not None and lng_final is not None:
            try:
                lat_f = float(lat_final)
                lng_f = float(lng_final)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail="Coordenadas inválidas") from exc
            if not (-90 <= lat_f <= 90) or not (-180 <= lng_f <= 180):
                raise HTTPException(status_code=422, detail="Coordenadas fora do intervalo válido")
            updates["commerce.depot_latitude"] = lat_f
            updates["commerce.depot_longitude"] = lng_f
        else:
            updates["commerce.depot_latitude"] = None
            updates["commerce.depot_longitude"] = None

    # Metadados opcionais da coordenada oficial: só são gravados quando
    # enviados explicitamente; nunca são inferidos.
    _meta_limits = {
        "depot_label": ("commerce.depot_label", 120),
        "depot_address": ("commerce.depot_address", 300),
        "depot_source": ("commerce.depot_source", 160),
        "depot_responsible": ("commerce.depot_responsible", 120),
        "depot_verified_at": ("commerce.depot_verified_at", 40),
    }
    for field_name, (setting_key, max_len) in _meta_limits.items():
        if field_name in payload:
            raw = payload[field_name]
            if raw is None:
                updates[setting_key] = None
            else:
                text = str(raw).strip()
                if len(text) > max_len:
                    raise HTTPException(status_code=422, detail=f"Campo {field_name} muito longo")
                if field_name == "depot_verified_at" and text:
                    from datetime import datetime as _dt

                    try:
                        _dt.fromisoformat(text.replace("Z", "+00:00"))
                    except ValueError as exc:
                        raise HTTPException(
                            status_code=422,
                            detail="depot_verified_at deve estar em ISO 8601",
                        ) from exc
                updates[setting_key] = text or None
    if "depot_precision_m" in payload:
        raw_precision = payload["depot_precision_m"]
        if raw_precision is None:
            updates["commerce.depot_precision_m"] = None
        else:
            try:
                precision = float(raw_precision)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail="Precisão inválida") from exc
            if precision < 0 or precision > 100000:
                raise HTTPException(status_code=422, detail="Precisão fora do intervalo (0–100000 m)")
            updates["commerce.depot_precision_m"] = precision

    if not updates:
        raise HTTPException(status_code=422, detail="Nenhuma alteração informada")

    changes: Dict[str, Dict[str, Any]] = {}
    try:
        for key, value in updates.items():
            row = _ensure_setting(db, key)
            before = row.value
            if before != value:
                row.value = value
                row.updated_by = str(ctx.user_id or "")
                changes[key] = {"before": before, "after": value}
        if not changes:
            db.rollback()
            raise HTTPException(status_code=422, detail="Nenhuma alteração efetiva")
        _audit(
            db,
            ctx,
            "COMMERCIAL_CONFIG_UPDATED",
            "commercial_settings",
            ",".join(sorted(changes)),
            before={k: v["before"] for k, v in changes.items()},
            after={k: v["after"] for k, v in changes.items()},
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_commercial_settings(db=db, ctx=ctx)


@router.put("/products/{codigo}")
def update_commercial_product(  # noqa: C901
    codigo: str,
    data: ProductPriceUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    product_repo = SQLAlchemyProductRepository(db, ctx.tenant_id)
    product = product_repo.buscar_por_codigo(codigo)
    if product is None:
        raise HTTPException(status_code=404, detail="Produto não encontrado")

    updates: Dict[str, Any] = {}
    if data.preco is not None:
        if data.preco <= 0:
            raise HTTPException(status_code=422, detail="Preço deve ser maior que zero")
        updates["preco"] = data.preco
    if data.cartao_habilitado is not None:
        updates["cartao_habilitado"] = data.cartao_habilitado
    if data.preco_cartao_1x is not None:
        updates["preco_cartao_1x"] = data.preco_cartao_1x
    if data.clear_preco_cartao_2x:
        updates["preco_cartao_2x"] = None
    elif data.preco_cartao_2x is not None:
        updates["preco_cartao_2x"] = data.preco_cartao_2x

    if not updates:
        raise HTTPException(status_code=422, detail="Nenhuma alteração informada")

    # Validação da combinação final (produto + alteração pedida).
    final_card_enabled = updates.get("cartao_habilitado", bool(product.cartao_habilitado))
    final_card_1x = updates.get("preco_cartao_1x", product.preco_cartao_1x)
    final_card_2x = updates.get("preco_cartao_2x", product.preco_cartao_2x)
    if final_card_enabled:
        if final_card_1x is None or final_card_1x <= 0:
            raise HTTPException(
                status_code=422,
                detail="Cartão habilitado exige preço de cartão 1x maior que zero",
            )
        if final_card_2x is not None and final_card_2x <= 0:
            raise HTTPException(status_code=422, detail="Preço de cartão 2x inválido")
        if final_card_2x is not None and final_card_1x is not None and final_card_2x < final_card_1x:
            raise HTTPException(
                status_code=422, detail="Preço total 2x não pode ser menor que o preço 1x"
            )
    elif final_card_1x is None and final_card_2x is not None:
        raise HTTPException(
            status_code=422, detail="Preço 2x exige o cartão habilitado"
        )

    before = _product_dict(product, [])
    try:
        updated = UpdateProductUseCase(product_repo).execute(codigo, updates)
        if updated is None:
            raise HTTPException(status_code=404, detail="Produto não encontrado")
        after = _product_dict(updated, [])
        _audit(
            db,
            ctx,
            "COMMERCIAL_PRODUCT_UPDATED",
            "product",
            codigo,
            before={k: before[k] for k in ("preco", "cartao_habilitado", "preco_cartao_1x", "preco_cartao_2x")},
            after={k: after[k] for k in ("preco", "cartao_habilitado", "preco_cartao_1x", "preco_cartao_2x")},
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return _product_dict(updated, [])


@router.get("/history")
def get_commercial_history(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    rows = (
        db.query(AuthAuditModel)
        .filter(
            AuthAuditModel.tenant_id == ctx.tenant_id,
            AuthAuditModel.action.in_(("COMMERCIAL_CONFIG_UPDATED", "COMMERCIAL_PRODUCT_UPDATED")),
        )
        .order_by(AuthAuditModel.timestamp.desc())
        .limit(limit)
        .all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "action": row.action,
                "resource": row.resource,
                "resource_id": row.resource_id,
                "actor_id": row.actor_id,
                "timestamp": row.timestamp.isoformat() if row.timestamp else None,
                "before": row.before_json,
                "after": row.after_json,
            }
            for row in rows
        ],
        "total": len(rows),
    }
