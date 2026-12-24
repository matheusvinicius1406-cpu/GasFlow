"""
Delivery Persistence Repository — SQLAlchemy implementation.

Replaces the in-memory store with real database persistence.
Single source of truth for delivery lifecycle.
"""

import hashlib
import uuid

from typing import Optional, List, Dict, Any, cast
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session
from sqlalchemy import CursorResult, func, update

from app.infrastructure.repositories.delivery_persistence_model import (
    DeliveryRecord,
    DriverLocationHistoryRecord,
    DriverLocationRecord,
    OutboxEntry,
    TrackingAlertStateRecord,
    DriverSessionRecord,
    DriverRefreshTokenRecord,
    OfflineSyncLogRecord,
    IdempotencyKeyRecord,
)
from app.infrastructure.repositories.inventory_model import StockMovementModel
from app.infrastructure.repositories.financial_repositories import (
    SQLAlchemyFinancialLedgerRepository,
    SQLAlchemyReceivableRepository,
)
from app.domain.security.models import (
    hash_session_token,
    is_hashed_session_token,
    verify_session_token,
)
from app.infrastructure.repositories.tenant_mixin import TenantMixin
import logging

logger = logging.getLogger(__name__)

# Fase 3 — histórico de posições
MAX_HISTORY_BATCH = 500  # insert em lote por request
MAX_HISTORY_READ = 5000  # leitura paginada
MAX_HISTORY_SPAN = 20000  # teto para cálculo de distância do dia
DEFAULT_TRACKING_TZ = "America/Sao_Paulo"


def _coerce_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _coerce_dt(value: Any) -> Optional[datetime]:
    """Aceita datetime ou string ISO; devolve naive UTC (convenção do repo)."""
    if value is None:
        return None
    dt: Optional[datetime]
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _local_day_start_utc(now_utc: datetime, tz_name: str = DEFAULT_TRACKING_TZ) -> datetime:
    """Meia-noite local (tz_name) do dia de `now_utc`, convertida para UTC naive."""
    try:
        start_local = now_utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
    except Exception:  # pragma: no cover - tz desconhecida → UTC
        logger.debug("delivery.tz_invalid", extra={"tz": tz_name}, exc_info=True)
        start_local = now_utc.replace(tzinfo=timezone.utc)
    start_local = start_local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start_local.astimezone(timezone.utc).replace(tzinfo=None)


def _stamp_status_time(record: DeliveryRecord, new_status: str, now: datetime) -> None:
    if new_status == "ASSIGNED":
        record.assigned_at = now
    elif new_status == "EN_ROUTE":
        record.started_at = now
    elif new_status == "ARRIVED":
        record.arrived_at = now
    elif new_status == "DELIVERED":
        record.delivered_at = now
    elif new_status == "FAILED":
        record.failed_at = now


def _apply_extra_fields(record: DeliveryRecord, extra_fields: Optional[Dict]) -> None:
    if not extra_fields:
        return
    for key, value in extra_fields.items():
        if hasattr(record, key):
            setattr(record, key, value)


def _append_timeline_entry(
    record: DeliveryRecord,
    new_status: str,
    actor_type: str,
    now: datetime,
    notes: str = "",
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    new_entry: Dict[str, Any] = {
        "status": new_status,
        "timestamp": now.isoformat(),
        "actor_type": actor_type,
    }
    if notes:
        new_entry["notes"] = notes
    if metadata:
        new_entry["metadata"] = metadata
    if record.timeline:
        record.timeline = record.timeline + [new_entry]
    else:
        record.timeline = [new_entry]
    # Force SQLAlchemy to detect JSON change
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(record, "timeline")


class SQLAlchemyDeliveryPersistenceRepository(TenantMixin):
    """Repository for delivery lifecycle persistence."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db, tenant_id)

    # ── Delivery CRUD ──────────────────────────────────

    def create_delivery(
        self,
        delivery_id: str,
        order_id: str,
        customer_codigo: str = "",
        customer_name: str = "",
        address: Optional[Dict] = None,
        notes: str = "",
        idempotency_key: Optional[str] = None,
        priority: str = "NORMAL",
        scheduled_at: Optional[datetime] = None,
    ) -> DeliveryRecord:
        """Create a new delivery record."""
        addr = address or {}
        record = DeliveryRecord(
            delivery_id=delivery_id,
            tenant_id=self.tenant_id,
            order_id=order_id,
            status="PENDING",
            priority=priority or "NORMAL",
            scheduled_at=scheduled_at,
            version=1,
            customer_codigo=customer_codigo,
            customer_name=customer_name,
            address_street=addr.get("street", ""),
            address_number=addr.get("number", ""),
            address_complement=addr.get("complement", ""),
            address_neighborhood=addr.get("neighborhood", ""),
            address_city=addr.get("city", ""),
            address_state=addr.get("state", ""),
            address_zip_code=addr.get("zip_code", ""),
            address_reference=addr.get("reference", ""),
            address_lat=addr.get("lat"),
            address_lng=addr.get("lng"),
            notes=notes,
            idempotency_key=idempotency_key,
            timeline=[
                {
                    "status": "PENDING",
                    "timestamp": datetime.utcnow().isoformat(),
                    "actor_type": "SYSTEM",
                    "notes": "Delivery created",
                }
            ],
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_delivery(self, delivery_id: str) -> Optional[DeliveryRecord]:
        return self._filter_by_tenant(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery_id).first()

    def get_delivery_by_order(self, order_id: str) -> Optional[DeliveryRecord]:
        """Entrega vinculada ao pedido (a mais recente, se houver histórico)."""
        return (
            self._filter_by_tenant(DeliveryRecord)
            .filter(DeliveryRecord.order_id == order_id)
            .order_by(DeliveryRecord.id.desc())
            .first()
        )

    #: Status em que o entregador está de fato em rota (mesma lista do app).
    ACTIVE_ROUTING_STATUSES = ("ASSIGNED", "DISPATCHED", "EN_ROUTE")

    def find_active_delivery(self, driver_id: str) -> Optional[DeliveryRecord]:
        """Entrega em rota do entregador (a mais antiga ainda aberta).

        Usada pelos alertas do rastreio (Fase 7.3) para saber a qual entrega a
        posição se refere, sem exigir que o app informe `delivery_id`.
        """
        return (
            self._filter_by_tenant(DeliveryRecord)
            .filter(
                DeliveryRecord.driver_id == driver_id,
                DeliveryRecord.status.in_(self.ACTIVE_ROUTING_STATUSES),
            )
            .order_by(DeliveryRecord.id.asc())
            .first()
        )

    def list_deliveries(
        self,
        status: Optional[str] = None,
        driver_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        created_after: Optional[datetime] = None,
        created_before: Optional[datetime] = None,
        statuses: Optional[List[str]] = None,
    ) -> List[DeliveryRecord]:
        q = self._filter_by_tenant(DeliveryRecord)
        if statuses:
            q = q.filter(DeliveryRecord.status.in_(statuses))
        elif status:
            q = q.filter(DeliveryRecord.status == status)
        if driver_id:
            q = q.filter(DeliveryRecord.driver_id == driver_id)
        if created_after:
            q = q.filter(DeliveryRecord.created_at >= created_after)
        if created_before:
            q = q.filter(DeliveryRecord.created_at < created_before)
        return q.order_by(DeliveryRecord.created_at.desc()).offset(offset).limit(limit).all()

    def count_by_status(self) -> Dict[str, int]:
        results = (
            self._filter_by_tenant(DeliveryRecord)
            .with_entities(DeliveryRecord.status, func.count())
            .group_by(DeliveryRecord.status)
            .all()
        )
        return {status: count for status, count in results}

    def list_by_driver(self, driver_id: str) -> List[DeliveryRecord]:
        return (
            self._filter_by_tenant(DeliveryRecord)
            .filter(DeliveryRecord.driver_id == driver_id)
            .order_by(DeliveryRecord.created_at.desc())
            .all()
        )

    def count_assigned_since(self, driver_id: str, since: datetime) -> int:
        """Entregas atribuídas ao entregador desde `since` (fairness do despacho, Fase 9).

        Conta por `assigned_at` (não `created_at`): o que interessa é quantas
        entregas caíram no colo dele na janela, não quando o pedido nasceu.
        """
        return (
            self._filter_by_tenant(DeliveryRecord)
            .filter(
                DeliveryRecord.driver_id == driver_id,
                DeliveryRecord.assigned_at.isnot(None),
                DeliveryRecord.assigned_at >= since,
            )
            .count()
        )

    def count_by_driver(self, driver_id: str) -> Dict[str, int]:
        results = (
            self._filter_by_tenant(DeliveryRecord)
            .filter(DeliveryRecord.driver_id == driver_id)
            .with_entities(DeliveryRecord.status, func.count())
            .group_by(DeliveryRecord.status)
            .all()
        )
        return {status: count for status, count in results}

    # ── State Transitions (version-locked) ─────────────

    def _transition(
        self,
        delivery_id: str,
        new_status: str,
        version: int,
        actor_type: str = "DRIVER",
        extra_fields: Optional[Dict] = None,
    ) -> Optional[DeliveryRecord]:
        """Atomic state transition with optimistic locking.

        A transição da entrega, o efeito de estoque (DELIVERED/CANCELLED) e a
        sincronização do status do pedido acontecem na MESMA transação. Falha
        de estoque (ex.: reserva ausente/inconsistente, saldo insuficiente)
        desfaz a transição em vez de deixar a entrega concluída sem baixa.
        """
        record = (
            self._filter_by_tenant(DeliveryRecord)
            .filter(
                DeliveryRecord.delivery_id == delivery_id,
                DeliveryRecord.version == version,
            )
            .first()
        )

        if not record:
            return None

        previous_status = record.status
        now = datetime.utcnow()
        record.status = new_status
        record.version = version + 1
        record.updated_at = now

        _stamp_status_time(record, new_status, now)
        _apply_extra_fields(record, extra_fields)
        _append_timeline_entry(record, new_status, actor_type, now)

        order_update: Optional[Dict[str, Any]] = None
        try:
            self.db.flush()
            order_update = self._sync_order_from_delivery(record, previous_status, new_status, now)
            self._apply_delivery_stock_effect(record, commit=False)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.refresh(record)
        if order_update:
            self._publish_order_update_event(record, order_update)
        return record

    def _sync_order_from_delivery(  # noqa: C901
        self,
        record: DeliveryRecord,
        previous_status: str,
        new_status: str,
        now: datetime,
    ) -> Optional[Dict[str, Any]]:
        """Espelha o avanço da entrega no status do pedido (mesma transação).

        - EN_ROUTE -> DELIVERING (quando o pedido ainda está antes disso)
        - DELIVERED -> DELIVERED (pedido cancelado não pode ser entregue)
        - CANCELLED -> CANCELLED; se a entrega ainda não foi entregue, libera
          as reservas RESERVED do pedido (idempotente)
        - FAILED/ARRIVED: não mexem no status do pedido (reentrega/cancelamento
          continuam sendo decisão do operador)
        """
        from app.infrastructure.repositories.order_model import OrderModel

        order = (
            self._filter_by_tenant(OrderModel)
            .filter(OrderModel.codigo == record.order_id)
            .first()
        )
        if order is None:
            return None

        current = (order.status or "PENDING").upper()
        target: Optional[str] = None
        if new_status == "EN_ROUTE":
            if current in ("PENDING", "CONFIRMED", "PREPARING"):
                target = "DELIVERING"
        elif new_status == "DELIVERED":
            if current == "CANCELLED":
                raise ValueError(
                    f"Pedido {record.order_id} está cancelado e não pode ser entregue"
                )
            if current != "DELIVERED":
                target = "DELIVERED"
        elif new_status == "CANCELLED":
            timeline_statuses = [
                e.get("status") for e in (record.timeline or [])[:-1] if isinstance(e, dict)
            ]
            was_delivered = previous_status == "DELIVERED" or "DELIVERED" in timeline_statuses
            if current != "CANCELLED":
                target = "CANCELLED"
            if not was_delivered:
                from app.infrastructure.repositories.inventory_repository import (
                    SQLAlchemyInventoryRepository,
                )

                SQLAlchemyInventoryRepository(self.db, self.tenant_id).release_order_reservations(
                    record.order_id,
                    reason=f"Cancelamento da entrega {record.delivery_id}",
                    commit=False,
                )
            # Consistência financeira: cancela o recebível ainda não pago.
            # Se já houve pagamento, o cancelamento é bloqueado (rollback de
            # toda a transação) até o estorno manual ser registrado.
            self._cancel_receivable_for_cancelled_order(order, now)

        if new_status == "DELIVERED" and (target == "DELIVERED" or current == "DELIVERED"):
            # Pedido entregue sem passar por CONFIRMED (ex.: fluxo público +
            # delivery sync) também materializa o recebível. Idempotente por
            # order_codigo; falha aqui desfaz a transição junto com o estoque.
            self._ensure_receivable(order)

        if target is None or target == current:
            return None

        order.status = target
        order.updated_at = now
        return {
            "codigo": order.codigo,
            "previous_status": current,
            "status": target,
            "client_codigo": order.client_codigo,
        }

    def _cancel_receivable_for_cancelled_order(self, order: Any, now: datetime) -> None:
        from app.domain.financial.receivable import ReceivableStatus

        repo = SQLAlchemyReceivableRepository(self.db, self.tenant_id)
        receivable = repo.get_by_order(order.codigo)
        if receivable is None or receivable.status == ReceivableStatus.CANCELLED:
            return
        if receivable.paid_amount > 0:
            raise ValueError(
                f"Pedido {order.codigo} possui pagamento registrado; estorne o pagamento antes de cancelar"
            )
        receivable.status = ReceivableStatus.CANCELLED
        receivable.settled_at = now
        repo.update(receivable, commit=False)

    def _ensure_receivable(self, order: Any) -> None:
        from app.application.financial.use_cases import CreateReceivableUseCase
        from app.domain.money import quantize_money

        raw_total = order.total
        total = quantize_money(raw_total if raw_total is not None else 0)
        if total <= 0 or not order.client_codigo:
            return
        CreateReceivableUseCase(
            receivable_repo=SQLAlchemyReceivableRepository(self.db, self.tenant_id),
            ledger_repo=SQLAlchemyFinancialLedgerRepository(self.db, self.tenant_id),
        ).execute(order.codigo, order.client_codigo, total, commit=False)

    def _publish_order_update_event(self, record: DeliveryRecord, order_update: Dict[str, Any]) -> None:
        """Publica ORDER_UPDATED após o commit da sincronização entrega→pedido."""
        try:
            from app.domain.events.event_bus import EventType, publish_order_event

            publish_order_event(
                EventType.ORDER_UPDATED,
                order_update["codigo"],
                self.tenant_id,
                data={
                    "codigo": order_update["codigo"],
                    "status": order_update["status"],
                    "previous_status": order_update["previous_status"],
                    "client_codigo": order_update.get("client_codigo"),
                    "delivery_id": record.delivery_id,
                    "delivery_status": record.status,
                    "source": "delivery_sync",
                },
            )
        except Exception:  # pragma: no cover — evento não derruba a transição commitada
            logger.debug("delivery.order_event_publish_failed", exc_info=True)

    def _dispatch_attempts(self, delivery_id: str) -> List[int]:
        """Tentativas de despacho já registradas (reference_id delivery:dispatch:n)."""
        prefix = f"{delivery_id}:dispatch:"
        rows = (
            self._filter_by_tenant(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id.like(f"{prefix}%"),
                StockMovementModel.type == "DISPATCH",
            )
            .all()
        )
        attempts = []
        for row in rows:
            ref = str(row.reference_id or "")
            if ref.startswith(prefix):
                try:
                    attempts.append(int(ref[len(prefix):]))
                except ValueError:
                    continue
        return sorted(set(attempts))

    def _has_transit_return(self, delivery_id: str, attempt: int) -> bool:
        return (
            self._filter_by_tenant(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id == f"{delivery_id}:return:{attempt}",
                StockMovementModel.type == "TRANSIT_RETURN",
            )
            .first()
            is not None
        )

    def _delivery_items_quantities(self, order_codigo: str) -> Dict[str, int]:

        from app.infrastructure.repositories.order_item_model import OrderItemModel

        items = (
            self.db.query(OrderItemModel)
            .filter(
                OrderItemModel.order_codigo == order_codigo,
                OrderItemModel.tenant_id == self.tenant_id,
            )
            .all()
        )
        quantities: Dict[str, int] = {}
        for item in items:
            quantities[item.product_codigo] = quantities.get(item.product_codigo, 0) + int(item.quantity)
        return quantities

    def _active_dispatch_attempt(self, delivery_id: str) -> Optional[int]:
        """Última tentativa despachada ainda não finalizada/devolvida."""
        attempts = self._dispatch_attempts(delivery_id)
        if not attempts:
            return None
        latest = attempts[-1]
        if self._has_transit_return(delivery_id, latest):
            return None
        # Se a entrega já teve SALE (finalizada), não há trânsito ativo.
        final = (
            self._filter_by_tenant(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id == delivery_id,
                StockMovementModel.type == "SALE",
            )
            .first()
        )
        if final is not None:
            return None
        return latest

    def _apply_delivery_stock_effect(self, record: DeliveryRecord, commit: bool = True) -> None:  # noqa: C901
        """Aplica os efeitos físicos do ciclo de entrega.

        FASE 4 (trânsito):
        - DISPATCHED/EN_ROUTE: retira do depósito e registra trânsito (1x);
        - DELIVERED após despacho: finaliza trânsito (sem debitar de novo);
        - FAILED/CANCELLED antes da entrega: devolve o trânsito ao depósito;
        - Fluxos legados sem despacho (sem reserva): DELIVERED debita na
          entrega e CANCELLED pós-DELIVERED reverte, como antes.
        """
        from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository

        new_status = record.status
        repo = SQLAlchemyInventoryRepository(self.db, self.tenant_id)
        quantities = self._delivery_items_quantities(record.order_id)

        if new_status in ("DISPATCHED", "EN_ROUTE"):
            if not quantities:
                return
            from app.infrastructure.repositories.order_model import OrderModel

            order_row = (
                self._filter_by_tenant(OrderModel)
                .filter(OrderModel.codigo == record.order_id)
                .first()
            )
            if order_row is not None and (order_row.status or "").upper() in ("CANCELLED", "DELIVERED"):
                return
            # Só entra no fluxo de trânsito quando há reserva ativa do pedido;
            # entregas legadas sem reserva seguem o débito na entrega.
            reserved: Dict[str, int] = {}
            attempts = self._dispatch_attempts(record.delivery_id)
            active = self._active_dispatch_attempt(record.delivery_id)
            if active is not None:
                return
            for product_codigo, qty in quantities.items():
                from app.infrastructure.repositories.inventory_model import StockReservationModel

                res = (
                    self._filter_by_tenant(StockReservationModel)
                    .filter(
                        StockReservationModel.order_codigo == record.order_id,
                        StockReservationModel.product_codigo == product_codigo,
                        StockReservationModel.status == "RESERVED",
                    )
                    .first()
                )
                if res is not None:
                    reserved[product_codigo] = qty
            if not reserved:
                return
            attempt = (attempts[-1] + 1) if attempts else 1
            repo.dispatch_order_stock(
                order_codigo=record.order_id,
                delivery_id=record.delivery_id,
                items=reserved,
                attempt=attempt,
                commit=False,
            )
            return

        if new_status == "DELIVERED":
            if self._delivery_stock_already_applied(record, "SALE"):
                return
            if not quantities:
                return
            active = self._active_dispatch_attempt(record.delivery_id)
            if active is not None:
                repo.finalize_transit_stock(
                    order_codigo=record.order_id,
                    delivery_id=record.delivery_id,
                    items=quantities,
                    attempt=active,
                    commit=False,
                )
                self._mirror_driver_stock(record, "DELIVERED", quantities, commit)
                return
            # Fluxo legado: débito direto na entrega.
            self._apply_delivery_quantities(repo, record, "DELIVERED", quantities, commit)
            self._mirror_driver_stock(record, "DELIVERED", quantities, commit)
            return

        if new_status == "FAILED":
            if not quantities:
                return
            active = self._active_dispatch_attempt(record.delivery_id)
            if active is not None:
                # FALHA APÓS O DESPACHO: o produto saiu fisicamente do depósito
                # e continua com o entregador/em trânsito. FAILED não prova o
                # retorno físico. A quantidade permanece em in_transit_quantity
                # até o registro do retorno físico (POST /inventory/returns com
                # delivery_id), que move para pending_inspection_quantity. A
                # reserva DISPATCHED só é encerrada nesse retorno físico.
                return
            # Falha antes do despacho: nada saiu do depósito; só libera reserva.
            repo.release_order_reservations(
                record.order_id,
                reason=f"Falha na entrega {record.delivery_id}",
                commit=False,
            )
            return

        if new_status == "CANCELLED":
            timeline_statuses = [e.get("status") for e in (record.timeline or []) if isinstance(e, dict)]
            was_delivered_before = "DELIVERED" in timeline_statuses[:-1]
            if was_delivered_before:
                if self._delivery_stock_already_applied(record, "RETURN"):
                    return
                if not quantities:
                    return
                self._apply_delivery_quantities(repo, record, "CANCELLED", quantities, commit)
                self._mirror_driver_stock(record, "CANCELLED", quantities, commit)
                return
            if not quantities:
                return
            active = self._active_dispatch_attempt(record.delivery_id)
            if active is not None:
                # Cancelamento pós-despacho: o produto continua em trânsito até
                # o retorno físico registrado (mesma regra do FAILED).
                return
            return

    def _delivery_stock_already_applied(self, record: DeliveryRecord, movement_type: str) -> bool:
        existing = (
            self._filter_by_tenant(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id == record.delivery_id,
                StockMovementModel.type == movement_type,
            )
            .first()
        )
        return existing is not None

    def _apply_delivery_quantities(
        self,
        repo: Any,
        record: DeliveryRecord,
        new_status: str,
        quantities: Any,
        commit: bool = True,
    ) -> None:
        for product_codigo, qty in quantities.items():
            if new_status == "DELIVERED":
                repo.deliver_stock_atomic(
                    product_codigo=product_codigo,
                    quantity=qty,
                    reason=f"Venda — entrega {record.delivery_id} (pedido #{record.order_id})",
                    reference_type="DELIVERY",
                    reference_id=record.delivery_id,
                    order_codigo=record.order_id,
                    commit=commit,
                )
            else:
                # CANCELLED após DELIVERED: devolve cheios ao estoque e
                # remove os vazios creditados (caminhão retorna os cilindros).
                repo.reverse_delivery_stock_atomic(
                    product_codigo=product_codigo,
                    quantity=qty,
                    reason=f"Reversão de venda — cancelamento entrega {record.delivery_id}",
                    reference_type="DELIVERY",
                    reference_id=record.delivery_id,
                    order_codigo=record.order_id,
                    commit=commit,
                )

    def _mirror_driver_stock(
        self,
        record: DeliveryRecord,
        new_status: str,
        quantities: Any,
        commit: bool = True,
    ) -> None:
        # ── F7: espelho no estoque do ENTREGADOR ────────────
        # DELIVERED: decrementa full_tanks_loaded do entregador (a base
        # já foi debitada acima — única vez). CANCELLED pós-DELIVERED:
        # devolve ao entregador o que a entrega consumiu. Best-effort:
        # nunca reverte/derruba a transição da entrega.
        driver_id = record.driver_id
        if not driver_id:
            return
        try:
            from app.application.delivery.driver_stock_service import DriverStockService

            svc = DriverStockService(self.db, self.tenant_id)

            def _apply() -> None:
                if new_status == "DELIVERED":
                    svc.apply_delivery_debit(
                        driver_id,
                        dict(quantities),
                        record.delivery_id,
                        commit=commit,
                    )
                else:
                    svc.reverse_delivery_debit(
                        driver_id,
                        dict(quantities),
                        record.delivery_id,
                        commit=commit,
                    )

            if commit:
                _apply()
            else:
                # Savepoint: falha no espelho do entregador não invalida a
                # transação principal (entrega + baixa da base + pedido).
                with self.db.begin_nested():
                    _apply()
        except Exception as exc:  # pragma: no cover — nunca derruba a transição
            logger.error(
                "falha ao espelhar estoque do entregador (delivery=%s driver=%s): %s",
                record.delivery_id,
                record.driver_id,
                exc,
            )

    def assign_delivery(
        self,
        delivery_id: str,
        driver_id: str,
        vehicle_id: Optional[str],
        version: int,
        *,
        commit: bool = True,
        actor_id: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[DeliveryRecord]:
        """Assign or reassign a delivery in one version-locked transaction.

        ``commit=False`` lets the caller (dispatch endpoint) update driver
        status and write the audit row in the same transaction before the
        single commit. Existing callers keep the default synchronous commit.
        """
        record = (
            self._filter_by_tenant(DeliveryRecord)
            .filter(
                DeliveryRecord.delivery_id == delivery_id,
                DeliveryRecord.version == version,
            )
            .first()
        )
        if not record:
            return None
        # Reassignment is only safe before the driver has hit the road.
        if record.status not in ("PENDING", "RESCHEDULED", "ASSIGNED", "DISPATCHED"):
            return None

        now = datetime.utcnow()
        previous_driver = record.driver_id
        previous_status = record.status
        previous_vehicle = record.vehicle_id

        new_status = previous_status
        new_assigned_at = record.assigned_at
        if previous_status in ("PENDING", "RESCHEDULED"):
            new_status = "ASSIGNED"
            new_assigned_at = now
        elif previous_driver and previous_driver != driver_id:
            new_assigned_at = now

        entry_metadata: Dict[str, Any] = {
            "action": "reassigned" if previous_driver and previous_driver != driver_id else "assigned",
            "from_driver_id": previous_driver,
            "to_driver_id": driver_id,
            "from_vehicle_id": previous_vehicle,
            "to_vehicle_id": vehicle_id,
            "from_status": previous_status,
        }
        if actor_id:
            entry_metadata["actor_id"] = actor_id
        if metadata:
            entry_metadata.update(metadata)
        new_entry: Dict[str, Any] = {
            "status": "ASSIGNED",
            "timestamp": now.isoformat(),
            "actor_type": "OPERATOR",
            "notes": "Reatribuída pelo despacho"
            if previous_driver and previous_driver != driver_id
            else "Atribuída pelo despacho",
            "metadata": entry_metadata,
        }
        new_timeline = list(record.timeline or []) + [new_entry]

        # UPDATE condicional por versão: duas atribuições concorrentes (mesmo
        # em múltiplos workers/PostgreSQL) só deixam uma vencer; a outra recebe
        # rowcount 0 → conflito 409, sem sobrescrita silenciosa.
        result = self.db.execute(
            update(DeliveryRecord)
            .where(
                DeliveryRecord.id == record.id,
                DeliveryRecord.tenant_id == self.tenant_id,
                DeliveryRecord.version == version,
                DeliveryRecord.status.in_(("PENDING", "RESCHEDULED", "ASSIGNED", "DISPATCHED")),
            )
            .values(
                status=new_status,
                assigned_at=new_assigned_at,
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                version=version + 1,
                updated_at=now,
                timeline=new_timeline,
            )
            .execution_options(synchronize_session=False)
        )
        if cast(CursorResult[Any], result).rowcount != 1:
            return None
        # Pedido ↔ entrega: o motorista atribuído também fica visível no pedido.
        from app.infrastructure.repositories.order_model import OrderModel

        self.db.execute(
            update(OrderModel)
            .where(
                OrderModel.tenant_id == self.tenant_id,
                OrderModel.codigo == record.order_id,
            )
            .values(delivery_driver_codigo=driver_id, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        self.db.expire(record)
        if commit:
            self.db.commit()
            self.db.refresh(record)
        return record

    def update_trip(  # noqa: C901
        self,
        delivery_id: str,
        *,
        expected_version: Optional[int] = None,
        notes: Optional[str] = None,
        priority: Optional[str] = None,
        scheduled_at: Optional[datetime] = None,
        update_schedule: bool = False,
        actor_id: str = "",
        commit: bool = True,
    ) -> Optional[DeliveryRecord]:
        """Edit dispatch fields (delay/schedule, priority, notes) atomically.

        ``notes``/``scheduled_at`` are applied only when explicitly provided by
        the endpoint (None means "not supplied" here; clearing notes uses "").
        """
        q = self._filter_by_tenant(DeliveryRecord).filter(DeliveryRecord.delivery_id == delivery_id)
        if expected_version is not None:
            q = q.filter(DeliveryRecord.version == expected_version)
        record = q.first()
        if not record:
            return None
        if record.status in ("DELIVERED", "CANCELLED"):
            return None

        now = datetime.utcnow()
        changed: Dict[str, Any] = {}
        new_notes = record.notes
        new_priority = record.priority
        new_scheduled = record.scheduled_at
        if notes is not None and notes != (record.notes or ""):
            changed["notes"] = {"from": record.notes or "", "to": notes}
            new_notes = notes
        if priority is not None and priority != (record.priority or "NORMAL"):
            changed["priority"] = {"from": record.priority or "NORMAL", "to": priority}
            new_priority = priority
        if update_schedule:
            old_scheduled = record.scheduled_at.isoformat() if record.scheduled_at else None
            new_scheduled_iso = scheduled_at.isoformat() if scheduled_at is not None else None
            if old_scheduled != new_scheduled_iso:
                changed["scheduled_at"] = {"from": old_scheduled, "to": new_scheduled_iso}
                new_scheduled = scheduled_at
        if not changed:
            return record

        new_version = (record.version or 0) + 1
        metadata: Dict[str, Any] = {"action": "trip_updated", "changed": changed}
        if actor_id:
            metadata["actor_id"] = actor_id
        new_entry: Dict[str, Any] = {
            "status": record.status,
            "timestamp": now.isoformat(),
            "actor_type": "OPERATOR",
            "notes": "Viagem editada no despacho",
            "metadata": metadata,
        }
        new_timeline = list(record.timeline or []) + [new_entry]
        base_version = record.version or 0
        result = self.db.execute(
            update(DeliveryRecord)
            .where(
                DeliveryRecord.id == record.id,
                DeliveryRecord.tenant_id == self.tenant_id,
                DeliveryRecord.version == base_version,
            )
            .values(
                notes=new_notes,
                priority=new_priority,
                scheduled_at=new_scheduled,
                version=new_version,
                updated_at=now,
                timeline=new_timeline,
            )
            .execution_options(synchronize_session=False)
        )
        if cast(CursorResult[Any], result).rowcount != 1:
            return None
        self.db.expire(record)
        if commit:
            self.db.commit()
            self.db.refresh(record)
        return record

    def start_delivery(self, delivery_id: str, version: int, driver_id: str) -> Optional[DeliveryRecord]:  # noqa: ARG002  # repo e chamado com driver_id=; transicao guarda apenas actor_type=DRIVER
        return self._transition(delivery_id, "EN_ROUTE", version, actor_type="DRIVER")

    def arrive_delivery(self, delivery_id: str, version: int) -> Optional[DeliveryRecord]:
        return self._transition(delivery_id, "ARRIVED", version, actor_type="DRIVER")

    def complete_delivery(
        self,
        delivery_id: str,
        version: int,
        proof_type: Optional[str] = None,
        proof_data: Optional[Dict] = None,
        driver_notes: str = "",
    ) -> Optional[DeliveryRecord]:
        extras: Dict[str, Any] = {}
        if proof_type:
            extras["proof_type"] = proof_type
        if proof_data:
            extras["proof_data"] = proof_data
        if driver_notes:
            extras["driver_notes"] = driver_notes
        return self._transition(delivery_id, "DELIVERED", version, actor_type="DRIVER", extra_fields=extras or None)

    def fail_delivery(
        self,
        delivery_id: str,
        version: int,
        reason: str = "OTHER",
        notes: str = "",
    ) -> Optional[DeliveryRecord]:
        return self._transition(
            delivery_id,
            "FAILED",
            version,
            actor_type="DRIVER",
            extra_fields={"failed_reason": reason, "failure_notes": notes},
        )

    def cancel_delivery(self, delivery_id: str, version: int) -> Optional[DeliveryRecord]:
        return self._transition(delivery_id, "CANCELLED", version, actor_type="OPERATOR")

    # ── Allowed Actions ────────────────────────────────

    @staticmethod
    def allowed_actions(status: str) -> Dict[str, bool]:
        return {
            "can_accept": status == "PENDING",
            "can_start": status in ("ASSIGNED", "DISPATCHED"),
            "can_arrive": status == "EN_ROUTE",
            "can_complete": status == "ARRIVED",
            "can_fail": status in ("EN_ROUTE", "ARRIVED"),
        }


# ── GPS Location Repository ──────────────────────────────


class SQLAlchemyDriverLocationRepository:
    """Repository for driver GPS locations — replaces in-memory locations store."""

    def __init__(self, db: Session):
        self.db = db

    def upsert_location(
        self,
        tenant_id: str,
        driver_id: str,
        latitude: float,
        longitude: float,
        accuracy: Optional[float] = None,
        speed: Optional[float] = None,
        bearing: Optional[float] = None,
    ) -> DriverLocationRecord:
        """Insert or update driver location (latest wins)."""
        existing = (
            self.db.query(DriverLocationRecord)
            .filter(
                DriverLocationRecord.tenant_id == tenant_id,
                DriverLocationRecord.driver_id == driver_id,
            )
            .first()
        )

        now = datetime.utcnow()
        if existing:
            existing.latitude = latitude
            existing.longitude = longitude
            existing.accuracy = accuracy
            existing.speed = speed
            existing.bearing = bearing
            existing.timestamp = now
            existing.is_stale = False
        else:
            existing = DriverLocationRecord(
                tenant_id=tenant_id,
                driver_id=driver_id,
                latitude=latitude,
                longitude=longitude,
                accuracy=accuracy,
                speed=speed,
                bearing=bearing,
                timestamp=now,
            )
            self.db.add(existing)

        self.db.commit()
        self.db.refresh(existing)
        return existing

    # ── Histórico append-only (Fase 3) ─────────────────────

    def bulk_insert_history(
        self,
        tenant_id: str,
        driver_id: str,
        points: List[Dict[str, Any]],
        received_at: Optional[datetime] = None,
    ) -> int:
        """Grava pontos no histórico (append-only). Devolve quantos foram aceitos.

        Pontos malformados (lat/lng ausente ou não numérico) são descartados sem
        derrubar o lote. Limita a MAX_HISTORY_BATCH por chamada.
        """
        if not points:
            return 0
        now = received_at or datetime.utcnow()
        rows: List[DriverLocationHistoryRecord] = []
        for point in points[:MAX_HISTORY_BATCH]:
            lat = _coerce_float(point.get("latitude", point.get("lat")))
            lng = _coerce_float(point.get("longitude", point.get("lng")))
            if lat is None or lng is None:
                continue
            recorded = _coerce_dt(point.get("recorded_at")) or now
            rows.append(
                DriverLocationHistoryRecord(
                    tenant_id=tenant_id,
                    driver_id=driver_id,
                    latitude=lat,
                    longitude=lng,
                    accuracy_m=_coerce_float(point.get("accuracy_m", point.get("accuracy"))),
                    speed_kmh=_coerce_float(point.get("speed_kmh", point.get("speed"))),
                    heading_deg=_coerce_float(point.get("heading_deg", point.get("heading", point.get("bearing")))),
                    recorded_at=recorded,
                    received_at=now,
                )
            )
        if rows:
            self.db.add_all(rows)
            self.db.commit()
        return len(rows)

    def get_history(
        self,
        tenant_id: str,
        driver_id: str,
        from_ts: Optional[datetime] = None,
        to_ts: Optional[datetime] = None,
        limit: int = MAX_HISTORY_READ,
    ) -> List[DriverLocationHistoryRecord]:
        """Leitura paginada do histórico, sempre escopada por tenant + driver."""
        query = self.db.query(DriverLocationHistoryRecord).filter(
            DriverLocationHistoryRecord.tenant_id == tenant_id,
            DriverLocationHistoryRecord.driver_id == driver_id,
        )
        if from_ts:
            query = query.filter(DriverLocationHistoryRecord.recorded_at >= from_ts)
        if to_ts:
            query = query.filter(DriverLocationHistoryRecord.recorded_at <= to_ts)
        return (
            query.order_by(DriverLocationHistoryRecord.recorded_at.asc())
            .limit(max(1, min(int(limit), MAX_HISTORY_READ)))
            .all()
        )

    def distance_km_between(
        self,
        tenant_id: str,
        driver_id: str,
        from_ts: Optional[datetime] = None,
        to_ts: Optional[datetime] = None,
    ) -> float:
        """Soma haversine entre pontos consecutivos do histórico (Python, portátil)."""
        from app.domain.delivery.driver import _haversine_km

        rows = self.db.query(
            DriverLocationHistoryRecord.latitude,
            DriverLocationHistoryRecord.longitude,
        ).filter(
            DriverLocationHistoryRecord.tenant_id == tenant_id,
            DriverLocationHistoryRecord.driver_id == driver_id,
        )
        if from_ts:
            rows = rows.filter(DriverLocationHistoryRecord.recorded_at >= from_ts)
        if to_ts:
            rows = rows.filter(DriverLocationHistoryRecord.recorded_at <= to_ts)
        points = rows.order_by(DriverLocationHistoryRecord.recorded_at.asc()).limit(MAX_HISTORY_SPAN).all()
        total = 0.0
        for (lat1, lng1), (lat2, lng2) in zip(points, points[1:]):
            total += _haversine_km(lat1, lng1, lat2, lng2)
        return round(total, 3)

    def today_distance_km(
        self,
        tenant_id: str,
        driver_id: str,
        now: Optional[datetime] = None,
        tz_name: str = DEFAULT_TRACKING_TZ,
    ) -> float:
        """Distância do dia local (default America/Sao_Paulo) a partir do histórico."""
        end = now or datetime.utcnow()
        start = _local_day_start_utc(end, tz_name)
        return self.distance_km_between(tenant_id, driver_id, from_ts=start, to_ts=end)

    def purge_history_older_than(self, days: int = 90) -> int:
        """LGPD: retenção do histórico (default 90 dias, igual a driver_locations)."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        deleted = (
            self.db.query(DriverLocationHistoryRecord)
            .filter(DriverLocationHistoryRecord.recorded_at < cutoff)
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return deleted

    def latest_history_point(self, tenant_id: str, driver_id: str) -> Optional[DriverLocationHistoryRecord]:
        """Ponto mais recente do histórico append-only (Fase 9).

        É a posição que o despacho usa: a linha de `driver_locations` é só o
        upsert da última posição e pode estar congelada há horas.
        """
        return (
            self.db.query(DriverLocationHistoryRecord)
            .filter(
                DriverLocationHistoryRecord.tenant_id == tenant_id,
                DriverLocationHistoryRecord.driver_id == driver_id,
            )
            .order_by(DriverLocationHistoryRecord.recorded_at.desc())
            .first()
        )

    def get_location(self, tenant_id: str, driver_id: str) -> Optional[DriverLocationRecord]:
        return (
            self.db.query(DriverLocationRecord)
            .filter(
                DriverLocationRecord.tenant_id == tenant_id,
                DriverLocationRecord.driver_id == driver_id,
            )
            .first()
        )

    def get_all_locations(self, tenant_id: str, stale_threshold_seconds: int = 300) -> List[Dict]:
        """Get all driver locations for admin map. Marks stale ones."""
        now = datetime.utcnow()
        records = self.db.query(DriverLocationRecord).filter(DriverLocationRecord.tenant_id == tenant_id).all()
        result = []
        for r in records:
            age = (now - r.timestamp).total_seconds()
            is_stale = age > stale_threshold_seconds
            if is_stale and not r.is_stale:
                r.is_stale = True
                self.db.commit()
            result.append(
                {
                    "driver_id": r.driver_id,
                    "latitude": r.latitude,
                    "longitude": r.longitude,
                    "accuracy": r.accuracy,
                    "speed": r.speed,
                    "bearing": r.bearing,
                    "timestamp": r.timestamp.isoformat(),
                    "is_stale": is_stale,
                    "age_seconds": int(age),
                }
            )
        return result

    def mark_stale(self, tenant_id: str, stale_threshold_seconds: int = 300):
        """Mark locations older than threshold as stale."""
        from datetime import timedelta

        cutoff = datetime.utcnow() - timedelta(seconds=stale_threshold_seconds)
        self.db.query(DriverLocationRecord).filter(
            DriverLocationRecord.tenant_id == tenant_id,
            DriverLocationRecord.timestamp < cutoff,
            DriverLocationRecord.is_stale == False,
        ).update({"is_stale": True})
        self.db.commit()


# ── Tracking Alert State Repository (Parte 1) ───────────


class SQLAlchemyTrackingAlertRepository:
    """Estado do cooldown dos alertas de rastreio — uma linha por (tenant, driver, kind).

    Persistir no banco é o que faz o cooldown sobreviver a restart do processo
    (o sintoma original era o alerta reenviando a cada lote de ingestão).
    """

    def __init__(self, db: Session):
        self.db = db

    def get_last_sent_at(self, tenant_id: str, driver_id: str, kind: str) -> Optional[datetime]:
        row = (
            self.db.query(TrackingAlertStateRecord)
            .filter(
                TrackingAlertStateRecord.tenant_id == tenant_id,
                TrackingAlertStateRecord.driver_id == driver_id,
                TrackingAlertStateRecord.kind == kind,
            )
            .first()
        )
        return row.last_sent_at if row else None

    def mark_sent(self, tenant_id: str, driver_id: str, kind: str, sent_at: datetime) -> None:
        row = (
            self.db.query(TrackingAlertStateRecord)
            .filter(
                TrackingAlertStateRecord.tenant_id == tenant_id,
                TrackingAlertStateRecord.driver_id == driver_id,
                TrackingAlertStateRecord.kind == kind,
            )
            .first()
        )
        if row:
            row.last_sent_at = sent_at
        else:
            self.db.add(
                TrackingAlertStateRecord(
                    tenant_id=tenant_id,
                    driver_id=driver_id,
                    kind=kind,
                    last_sent_at=sent_at,
                )
            )
        self.db.commit()

    def clear_kind(self, tenant_id: str, driver_id: str, kind: str) -> int:
        """Zera o cooldown de um tipo (usado quando o entregador volta a se mover)."""
        deleted = (
            self.db.query(TrackingAlertStateRecord)
            .filter(
                TrackingAlertStateRecord.tenant_id == tenant_id,
                TrackingAlertStateRecord.driver_id == driver_id,
                TrackingAlertStateRecord.kind == kind,
            )
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return deleted


# ── Outbox Repository ──────────────────────────────────


class SQLAlchemyOutboxRepository:
    """Repository for event outbox — guarantees at-least-once delivery."""

    def __init__(self, db: Session):
        self.db = db

    def enqueue(
        self,
        event_type: str,
        tenant_id: str,
        aggregate_id: str,
        payload: Dict[str, Any],
        actor_id: str = "",
        actor_type: str = "SYSTEM",
    ) -> OutboxEntry:
        """Insert event into outbox (within same DB transaction)."""
        entry = OutboxEntry(
            event_type=event_type,
            tenant_id=tenant_id,
            aggregate_id=aggregate_id,
            actor_id=actor_id,
            actor_type=actor_type,
            payload=payload,
            status="PENDING",
        )
        self.db.add(entry)
        self.db.commit()
        self.db.refresh(entry)
        return entry

    def get_pending(self, limit: int = 100) -> List[OutboxEntry]:
        return (
            self.db.query(OutboxEntry)
            .filter(OutboxEntry.status == "PENDING")
            .order_by(OutboxEntry.created_at.asc())
            .limit(limit)
            .all()
        )

    def mark_processed(self, entry_id: int):
        entry = self.db.query(OutboxEntry).filter(OutboxEntry.id == entry_id).first()
        if entry:
            entry.status = "PROCESSED"
            entry.processed_at = datetime.utcnow()
            self.db.commit()

    def mark_failed(self, entry_id: int, error_message: str):
        entry = self.db.query(OutboxEntry).filter(OutboxEntry.id == entry_id).first()
        if entry:
            entry.retry_count = (entry.retry_count or 0) + 1
            if entry.retry_count >= (entry.max_retries or 0):
                entry.status = "FAILED"
            entry.error_message = error_message
            self.db.commit()

    def cleanup_old(self, days: int = 7):
        """Remove old processed entries."""
        from datetime import timedelta

        cutoff = datetime.utcnow() - timedelta(days=days)
        self.db.query(OutboxEntry).filter(
            OutboxEntry.status == "PROCESSED",
            OutboxEntry.processed_at < cutoff,
        ).delete()
        self.db.commit()


# ── Driver Session Repository ──────────────────────────


class SQLAlchemyDriverRefreshTokenRepository:
    """Refresh tokens do mobile — rotação com detecção de replay.

    Regras (prompt App do Entregador 7): rotação a cada uso; reuso de token
    já rotacionado revoga a família inteira.

    Os tokens são armazenados APENAS como hash SHA-256 (segurança: vazamento
    do banco não permite usar nem forjar sessões); as consultas recebem o
    token literal e hasheiam na entrada.
    """

    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def __init__(self, db: Session):
        self.db = db

    def create_family(
        self, token: str, driver_id: str, tenant_id: str, expires_at: datetime
    ) -> DriverRefreshTokenRecord:
        record = DriverRefreshTokenRecord(
            token=self._hash(token),
            family_id=str(uuid.uuid4()),
            driver_id=driver_id,
            tenant_id=tenant_id,
            status="ACTIVE",
            expires_at=expires_at,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_active(self, token: str) -> Optional[DriverRefreshTokenRecord]:
        return (
            self.db.query(DriverRefreshTokenRecord)
            .filter(
                DriverRefreshTokenRecord.token == self._hash(token),
                DriverRefreshTokenRecord.status == "ACTIVE",
            )
            .first()
        )

    def get_any(self, token: str) -> Optional[DriverRefreshTokenRecord]:
        return (
            self.db.query(DriverRefreshTokenRecord).filter(DriverRefreshTokenRecord.token == self._hash(token)).first()
        )

    def rotate(
        self, old: DriverRefreshTokenRecord, new_token: str, new_expires_at: datetime
    ) -> DriverRefreshTokenRecord:
        """Marca o antigo como ROTATED e cria o novo na mesma família."""
        old.status = "ROTATED"
        record = DriverRefreshTokenRecord(
            token=self._hash(new_token),
            family_id=old.family_id,
            driver_id=old.driver_id,
            tenant_id=old.tenant_id,
            status="ACTIVE",
            expires_at=new_expires_at,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def revoke_family(self, family_id: str):
        self.db.query(DriverRefreshTokenRecord).filter(
            DriverRefreshTokenRecord.family_id == family_id,
            DriverRefreshTokenRecord.status.in_(("ACTIVE", "ROTATED")),
        ).update({"status": "REVOKED"}, synchronize_session=False)
        self.db.commit()

    def revoke_all_for_driver(self, driver_id: str):
        self.db.query(DriverRefreshTokenRecord).filter(
            DriverRefreshTokenRecord.driver_id == driver_id,
            DriverRefreshTokenRecord.status == "ACTIVE",
        ).update({"status": "REVOKED"}, synchronize_session=False)
        self.db.commit()


class SQLAlchemyOfflineSyncLogRepository:
    """Delta sync log — alimenta GET /driver/sync?since= do mobile."""

    def __init__(self, db: Session):
        self.db = db

    def record_change(self, tenant_id: str, entity_type: str, entity_id: str, action: str) -> None:
        self.db.add(
            OfflineSyncLogRecord(
                tenant_id=tenant_id,
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
            )
        )
        self.db.commit()

    def changes_since(self, tenant_id: str, since: datetime, limit: int = 500) -> List[OfflineSyncLogRecord]:
        return (
            self.db.query(OfflineSyncLogRecord)
            .filter(
                OfflineSyncLogRecord.tenant_id == tenant_id,
                OfflineSyncLogRecord.changed_at > since,
            )
            .order_by(OfflineSyncLogRecord.changed_at.asc())
            .limit(limit)
            .all()
        )

    def purge_older_than(self, cutoff: datetime) -> int:
        deleted = (
            self.db.query(OfflineSyncLogRecord)
            .filter(OfflineSyncLogRecord.changed_at < cutoff)
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return deleted


class SQLAlchemyDriverSessionRepository:
    """Repository for driver sessions — replaces in-memory sessions store."""

    def __init__(self, db: Session):
        self.db = db

    def create_session(
        self,
        token: str,
        driver_id: str,
        tenant_id: str,
        role: str = "DRIVER",
        device_id: Optional[str] = None,
        device_name: Optional[str] = None,
        platform: Optional[str] = None,
        expires_at: Optional[datetime] = None,
    ) -> DriverSessionRecord:
        record = DriverSessionRecord(
            # Só o hash é persistido (mesma transição de auth_sessions):
            # dump do banco não entrega sessão de entregador utilizável.
            token=hash_session_token(token),
            driver_id=driver_id,
            tenant_id=tenant_id,
            role=role,
            device_id=device_id,
            device_name=device_name,
            platform=platform,
            status="ACTIVE",
            expires_at=expires_at,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_session(self, token: str) -> Optional[DriverSessionRecord]:
        """Resolve pelo token apresentado; linha legada em claro é
        aceita uma vez e reescrita hasheada (sessão viva não cai)."""
        if not token:
            return None
        record = (
            self.db.query(DriverSessionRecord)
            .filter(
                DriverSessionRecord.token == hash_session_token(token),
                DriverSessionRecord.status == "ACTIVE",
            )
            .first()
        )
        if record is not None:
            return record if verify_session_token(token, record.token) else None
        legacy = (
            self.db.query(DriverSessionRecord)
            .filter(
                DriverSessionRecord.token == token,
                DriverSessionRecord.status == "ACTIVE",
            )
            # populate_existing: o banco é a fonte da verdade — sem isto o
            # identity map pode devolver a linha com o token antigo
            # (hash) e a linha legada em claro nunca é reconhecida.
            .populate_existing()
            .first()
        )
        if legacy is None or is_hashed_session_token(legacy.token):
            return None
        if not verify_session_token(token, legacy.token):
            return None
        legacy.token = hash_session_token(token)
        self.db.commit()
        return legacy

    def revoke_session(self, token: str):
        if not token:
            return
        record = (
            self.db.query(DriverSessionRecord)
            .filter(DriverSessionRecord.token == hash_session_token(token))
            .first()
        )
        if record is None:
            record = (
                self.db.query(DriverSessionRecord)
                .filter(DriverSessionRecord.token == token)
                .populate_existing()
                .first()
            )
            if record is not None and is_hashed_session_token(record.token):
                record = None
        if record is not None and not verify_session_token(token, record.token):
            record = None
        if record:
            record.status = "REVOKED"
            self.db.commit()

    def revoke_all_for_driver(self, driver_id: str):
        self.db.query(DriverSessionRecord).filter(
            DriverSessionRecord.driver_id == driver_id,
            DriverSessionRecord.status == "ACTIVE",
        ).update({"status": "REVOKED"})
        self.db.commit()

    def cleanup_expired(self):
        now = datetime.utcnow()
        self.db.query(DriverSessionRecord).filter(
            DriverSessionRecord.status == "ACTIVE",
            DriverSessionRecord.expires_at < now,
        ).update({"status": "EXPIRED"})
        self.db.commit()

    def to_dict(self, record: DriverSessionRecord) -> dict:
        return record.to_dict()


# ── Idempotency Key Repository ─────────────────────────


class SQLAlchemyIdempotencyRepository:
    """Repository for idempotency keys — replaces in-memory idempotency store.

    P1 §12: a chave é escopada por TENANT. Antes era global (`UniqueConstraint`
    só em `key`, `exists()` sem tenant), o que produzia dois defeitos:

    1. **Interferência entre empresas.** A operação repetida do entregador da
       empresa B com uma chave que já existisse na empresa A era respondida
       como replay — a entrega de B nunca acontecia e o app recebia "sucesso".
    2. **Registro no tenant errado.** `record()` era chamado sem `tenant_id`,
       então tudo caía em `default`.

    Agora `(tenant_id, key)` é a chave de unicidade, e `result_json` guarda a
    resposta original para ser devolvida no replay (o contrato exige
    "devolver o resultado original quando a mesma operação for repetida").
    """

    def __init__(self, db: Session):
        self.db = db

    def exists(self, key: str, tenant_id: str) -> bool:
        return (
            self.db.query(IdempotencyKeyRecord.id)
            .filter(
                IdempotencyKeyRecord.key == key,
                IdempotencyKeyRecord.tenant_id == tenant_id,
            )
            .first()
            is not None
        )

    def get_result(self, key: str, tenant_id: str) -> Optional[Dict]:
        """Resultado original da operação já processada, se houver."""
        record = self.get_record(key, tenant_id)
        if record is None:
            return None
        return record.result_json if isinstance(record.result_json, dict) else None

    def get_record(self, key: str, tenant_id: str) -> Optional[IdempotencyKeyRecord]:
        """Registro completo da chave (inclui `expires_at`/`created_at`)."""
        return (
            self.db.query(IdempotencyKeyRecord)
            .filter(
                IdempotencyKeyRecord.key == key,
                IdempotencyKeyRecord.tenant_id == tenant_id,
            )
            .first()
        )

    def record(
        self,
        key: str,
        tenant_id: str,
        result_json: Optional[Dict] = None,
    ):
        if self.exists(key, tenant_id):
            return
        record = IdempotencyKeyRecord(
            key=key,
            tenant_id=tenant_id,
            result_json=result_json,
        )
        self.db.add(record)
        self.db.commit()

    def reserve(
        self,
        key: str,
        tenant_id: str,
        result_json: Optional[Dict],
        expires_at: Optional[datetime] = None,
    ) -> bool:
        """Reserva a chave atomicamente (INSERT + commit).

        Devolve ``False`` quando outra requisição já detém `(tenant_id, key)`
        (corrida de unicidade) — o chamador relê o registro vencedor.
        """
        from sqlalchemy.exc import IntegrityError

        record = IdempotencyKeyRecord(
            key=key,
            tenant_id=tenant_id,
            result_json=result_json,
            expires_at=expires_at,
        )
        self.db.add(record)
        try:
            self.db.commit()
            return True
        except IntegrityError:
            self.db.rollback()
            return False

    def update_result(
        self,
        key: str,
        tenant_id: str,
        result_json: Optional[Dict],
    ) -> bool:
        """Atualiza `result_json` do registro reservado."""
        record = self.get_record(key, tenant_id)
        if record is None:
            return False
        record.result_json = result_json
        self.db.commit()
        return True

    def delete(self, key: str, tenant_id: str) -> None:
        """Remove a chave (expiração/rollback de reserva pública)."""
        self.db.query(IdempotencyKeyRecord).filter(
            IdempotencyKeyRecord.key == key,
            IdempotencyKeyRecord.tenant_id == tenant_id,
        ).delete()
        self.db.commit()

    def cleanup_old(self, days: int = 7):
        from datetime import timedelta

        cutoff = datetime.utcnow() - timedelta(days=days)
        self.db.query(IdempotencyKeyRecord).filter(
            IdempotencyKeyRecord.created_at < cutoff,
        ).delete()
        self.db.commit()
