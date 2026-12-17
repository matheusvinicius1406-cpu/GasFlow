"""prioridade de entrega para a Central de Despacho

Adiciona `delivery_records.priority` (LOW | NORMAL | HIGH | URGENT) usada pela
edição de viagem no despacho. Idempotente: confere o catálogo antes de alterar
— segura para banco novo e para banco carimbado sem DDL. `downgrade` é no-op
de propósito para não perder prioridade definida em produção.

Revision ID: a9d4e2f7c1b0
Revises: d2_006
Create Date: 2026-12-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a9d4e2f7c1b0"
down_revision: Union[str, Sequence[str], None] = "d2_006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_priority_column() -> bool:
    inspector = sa.inspect(op.get_bind())
    if "delivery_records" not in inspector.get_table_names():
        return True  # tabela nasce pelo create_all com a coluna
    return any(col["name"] == "priority" for col in inspector.get_columns("delivery_records"))


def upgrade() -> None:
    if _has_priority_column():
        return
    with op.batch_alter_table("delivery_records", schema=None) as batch:
        batch.add_column(
            sa.Column(
                "priority",
                sa.String(length=10),
                nullable=False,
                server_default="NORMAL",
            )
        )


def downgrade() -> None:
    # No-op: reverter apagaria a prioridade operacional já usada pelo despacho.
    return
