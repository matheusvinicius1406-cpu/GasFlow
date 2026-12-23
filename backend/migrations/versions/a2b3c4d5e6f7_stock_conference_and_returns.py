"""FASE 5/6: conferência de estoque e devoluções pendentes de inspeção.

Revision ID: a2b3c4d5e6f7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-23

Aditivo (SQLite/PostgreSQL):
- `inventory.pending_inspection_quantity` (devoluções fora do vendável);
- tabelas `stock_conferences`, `stock_conference_items`, `stock_returns`.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if "inventory" in _tables() and "pending_inspection_quantity" not in _columns("inventory"):
        op.add_column(
            "inventory",
            sa.Column("pending_inspection_quantity", sa.Integer(), nullable=False, server_default="0"),
        )

    existing = _tables()
    if "stock_conferences" not in existing:
        op.create_table(
            "stock_conferences",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.String(), nullable=True),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="DRAFT"),
            sa.Column("notes", sa.String(), nullable=True),
            sa.Column("created_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("confirmed_by", sa.String(), nullable=True),
            sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_stock_conferences_tenant_id", "stock_conferences", ["tenant_id"])
        op.create_index("ix_stock_conferences_id", "stock_conferences", ["id"])

    if "stock_conference_items" not in existing:
        op.create_table(
            "stock_conference_items",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.String(), nullable=True),
            sa.Column(
                "conference_id",
                sa.Integer(),
                sa.ForeignKey("stock_conferences.id"),
                nullable=False,
            ),
            sa.Column("product_codigo", sa.String(), nullable=False),
            sa.Column("registered_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("physical_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reserved_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("in_transit_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("divergence", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reason", sa.String(), nullable=True),
        )
        op.create_index(
            "ix_stock_conference_items_conference_id",
            "stock_conference_items",
            ["conference_id"],
        )
        op.create_index("ix_stock_conference_items_tenant_id", "stock_conference_items", ["tenant_id"])

    if "stock_returns" not in existing:
        op.create_table(
            "stock_returns",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.String(), nullable=True),
            sa.Column("order_codigo", sa.String(), nullable=True),
            sa.Column("delivery_id", sa.String(), nullable=True),
            sa.Column("product_codigo", sa.String(), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="PENDING_INSPECTION"),
            sa.Column("reason", sa.String(), nullable=True),
            sa.Column("destination", sa.String(), nullable=True),
            sa.Column("created_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("inspected_by", sa.String(), nullable=True),
            sa.Column("inspected_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_stock_returns_tenant_id", "stock_returns", ["tenant_id"])
        op.create_index("ix_stock_returns_order_codigo", "stock_returns", ["order_codigo"])
        op.create_index("ix_stock_returns_id", "stock_returns", ["id"])


def downgrade() -> None:
    existing = _tables()
    for table in ("stock_returns", "stock_conference_items", "stock_conferences"):
        if table in existing:
            op.drop_table(table)
    if "inventory" in existing and "pending_inspection_quantity" in _columns("inventory"):
        op.drop_column("inventory", "pending_inspection_quantity")
