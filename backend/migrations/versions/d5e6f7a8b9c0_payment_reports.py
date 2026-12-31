"""Inbox idempotente de declarações PIX manuais (payment_reports).

Revision ID: d5e6f7a8b9c0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-31

- Cria ``payment_reports`` para rastrear declarações de pagamento PIX manual
  pelo cliente e conferência administrativa.
- Migração aditiva e reversível: não altera tabelas existentes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "payment_reports",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=64), nullable=False, server_default="default"),
        sa.Column("payment_id", sa.String(length=36), nullable=False, server_default=""),
        sa.Column("order_id", sa.String(length=36), nullable=False, server_default=""),
        sa.Column("order_codigo", sa.String(length=50), nullable=False, server_default=""),
        sa.Column("declared_sender_name", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("declared_origin_bank", sa.String(length=100), nullable=True, server_default=""),
        sa.Column("declared_amount", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("declared_reference", sa.String(length=100), nullable=True, server_default=""),
        sa.Column("destination_account_id", sa.String(length=36), nullable=True, server_default=""),
        sa.Column("submitted_at", sa.DateTime(), nullable=False),
        sa.Column("review_status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("verified_sender_name", sa.String(length=200), nullable=True, server_default=""),
        sa.Column("verified_amount", sa.Float(), nullable=True),
        sa.Column("verified_destination_account_id", sa.String(length=36), nullable=True, server_default=""),
        sa.Column("verified_reference", sa.String(length=100), nullable=True),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("verified_by_admin_id", sa.String(length=100), nullable=True, server_default=""),
        sa.Column("rejection_reason", sa.Text(), nullable=True, server_default=""),
        sa.Column("audit_metadata", sa.Text(), nullable=True, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_payment_report_tenant", "payment_reports", ["tenant_id"])
    op.create_index("ix_payment_report_payment", "payment_reports", ["payment_id"])
    op.create_index("ix_payment_report_order", "payment_reports", ["order_id"])
    op.create_index("ix_payment_report_status", "payment_reports", ["review_status"])


def downgrade() -> None:
    op.drop_index("ix_payment_report_status", table_name="payment_reports")
    op.drop_index("ix_payment_report_order", table_name="payment_reports")
    op.drop_index("ix_payment_report_payment", table_name="payment_reports")
    op.drop_index("ix_payment_report_tenant", table_name="payment_reports")
    op.drop_table("payment_reports")