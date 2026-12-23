"""FASE 4: coluna de estoque em trânsito (despacho → entrega).

Revision ID: a1b2c3d4e5f6
Revises: f1a2b3c4d5e6
Create Date: 2026-12-23

Aditivo e compatível com SQLite/PostgreSQL. `in_transit_quantity` separa o
que saiu fisicamente do depósito no despacho do que ainda está reservado.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column(table: str, column: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return False
    return column in {col["name"] for col in inspector.get_columns(table)}


def upgrade() -> None:
    if not _has_column("inventory", "in_transit_quantity"):
        op.add_column(
            "inventory",
            sa.Column("in_transit_quantity", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    if _has_column("inventory", "in_transit_quantity"):
        op.drop_column("inventory", "in_transit_quantity")
