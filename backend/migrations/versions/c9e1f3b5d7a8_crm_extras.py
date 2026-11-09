"""CRM completo — endereços alternativos, tags, VIP e preço por segmento (P1 §9)

O que faltava, segundo a auditoria:

1. **Endereços alternativos (§9.1)** — o cliente tinha UM endereço, em colunas
   de `clients`. Restaurante, escola e condomínio entregam em pontos diferentes
   do mesmo cadastro.
2. **Tags manuais (§9.2)** — não existiam. Só havia segmentos por regra.
3. **VIP (§9.3)** — existia apenas como *nome de exemplo* em texto de
   segmentação: sem flag, sem data, sem histórico, sem permissão.
4. **Preço por segmento (§9.4)** — `products.preco` era único; nenhuma condição
   comercial separada para restaurante/escola/residência.

Compatibilidade e integridade
-----------------------------
- Migração **aditiva**: nenhuma coluna é removida, nenhum dado é apagado. As
  colunas de endereço em `clients` continuam existindo e sendo lidas (o pedido e
  vários relatórios dependem delas).
- O endereço atual de cada cliente é copiado para `client_addresses` com
  `is_primary=1`. A cópia é idempotente: só roda para clientes que ainda não têm
  endereço principal na tabela nova.
- `order_items.unit_price` já congela o preço no pedido; a tabela de preço por
  segmento só é consultada **na criação**. Nada é recalculado retroativamente.

Revision ID: c9e1f3b5d7a8
Revises: b7d3e1f9a2c4
Create Date: 2026-11-06
"""

from alembic import op
import sqlalchemy as sa
from typing import Union


revision: str = "c9e1f3b5d7a8"
down_revision: Union[str, None] = "b7d3e1f9a2c4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. VIP em `clients` (aditivo, idempotente via batch nos dois dialetos) ──
    with op.batch_alter_table("clients", schema=None) as batch:
        # `sa.false()`/`sa.true()` compilam para `false`/`true` no PostgreSQL e
        # `0`/`1` no SQLite. `sa.text("0")` gera `BOOLEAN DEFAULT 0`, que o
        # PostgreSQL recusa ("default expression is of type integer").
        batch.add_column(sa.Column("is_vip", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("vip_since", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("vip_note", sa.String(length=500), nullable=True))
    op.create_index("ix_clients_is_vip", "clients", ["is_vip"], if_not_exists=True)

    # ── 2. Endereços alternativos ─────────────────────────────────────────
    op.create_table(
        "client_addresses",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=60), nullable=True),
        sa.Column("rua", sa.String(), nullable=False),
        sa.Column("numero", sa.String(), nullable=False),
        sa.Column("complemento", sa.String(), nullable=True),
        sa.Column("referencia", sa.String(), nullable=True),
        sa.Column("bairro", sa.String(), nullable=False),
        sa.Column("cidade", sa.String(), nullable=True),
        sa.Column("uf", sa.String(length=2), nullable=True),
        sa.Column("cep", sa.String(length=9), nullable=True),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_client_addresses_tenant_id", "client_addresses", ["tenant_id"])
    op.create_index("ix_client_addresses_client_id", "client_addresses", ["client_id"])
    op.create_index("ix_client_addresses_tenant_client", "client_addresses", ["tenant_id", "client_id"])

    # ── 3. Tags manuais ───────────────────────────────────────────────────
    op.create_table(
        "client_tags",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("nome", sa.String(length=60), nullable=False),
        sa.Column("nome_normalizado", sa.String(length=60), nullable=False),
        sa.Column("cor", sa.String(length=9), nullable=True),
        sa.Column("arquivada", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        # Duplicidade de nome dentro da MESMA empresa é impedida; entre empresas
        # diferentes é permitida (é o mesmo nome, com donos diferentes).
        sa.UniqueConstraint("tenant_id", "nome_normalizado", name="uq_client_tag_tenant_nome"),
    )
    op.create_index("ix_client_tags_tenant_id", "client_tags", ["tenant_id"])

    op.create_table(
        "client_tag_links",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("tag_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "client_id", "tag_id", name="uq_client_tag_link"),
    )
    op.create_index("ix_client_tag_links_tenant_id", "client_tag_links", ["tenant_id"])
    op.create_index("ix_client_tag_links_client_id", "client_tag_links", ["client_id"])
    op.create_index("ix_client_tag_links_tag_id", "client_tag_links", ["tag_id"])

    # ── 4. Histórico de VIP (append-only) ─────────────────────────────────
    op.create_table(
        "client_vip_history",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("de_vip", sa.Boolean(), nullable=False),
        sa.Column("para_vip", sa.Boolean(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("actor_user_id", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_client_vip_history_tenant_id", "client_vip_history", ["tenant_id"])
    op.create_index("ix_client_vip_history_client_id", "client_vip_history", ["client_id"])
    op.create_index("ix_client_vip_history_tenant_client", "client_vip_history", ["tenant_id", "client_id"])

    # ── 5. Preço por segmento ─────────────────────────────────────────────
    op.create_table(
        "product_segment_prices",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("product_codigo", sa.String(), nullable=False),
        sa.Column("segmento", sa.String(length=30), nullable=False),
        sa.Column("preco", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "product_codigo", "segmento", name="uq_product_segment_price"),
    )
    op.create_index("ix_product_segment_prices_tenant_id", "product_segment_prices", ["tenant_id"])
    op.create_index("ix_product_segment_prices_product_codigo", "product_segment_prices", ["product_codigo"])

    # ── 6. Backfill: endereço atual → endereço principal ──────────────────
    # Idempotente: só cria para clientes que ainda não têm nada na tabela nova.
    # `rua`/`bairro`/`numero` são NOT NULL em `clients`; valores vazios viram
    # "A definir" para não gravar string vazia na tabela nova.
    conn = op.get_bind()
    conn.execute(
        sa.text(
            """
            INSERT INTO client_addresses
                (tenant_id, client_id, label, rua, numero, complemento, referencia,
                 bairro, cidade, uf, cep, lat, lng, is_primary, ativo, created_at, updated_at)
            SELECT
                COALESCE(c.tenant_id, 'default'),
                c.id,
                'Principal',
                COALESCE(NULLIF(c.rua, ''), 'A definir'),
                COALESCE(NULLIF(c.numero, ''), 'S/N'),
                c.complemento,
                c.referencia,
                COALESCE(NULLIF(c.bairro, ''), 'A definir'),
                c.cidade,
                c.uf,
                c.cep,
                c.lat,
                c.lng,
                TRUE,
                TRUE,
                CURRENT_TIMESTAMP,
                CURRENT_TIMESTAMP
            FROM clients c
            WHERE NOT EXISTS (
                SELECT 1 FROM client_addresses a
                WHERE a.client_id = c.id
                  AND COALESCE(a.tenant_id, 'default') = COALESCE(c.tenant_id, 'default')
            )
            """
        )
    )


def downgrade() -> None:
    op.drop_index("ix_product_segment_prices_product_codigo", table_name="product_segment_prices")
    op.drop_index("ix_product_segment_prices_tenant_id", table_name="product_segment_prices")
    op.drop_table("product_segment_prices")

    op.drop_index("ix_client_vip_history_tenant_client", table_name="client_vip_history")
    op.drop_index("ix_client_vip_history_client_id", table_name="client_vip_history")
    op.drop_index("ix_client_vip_history_tenant_id", table_name="client_vip_history")
    op.drop_table("client_vip_history")

    op.drop_index("ix_client_tag_links_tag_id", table_name="client_tag_links")
    op.drop_index("ix_client_tag_links_client_id", table_name="client_tag_links")
    op.drop_index("ix_client_tag_links_tenant_id", table_name="client_tag_links")
    op.drop_table("client_tag_links")

    op.drop_index("ix_client_tags_tenant_id", table_name="client_tags")
    op.drop_table("client_tags")

    op.drop_index("ix_client_addresses_tenant_client", table_name="client_addresses")
    op.drop_index("ix_client_addresses_client_id", table_name="client_addresses")
    op.drop_index("ix_client_addresses_tenant_id", table_name="client_addresses")
    op.drop_table("client_addresses")

    op.drop_index("ix_clients_is_vip", table_name="clients")
    with op.batch_alter_table("clients", schema=None) as batch:
        batch.drop_column("vip_note")
        batch.drop_column("vip_since")
        batch.drop_column("is_vip")
