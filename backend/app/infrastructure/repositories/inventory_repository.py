"""
Inventory Repository Implementation — FASE 7.1

CRITICAL FIX: All stock operations are now atomic.
Single transaction: validate → update quantity → insert movement.
On error: ROLLBACK both.

Idempotency: UNIQUE(reference_type, reference_id, product_codigo, type) prevents duplicate movements.
Concurrency: Atomic UPDATE with WHERE quantity >= N prevents negative stock.
"""

from datetime import datetime
from typing import Any, Optional, List, Tuple, cast
from sqlalchemy.orm import Session
from sqlalchemy import CursorResult, text
from app.domain.inventory.entity import Inventory
from app.domain.inventory.stock_movement import StockMovement, MovementType
from app.domain.inventory.repository import InventoryRepository
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockMovementModel,
    StockReservationModel,
)
from app.infrastructure.repositories.tenant_mixin import TenantMixin


class SQLAlchemyInventoryRepository(TenantMixin, InventoryRepository):
    """Implementation with atomic stock operations."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db, tenant_id)

    # ── Entity Conversion ──────────────────────────────────

    def _to_entity(self, model: InventoryModel) -> Inventory:
        return Inventory(
            id=model.id,
            product_codigo=model.product_codigo,
            quantity=model.quantity,
            minimum_quantity=model.minimum_quantity,
            maximum_quantity=model.maximum_quantity,
            reserved_quantity=model.reserved_quantity or 0,
            in_transit_quantity=model.in_transit_quantity or 0,
            pending_inspection_quantity=getattr(model, "pending_inspection_quantity", 0) or 0,
            quantity_full=model.quantity_full or 0,
            quantity_empty=model.quantity_empty or 0,
            updated_at=model.updated_at,
        )

    def _movement_to_entity(self, model: StockMovementModel) -> StockMovement:
        return StockMovement(
            id=model.id,
            product_codigo=model.product_lineno if hasattr(model, "product_lineno") else model.product_codigo,
            type=MovementType(model.type),
            quantity=model.quantity,
            reason=model.reason,
            reference_type=model.reference_type,
            reference_id=model.reference_id,
            balance_before=model.balance_before,
            balance_after=model.balance_after,
            created_at=model.created_at,
            created_by=model.created_by,
        )

    # ── Read Operations ────────────────────────────────────

    def get_by_product(self, product_codigo: str) -> Optional[Inventory]:
        model = self._filter_by_tenant(InventoryModel).filter(InventoryModel.product_codigo == product_codigo).first()
        return self._to_entity(model) if model else None

    def get_or_create(self, product_codigo: str, initial_quantity: int = 0) -> Inventory:
        model = self._filter_by_tenant(InventoryModel).filter(InventoryModel.product_codigo == product_codigo).first()
        if model:
            return self._to_entity(model)

        model = InventoryModel(
            product_codigo=product_codigo,
            quantity=initial_quantity,
            minimum_quantity=0,
            # Sem o tenant explícito a coluna cai no default "default" e a
            # linha vira invisível (e inalcançável) para o tenant real.
            tenant_id=self.tenant_id,
        )
        self.db.add(model)
        self.db.flush()
        return self._to_entity(model)

    def list_all(self, stock_status: Optional[str] = None, product_type: Optional[str] = None) -> List[Inventory]:  # noqa: ARG002  # filtro de tipo aplicado na API apos join com o produto
        q = self._filter_by_tenant(InventoryModel)
        models = q.all()
        entities = [self._to_entity(m) for m in models]

        if stock_status is not None:
            entities = [e for e in entities if e.stock_status.value == stock_status]

        return entities

    def get_movements(self, product_codigo: str, page: int = 1, page_size: int = 20) -> Tuple[List[StockMovement], int]:
        q = self._filter_by_tenant(StockMovementModel).filter(StockMovementModel.product_codigo == product_codigo)
        total = q.count()
        offset = (page - 1) * page_size
        models = q.order_by(StockMovementModel.created_at.desc()).offset(offset).limit(page_size).all()
        return [self._movement_to_entity(m) for m in models], total

    def get_movement_by_reference(
        self,
        reference_type: str,
        reference_id: str,
        product_codigo: Optional[str] = None,
        movement_type: Optional[str] = None,
    ) -> Optional[StockMovement]:
        q = self._filter_by_tenant(StockMovementModel).filter(
            StockMovementModel.reference_type == reference_type,
            StockMovementModel.reference_id == reference_id,
        )
        if product_codigo:
            q = q.filter(StockMovementModel.product_codigo == product_codigo)
        if movement_type:
            q = q.filter(StockMovementModel.type == movement_type)
        model = q.first()
        return self._movement_to_entity(model) if model else None

    def has_movement_by_reference(self, reference_type: str, reference_id: str) -> bool:
        """Check if ANY movement exists for a given reference (any product/type)."""
        model = (
            self._filter_by_tenant(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == reference_type,
                StockMovementModel.reference_id == reference_id,
            )
            .first()
        )
        return model is not None

    # ── Reservas de estoque (pedido → entrega/cancelamento) ──

    def get_order_reservations(self, order_codigo: str) -> List[StockReservationModel]:
        return (
            self._filter_by_tenant(StockReservationModel)
            .filter(StockReservationModel.order_codigo == order_codigo)
            .order_by(StockReservationModel.id.asc())
            .all()
        )

    def reserve_order_stock(
        self,
        order_codigo: str,
        items: dict,
        created_by: Optional[str] = None,
    ) -> List[StockReservationModel]:
        """Reserva estoque de um pedido de forma atômica (1 commit).

        Para cada produto: UPDATE condicional em `inventory` garantindo reserva
        dentro do disponível (`quantity - reserved_quantity >= qty`), grava a
        linha em `stock_reservations` (RESERVED) e o movimento RESERVE para
        auditoria. Idempotente para reservas já RESERVED do mesmo pedido.
        Falha em qualquer item → rollback de tudo.
        """
        now = datetime.utcnow()
        reservations: List[StockReservationModel] = []
        try:
            for product_codigo, raw_qty in items.items():
                qty = int(raw_qty or 0)
                if qty <= 0:
                    continue
                existing = (
                    self._filter_by_tenant(StockReservationModel)
                    .filter(
                        StockReservationModel.order_codigo == order_codigo,
                        StockReservationModel.product_codigo == product_codigo,
                    )
                    .first()
                )
                if existing is not None:
                    if existing.status == "RESERVED":
                        reservations.append(existing)
                        continue
                    raise ValueError(
                        f"Reserva já finalizada para o pedido {order_codigo} no produto {product_codigo}"
                    )

                inv = (
                    self._filter_by_tenant(InventoryModel)
                    .filter(InventoryModel.product_codigo == product_codigo)
                    .first()
                )
                if inv is None:
                    raise ValueError(f"Inventário não encontrado para produto {product_codigo}")

                result = self.db.execute(
                    text(
                        "UPDATE inventory SET reserved_quantity = reserved_quantity + :qty, "
                        "updated_at = :now "
                        "WHERE tenant_id = :tenant AND product_codigo = :code "
                        "AND (quantity - reserved_quantity) >= :qty"
                    ),
                    {
                        "qty": qty,
                        "now": now,
                        "code": product_codigo,
                        "tenant": self.tenant_id,
                    },
                )
                if cast(CursorResult[Any], result).rowcount == 0:
                    self.db.rollback()
                    inv_now = (
                        self._filter_by_tenant(InventoryModel)
                        .filter(InventoryModel.product_codigo == product_codigo)
                        .first()
                    )
                    available = (
                        (inv_now.quantity - (inv_now.reserved_quantity or 0))
                        if inv_now is not None
                        else 0
                    )
                    raise ValueError(
                        f"Estoque insuficiente para {product_codigo}. Disponível: {available}, solicitado: {qty}"
                    )

                inv = (
                    self._filter_by_tenant(InventoryModel)
                    .populate_existing()
                    .filter(InventoryModel.product_codigo == product_codigo)
                    .first()
                )
                if inv is None:
                    self.db.rollback()
                    raise ValueError(f"Estoque não encontrado para {product_codigo}")
                available_before = inv.quantity - (inv.reserved_quantity or 0) + qty
                available_after = inv.quantity - (inv.reserved_quantity or 0)

                reservation = StockReservationModel(
                    tenant_id=self.tenant_id,
                    order_codigo=order_codigo,
                    product_codigo=product_codigo,
                    quantity=qty,
                    status="RESERVED",
                    created_at=now,
                    updated_at=now,
                )
                self.db.add(reservation)
                self.db.add(
                    StockMovementModel(
                        product_codigo=product_codigo,
                        type=MovementType.RESERVE.value,
                        quantity=qty,
                        reason=f"Reserva de estoque — pedido #{order_codigo}",
                        reference_type="ORDER",
                        reference_id=order_codigo,
                        balance_before=available_before,
                        balance_after=available_after,
                        created_at=now,
                        created_by=created_by,
                    )
                )
                reservations.append(reservation)
            self.db.commit()
            for reservation in reservations:
                self.db.refresh(reservation)
            return reservations
        except Exception:
            self.db.rollback()
            raise

    def release_order_reservations(
        self,
        order_codigo: str,
        reason: Optional[str] = None,
        commit: bool = True,
        created_by: Optional[str] = None,
    ) -> int:
        """Libera reservas ativas do pedido (RESERVED ou DISPATCHED). Idempotente.

        RESERVED devolve `reserved_quantity`; DISPATCHED já saiu do depósito e
        o retorno físico é tratado por `return_transit_stock` (aqui só encerra
        a reserva para não deixá-la órfã).
        """
        reservations = (
            self._filter_by_tenant(StockReservationModel)
            .filter(
                StockReservationModel.order_codigo == order_codigo,
                StockReservationModel.status.in_(("RESERVED", "DISPATCHED")),
            )
            .all()
        )
        if not reservations:
            return 0
        now = datetime.utcnow()
        released = 0
        try:
            for reservation in reservations:
                qty = int(reservation.quantity or 0)
                was_reserved = reservation.status == "RESERVED"
                if qty <= 0 or not was_reserved:
                    reservation.status = "RELEASED"
                    reservation.updated_at = now
                    released += 1
                    continue
                inv = (
                    self._filter_by_tenant(InventoryModel)
                    .filter(InventoryModel.product_codigo == reservation.product_codigo)
                    .first()
                )
                result = self.db.execute(
                    text(
                        "UPDATE inventory SET reserved_quantity = reserved_quantity - :qty, "
                        "updated_at = :now "
                        "WHERE tenant_id = :tenant AND product_codigo = :code "
                        "AND reserved_quantity >= :qty"
                    ),
                    {
                        "qty": qty,
                        "now": now,
                        "code": reservation.product_codigo,
                        "tenant": self.tenant_id,
                    },
                )
                if cast(CursorResult[Any], result).rowcount == 0:
                    raise ValueError(
                        f"Reserva inconsistente para o pedido {order_codigo} no produto {reservation.product_codigo}"
                    )
                if inv is not None:
                    self.db.refresh(inv)
                    available_before = inv.quantity - (inv.reserved_quantity or 0) - qty
                    available_after = inv.quantity - (inv.reserved_quantity or 0)
                else:
                    available_before = available_after = 0
                reservation.status = "RELEASED"
                reservation.updated_at = now
                self.db.add(
                    StockMovementModel(
                        product_codigo=reservation.product_codigo,
                        type=MovementType.RELEASE.value,
                        quantity=qty,
                        reason=reason or f"Liberação de reserva — pedido #{order_codigo}",
                        reference_type="ORDER",
                        reference_id=order_codigo,
                        balance_before=max(0, available_before),
                        balance_after=max(0, available_after),
                        created_at=now,
                        created_by=created_by,
                    )
                )
                released += 1
            if commit:
                self.db.commit()
            else:
                self.db.flush()
            return released
        except Exception:
            if commit:
                self.db.rollback()
            raise

    # ── Atomic Write Operations ────────────────────────────

    def _find_delivery_reservation(
        self, order_codigo: str, product_codigo: str, quantity: int
    ) -> Optional[StockReservationModel]:
        """Reserva RESERVED do pedido/produto para converter na entrega.

        Retorna None quando o pedido não tem reserva (fluxos legados sem
        reserva). Reserva em outro estado ou quantidade divergente falha alto:
        entregar sem reserva válida quebraria o disponível do estoque.
        """
        reservation = (
            self._filter_by_tenant(StockReservationModel)
            .filter(
                StockReservationModel.order_codigo == order_codigo,
                StockReservationModel.product_codigo == product_codigo,
            )
            .first()
        )
        if reservation is None:
            return None
        if reservation.status != "RESERVED":
            raise ValueError(
                f"Reserva do pedido {order_codigo} para {product_codigo} está {reservation.status}; "
                "não é possível entregar"
            )
        reserved_qty = int(reservation.quantity or 0)
        if reserved_qty != quantity:
            raise ValueError(
                f"Reserva do pedido {order_codigo} para {product_codigo} difere do entregue "
                f"(reservado: {reserved_qty}, entregue: {quantity})"
            )
        return reservation

    def _create_movement_model(self, movement: StockMovement) -> StockMovementModel:
        return StockMovementModel(
            product_codigo=movement.product_codigo,
            type=movement.type.value,
            quantity=movement.quantity,
            reason=movement.reason,
            reference_type=movement.reference_type,
            reference_id=movement.reference_id,
            balance_before=movement.balance_before,
            balance_after=movement.balance_after,
            created_at=movement.created_at or datetime.utcnow(),
            created_by=movement.created_by,
        )

    def _is_gas_product(self, product_codigo: str) -> bool:
        """Somente GLP usa controle físico de cheios/vazios (água não tem cascos)."""
        from app.infrastructure.repositories.product_model import ProductModel

        product = (
            self._filter_by_tenant(ProductModel)
            .filter(ProductModel.codigo == product_codigo)
            .first()
        )
        if product is None:
            return True
        tipo = (product.tipo or "").upper()
        return tipo in ("GAS", "GLP", "P13")

    def _lock_inventory(self, product_codigo: str) -> Optional[InventoryModel]:
        """Carrega a linha de inventário com lock (PostgreSQL) / leitura atual."""
        query = self._filter_by_tenant(InventoryModel).filter(
            InventoryModel.product_codigo == product_codigo
        )
        try:
            query = query.with_for_update()
        except Exception:
            pass
        return query.first()

    def add_stock_atomic(
        self,
        product_codigo: str,
        quantity: int,
        reason: str,
        reference_type: Optional[str] = None,
        reference_id: Optional[str] = None,
        created_by: Optional[str] = None,
    ) -> dict:
        """ATOMIC: Add stock + create movement in single transaction."""
        now = datetime.utcnow()

        # Check idempotency (per product + type)
        if reference_type and reference_id:
            existing = (
                self._filter_by_tenant(StockMovementModel)
                .filter(
                    StockMovementModel.reference_type == reference_type,
                    StockMovementModel.reference_id == reference_id,
                    StockMovementModel.product_codigo == product_codigo,
                    StockMovementModel.type == MovementType.ENTRY.value,
                )
                .first()
            )
            if existing:
                raise ValueError(
                    f"Movimento já registrado para {reference_type} #{reference_id} no produto {product_codigo}"
                )

        # Get or create inventory
        inv_model = self._lock_inventory(product_codigo)
        if not inv_model:
            inv_model = InventoryModel(
                product_codigo=product_codigo,
                quantity=0,
                quantity_full=0,
                quantity_empty=0,
                minimum_quantity=0,
                tenant_id=self.tenant_id,
            )
            self.db.add(inv_model)
            self.db.flush()

        balance_before = inv_model.quantity
        balance_after = balance_before + quantity

        # Update inventory — ENTRY repõe cheios; vazios só fazem sentido para GLP.
        inv_model.quantity = balance_after
        inv_model.quantity_full = (inv_model.quantity_full or 0) + quantity
        inv_model.updated_at = now

        # Create movement
        movement_model = StockMovementModel(
            product_codigo=product_codigo,
            type=MovementType.ENTRY.value,
            quantity=quantity,
            quantity_full_delta=quantity,
            quantity_empty_delta=0,
            reason=reason,
            reference_type=reference_type,
            reference_id=reference_id,
            balance_before=balance_before,
            balance_after=balance_after,
            created_at=now,
            created_by=created_by,
        )
        self.db.add(movement_model)

        # SINGLE COMMIT — atomic
        self.db.commit()
        self.db.refresh(inv_model)
        self.db.refresh(movement_model)

        return {
            "inventory": self._to_entity(inv_model),
            "movement": self._movement_to_entity(movement_model),
        }

    def deduct_stock_atomic(
        self,
        product_codigo: str,
        quantity: int,
        reason: str,
        reference_type: Optional[str] = None,
        reference_id: Optional[str] = None,
        created_by: Optional[str] = None,
    ) -> dict:
        """ATOMIC: Deduct stock + create movement in single transaction.

        Uses UPDATE WHERE quantity >= N for concurrency safety.
        Returns INSUFFICIENT_STOCK if not enough stock.
        """
        now = datetime.utcnow()

        # Check idempotency (per product + type)
        if reference_type and reference_id:
            existing = (
                self._filter_by_tenant(StockMovementModel)
                .filter(
                    StockMovementModel.reference_type == reference_type,
                    StockMovementModel.reference_id == reference_id,
                    StockMovementModel.product_codigo == product_codigo,
                    StockMovementModel.type == MovementType.SALE.value,
                )
                .first()
            )
            if existing:
                raise ValueError(
                    f"Movimento já registrado para {reference_type} #{reference_id} no produto {product_codigo}"
                )

        # Atomic UPDATE: only succeeds if quantity available (not reserved).
        # O filtro de tenant é obrigatório aqui: sem ele o débito cruzaria
        # tenants (a linha errada de outro tenant seria a atualizada).
        result = self.db.execute(
            text(
                "UPDATE inventory SET quantity = quantity - :qty, "
                "quantity_full = quantity_full - :qty, "
                "updated_at = :now "
                "WHERE product_codigo = :code AND (quantity - reserved_quantity) >= :qty "
                "AND tenant_id = :tenant"
            ),
            {"qty": quantity, "now": now, "code": product_codigo, "tenant": self.tenant_id},
        )

        if cast(CursorResult[Any], result).rowcount == 0:
            # Either product doesn't exist or insufficient stock
            self.db.rollback()
            inv = self._filter_by_tenant(InventoryModel).filter(InventoryModel.product_codigo == product_codigo).first()
            if inv is None:
                raise ValueError(f"Inventário não encontrado para produto {product_codigo}")
            available = max(0, inv.quantity - (inv.reserved_quantity or 0))
            raise ValueError(f"Estoque insuficiente. Disponível: {available}, solicitado: {quantity}")

        # Read the updated inventory
        inv_model = (
            self._filter_by_tenant(InventoryModel).filter(InventoryModel.product_codigo == product_codigo).first()
        )
        if inv_model is None:
            raise ValueError(f"Inventário não encontrado para produto {product_codigo}")
        balance_before = inv_model.quantity + quantity  # reverse the update
        balance_after = inv_model.quantity

        # Create movement
        movement_model = StockMovementModel(
            product_codigo=product_codigo,
            type=MovementType.SALE.value,
            quantity=quantity,
            # Débito genérico de venda: debita cheios, não toca vazios.
            # O fluxo de ENTREGA usa deliver_stock_atomic (Decisão B3a),
            # que também credita quantity_empty.
            quantity_full_delta=-quantity,
            quantity_empty_delta=0,
            reason=reason,
            reference_type=reference_type,
            reference_id=reference_id,
            balance_before=balance_before,
            balance_after=balance_after,
            created_at=now,
            created_by=created_by,
        )
        self.db.add(movement_model)

        # SINGLE COMMIT — atomic
        self.db.commit()
        self.db.refresh(movement_model)

        return {
            "inventory": self._to_entity(inv_model),
            "movement": self._movement_to_entity(movement_model),
        }

    def has_dispatched_stock(self, order_codigo: str) -> bool:
        """True quando o pedido já saiu do depósito (reserva DISPATCHED)."""
        return (
            self._filter_by_tenant(StockReservationModel)
            .filter(
                StockReservationModel.order_codigo == order_codigo,
                StockReservationModel.status == "DISPATCHED",
            )
            .first()
            is not None
        )

    # ── FASE 4: despacho / trânsito / entrega ──────────────

    def has_delivery_dispatch(self, delivery_id: str) -> bool:
        """True quando a entrega já teve saída física do depósito registrada."""
        return (
            self._filter_by_tenant(StockMovementModel)
            .filter(
                StockMovementModel.reference_type == "DELIVERY",
                StockMovementModel.reference_id.like(f"{delivery_id}:dispatch:%"),
                StockMovementModel.type == MovementType.DISPATCH.value,
            )
            .first()
            is not None
        )

    def dispatch_order_stock(  # noqa: C901
        self,
        order_codigo: str,
        delivery_id: str,
        items: dict,
        attempt: int = 1,
        created_by: Optional[str] = None,
        commit: bool = True,
    ) -> int:
        """Despacho: retira do depósito e registra trânsito (idempotente).

        - Consome a reserva RESERVED do pedido/produto (reserved_quantity -= qty,
          reserva → DISPATCHED) quando ela existe;
        - Sem reserva (fluxo legado), exige disponível livre;
        - quantity/quantity_full caem do depósito; in_transit_quantity sobe;
        - Movimento DISPATCH com reference_id ``{delivery}:dispatch:{attempt}``.
        """
        now = datetime.utcnow()
        ref_id = f"{delivery_id}:dispatch:{attempt}"
        applied = 0
        try:
            for product_codigo, raw_qty in items.items():
                qty = int(raw_qty or 0)
                if qty <= 0:
                    continue
                existing = (
                    self._filter_by_tenant(StockMovementModel)
                    .filter(
                        StockMovementModel.reference_type == "DELIVERY",
                        StockMovementModel.reference_id == ref_id,
                        StockMovementModel.product_codigo == product_codigo,
                        StockMovementModel.type == MovementType.DISPATCH.value,
                    )
                    .first()
                )
                if existing is not None:
                    continue

                reservation = (
                    self._filter_by_tenant(StockReservationModel)
                    .filter(
                        StockReservationModel.order_codigo == order_codigo,
                        StockReservationModel.product_codigo == product_codigo,
                    )
                    .first()
                )
                consume_reserved = False
                if reservation is not None:
                    if reservation.status != "RESERVED":
                        raise ValueError(
                            f"Reserva do pedido {order_codigo} para {product_codigo} está "
                            f"{reservation.status}; não é possível despachar"
                        )
                    if int(reservation.quantity or 0) != qty:
                        raise ValueError(
                            f"Reserva do pedido {order_codigo} para {product_codigo} difere do despacho "
                            f"(reservado: {reservation.quantity}, despachado: {qty})"
                        )
                    consume_reserved = True

                inv_before = self._lock_inventory(product_codigo)
                if inv_before is None:
                    raise ValueError(f"Inventário não encontrado para produto {product_codigo}")

                if consume_reserved:
                    guard = "quantity >= :qty AND reserved_quantity >= :qty"
                    reserved_update = ", reserved_quantity = reserved_quantity - :qty"
                else:
                    guard = "(quantity - reserved_quantity) >= :qty"
                    reserved_update = ""

                result = self.db.execute(
                    text(
                        "UPDATE inventory SET quantity = quantity - :qty, "
                        "quantity_full = quantity_full - :qty, "
                        "in_transit_quantity = in_transit_quantity + :qty"
                        f"{reserved_update}, updated_at = :now "
                        f"WHERE tenant_id = :tenant AND product_codigo = :code AND {guard}"
                    ),
                    {
                        "qty": qty,
                        "now": now,
                        "code": product_codigo,
                        "tenant": self.tenant_id,
                    },
                )
                if cast(CursorResult[Any], result).rowcount == 0:
                    if commit:
                        self.db.rollback()
                    raise ValueError(
                        f"Estoque insuficiente para despacho de {product_codigo} "
                        f"(solicitado: {qty})"
                    )

                inv_after = (
                    self._filter_by_tenant(InventoryModel)
                    .populate_existing()
                    .filter(InventoryModel.product_codigo == product_codigo)
                    .first()
                )
                if inv_after is None:
                    raise ValueError(f"Inventário não encontrado para produto {product_codigo}")
                if reservation is not None:
                    reservation.status = "DISPATCHED"
                    reservation.updated_at = now

                self.db.add(
                    StockMovementModel(
                        product_codigo=product_codigo,
                        type=MovementType.DISPATCH.value,
                        quantity=qty,
                        quantity_full_delta=-qty,
                        quantity_empty_delta=0,
                        reason=f"Despacho — saída do depósito (entrega {delivery_id}, pedido #{order_codigo})",
                        reference_type="DELIVERY",
                        reference_id=ref_id,
                        balance_before=inv_after.quantity + qty,
                        balance_after=inv_after.quantity,
                        created_at=now,
                        created_by=created_by,
                    )
                )
                applied += 1
            if commit:
                self.db.commit()
            else:
                self.db.flush()
            return applied
        except Exception:
            if commit:
                self.db.rollback()
            raise

    def finalize_transit_stock(  # noqa: C901
        self,
        order_codigo: str,
        delivery_id: str,
        items: dict,
        attempt: int = 1,
        created_by: Optional[str] = None,
        commit: bool = True,
    ) -> int:
        """Entrega finaliza o trânsito (sem debitar o depósito de novo).

        - in_transit_quantity -= qty;
        - GLP: quantity_empty += qty (vazios retornam); água não credita vazios;
        - Movimento SALE com reference_id = delivery_id (idempotente);
        - Reserva DISPATCHED → CONVERTED.
        """
        now = datetime.utcnow()
        dispatch_ref = f"{delivery_id}:dispatch:{attempt}"
        applied = 0
        try:
            for product_codigo, raw_qty in items.items():
                qty = int(raw_qty or 0)
                if qty <= 0:
                    continue
                existing = (
                    self._filter_by_tenant(StockMovementModel)
                    .filter(
                        StockMovementModel.reference_type == "DELIVERY",
                        StockMovementModel.reference_id == delivery_id,
                        StockMovementModel.product_codigo == product_codigo,
                        StockMovementModel.type == MovementType.SALE.value,
                    )
                    .first()
                )
                if existing is not None:
                    continue
                dispatched = (
                    self._filter_by_tenant(StockMovementModel)
                    .filter(
                        StockMovementModel.reference_type == "DELIVERY",
                        StockMovementModel.reference_id == dispatch_ref,
                        StockMovementModel.product_codigo == product_codigo,
                        StockMovementModel.type == MovementType.DISPATCH.value,
                    )
                    .first()
                )
                if dispatched is None:
                    raise ValueError(
                        f"Trânsito não registrado para a entrega {delivery_id} / produto {product_codigo}"
                    )
                reservation = (
                    self._filter_by_tenant(StockReservationModel)
                    .filter(
                        StockReservationModel.order_codigo == order_codigo,
                        StockReservationModel.product_codigo == product_codigo,
                    )
                    .first()
                )
                if reservation is not None and reservation.status != "DISPATCHED":
                    raise ValueError(
                        f"Reserva do pedido {order_codigo} para {product_codigo} está "
                        f"{reservation.status}; não é possível entregar"
                    )

                is_gas = self._is_gas_product(product_codigo)
                empty_update = ", quantity_empty = quantity_empty + :qty" if is_gas else ""
                result = self.db.execute(
                    text(
                        "UPDATE inventory SET in_transit_quantity = in_transit_quantity - :qty"
                        f"{empty_update}, updated_at = :now "
                        "WHERE tenant_id = :tenant AND product_codigo = :code "
                        "AND in_transit_quantity >= :qty"
                    ),
                    {
                        "qty": qty,
                        "now": now,
                        "code": product_codigo,
                        "tenant": self.tenant_id,
                    },
                )
                if cast(CursorResult[Any], result).rowcount == 0:
                    if commit:
                        self.db.rollback()
                    raise ValueError(
                        f"Trânsito inconsistente para {product_codigo} (entrega {delivery_id})"
                    )

                inv_after = (
                    self._filter_by_tenant(InventoryModel)
                    .populate_existing()
                    .filter(InventoryModel.product_codigo == product_codigo)
                    .first()
                )
                if inv_after is None:
                    raise ValueError(f"Inventário não encontrado para produto {product_codigo}")

                if reservation is not None:
                    reservation.status = "CONVERTED"
                    reservation.updated_at = now

                self.db.add(
                    StockMovementModel(
                        product_codigo=product_codigo,
                        type=MovementType.SALE.value,
                        quantity=qty,
                        quantity_full_delta=0,
                        quantity_empty_delta=qty if is_gas else 0,
                        reason=f"Venda — entrega {delivery_id} finaliza trânsito (pedido #{order_codigo})",
                        reference_type="DELIVERY",
                        reference_id=delivery_id,
                        balance_before=inv_after.quantity,
                        balance_after=inv_after.quantity,
                        created_at=now,
                        created_by=created_by,
                    )
                )
                applied += 1
            if commit:
                self.db.commit()
            else:
                self.db.flush()
            return applied
        except Exception:
            if commit:
                self.db.rollback()
            raise

    def return_transit_stock(  # noqa: C901
        self,
        order_codigo: str,
        delivery_id: str,
        items: dict,
        attempt: int = 1,
        created_by: Optional[str] = None,
        commit: bool = True,
    ) -> int:
        """Falha antes da entrega: devolve o que saiu em trânsito ao depósito.

        - in_transit_quantity -= qty; quantity/quantity_full += qty;
        - Movimento TRANSIT_RETURN idempotente por ``{delivery}:return:{attempt}``;
        - Reserva DISPATCHED → RELEASED (sem tocar reserved_quantity).
        """
        now = datetime.utcnow()
        dispatch_ref = f"{delivery_id}:dispatch:{attempt}"
        return_ref = f"{delivery_id}:return:{attempt}"
        applied = 0
        try:
            for product_codigo, raw_qty in items.items():
                qty = int(raw_qty or 0)
                if qty <= 0:
                    continue
                existing = (
                    self._filter_by_tenant(StockMovementModel)
                    .filter(
                        StockMovementModel.reference_type == "DELIVERY",
                        StockMovementModel.reference_id == return_ref,
                        StockMovementModel.product_codigo == product_codigo,
                        StockMovementModel.type == MovementType.TRANSIT_RETURN.value,
                    )
                    .first()
                )
                if existing is not None:
                    continue
                dispatched = (
                    self._filter_by_tenant(StockMovementModel)
                    .filter(
                        StockMovementModel.reference_type == "DELIVERY",
                        StockMovementModel.reference_id == dispatch_ref,
                        StockMovementModel.product_codigo == product_codigo,
                        StockMovementModel.type == MovementType.DISPATCH.value,
                    )
                    .first()
                )
                if dispatched is None:
                    continue

                result = self.db.execute(
                    text(
                        "UPDATE inventory SET in_transit_quantity = in_transit_quantity - :qty, "
                        "quantity = quantity + :qty, quantity_full = quantity_full + :qty, "
                        "updated_at = :now "
                        "WHERE tenant_id = :tenant AND product_codigo = :code "
                        "AND in_transit_quantity >= :qty"
                    ),
                    {
                        "qty": qty,
                        "now": now,
                        "code": product_codigo,
                        "tenant": self.tenant_id,
                    },
                )
                if cast(CursorResult[Any], result).rowcount == 0:
                    if commit:
                        self.db.rollback()
                    raise ValueError(
                        f"Trânsito inconsistente para {product_codigo} (entrega {delivery_id})"
                    )

                inv_after = (
                    self._filter_by_tenant(InventoryModel)
                    .populate_existing()
                    .filter(InventoryModel.product_codigo == product_codigo)
                    .first()
                )
                if inv_after is None:
                    raise ValueError(f"Inventário não encontrado para produto {product_codigo}")

                reservation = (
                    self._filter_by_tenant(StockReservationModel)
                    .filter(
                        StockReservationModel.order_codigo == order_codigo,
                        StockReservationModel.product_codigo == product_codigo,
                    )
                    .first()
                )
                if reservation is not None and reservation.status == "DISPATCHED":
                    reservation.status = "RELEASED"
                    reservation.updated_at = now

                self.db.add(
                    StockMovementModel(
                        product_codigo=product_codigo,
                        type=MovementType.TRANSIT_RETURN.value,
                        quantity=qty,
                        quantity_full_delta=qty,
                        quantity_empty_delta=0,
                        reason=f"Falha antes da entrega — retorno do trânsito (entrega {delivery_id}, pedido #{order_codigo})",
                        reference_type="DELIVERY",
                        reference_id=return_ref,
                        balance_before=inv_after.quantity - qty,
                        balance_after=inv_after.quantity,
                        created_at=now,
                        created_by=created_by,
                    )
                )
                applied += 1
            if commit:
                self.db.commit()
            else:
                self.db.flush()
            return applied
        except Exception:
            if commit:
                self.db.rollback()
            raise

    def deliver_stock_atomic(  # noqa: C901
        self,
        product_codigo: str,
        quantity: int,
        reason: str,
        reference_type: Optional[str] = None,
        reference_id: Optional[str] = None,
        order_codigo: Optional[str] = None,
        commit: bool = True,
        created_by: Optional[str] = None,
    ) -> dict:
        """Decisão B3(a): débito da venda na ENTREGA (DELIVERED).

        Efeito físico da entrega em UM único commit:
        - quantity (cheios operáveis) -= quantity
        - quantity_full -= quantity
        - quantity_empty += quantity (cliente devolve os vazios)
        - se `order_codigo` tem reserva RESERVED: reserved_quantity -= qty e
          reserva vira CONVERTED na MESMA transação (disponível não muda).

        Invariante quantity == quantity_full preservada; quantity_empty é
        rastreamento paralelo da física da troca.

        Idempotente por (reference_type, reference_id, product_codigo, SALE)
        — protegido pela constraint uq_stock_movements_reference_product_type.
        Estoque insuficiente levanta ValueError e NÃO registra movimento.
        """
        now = datetime.utcnow()

        # Idempotency (per product + type)
        if reference_type and reference_id:
            existing = (
                self._filter_by_tenant(StockMovementModel)
                .filter(
                    StockMovementModel.reference_type == reference_type,
                    StockMovementModel.reference_id == reference_id,
                    StockMovementModel.product_codigo == product_codigo,
                    StockMovementModel.type == MovementType.SALE.value,
                )
                .first()
            )
            if existing:
                raise ValueError(
                    f"Movimento já registrado para {reference_type} #{reference_id} no produto {product_codigo}"
                )

        reservation: Optional[StockReservationModel] = None
        if order_codigo:
            reservation = self._find_delivery_reservation(order_codigo, product_codigo, quantity)

        # Com reserva do próprio pedido, o débito consome a reserva e a
        # invariante quantity >= reserved continua válida. Sem reserva, o
        # débito só pode usar o disponível (quantity - reserved).
        stock_guard = "quantity >= :qty" if reservation is not None else "(quantity - reserved_quantity) >= :qty"

        # Atomic UPDATE: only succeeds if quantity >= requested.
        # Filtro de tenant obrigatório (mesma razão do deduct_stock_atomic).
        is_gas = self._is_gas_product(product_codigo)
        empty_update = "quantity_empty = quantity_empty + :qty, " if is_gas else ""
        result = self.db.execute(
            text(
                "UPDATE inventory SET quantity = quantity - :qty, "
                "quantity_full = quantity_full - :qty, "
                f"{empty_update}updated_at = :now "
                f"WHERE product_codigo = :code AND {stock_guard} "
                "AND tenant_id = :tenant"
            ),
            {"qty": quantity, "now": now, "code": product_codigo, "tenant": self.tenant_id},
        )

        if cast(CursorResult[Any], result).rowcount == 0:
            if commit:
                self.db.rollback()
            inv = (
                self._filter_by_tenant(InventoryModel)
                .populate_existing()
                .filter(InventoryModel.product_codigo == product_codigo)
                .first()
            )
            if inv is None:
                raise ValueError(f"Inventário não encontrado para produto {product_codigo}")
            available = max(0, inv.quantity - (inv.reserved_quantity or 0))
            raise ValueError(f"Estoque insuficiente. Disponível: {available}, solicitado: {quantity}")

        # Read the updated inventory (populate_existing evita identidade em cache
        # desatualizada após o UPDATE SQL direto)
        inv_model = (
            self._filter_by_tenant(InventoryModel)
            .populate_existing()
            .filter(InventoryModel.product_codigo == product_codigo)
            .first()
        )
        if inv_model is None:
            raise ValueError(f"Inventário não encontrado para produto {product_codigo}")
        balance_before = inv_model.quantity + quantity  # reverse the update
        balance_after = inv_model.quantity

        if reservation is not None:
            res = self.db.execute(
                text(
                    "UPDATE inventory SET reserved_quantity = reserved_quantity - :qty, "
                    "updated_at = :now "
                    "WHERE tenant_id = :tenant AND product_codigo = :code "
                    "AND reserved_quantity >= :qty"
                ),
                {"qty": quantity, "now": now, "code": product_codigo, "tenant": self.tenant_id},
            )
            if cast(CursorResult[Any], res).rowcount == 0:
                if commit:
                    self.db.rollback()
                raise ValueError(
                    f"Reserva de estoque inconsistente para {product_codigo} (pedido {order_codigo})"
                )
            reservation.status = "CONVERTED"
            reservation.updated_at = now

        movement_model = StockMovementModel(
            product_codigo=product_codigo,
            type=MovementType.SALE.value,
            quantity=quantity,
            quantity_full_delta=-quantity,
            quantity_empty_delta=quantity if is_gas else 0,
            reason=reason,
            reference_type=reference_type,
            reference_id=reference_id,
            balance_before=balance_before,
            balance_after=balance_after,
            created_at=now,
            created_by=created_by,
        )
        self.db.add(movement_model)

        try:
            if commit:
                # SINGLE COMMIT — atomic
                self.db.commit()
                self.db.refresh(movement_model)
            else:
                self.db.flush()
        except Exception:
            if commit:
                self.db.rollback()
            raise

        return {
            "inventory": self._to_entity(inv_model),
            "movement": self._movement_to_entity(movement_model),
        }

    def reverse_delivery_stock_atomic(
        self,
        product_codigo: str,
        quantity: int,
        reason: str,
        reference_type: Optional[str] = None,
        reference_id: Optional[str] = None,
        order_codigo: Optional[str] = None,
        commit: bool = True,
        created_by: Optional[str] = None,
    ) -> dict:
        """Decisão B3(a): reverte a entrega (CANCELLED após DELIVERED).

        Inverso exato de deliver_stock_atomic:
        - quantity (cheios operáveis) += quantity
        - quantity_full += quantity
        - quantity_empty -= quantity (clamp em 0)
        - reserva CONVERTED do pedido vira RELEASED (o reserved_quantity já
          foi consumido na conversão, então não é tocado de novo).

        Idempotente por (reference_type, reference_id, product_codigo, RETURN).
        """
        now = datetime.utcnow()

        if reference_type and reference_id:
            existing = (
                self._filter_by_tenant(StockMovementModel)
                .filter(
                    StockMovementModel.reference_type == reference_type,
                    StockMovementModel.reference_id == reference_id,
                    StockMovementModel.product_codigo == product_codigo,
                    StockMovementModel.type == MovementType.RETURN.value,
                )
                .first()
            )
            if existing:
                raise ValueError(
                    f"Reversão já registrada para {reference_type} #{reference_id} no produto {product_codigo}"
                )

        inv_model = (
            self._filter_by_tenant(InventoryModel).filter(InventoryModel.product_codigo == product_codigo).first()
        )
        if not inv_model:
            if commit:
                self.db.rollback()
            raise ValueError(f"Inventário não encontrado para produto {product_codigo}")

        balance_before = inv_model.quantity
        balance_after = balance_before + quantity

        is_gas = self._is_gas_product(product_codigo)
        empty_before = (inv_model.quantity_empty or 0) if is_gas else 0
        actual_removed = min(empty_before, quantity) if is_gas else 0  # clamp: nunca negativo
        inv_model.quantity = balance_after
        inv_model.quantity_full = (inv_model.quantity_full or 0) + quantity
        inv_model.quantity_empty = (empty_before - actual_removed) if is_gas else 0
        inv_model.updated_at = now

        if order_codigo:
            reservation = (
                self._filter_by_tenant(StockReservationModel)
                .filter(
                    StockReservationModel.order_codigo == order_codigo,
                    StockReservationModel.product_codigo == product_codigo,
                )
                .first()
            )
            if reservation is not None and reservation.status == "CONVERTED":
                reservation.status = "RELEASED"
                reservation.updated_at = now

        movement_model = StockMovementModel(
            product_codigo=product_codigo,
            type=MovementType.RETURN.value,
            quantity=quantity,
            quantity_full_delta=quantity,
            quantity_empty_delta=-actual_removed,
            reason=reason,
            reference_type=reference_type,
            reference_id=reference_id,
            balance_before=balance_before,
            balance_after=balance_after,
            created_at=now,
            created_by=created_by,
        )
        self.db.add(movement_model)

        try:
            if commit:
                # SINGLE COMMIT — atomic
                self.db.commit()
                self.db.refresh(inv_model)
                self.db.refresh(movement_model)
            else:
                self.db.flush()
        except Exception:
            if commit:
                self.db.rollback()
            raise

        return {
            "inventory": self._to_entity(inv_model),
            "movement": self._movement_to_entity(movement_model),
        }

    def adjust_stock_atomic(
        self,
        product_codigo: str,
        new_quantity: int,
        reason: str,
        created_by: Optional[str] = None,
    ) -> dict:
        """ATOMIC: Adjust stock + create movement in single transaction.

        Ajuste é contagem física de cheios operáveis: atualiza `quantity` e
        `quantity_full` juntos; `quantity_empty` (cascos vazios) é preservado.
        """
        now = datetime.utcnow()

        inv_model = self._lock_inventory(product_codigo)
        if not inv_model:
            self.db.rollback()
            raise ValueError(f"Inventário não encontrado para produto {product_codigo}")

        reserved = inv_model.reserved_quantity or 0
        if new_quantity < reserved:
            raise ValueError(
                f"Estoque ajustado ({new_quantity}) não pode ser menor que o reservado ({reserved})"
            )

        balance_before = inv_model.quantity
        full_before = inv_model.quantity_full or 0
        if balance_before == new_quantity:
            return {"inventory": self._to_entity(inv_model), "movement": None}

        # Update inventory
        inv_model.quantity = new_quantity
        inv_model.quantity_full = new_quantity
        inv_model.updated_at = now

        # Create movement
        movement_model = StockMovementModel(
            product_codigo=product_codigo,
            type=MovementType.ADJUSTMENT.value,
            quantity=abs(new_quantity - balance_before),
            quantity_full_delta=new_quantity - full_before,
            quantity_empty_delta=0,
            reason=reason,
            reference_type="ADJUSTMENT",
            balance_before=balance_before,
            balance_after=new_quantity,
            created_at=now,
            created_by=created_by,
        )
        self.db.add(movement_model)

        # SINGLE COMMIT
        self.db.commit()
        self.db.refresh(inv_model)
        self.db.refresh(movement_model)

        return {
            "inventory": self._to_entity(inv_model),
            "movement": self._movement_to_entity(movement_model),
        }

    def return_stock_atomic(
        self,
        product_codigo: str,
        quantity: int,
        reason: str,
        reference_type: Optional[str] = None,
        reference_id: Optional[str] = None,
        created_by: Optional[str] = None,
    ) -> dict:
        """ATOMIC: Return stock + create movement in single transaction."""
        now = datetime.utcnow()

        # Check idempotency
        if reference_type and reference_id:
            existing = (
                self._filter_by_tenant(StockMovementModel)
                .filter(
                    StockMovementModel.reference_type == reference_type,
                    StockMovementModel.reference_id == reference_id,
                    StockMovementModel.product_codigo == product_codigo,
                    StockMovementModel.type == MovementType.RETURN.value,
                )
                .first()
            )
            if existing:
                raise ValueError(
                    f"Devolução já registrada para {reference_type} #{reference_id} no produto {product_codigo}"
                )

        # Get or create inventory
        inv_model = (
            self._filter_by_tenant(InventoryModel).filter(InventoryModel.product_codigo == product_codigo).first()
        )
        if not inv_model:
            inv_model = InventoryModel(
                product_codigo=product_codigo,
                quantity=0,
                minimum_quantity=0,
                tenant_id=self.tenant_id,
            )
            self.db.add(inv_model)
            self.db.flush()

        balance_before = inv_model.quantity
        balance_after = balance_before + quantity

        # Update inventory — P0: RETURN repõe cheios (reversão da reserva).
        inv_model.quantity = balance_after
        inv_model.quantity_full = (inv_model.quantity_full or 0) + quantity
        inv_model.updated_at = now

        # Create movement
        movement_model = StockMovementModel(
            product_codigo=product_codigo,
            type=MovementType.RETURN.value,
            quantity=quantity,
            quantity_full_delta=quantity,
            quantity_empty_delta=0,
            reason=reason,
            reference_type=reference_type,
            reference_id=reference_id,
            balance_before=balance_before,
            balance_after=balance_after,
            created_at=now,
            created_by=created_by,
        )
        self.db.add(movement_model)

        # SINGLE COMMIT
        self.db.commit()
        self.db.refresh(inv_model)
        self.db.refresh(movement_model)

        return {
            "inventory": self._to_entity(inv_model),
            "movement": self._movement_to_entity(movement_model),
        }

    def update_minimum(self, product_codigo: str, minimum: int) -> Optional[Inventory]:
        model = self._filter_by_tenant(InventoryModel).filter(InventoryModel.product_codigo == product_codigo).first()
        if not model:
            return None
        model.minimum_quantity = minimum
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model)
