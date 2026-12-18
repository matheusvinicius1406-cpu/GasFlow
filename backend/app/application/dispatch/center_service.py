"""
Dispatch Center read models + assignment constraints.

Everything here is derived from persisted rows (deliveries, drivers, GPS,
driver stock, vehicle capacity and order items). Nothing is fabricated:
missing GPS, missing coordinates, missing stock control and missing
timestamps stay explicitly `null` / absent instead of becoming zero.

Weight (kg) is not stored anywhere in the GasFlow schema today, so capacity is
reported only in the units that actually exist (cylinders / gallons per
product). We do not invent a weight table.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.infrastructure.repositories.delivery_model import DeliveryDriverModel
from app.infrastructure.repositories.delivery_persistence_model import (
    DeliveryRecord,
    DriverLocationRecord,
)
from app.infrastructure.repositories.driver_stock_model import DriverStockModel
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.product_model import ProductModel
from app.infrastructure.repositories.route_plan_model import RoutePlanRecord
from app.infrastructure.repositories.vehicle_model import (
    VehicleCapacityModel,
    VehicleLoadModel,
    VehicleModel,
)

ACTIVE_STATUSES = ("ASSIGNED", "DISPATCHED", "EN_ROUTE", "ARRIVED")
IN_ROUTE_STATUSES = ("EN_ROUTE", "ARRIVED")
TERMINAL_STATUSES = ("DELIVERED", "FAILED", "CANCELLED")
PRIORITY_RANK = {"URGENT": 0, "HIGH": 1, "NORMAL": 2, "LOW": 3}
GPS_STALE_SECONDS = 300
DISPLAY_TZ = "America/Sao_Paulo"
WEEKDAY_PT = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")


class AssignmentConflict(Exception):
    """Regra de negócio impede a atribuição (estado, capacidade ou estoque)."""


# ── Tempo / formatação ────────────────────────────────────


def _tz() -> ZoneInfo:
    try:
        return ZoneInfo(DISPLAY_TZ)
    except Exception:  # pragma: no cover - tz database ausente
        return ZoneInfo("UTC")


def _local_dt(dt_naive_utc: datetime) -> datetime:
    if dt_naive_utc.tzinfo is None:
        dt_naive_utc = dt_naive_utc.replace(tzinfo=timezone.utc)
    return dt_naive_utc.astimezone(_tz())


def _local_day_bounds_utc(day: date) -> Tuple[datetime, datetime]:
    tz = _tz()
    start_local = datetime.combine(day, time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    return start_utc, end_utc


def _today_local(now_utc: datetime) -> date:
    return _local_dt(now_utc).date()


def _iso(dt: Optional[datetime]) -> Optional[str]:
    """Datas do banco são UTC naive; a borda devolve ISO com fuso explícito."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _minutes_between(start: Optional[datetime], end: Optional[datetime]) -> Optional[float]:
    if start is None or end is None:
        return None
    seconds = (end - start).total_seconds()
    if seconds < 0:
        return None
    return round(seconds / 60.0, 1)


def _avg(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return round(sum(values) / len(values), 1)


def _pct(numerator: int, denominator: int) -> Optional[float]:
    if denominator == 0:
        return None
    return round(numerator / denominator * 100.0, 1)


def _pct_delta(current: int, previous: int) -> Optional[float]:
    if previous == 0:
        return None
    return round((current - previous) / previous * 100.0, 1)


# ── Consultas auxiliares ──────────────────────────────────


def _demand_for_orders(db: Session, tenant_id: str, order_ids: Iterable[str]) -> Dict[str, Dict[str, int]]:
    ids = [oid for oid in set(order_ids) if oid]
    if not ids:
        return {}
    rows = (
        db.query(OrderItemModel)
        .filter(OrderItemModel.tenant_id == tenant_id, OrderItemModel.order_codigo.in_(ids))
        .all()
    )
    result: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for item in rows:
        if not item.product_codigo:
            continue
        result[item.order_codigo][item.product_codigo] += int(item.quantity or 0)
    return {oid: dict(products) for oid, products in result.items()}


def _product_names(db: Session, tenant_id: str, product_codes: Iterable[str]) -> Dict[str, str]:
    codes = {c for c in product_codes if c}
    if not codes:
        return {}
    rows = db.query(ProductModel).filter(ProductModel.tenant_id == tenant_id, ProductModel.codigo.in_(codes)).all()
    return {row.codigo: row.nome for row in rows if row.codigo}


def _order_item_names(db: Session, tenant_id: str, order_ids: Iterable[str]) -> Dict[str, str]:
    ids = [oid for oid in set(order_ids) if oid]
    if not ids:
        return {}
    rows = (
        db.query(OrderItemModel)
        .filter(OrderItemModel.tenant_id == tenant_id, OrderItemModel.order_codigo.in_(ids))
        .all()
    )
    names: Dict[str, str] = {}
    for row in rows:
        if row.product_codigo and row.product_nome:
            names.setdefault(row.product_codigo, row.product_nome)
    return names


def _address_label(record: DeliveryRecord) -> str:
    parts: List[str] = []
    if record.address_street:
        line = record.address_street
        if record.address_number:
            line += f", {record.address_number}"
        parts.append(line)
    if record.address_neighborhood:
        parts.append(record.address_neighborhood)
    if record.address_city:
        city = record.address_city
        if record.address_state:
            city += f" - {record.address_state}"
        parts.append(city)
    return ", ".join(parts)


def _addr_dict(record: DeliveryRecord) -> Dict[str, Any]:
    return {
        "street": record.address_street or "",
        "number": record.address_number or "",
        "complement": record.address_complement or "",
        "neighborhood": record.address_neighborhood or "",
        "city": record.address_city or "",
        "state": record.address_state or "",
        "zip_code": record.address_zip_code or "",
        "reference": record.address_reference or "",
        "lat": record.address_lat,
        "lng": record.address_lng,
    }


def _completion_time(record: DeliveryRecord) -> Optional[datetime]:
    if record.status == "DELIVERED":
        return record.delivered_at
    if record.status == "FAILED":
        return record.failed_at
    if record.status == "CANCELLED":
        return record.updated_at
    return None


def _is_late(record: DeliveryRecord, now: datetime) -> bool:
    if not record.scheduled_at:
        return False
    if record.status == "CANCELLED":
        return False
    if record.status in ("DELIVERED", "FAILED"):
        completed = _completion_time(record)
        return bool(completed and completed > record.scheduled_at)
    return record.scheduled_at < now


def _delay_minutes(record: DeliveryRecord, now: datetime) -> Optional[int]:
    if not record.scheduled_at:
        return None
    reference = now if record.status not in TERMINAL_STATUSES else _completion_time(record)
    if reference is None:
        reference = now
    seconds = (reference - record.scheduled_at).total_seconds()
    return max(0, int(seconds // 60))


def _delivery_dto(
    record: DeliveryRecord,
    *,
    now: datetime,
    driver_names: Dict[str, str],
    vehicle_plates: Dict[str, str],
    demand_map: Dict[str, Dict[str, int]],
    item_names: Dict[str, str],
    product_names: Dict[str, str],
    include_timeline: bool = False,
) -> Dict[str, Any]:
    demand = demand_map.get(record.order_id, {})
    has_coords = record.address_lat is not None and record.address_lng is not None
    waiting = None
    if record.created_at is not None and record.status == "PENDING":
        waiting = max(0, int((now - record.created_at).total_seconds() // 60))
    dto: Dict[str, Any] = {
        "id": record.delivery_id,
        "order_id": record.order_id,
        "tenant_id": record.tenant_id,
        "status": record.status,
        "version": record.version,
        "priority": record.priority or "NORMAL",
        "customer_codigo": record.customer_codigo or "",
        "customer_name": record.customer_name or "",
        "address": _addr_dict(record),
        "address_label": _address_label(record),
        "latitude": record.address_lat,
        "longitude": record.address_lng,
        "has_coordinates": has_coords,
        "driver_id": record.driver_id,
        "driver_name": driver_names.get(record.driver_id or ""),
        "vehicle_id": record.vehicle_id,
        "vehicle_plate": vehicle_plates.get(record.vehicle_id or ""),
        "scheduled_at": _iso(record.scheduled_at),
        "created_at": _iso(record.created_at),
        "assigned_at": _iso(record.assigned_at),
        "started_at": _iso(record.started_at),
        "arrived_at": _iso(record.arrived_at),
        "delivered_at": _iso(record.delivered_at),
        "failed_at": _iso(record.failed_at),
        "updated_at": _iso(record.updated_at),
        "late": _is_late(record, now),
        "delay_minutes": _delay_minutes(record, now),
        "waiting_minutes": waiting,
        "failed_reason": record.failed_reason,
        "failure_notes": record.failure_notes or "",
        "notes": record.notes or "",
        "demand": [
            {
                "product_codigo": pc,
                "product_name": product_names.get(pc) or item_names.get(pc) or pc,
                "quantity": qty,
            }
            for pc, qty in sorted(demand.items())
        ],
    }
    if include_timeline:
        dto["timeline"] = record.timeline or []
    return dto


def _load_vehicles(
    db: Session, tenant_id: str
) -> Tuple[
    Dict[str, VehicleModel], Dict[str, str], Dict[int, List[VehicleCapacityModel]], Dict[int, List[VehicleLoadModel]]
]:
    vehicles = db.query(VehicleModel).filter(VehicleModel.tenant_id == tenant_id).all()
    by_id = {str(v.id): v for v in vehicles}
    plates = {str(v.id): v.plate for v in vehicles}
    caps: Dict[int, List[VehicleCapacityModel]] = defaultdict(list)
    for cap in db.query(VehicleCapacityModel).filter(VehicleCapacityModel.tenant_id == tenant_id).all():
        caps[int(cap.vehicle_id)].append(cap)
    loads: Dict[int, List[VehicleLoadModel]] = defaultdict(list)
    for load in db.query(VehicleLoadModel).filter(VehicleLoadModel.tenant_id == tenant_id).all():
        loads[int(load.vehicle_id)].append(load)
    return by_id, plates, caps, loads


def _resolve_vehicle(driver: DeliveryDriverModel, vehicles_by_id: Dict[str, VehicleModel]) -> Optional[VehicleModel]:
    if driver.vehicle_id:
        found = vehicles_by_id.get(str(driver.vehicle_id))
        if found is not None:
            return found
    for vehicle in vehicles_by_id.values():
        if getattr(vehicle, "assigned_driver_id", None) == driver.codigo:
            return vehicle
    return None


def _latest_locations(db: Session, tenant_id: str) -> Dict[str, DriverLocationRecord]:
    rows = (
        db.query(DriverLocationRecord)
        .filter(DriverLocationRecord.tenant_id == tenant_id)
        .order_by(DriverLocationRecord.timestamp.desc())
        .limit(1000)
        .all()
    )
    result: Dict[str, DriverLocationRecord] = {}
    for row in rows:
        result.setdefault(row.driver_id, row)
    return result


def _location_dict(record: Optional[DriverLocationRecord], now: datetime) -> Optional[Dict[str, Any]]:
    if record is None:
        return None
    if record.latitude is None or record.longitude is None:
        return None
    age = None
    if record.timestamp is not None:
        age = max(0, int((now - record.timestamp).total_seconds()))
    stale = bool(record.is_stale) or (age is not None and age > GPS_STALE_SECONDS)
    return {
        "latitude": record.latitude,
        "longitude": record.longitude,
        "accuracy": record.accuracy,
        "speed": record.speed,
        "bearing": record.bearing,
        "timestamp": _iso(record.timestamp),
        "age_seconds": age,
        "is_stale": stale,
    }


def _committed_demand(
    db: Session,
    tenant_id: str,
    *,
    driver_id: Optional[str] = None,
    exclude_delivery_id: Optional[str] = None,
) -> Dict[str, int]:
    """Demanda já comprometida em entregas ativas (ainda não debitada)."""
    q = db.query(DeliveryRecord).filter(
        DeliveryRecord.tenant_id == tenant_id,
        DeliveryRecord.status.in_(ACTIVE_STATUSES),
        DeliveryRecord.driver_id.isnot(None),
    )
    if driver_id:
        q = q.filter(DeliveryRecord.driver_id == driver_id)
    if exclude_delivery_id:
        q = q.filter(DeliveryRecord.delivery_id != exclude_delivery_id)
    records = q.all()
    demand_by_order = _demand_for_orders(db, tenant_id, [r.order_id for r in records])
    totals: Dict[str, int] = defaultdict(int)
    for record in records:
        for pc, qty in demand_by_order.get(record.order_id, {}).items():
            totals[pc] += qty
    return dict(totals)


def _stock_rows(db: Session, tenant_id: str) -> Dict[str, List[DriverStockModel]]:
    rows = db.query(DriverStockModel).filter(DriverStockModel.tenant_id == tenant_id).all()
    grouped: Dict[str, List[DriverStockModel]] = defaultdict(list)
    for row in rows:
        grouped[row.driver_id].append(row)
    return grouped


def _route_plan_orders(db: Session, tenant_id: str) -> Dict[str, List[str]]:
    rows = (
        db.query(RoutePlanRecord)
        .filter(RoutePlanRecord.tenant_id == tenant_id)
        .order_by(RoutePlanRecord.plan_version.desc())
        .all()
    )
    result: Dict[str, List[str]] = {}
    for row in rows:
        if row.driver_id and row.driver_id not in result:
            result[row.driver_id] = list(row.ordered_delivery_ids or [])
    return result


def _vehicle_capacity_view(
    vehicle: VehicleModel,
    caps: List[VehicleCapacityModel],
    loads: List[VehicleLoadModel],
    committed: Dict[str, int],
    product_names: Dict[str, str],
) -> Dict[str, Any]:
    load_map = {row.product_codigo: row for row in loads}
    capacities: List[Dict[str, Any]] = []
    for cap in sorted(caps, key=lambda c: c.product_codigo or ""):
        code = cap.product_codigo or ""
        load = load_map.get(code)
        loaded = int(load.loaded or 0) if load else 0
        reserved = int(load.reserved or 0) if load else 0
        committed_qty = int(committed.get(code, 0))
        max_capacity = int(cap.max_capacity or 0)
        available = max(0, max_capacity - loaded - reserved - committed_qty)
        capacities.append(
            {
                "product_codigo": code,
                "product_name": cap.product_name or product_names.get(code, code),
                "unit": cap.unit or "UNITS",
                "max_capacity": max_capacity,
                "loaded": loaded,
                "reserved": reserved,
                "committed": committed_qty,
                "available": available,
            }
        )
    return {
        "id": str(vehicle.id),
        "plate": vehicle.plate,
        "model": vehicle.model,
        "vehicle_type": vehicle.vehicle_type or "VAN",
        "status": vehicle.status or "AVAILABLE",
        "capacity_total": vehicle.capacity_total,
        "capacities": capacities,
        "weight_tracking": False,
    }


# ── Validação de atribuição ───────────────────────────────


def validate_assignment_constraints(  # noqa: C901
    db: Session,
    tenant_id: str,
    delivery: DeliveryRecord,
    driver: DeliveryDriverModel,
    vehicle_id: Optional[str] = None,
) -> None:
    """Valida estoque carregado e capacidade do veículo quando controlados.

    Operações legadas sem controle de carga (nenhuma linha em `driver_stock`)
    e sem capacidade por produto cadastrada no veículo continuam funcionando
    — apenas não inventamos capacidade. Quando existe controle, a demanda real
    do pedido precisa caber no saldo livre, descontando o que já está
    comprometido em entregas ativas do mesmo entregador.
    """
    demand_by_order = _demand_for_orders(db, tenant_id, [delivery.order_id])
    demand = demand_by_order.get(delivery.order_id, {})
    if not demand:
        return

    stock_rows = (
        db.query(DriverStockModel)
        .filter(
            DriverStockModel.tenant_id == tenant_id,
            DriverStockModel.driver_id == driver.codigo,
        )
        .all()
    )
    if stock_rows:
        blocked = [row for row in stock_rows if row.blocked]
        if blocked:
            reason = blocked[0].blocked_reason or "reconciliação pendente"
            raise AssignmentConflict(f"Estoque do entregador bloqueado: {reason}")
        committed = _committed_demand(db, tenant_id, driver_id=driver.codigo, exclude_delivery_id=delivery.delivery_id)
        stock_map = {row.product_codigo: int(row.full_tanks_loaded or 0) for row in stock_rows}
        names = _product_names(db, tenant_id, set(demand) | set(stock_map))
        for product_codigo, needed in demand.items():
            available = max(0, stock_map.get(product_codigo, 0) - committed.get(product_codigo, 0))
            if available < needed:
                label = names.get(product_codigo, product_codigo)
                raise AssignmentConflict(
                    f"Estoque carregado insuficiente para {label}: necessário {needed}, "
                    f"disponível {available}. Registre a carga do entregador antes de atribuir."
                )

    effective_vehicle_id = vehicle_id or (driver.vehicle_id if driver.vehicle_id else None)
    if not effective_vehicle_id:
        return
    try:
        vehicle_int_id = int(str(effective_vehicle_id))
    except (TypeError, ValueError):
        return
    vehicle = (
        db.query(VehicleModel).filter(VehicleModel.tenant_id == tenant_id, VehicleModel.id == vehicle_int_id).first()
    )
    if vehicle is None:
        return
    assigned_to = getattr(vehicle, "assigned_driver_id", None)
    if assigned_to and assigned_to not in (driver.codigo, str(driver.codigo)):
        raise AssignmentConflict(f"Veículo {vehicle.plate} está vinculado a outro entregador")
    capacities = (
        db.query(VehicleCapacityModel)
        .filter(
            VehicleCapacityModel.tenant_id == tenant_id,
            VehicleCapacityModel.vehicle_id == vehicle_int_id,
        )
        .all()
    )
    if not capacities:
        return
    loads = (
        db.query(VehicleLoadModel)
        .filter(
            VehicleLoadModel.tenant_id == tenant_id,
            VehicleLoadModel.vehicle_id == vehicle_int_id,
        )
        .all()
    )
    load_map = {row.product_codigo: row for row in loads}
    cap_map = {row.product_codigo: int(row.max_capacity or 0) for row in capacities}
    committed = _committed_demand(db, tenant_id, driver_id=driver.codigo, exclude_delivery_id=delivery.delivery_id)
    names = _product_names(db, tenant_id, set(demand) | set(cap_map))
    for product_codigo, needed in demand.items():
        label = names.get(product_codigo, product_codigo)
        if product_codigo not in cap_map:
            raise AssignmentConflict(f"Veículo {vehicle.plate} sem capacidade cadastrada para {label}")
        load = load_map.get(product_codigo)
        occupied = int(load.loaded or 0) + int(load.reserved or 0) if load else 0
        available = cap_map[product_codigo] - occupied - committed.get(product_codigo, 0)
        if available < needed:
            raise AssignmentConflict(
                f"Capacidade do veículo {vehicle.plate} insuficiente para {label}: "
                f"necessário {needed}, disponível {max(available, 0)}."
            )


# ── Board do despacho ─────────────────────────────────────


def build_dispatch_board(  # noqa: C901
    db: Session,
    tenant_id: str,
    *,
    now: Optional[datetime] = None,
    driver_scope: Optional[str] = None,
) -> Dict[str, Any]:
    """Painel de despacho derivado do banco.

    `driver_scope` restringe tudo ao próprio entregador (role DRIVER):
    ele não vê o pool de entregas sem atribuição nem dados de colegas.
    """
    now = now or datetime.utcnow()
    today = _today_local(now)
    day_start, day_end = _local_day_bounds_utc(today)

    drivers_query = db.query(DeliveryDriverModel).filter(
        DeliveryDriverModel.tenant_id == tenant_id,
        DeliveryDriverModel.ativo == True,  # noqa: E712
    )
    if driver_scope:
        drivers_query = drivers_query.filter(DeliveryDriverModel.codigo == driver_scope)
    drivers = drivers_query.order_by(DeliveryDriverModel.nome.asc(), DeliveryDriverModel.codigo.asc()).all()

    counts_query = db.query(DeliveryRecord.status).filter(DeliveryRecord.tenant_id == tenant_id)
    if driver_scope:
        counts_query = counts_query.filter(DeliveryRecord.driver_id == driver_scope)
    status_counts: Dict[str, int] = defaultdict(int)
    for (status_value,) in counts_query.all():
        status_counts[status_value] += 1

    pending_query = db.query(DeliveryRecord).filter(
        DeliveryRecord.tenant_id == tenant_id,
        DeliveryRecord.status == "PENDING",
    )
    if driver_scope:
        pending_query = pending_query.filter(DeliveryRecord.driver_id == driver_scope)
    pending_records = pending_query.order_by(DeliveryRecord.created_at.asc()).limit(500).all()
    pending_records.sort(
        key=lambda r: (
            PRIORITY_RANK.get(r.priority or "NORMAL", 2),
            r.created_at or datetime.min,
            r.delivery_id,
        )
    )
    active_query = db.query(DeliveryRecord).filter(
        DeliveryRecord.tenant_id == tenant_id,
        DeliveryRecord.status.in_(ACTIVE_STATUSES),
    )
    if driver_scope:
        active_query = active_query.filter(DeliveryRecord.driver_id == driver_scope)
    active_records = (
        active_query.order_by(DeliveryRecord.assigned_at.asc(), DeliveryRecord.created_at.asc()).limit(1000).all()
    )

    route_orders = _route_plan_orders(db, tenant_id)
    plan_sequence: Dict[str, int] = {}
    for driver_id, ordered_ids in route_orders.items():
        for idx, delivery_id in enumerate(ordered_ids, start=1):
            plan_sequence[delivery_id] = idx

    def active_sort_key(record: DeliveryRecord) -> Tuple[Any, ...]:
        if record.delivery_id in plan_sequence:
            return (0, plan_sequence[record.delivery_id], record.delivery_id)
        return (
            1,
            PRIORITY_RANK.get(record.priority or "NORMAL", 2),
            record.scheduled_at or record.assigned_at or record.created_at or datetime.min,
            record.delivery_id,
        )

    active_records.sort(
        key=lambda r: (
            r.driver_id or "",
            active_sort_key(r),
        )
    )

    order_ids = {r.order_id for r in pending_records + active_records}
    demand_map = _demand_for_orders(db, tenant_id, order_ids)
    item_names = _order_item_names(db, tenant_id, order_ids)
    stock_grouped = _stock_rows(db, tenant_id)
    vehicles_by_id, vehicle_plates, capacities_by_vehicle, loads_by_vehicle = _load_vehicles(db, tenant_id)
    product_names = _product_names(
        db,
        tenant_id,
        {pc for products in demand_map.values() for pc in products}
        | {row.product_codigo for rows in stock_grouped.values() for row in rows}
        | {cap.product_codigo for caps in capacities_by_vehicle.values() for cap in caps},
    )
    locations = _latest_locations(db, tenant_id)

    committed_by_driver: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for record in active_records:
        if not record.driver_id:
            continue
        for pc, qty in demand_map.get(record.order_id, {}).items():
            committed_by_driver[record.driver_id][pc] += qty
    committed_by_driver = {driver_id: dict(products) for driver_id, products in committed_by_driver.items()}

    driver_names = {d.codigo: d.nome for d in drivers if d.codigo}
    active_count_by_driver: Dict[str, int] = defaultdict(int)
    for record in active_records:
        if record.driver_id:
            active_count_by_driver[record.driver_id] += 1

    driver_dtos: List[Dict[str, Any]] = []
    alerts: List[Dict[str, Any]] = []

    for driver in drivers:
        code = driver.codigo or ""
        status = driver.status or "AVAILABLE"
        stock_models = stock_grouped.get(code, [])
        committed = committed_by_driver.get(code, {})
        stock_dto: List[Dict[str, Any]] = []
        available_to_promise: Dict[str, int] = {}
        blocked_rows = [row for row in stock_models if row.blocked]
        for row in sorted(stock_models, key=lambda r: r.product_codigo):
            full = int(row.full_tanks_loaded or 0)
            stock_dto.append(
                {
                    "product_codigo": row.product_codigo,
                    "product_name": product_names.get(row.product_codigo, row.product_codigo),
                    "full_tanks_loaded": full,
                    "empty_tanks_returned": int(row.empty_tanks_returned or 0),
                    "blocked": bool(row.blocked),
                    "blocked_reason": row.blocked_reason,
                    "committed": int(committed.get(row.product_codigo, 0)),
                }
            )
            if not row.blocked:
                available_to_promise[row.product_codigo] = max(0, full - int(committed.get(row.product_codigo, 0)))
        vehicle_model = _resolve_vehicle(driver, vehicles_by_id)
        vehicle_dto = None
        if vehicle_model is not None:
            vehicle_dto = _vehicle_capacity_view(
                vehicle_model,
                capacities_by_vehicle.get(int(vehicle_model.id), []),
                loads_by_vehicle.get(int(vehicle_model.id), []),
                committed,
                product_names,
            )
        location = _location_dict(locations.get(code), now)
        driver_dtos.append(
            {
                "driver_id": code,
                "name": driver.nome,
                "phone": driver.telefone or "",
                "status": status,
                "active": bool(driver.ativo),
                "vehicle_id": vehicle_dto["id"]
                if vehicle_dto
                else (str(driver.vehicle_id) if driver.vehicle_id else None),
                "vehicle": vehicle_dto,
                "active_deliveries": active_count_by_driver.get(code, 0),
                "location": location,
                "stock": stock_dto,
                "stock_tracked": bool(stock_models),
                "stock_blocked": bool(blocked_rows),
                "stock_blocked_reason": blocked_rows[0].blocked_reason if blocked_rows else None,
                "available_to_promise": available_to_promise,
            }
        )

        if blocked_rows:
            alerts.append(
                {
                    "id": f"stock_blocked:{code}",
                    "kind": "stock_blocked",
                    "severity": "warning",
                    "title": "Estoque bloqueado",
                    "message": f"{driver.nome}: {blocked_rows[0].blocked_reason or 'reconciliação pendente'}",
                    "driver_id": code,
                    "delivery_id": None,
                    "created_at": _iso(blocked_rows[0].updated_at or now),
                }
            )
        if location is None and (status == "BUSY" or active_count_by_driver.get(code, 0) > 0):
            alerts.append(
                {
                    "id": f"gps_missing:{code}",
                    "kind": "gps_stale",
                    "severity": "warning",
                    "title": "Sem posição GPS",
                    "message": f"{driver.nome} está em rota sem posição reportada",
                    "driver_id": code,
                    "delivery_id": None,
                    "created_at": _iso(now),
                }
            )
        if location and location["is_stale"] and (status == "BUSY" or active_count_by_driver.get(code, 0) > 0):
            alerts.append(
                {
                    "id": f"gps_stale:{code}",
                    "kind": "gps_stale",
                    "severity": "warning",
                    "title": "GPS desatualizado",
                    "message": (
                        f"{driver.nome} está em rota sem posição recente"
                        + (f" ({location['age_seconds'] // 60} min)" if location.get("age_seconds") is not None else "")
                    ),
                    "driver_id": code,
                    "delivery_id": None,
                    "created_at": location.get("timestamp") or _iso(now),
                }
            )
        if stock_models and not blocked_rows:
            short = []
            for product_codigo, needed in committed.items():
                held = int(
                    next(
                        (row.full_tanks_loaded or 0 for row in stock_models if row.product_codigo == product_codigo),
                        0,
                    )
                )
                if held < needed:
                    short.append(f"{product_names.get(product_codigo, product_codigo)} ({needed}/{held})")
            if short:
                alerts.append(
                    {
                        "id": f"stock_shortfall:{code}",
                        "kind": "stock_shortfall",
                        "severity": "critical",
                        "title": "Carga abaixo das entregas ativas",
                        "message": f"{driver.nome}: demanda ativa excede carga em {', '.join(short)}",
                        "driver_id": code,
                        "delivery_id": None,
                        "created_at": _iso(now),
                    }
                )
        if vehicle_dto and not blocked_rows:
            short_capacity = []
            for cap in vehicle_dto["capacities"]:
                if cap["committed"] > cap["max_capacity"]:
                    short_capacity.append(f"{cap['product_name']} ({cap['committed']}/{cap['max_capacity']})")
            if short_capacity:
                alerts.append(
                    {
                        "id": f"vehicle_capacity:{code}",
                        "kind": "vehicle_capacity",
                        "severity": "critical",
                        "title": "Capacidade do veículo excedida",
                        "message": f"{driver.nome} ({vehicle_dto['plate']}): {', '.join(short_capacity)}",
                        "driver_id": code,
                        "delivery_id": None,
                        "created_at": _iso(now),
                    }
                )

    active_per_driver_seq: Dict[str, int] = defaultdict(int)
    active: List[Dict[str, Any]] = []
    for record in active_records:
        data = _delivery_dto(
            record,
            now=now,
            driver_names=driver_names,
            vehicle_plates=vehicle_plates,
            demand_map=demand_map,
            item_names=item_names,
            product_names=product_names,
        )
        if record.driver_id:
            active_per_driver_seq[record.driver_id] += 1
            data["sequence"] = active_per_driver_seq[record.driver_id]
        active.append(data)
        if _is_late(record, now):
            alerts.append(
                {
                    "id": f"delivery_active_late:{record.delivery_id}",
                    "kind": "delivery_late",
                    "severity": "warning",
                    "title": "Entrega atrasada",
                    "message": (
                        f"{record.customer_name or record.order_id} está {record.status} após o horário previsto"
                    ),
                    "driver_id": record.driver_id,
                    "delivery_id": record.delivery_id,
                    "created_at": _iso(record.scheduled_at or record.updated_at),
                }
            )

    unassigned: List[Dict[str, Any]] = []
    for record in pending_records:
        item = _delivery_dto(
            record,
            now=now,
            driver_names=driver_names,
            vehicle_plates=vehicle_plates,
            demand_map=demand_map,
            item_names=item_names,
            product_names=product_names,
        )
        item["driver_id"] = None
        item["driver_name"] = None
        unassigned.append(item)
        if item["late"]:
            overdue_min = int((now - record.scheduled_at).total_seconds() // 60) if record.scheduled_at else 0
            alerts.append(
                {
                    "id": f"delivery_overdue:{record.delivery_id}",
                    "kind": "delivery_overdue",
                    "severity": "warning",
                    "title": "Entrega aguardando despacho",
                    "message": (
                        f"{record.customer_name or record.order_id} aguarda atribuição"
                        f" há {overdue_min} min após o horário previsto"
                    ),
                    "driver_id": None,
                    "delivery_id": record.delivery_id,
                    "created_at": _iso(record.scheduled_at or record.created_at),
                }
            )

    delivered_today_query = db.query(DeliveryRecord).filter(
        DeliveryRecord.tenant_id == tenant_id,
        DeliveryRecord.status == "DELIVERED",
        DeliveryRecord.delivered_at >= day_start,
        DeliveryRecord.delivered_at < day_end,
    )
    failed_today_query = db.query(DeliveryRecord).filter(
        DeliveryRecord.tenant_id == tenant_id,
        DeliveryRecord.status == "FAILED",
        DeliveryRecord.failed_at >= day_start,
        DeliveryRecord.failed_at < day_end,
    )
    if driver_scope:
        # DRIVER só vê o próprio escopo — inclusive contadores e alertas de
        # falha (que carregam nome do cliente/pedido).
        delivered_today_query = delivered_today_query.filter(DeliveryRecord.driver_id == driver_scope)
        failed_today_query = failed_today_query.filter(DeliveryRecord.driver_id == driver_scope)
    delivered_today_count = delivered_today_query.count()
    failed_today_count = failed_today_query.count()
    failed_today_records = failed_today_query.order_by(DeliveryRecord.failed_at.desc()).limit(10).all()
    for record in failed_today_records:
        alerts.append(
            {
                "id": f"delivery_failed:{record.delivery_id}",
                "kind": "delivery_failed",
                "severity": "info",
                "title": "Entrega com falha",
                "message": (
                    f"{record.customer_name or record.order_id}: {record.failed_reason or 'motivo não informado'}"
                ),
                "driver_id": record.driver_id,
                "delivery_id": record.delivery_id,
                "created_at": _iso(record.failed_at),
            }
        )

    driver_status_counts: Dict[str, int] = defaultdict(int)
    for d in drivers:
        driver_status_counts[d.status or "AVAILABLE"] += 1

    severity_rank = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda a: (severity_rank.get(a["severity"], 9), a["created_at"] or ""))

    return {
        "generated_at": _iso(now),
        "timezone": DISPLAY_TZ,
        "weight_tracking": False,
        "summary": {
            "deliveries": {
                "total": sum(status_counts.values()),
                "by_status": dict(status_counts),
                "pending": len(pending_records),
                "active": len(active_records),
                "late": sum(1 for item in active if item["late"]) + sum(1 for item in unassigned if item["late"]),
                "delivered_today": delivered_today_count,
                "failed_today": failed_today_count,
            },
            "drivers": {
                "total": len(drivers),
                "available": driver_status_counts.get("AVAILABLE", 0),
                "busy": driver_status_counts.get("BUSY", 0),
                "paused": driver_status_counts.get("PAUSED", 0),
                "offline": driver_status_counts.get("OFFLINE", 0)
                + driver_status_counts.get("INACTIVE", 0)
                + driver_status_counts.get("DISABLED", 0),
                "with_gps": sum(1 for d in driver_dtos if d["location"] is not None),
                "stale_gps": sum(1 for d in driver_dtos if d["location"] and d["location"]["is_stale"]),
            },
        },
        "unassigned": unassigned,
        "active": active,
        "drivers": driver_dtos,
        "alerts": alerts,
    }


# ── Viagens / rotas do dia ────────────────────────────────


def build_trips(  # noqa: C901
    db: Session,
    tenant_id: str,
    *,
    now: Optional[datetime] = None,
    driver_scope: Optional[str] = None,
) -> Dict[str, Any]:
    """Agrupa as paradas do dia por entregador (rota ativa + encerradas hoje)."""
    now = now or datetime.utcnow()
    today = _today_local(now)
    day_start, day_end = _local_day_bounds_utc(today)

    records_query = db.query(DeliveryRecord).filter(
        DeliveryRecord.tenant_id == tenant_id,
        or_(
            DeliveryRecord.status.in_(ACTIVE_STATUSES),
            and_(
                DeliveryRecord.status == "DELIVERED",
                DeliveryRecord.delivered_at >= day_start,
                DeliveryRecord.delivered_at < day_end,
            ),
            and_(
                DeliveryRecord.status == "FAILED",
                DeliveryRecord.failed_at >= day_start,
                DeliveryRecord.failed_at < day_end,
            ),
        ),
    )
    if driver_scope:
        records_query = records_query.filter(DeliveryRecord.driver_id == driver_scope)
    records = records_query.order_by(DeliveryRecord.created_at.asc()).limit(2000).all()
    drivers_query = db.query(DeliveryDriverModel).filter(DeliveryDriverModel.tenant_id == tenant_id)
    if driver_scope:
        drivers_query = drivers_query.filter(DeliveryDriverModel.codigo == driver_scope)
    drivers = drivers_query.all()
    driver_names = {d.codigo: d.nome for d in drivers if d.codigo}
    _, vehicle_plates, _, _ = _load_vehicles(db, tenant_id)
    route_orders = _route_plan_orders(db, tenant_id)
    plan_index: Dict[str, int] = {}
    for driver_id, ordered in route_orders.items():
        for idx, delivery_id in enumerate(ordered, start=1):
            plan_index[delivery_id] = idx

    selected: List[DeliveryRecord] = []
    for record in records:
        if not record.driver_id:
            continue
        if record.status in ACTIVE_STATUSES:
            selected.append(record)
        elif record.status in ("DELIVERED", "FAILED"):
            completed = _completion_time(record)
            if completed and day_start <= completed < day_end:
                selected.append(record)

    order_ids = {r.order_id for r in selected}
    demand_map = _demand_for_orders(db, tenant_id, order_ids)
    item_names = _order_item_names(db, tenant_id, order_ids)
    product_names = _product_names(db, tenant_id, {pc for products in demand_map.values() for pc in products})

    grouped: Dict[str, List[DeliveryRecord]] = defaultdict(list)
    for record in selected:
        driver_key = record.driver_id
        if not driver_key:
            continue
        grouped[driver_key].append(record)

    trips: List[Dict[str, Any]] = []
    for driver_id, stops in grouped.items():
        active_stops = [r for r in stops if r.status in ACTIVE_STATUSES]
        done_stops = [r for r in stops if r.status in ("DELIVERED", "FAILED")]

        def done_key(record: DeliveryRecord) -> Tuple[Any, ...]:
            return (_completion_time(record) or record.updated_at or datetime.min, record.delivery_id)

        def active_key(record: DeliveryRecord) -> Tuple[Any, ...]:
            if record.delivery_id in plan_index:
                return (0, plan_index[record.delivery_id], record.delivery_id)
            return (
                1,
                PRIORITY_RANK.get(record.priority or "NORMAL", 2),
                record.scheduled_at or record.assigned_at or record.created_at or datetime.min,
                record.delivery_id,
            )

        ordered_stops = sorted(done_stops, key=done_key) + sorted(active_stops, key=active_key)
        stop_dtos: List[Dict[str, Any]] = []
        for index, record in enumerate(ordered_stops, start=1):
            dto = _delivery_dto(
                record,
                now=now,
                driver_names=driver_names,
                vehicle_plates=vehicle_plates,
                demand_map=demand_map,
                item_names=item_names,
                product_names=product_names,
                include_timeline=True,
            )
            dto["sequence"] = index
            stop_dtos.append(dto)

        completed_count = sum(1 for s in stop_dtos if s["status"] == "DELIVERED")
        failed = sum(1 for s in stop_dtos if s["status"] == "FAILED")
        active_count = sum(1 for s in stop_dtos if s["status"] in ACTIVE_STATUSES)
        started_values = [s["assigned_at"] or s["created_at"] for s in stop_dtos if s["assigned_at"] or s["created_at"]]
        updated_values = [s["updated_at"] for s in stop_dtos if s["updated_at"]]
        trips.append(
            {
                "id": f"{driver_id}:{today.isoformat()}",
                "date": today.isoformat(),
                "driver_id": driver_id,
                "driver_name": driver_names.get(driver_id, driver_id),
                "state": "ACTIVE" if active_stops else "FINISHED",
                "status": "EM_ROTA" if active_stops else "ENCERRADA_HOJE",
                "stop_count": len(stop_dtos),
                "completed_stops": completed_count,
                "failed_stops": failed,
                "active_stops": active_count,
                "late_stops": sum(1 for s in stop_dtos if s["late"]),
                "started_at": min(started_values) if started_values else None,
                "last_updated_at": max(updated_values) if updated_values else None,
                "stops": stop_dtos,
            }
        )

    state_order = {"ACTIVE": 0, "FINISHED": 1}
    trips.sort(key=lambda t: (state_order.get(t["state"], 9), (t["driver_name"] or "").lower(), t["id"]))
    return {
        "generated_at": _iso(now),
        "timezone": DISPLAY_TZ,
        "date": today.isoformat(),
        "trips": trips,
        "count": len(trips),
        "total_stops": sum(t["stop_count"] for t in trips),
    }


# ── Performance (duas semanas, mesmo dia da semana) ───────


def _day_metrics(
    day: date,
    delivered_by_day: Dict[date, int],
    failed_by_day: Dict[date, int],
    late_by_day: Dict[date, int],
    delay_values_by_day: Dict[date, List[float]],
    durations_by_day: Dict[date, List[float]],
    today: date,
) -> Dict[str, Any]:
    delivered = delivered_by_day.get(day, 0)
    failed = failed_by_day.get(day, 0)
    late = late_by_day.get(day, 0)
    attempted = delivered + failed
    return {
        "date": day.isoformat(),
        "weekday": day.weekday(),
        "weekday_label": WEEKDAY_PT[day.weekday()],
        "is_partial": day == today,
        "is_future": day > today,
        "delivered": delivered,
        "failed": failed,
        "late_delivered": late,
        "on_time_rate": _pct(delivered - late, delivered),
        "success_rate": _pct(delivered, attempted),
        "avg_delay_minutes": _avg(delay_values_by_day.get(day, [])),
        "avg_delivery_minutes": _avg(durations_by_day.get(day, [])),
    }


def build_performance(  # noqa: C901
    db: Session,
    tenant_id: str,
    *,
    days: int = 14,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Desempenho diário (default 14 dias) com comparação mesma-dia-da-semana."""
    now = now or datetime.utcnow()
    days = max(1, min(int(days), 90))
    today = _today_local(now)
    start_date = today - timedelta(days=days - 1)
    previous_start_date = start_date - timedelta(days=7)

    window_start_dt, _ = _local_day_bounds_utc(previous_start_date)
    window_end_dt, _ = _local_day_bounds_utc(today + timedelta(days=1))

    rows = (
        db.query(DeliveryRecord)
        .filter(
            DeliveryRecord.tenant_id == tenant_id,
            or_(
                (DeliveryRecord.delivered_at >= window_start_dt) & (DeliveryRecord.delivered_at < window_end_dt),
                (DeliveryRecord.failed_at >= window_start_dt) & (DeliveryRecord.failed_at < window_end_dt),
            ),
        )
        .all()
    )

    delivered_by_day: Dict[date, int] = defaultdict(int)
    failed_by_day: Dict[date, int] = defaultdict(int)
    late_by_day: Dict[date, int] = defaultdict(int)
    delay_values_by_day: Dict[date, List[float]] = defaultdict(list)
    durations_by_day: Dict[date, List[float]] = defaultdict(list)
    driver_stats: Dict[str, Dict[str, Any]] = {}

    for record in rows:
        if record.status == "DELIVERED" and record.delivered_at:
            local_day = _local_dt(record.delivered_at).date()
            delivered_by_day[local_day] += 1
            late_delay = _minutes_between(record.scheduled_at, record.delivered_at)
            is_late = late_delay is not None and late_delay > 0
            if is_late:
                late_by_day[local_day] += 1
                delay_values_by_day[local_day].append(late_delay or 0.0)
            duration = _minutes_between(record.assigned_at or record.started_at, record.delivered_at)
            if duration is not None:
                durations_by_day[local_day].append(duration)
            if record.driver_id:
                stats = driver_stats.setdefault(
                    record.driver_id,
                    {"delivered": 0, "failed": 0, "late": 0, "durations": [], "delays": []},
                )
                stats["delivered"] += 1
                if is_late:
                    stats["late"] += 1
                    stats["delays"].append(late_delay or 0.0)
                if duration is not None:
                    stats["durations"].append(duration)
        elif record.status == "FAILED" and record.failed_at:
            local_day = _local_dt(record.failed_at).date()
            failed_by_day[local_day] += 1
            if record.driver_id:
                stats = driver_stats.setdefault(
                    record.driver_id,
                    {"delivered": 0, "failed": 0, "late": 0, "durations": [], "delays": []},
                )
                stats["failed"] += 1

    daily: List[Dict[str, Any]] = []
    for offset in range(days):
        day = start_date + timedelta(days=offset)
        current = _day_metrics(
            day, delivered_by_day, failed_by_day, late_by_day, delay_values_by_day, durations_by_day, today
        )
        previous_day = day - timedelta(days=7)
        previous = _day_metrics(
            previous_day,
            delivered_by_day,
            failed_by_day,
            late_by_day,
            delay_values_by_day,
            durations_by_day,
            today,
        )
        current["previous_week"] = previous
        current["previous_week_delivered"] = previous["delivered"]
        current["previous_week_failed"] = previous["failed"]
        current["previous_week_late_delivered"] = previous["late_delivered"]
        current["delta_delivered"] = current["delivered"] - previous["delivered"]
        current["delta_pct"] = _pct_delta(current["delivered"], previous["delivered"])
        daily.append(current)

    period_dates = [start_date + timedelta(days=offset) for offset in range(days)]
    previous_period_dates = [day - timedelta(days=7) for day in period_dates]

    def period_totals(dates: List[date]) -> Dict[str, Any]:
        delivered = sum(delivered_by_day.get(d, 0) for d in dates)
        failed = sum(failed_by_day.get(d, 0) for d in dates)
        late = sum(late_by_day.get(d, 0) for d in dates)
        delays = [value for d in dates for value in delay_values_by_day.get(d, [])]
        durations = [value for d in dates for value in durations_by_day.get(d, [])]
        attempted = delivered + failed
        return {
            "delivered": delivered,
            "failed": failed,
            "attempted": attempted,
            "late_delivered": late,
            "success_rate": _pct(delivered, attempted),
            "on_time_rate": _pct(delivered - late, delivered),
            "avg_delay_minutes": _avg(delays),
            "avg_delivery_minutes": _avg(durations),
        }

    totals = period_totals(period_dates)
    previous_totals = period_totals(previous_period_dates)
    totals["previous_week_delivered"] = previous_totals["delivered"]
    totals["previous_week_failed"] = previous_totals["failed"]
    totals["previous_week_late_delivered"] = previous_totals["late_delivered"]
    totals["previous_week_success_rate"] = previous_totals["success_rate"]
    totals["previous_week_on_time_rate"] = previous_totals["on_time_rate"]
    totals["delta_delivered"] = totals["delivered"] - previous_totals["delivered"]
    totals["delta_pct"] = _pct_delta(totals["delivered"], previous_totals["delivered"])

    today_metrics = _day_metrics(
        today, delivered_by_day, failed_by_day, late_by_day, delay_values_by_day, durations_by_day, today
    )
    previous_today = today - timedelta(days=7)
    previous_today_metrics = _day_metrics(
        previous_today, delivered_by_day, failed_by_day, late_by_day, delay_values_by_day, durations_by_day, today
    )
    today_vs_last_week = dict(today_metrics)
    today_vs_last_week["previous_week"] = previous_today_metrics
    today_vs_last_week["previous_week_date"] = previous_today.isoformat()
    today_vs_last_week["previous_week_delivered"] = previous_today_metrics["delivered"]
    today_vs_last_week["delta_delivered"] = today_metrics["delivered"] - previous_today_metrics["delivered"]
    today_vs_last_week["delta_pct"] = _pct_delta(today_metrics["delivered"], previous_today_metrics["delivered"])

    drivers = (
        db.query(DeliveryDriverModel)
        .filter(DeliveryDriverModel.tenant_id == tenant_id)
        .order_by(DeliveryDriverModel.nome.asc())
        .all()
    )
    driver_rows: List[Dict[str, Any]] = []
    for driver in drivers:
        code = driver.codigo or ""
        stats = driver_stats.get(code, {"delivered": 0, "failed": 0, "late": 0, "durations": [], "delays": []})
        if not driver.ativo and stats["delivered"] + stats["failed"] == 0:
            continue
        delivered = stats["delivered"]
        failed = stats["failed"]
        attempted = delivered + failed
        driver_rows.append(
            {
                "driver_id": code,
                "driver_name": driver.nome,
                "active": bool(driver.ativo),
                "status": driver.status or "AVAILABLE",
                "delivered": delivered,
                "failed": failed,
                "attempted": attempted,
                "late_delivered": stats["late"],
                "success_rate": _pct(delivered, attempted),
                "on_time_rate": _pct(delivered - stats["late"], delivered),
                "avg_delay_minutes": _avg(stats["delays"]),
                "avg_minutes": _avg(stats["durations"]),
            }
        )
    driver_rows.sort(key=lambda r: (-r["delivered"], (r["driver_name"] or "").lower()))

    driver_status_counts: Dict[str, int] = defaultdict(int)
    active_drivers = [d for d in drivers if d.ativo]
    for driver in active_drivers:
        driver_status_counts[driver.status or "AVAILABLE"] += 1

    return {
        "generated_at": _iso(now),
        "timezone": DISPLAY_TZ,
        "period": {
            "days": days,
            "from": start_date.isoformat(),
            "to": today.isoformat(),
        },
        "totals": totals,
        "today_vs_last_week": today_vs_last_week,
        "daily": daily,
        "drivers": driver_rows,
        "team_availability": {
            "snapshot": "current",
            "active_drivers": len(active_drivers),
            "available": driver_status_counts.get("AVAILABLE", 0),
            "busy": driver_status_counts.get("BUSY", 0),
            "paused": driver_status_counts.get("PAUSED", 0),
            "offline": driver_status_counts.get("OFFLINE", 0)
            + driver_status_counts.get("DISABLED", 0)
            + driver_status_counts.get("INACTIVE", 0),
            "note": "Retrato da equipe agora; o sistema ainda não registra turnos históricos.",
        },
    }
