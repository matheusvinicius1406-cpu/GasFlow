"""commerce: vitrine de produtos e reserva de estoque (aditivo)

Revision ID: d7f3b5a9c1e2
Revises: c4f9a2b7d1e6
Create Date: 2026-12-22

Aditivo, sem backfill destrutivo:

- `products.descricao`, `products.unidade`, `products.imagem_url` — campos de
  vitrine/cadastro (todos nullable; linhas antigas ficam sem descrição/imagem
  e a entidade normaliza `unidade` para "UN").
- `inventory.reserved_quantity` — quantidade comprometida com pedidos ainda
  não entregues (default 0). Disponível para venda =
  `quantity - reserved_quantity`.
- `stock_reservations` — 1 linha por (tenant, pedido, produto) com o ciclo
  RESERVED → CONVERTED (baixa física na entrega) ou RELEASED (cancelamento).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d7f3b5a9c1e2"
down_revision: Union[str, None] = "c4f9a2b7d1e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("products", sa.Column("descricao", sa.Text(), nullable=True))
    op.add_column("products", sa.Column("unidade", sa.String(length=20), nullable=True))
    op.add_column("products", sa.Column("imagem_url", sa.String(length=500), nullable=True))

    op.add_column(
        "inventory",
        sa.Column("reserved_quantity", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "stock_reservations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=True),
        sa.Column("order_codigo", sa.String(), nullable=False),
        sa.Column("product_codigo", sa.String(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "order_codigo",
            "product_codigo",
            name="uq_stock_reservation_order_product",
        ),
    )
    with op.batch_alter_table("stock_reservations", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_stock_reservations_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_stock_reservations_tenant_id"), ["tenant_id"], unique=False)
        batch_op.create_index("ix_stock_reservations_order", ["order_codigo"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("stock_reservations", schema=None) as batch_op:
        batch_op.drop_index("ix_stock_reservations_order")
        batch_op.drop_index(batch_op.f("ix_stock_reservations_tenant_id"))
        batch_op.drop_index(batch_op.f("ix_stock_reservations_id"))
    op.drop_table("stock_reservations")

    with op.batch_alter_table("inventory", schema=None) as batch_op:
        batch_op.drop_column("reserved_quantity")

    with op.batch_alter_table("products", schema=None) as batch_op:
        batch_op.drop_column("imagem_url")
        batch_op.drop_column("unidade")
        batch_op.drop_column("descricao")
