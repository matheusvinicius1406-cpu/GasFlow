"""
Delivery Persistence Model — SQLAlchemy model for delivery lifecycle.

This model backs the Delivery domain entity with real database persistence.
Replaces the in-memory store used in driver_api.py.

Includes:
- Delivery lifecycle (PENDING → ASSIGNED → EN_ROUTE → ARRIVED → DELIVERED/FAILED)
- Driver assignment
- GPS locations
- Outbox entries for event delivery

Estilo SQLAlchemy 2.0 tipado (`Mapped[...]`): a nullability da anotação
reproduz a do modelo legado/Alembic.
"""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base


class DeliveryRecord(Base):
    """Persistent delivery record — single source of truth."""

    __tablename__ = "delivery_records"

    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_delivery_idempotency"),
        Index("ix_delivery_tenant_status", "tenant_id", "status"),
        Index("ix_delivery_tenant_driver", "tenant_id", "driver_id"),
        Index("ix_delivery_order", "order_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    delivery_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False, index=True)
    order_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)

    # State machine
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    # Customer
    customer_codigo: Mapped[Optional[str]] = mapped_column(String(10), default="")
    customer_name: Mapped[Optional[str]] = mapped_column(String(200), default="")

    # Address snapshot
    address_street: Mapped[Optional[str]] = mapped_column(String(200), default="")
    address_number: Mapped[Optional[str]] = mapped_column(String(20), default="")
    address_complement: Mapped[Optional[str]] = mapped_column(String(100), default="")
    address_neighborhood: Mapped[Optional[str]] = mapped_column(String(100), default="")
    address_city: Mapped[Optional[str]] = mapped_column(String(100), default="")
    address_state: Mapped[Optional[str]] = mapped_column(String(2), default="")
    address_zip_code: Mapped[Optional[str]] = mapped_column(String(10), default="")
    address_reference: Mapped[Optional[str]] = mapped_column(String(200), default="")
    address_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    address_lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Assignment
    driver_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    vehicle_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    route_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    # Timestamps
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    arrived_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    failed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Failure
    failed_reason: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    failure_notes: Mapped[Optional[str]] = mapped_column(Text, default="")

    # Proof
    proof_type: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    proof_data: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)

    # Notes / dispatch metadata
    notes: Mapped[Optional[str]] = mapped_column(Text, default="")
    driver_notes: Mapped[Optional[str]] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(10), default="NORMAL", server_default="NORMAL", nullable=False)

    # Idempotency
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Timeline as JSON array
    timeline: Mapped[Optional[Any]] = mapped_column(JSON, default=list)

    def to_dict(self) -> dict:
        return {
            "id": self.delivery_id,
            "order_id": self.order_id,
            "tenant_id": self.tenant_id,
            "status": self.status,
            "version": self.version,
            "customer_codigo": self.customer_codigo,
            "customer_name": self.customer_name,
            "address": {
                "street": self.address_street,
                "number": self.address_number,
                "complement": self.address_complement,
                "neighborhood": self.address_neighborhood,
                "city": self.address_city,
                "state": self.address_state,
                "zip_code": self.address_zip_code,
                "reference": self.address_reference,
                "lat": self.address_lat,
                "lng": self.address_lng,
            },
            "driver_id": self.driver_id,
            "vehicle_id": self.vehicle_id,
            "route_id": self.route_id,
            "scheduled_at": self.scheduled_at.isoformat() if self.scheduled_at else None,
            "assigned_at": self.assigned_at.isoformat() if self.assigned_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "arrived_at": self.arrived_at.isoformat() if self.arrived_at else None,
            "delivered_at": self.delivered_at.isoformat() if self.delivered_at else None,
            "failed_at": self.failed_at.isoformat() if self.failed_at else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "failed_reason": self.failed_reason,
            "failure_notes": self.failure_notes,
            "proof_type": self.proof_type,
            "notes": self.notes,
            "driver_notes": self.driver_notes,
            "priority": self.priority or "NORMAL",
            "timeline": self.timeline or [],
        }


class DriverLocationRecord(Base):
    """Persistent driver GPS location — replaces in-memory locations store."""

    __tablename__ = "driver_locations"

    __table_args__ = (Index("ix_driver_loc_tenant_driver", "tenant_id", "driver_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    driver_id: Mapped[str] = mapped_column(String(36), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speed: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bearing: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    is_stale: Mapped[Optional[bool]] = mapped_column(Boolean, default=False)


class DriverLocationHistoryRecord(Base):
    """Histórico append-only de posições GPS (Fase 3).

    `driver_locations` continua sendo a "última posição" (upsert). Esta tabela
    é o log imutável que destrava distância percorrida, replay do dia,
    geofencing e ETA. `driver_id` guarda `delivery_drivers.codigo` — mesma
    identidade de `driver_locations` e do canal WS `driver:{id}`.

    Variante sem PostGIS (padrão). Com PostGIS, trocar lat/lng por
    `geography(POINT, 4326)` + índice GiST (ver docs/migrations).
    """

    __tablename__ = "driver_location_history"

    __table_args__ = (
        Index("ix_driver_loc_hist_driver_id", "driver_id"),
        Index("ix_driver_loc_hist_recorded_at", "recorded_at"),
        Index("ix_driver_loc_hist_tenant_id", "tenant_id"),
        Index("ix_driver_loc_hist_driver_time", "driver_id", "recorded_at"),
        Index("ix_driver_loc_hist_tenant_time", "tenant_id", "recorded_at"),
    )

    # BigInteger com variante Integer p/ SQLite (só INTEGER PRIMARY KEY
    # autoincrementa no SQLite; BIGINT não é alias de rowid).
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    driver_id: Mapped[str] = mapped_column(String(36), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speed_kmh: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Naive UTC na coluna (convenção do repo, compatível com SQLite); o
    # tz-aware fica na borda (API/UI).
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class TrackingAlertStateRecord(Base):
    """Estado do cooldown de alertas de rastreio (Parte 1, fix 1).

    Uma linha por `(tenant, driver, kind)`. Persistir (em vez de guardar em
    memória) é o que faz o cooldown sobreviver a restart — o alerta piscando
    era justamente o sintoma de não haver memória nenhuma.
    """

    __tablename__ = "tracking_alert_state"

    __table_args__ = (
        UniqueConstraint("tenant_id", "driver_id", "kind", name="uq_tracking_alert_state"),
        Index("ix_tracking_alert_state_tenant", "tenant_id"),
        Index("ix_tracking_alert_state_driver", "driver_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    driver_id: Mapped[str] = mapped_column(String(36), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    last_sent_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class OutboxEntry(Base):
    """Event outbox — guarantees at-least-once event delivery."""

    __tablename__ = "outbox_entries"

    __table_args__ = (
        Index("ix_outbox_status", "status", "created_at"),
        Index("ix_outbox_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(36), nullable=False)
    actor_id: Mapped[Optional[str]] = mapped_column(String(36), default="")
    actor_type: Mapped[Optional[str]] = mapped_column(String(20), default="SYSTEM")
    payload: Mapped[Any] = mapped_column(JSON, nullable=False)
    status: Mapped[Optional[str]] = mapped_column(String(20), default="PENDING")  # PENDING, PROCESSED, FAILED
    retry_count: Mapped[Optional[int]] = mapped_column(Integer, default=0)
    max_retries: Mapped[Optional[int]] = mapped_column(Integer, default=3)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class DriverRefreshTokenRecord(Base):
    """Refresh token do app mobile (App do Entregador — Fase 1).

    Token opaco de 7 dias, DB-backed (mesmo modelo do DriverSessionRecord).
    Rotação a cada refresh; reuso de um token já rotacionado revoga a família
    inteira (detecção de replay — regra de segurança do prompt 3.1).
    """

    __tablename__ = "driver_refresh_tokens"

    __table_args__ = (
        UniqueConstraint("token", name="uq_driver_refresh_token"),
        Index("ix_driver_refresh_family", "family_id"),
        Index("ix_driver_refresh_driver", "driver_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Hash SHA-256 do refresh token — o token literal NUNCA toca o banco
    # (auditoria de segurança: vazamento do DB não compromete sessões).
    token: Mapped[str] = mapped_column(String(64), nullable=False)
    family_id: Mapped[str] = mapped_column(String(36), nullable=False)  # rotação mantém a família
    driver_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    status: Mapped[Optional[str]] = mapped_column(String(20), default="ACTIVE")  # ACTIVE | ROTATED | REVOKED
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class OfflineSyncLogRecord(Base):
    """Delta sync log (App do Entregador): mudanças por entidade p/ /driver/sync.

    Cada mutação de entrega grava uma linha; o mobile pede o delta desde o
    último timestamp e detecta exclusões via action=DELETED.
    """

    __tablename__ = "offline_sync_log"

    __table_args__ = (Index("ix_sync_log_tenant_time", "tenant_id", "changed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)  # delivery | route | driver
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)  # CREATED | UPDATED | DELETED
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class DriverSessionRecord(Base):
    """Persistent driver session — replaces in-memory sessions store."""

    __tablename__ = "driver_sessions"

    __table_args__ = (
        UniqueConstraint("token", name="uq_driver_session_token"),
        Index("ix_driver_session_driver", "driver_id"),
        Index("ix_driver_session_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(200), nullable=False)
    driver_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    role: Mapped[Optional[str]] = mapped_column(String(20), default="DRIVER")
    device_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    device_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    platform: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[Optional[str]] = mapped_column(String(20), default="ACTIVE")  # ACTIVE, REVOKED, EXPIRED
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        # Sem "token": o valor guardado é o HASH da sessão. Devolvê-lo
        # fazia o logout revogar pelo hash (não revogava nada) e expunha
        # material de sessão a qualquer chamador do dict.
        return {
            "driver_id": self.driver_id,
            "tenant_id": self.tenant_id,
            "role": self.role,
            "device_id": self.device_id,
            "device_name": self.device_name,
            "platform": self.platform,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
        }


class IdempotencyKeyRecord(Base):
    """Persistent idempotency key — replaces in-memory idempotency store."""

    __tablename__ = "idempotency_keys"

    __table_args__ = (
        # P1 §12: unicidade por TENANT. Uma chave global fazia a ação repetida
        # de outra empresa ser respondida como replay (entrega não acontecia e
        # o app recebia sucesso). Ver migração e5a7c9d1f3b6.
        UniqueConstraint("tenant_id", "key", name="uq_idempotency_tenant_key"),
        Index("ix_idempotency_tenant", "tenant_id"),
        Index("ix_idempotency_tenant_key", "tenant_id", "key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    result_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
