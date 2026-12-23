"""FASE 7: snapshot comercial no pedido (payment_timing, parcelas, distância).

Revision ID: c4d5e6f7a8b9
Revises: a2b3c4d5e6f7
Create Date: 2026-12-23

Aditivo (SQLite/PostgreSQL) — colunas anuláveis/default para não exigir
backfill inventado em pedidos antigos.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4d5e6f7a8b9"
down_revision: Union[str, None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def upgrade() -> None:
    cols = _columns("orders")
    if not cols:
        return
    if "payment_timing" not in cols:
        op.add_column("orders", sa.Column("payment_timing", sa.String(), nullable=True))
    if "installments" not in cols:
        op.add_column(
            "orders",
            sa.Column("installments", sa.Integer(), nullable=False, server_default="1"),
        )
    if "route_distance_km" not in cols:
        op.add_column("orders", sa.Column("route_distance_km", sa.Numeric(10, 3), nullable=True))


def downgrade() -> None:
    cols = _columns("orders")
    for column in ("route_distance_km", "installments", "payment_timing"):
        if column in cols:
            op.drop_column("orders", column)
