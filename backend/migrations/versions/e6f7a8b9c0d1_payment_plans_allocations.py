"""Planos de pagamento e alocações por método (payment_plans / payment_allocations).

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-12-31

- Cria ``payment_plans`` (total devido + snapshot comercial do pedido).
- Cria ``payment_allocations`` (componentes PIX/dinheiro/cartão).
- Valores monetários em centavos (Integer), sem float.
- Migração aditiva e reversível: não altera tabelas existentes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e6f7a8b9c0d1"
down_revision: Union[str, None] = "d5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "payment_plans",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=64), nullable=False, server_default="default"),
        sa.Column("order_codigo", sa.String(length=50), nullable=False, server_default=""),
        sa.Column("pricing_plan", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("installment_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("base_total_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_due_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="BRL"),
        sa.Column("pricing_snapshot", sa.Text(), nullable=True, server_default=""),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("tenant_id", "order_codigo", name="uq_payment_plan_tenant_order"),
        sa.CheckConstraint("total_due_cents >= 0", name="ck_payment_plan_total_non_negative"),
    )
    op.create_index("ix_payment_plan_tenant", "payment_plans", ["tenant_id"])
    op.create_index("ix_payment_plan_order", "payment_plans", ["order_codigo"])

    op.create_table(
        "payment_allocations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=64), nullable=False, server_default="default"),
        sa.Column(
            "plan_id",
            sa.String(length=36),
            sa.ForeignKey("payment_plans.id", ondelete="CASCADE", name="fk_payment_alloc_plan"),
            nullable=False,
            server_default="",
        ),
        sa.Column("order_codigo", sa.String(length=50), nullable=False, server_default=""),
        sa.Column("method", sa.String(length=10), nullable=False, server_default="PIX"),
        sa.Column("amount_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("installments", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="CREATED"),
        sa.Column("payment_id", sa.String(length=36), nullable=False, server_default=""),
        sa.Column("received_at", sa.DateTime(), nullable=True),
        sa.Column("received_by", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("settlement_reference", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("amount_cents >= 0", name="ck_payment_alloc_amount_non_negative"),
        sa.CheckConstraint("installments >= 1", name="ck_payment_alloc_installments_positive"),
    )
    op.create_index("ix_payment_alloc_tenant", "payment_allocations", ["tenant_id"])
    op.create_index("ix_payment_alloc_plan", "payment_allocations", ["plan_id"])
    op.create_index("ix_payment_alloc_order", "payment_allocations", ["order_codigo"])
    op.create_index("ix_payment_alloc_status", "payment_allocations", ["status"])


def downgrade() -> None:
    op.drop_index("ix_payment_alloc_status", table_name="payment_allocations")
    op.drop_index("ix_payment_alloc_order", table_name="payment_allocations")
    op.drop_index("ix_payment_alloc_plan", table_name="payment_allocations")
    op.drop_index("ix_payment_alloc_tenant", table_name="payment_allocations")
    op.drop_table("payment_allocations")

    op.drop_index("ix_payment_plan_order", table_name="payment_plans")
    op.drop_index("ix_payment_plan_tenant", table_name="payment_plans")
    op.drop_table("payment_plans")
