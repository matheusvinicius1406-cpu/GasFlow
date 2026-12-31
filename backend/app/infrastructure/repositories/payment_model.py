"""
Payment Service Persistence Models — SQLAlchemy models.

Replaces in-memory PaymentService storage with database persistence.
Single source of truth for payment methods, PIX config, and payments.

Models:
- PaymentMethodRecord: payment_methods table
- PixConfigRecord: pix_configs table
- PaymentServiceRecord: service_payments table (distinct from financial payments)

Estilo SQLAlchemy 2.0 tipado (`Mapped[...]`): a nullability da anotação
reproduz a do modelo legado/Alembic.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base


class PaymentMethodRecord(Base):
    """Persistent payment method — replaces in-memory _methods dict."""

    __tablename__ = "payment_methods"

    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_payment_method_tenant_code"),
        Index("ix_payment_method_tenant", "tenant_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    payment_type: Mapped[str] = mapped_column(String(30), nullable=False, default="CUSTOM")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    requires_confirmation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, default="")
    fee_type: Mapped[str] = mapped_column(String(20), default="NONE", nullable=False)
    fee_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(20), default="NONE", nullable=False)
    discount_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PixConfigRecord(Base):
    """Persistent PIX configuration — replaces in-memory _pix_configs dict."""

    __tablename__ = "pix_configs"

    __table_args__ = (Index("ix_pix_config_tenant", "tenant_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    key_type: Mapped[str] = mapped_column(String(20), nullable=False, default="RANDOM")
    holder_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    holder_document: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    institution: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    city: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    copy_paste_code: Mapped[Optional[str]] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PaymentServiceRecord(Base):
    """Persistent payment record from PaymentService — replaces in-memory _payments dict.

    Note: This is distinct from the financial PaymentModel which tracks
    accounting entries. This tracks the PaymentService domain lifecycle.
    """

    __tablename__ = "service_payments"

    __table_args__ = (
        Index("ix_service_payment_tenant", "tenant_id"),
        Index("ix_service_payment_order", "order_id"),
        Index("ix_service_payment_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    order_id: Mapped[str] = mapped_column(String(36), nullable=False, default="")
    order_codigo: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    customer_codigo: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    method_code: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    method_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    pix_key_used: Mapped[Optional[str]] = mapped_column(String(200), default="")
    pix_copy_paste: Mapped[Optional[str]] = mapped_column(Text, default="")
    confirmed_by: Mapped[Optional[str]] = mapped_column(String(100), default="")
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    confirmation_notes: Mapped[Optional[str]] = mapped_column(Text, default="")
    refunded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    refund_reason: Mapped[Optional[str]] = mapped_column(Text, default="")
    provider: Mapped[Optional[str]] = mapped_column(String(50), default="")
    external_id: Mapped[Optional[str]] = mapped_column(String(100), default="")
    provider_status: Mapped[Optional[str]] = mapped_column(String(50), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PaymentReportRecord(Base):
    """Persistent record of a client's PIX transfer declaration, pending admin review."""

    __tablename__ = "payment_reports"

    __table_args__ = (
        Index("ix_payment_report_tenant", "tenant_id"),
        Index("ix_payment_report_payment", "payment_id"),
        Index("ix_payment_report_order", "order_id"),
        Index("ix_payment_report_status", "review_status"),
        UniqueConstraint("verified_reference", name="uq_payment_report_verified_reference"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    payment_id: Mapped[str] = mapped_column(String(36), nullable=False, default="")
    order_id: Mapped[str] = mapped_column(String(36), nullable=False, default="")
    order_codigo: Mapped[str] = mapped_column(String(50), nullable=False, default="")

    declared_sender_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    declared_origin_bank: Mapped[Optional[str]] = mapped_column(String(100), default="")
    declared_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    declared_reference: Mapped[Optional[str]] = mapped_column(String(100), default="")
    destination_account_id: Mapped[Optional[str]] = mapped_column(String(36), default="")

    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")

    verified_sender_name: Mapped[Optional[str]] = mapped_column(String(200), default="")
    verified_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    verified_destination_account_id: Mapped[Optional[str]] = mapped_column(String(36), default="")
    # NULL (não "") em declarações ainda não verificadas: o índice único
    # permite vários NULL, mas não vários "".
    verified_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, default=None)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    verified_by_admin_id: Mapped[Optional[str]] = mapped_column(String(100), default="")
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, default="")

    audit_metadata: Mapped[Optional[str]] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PaymentPlanRecord(Base):
    """Plano de pagamento de um pedido (total devido + snapshot comercial).

    Valores monetários em centavos (Integer), sem float.
    """

    __tablename__ = "payment_plans"

    __table_args__ = (
        Index("ix_payment_plan_tenant", "tenant_id"),
        Index("ix_payment_plan_order", "order_codigo"),
        UniqueConstraint("tenant_id", "order_codigo", name="uq_payment_plan_tenant_order"),
        CheckConstraint("total_due_cents >= 0", name="ck_payment_plan_total_non_negative"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    order_codigo: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    pricing_plan: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    installment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    base_total_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_due_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="BRL")
    pricing_snapshot: Mapped[Optional[str]] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PaymentAllocationRecord(Base):
    """Componente individual de um plano de pagamento (PIX, dinheiro, cartão)."""

    __tablename__ = "payment_allocations"

    __table_args__ = (
        Index("ix_payment_alloc_tenant", "tenant_id"),
        Index("ix_payment_alloc_plan", "plan_id"),
        Index("ix_payment_alloc_order", "order_codigo"),
        Index("ix_payment_alloc_status", "status"),
        CheckConstraint("amount_cents >= 0", name="ck_payment_alloc_amount_non_negative"),
        CheckConstraint("installments >= 1", name="ck_payment_alloc_installments_positive"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, default="default", nullable=False)
    plan_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("payment_plans.id", ondelete="CASCADE"), nullable=False, default=""
    )
    order_codigo: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    method: Mapped[str] = mapped_column(String(10), nullable=False, default="PIX")
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    installments: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="CREATED")
    payment_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=False, default="")
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    received_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=False, default="")
    settlement_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PixWebhookEventRecord(Base):
    """Inbox idempotente de webhooks PIX (event_id único).

    Garante que um evento assinado não seja processado duas vezes, mesmo
    entre réplicas/workers, e mantém trilha de auditoria do payload (hash).
    """

    __tablename__ = "pix_webhook_events"

    __table_args__ = (
        UniqueConstraint("event_id", name="uq_pix_webhook_event_id"),
        Index("ix_pix_webhook_event_txid", "txid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    txid: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    payment_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    tenant_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    outcome: Mapped[str] = mapped_column(String(40), nullable=False, default="PROCESSED")
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
