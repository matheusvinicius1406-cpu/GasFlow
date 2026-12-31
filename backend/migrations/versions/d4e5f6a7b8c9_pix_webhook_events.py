"""Inbox idempotente de webhooks PIX (pix_webhook_events).

Revision ID: d4e5f6a7b8c9
Revises: b8e1f2a3c4d5
Create Date: 2026-12-31

- Cria ``pix_webhook_events`` com ``event_id`` único para idempotência
  persistente de webhooks PIX entre workers/replicas.
- Migração aditiva e reversível: não altera tabelas existentes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "b8e1f2a3c4d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pix_webhook_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("txid", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("payment_id", sa.String(length=36), nullable=True),
        sa.Column("tenant_id", sa.String(length=64), nullable=True),
        sa.Column("payload_hash", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("outcome", sa.String(length=40), nullable=False, server_default="PROCESSED"),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("event_id", name="uq_pix_webhook_event_id"),
    )
    op.create_index("ix_pix_webhook_event_txid", "pix_webhook_events", ["txid"])


def downgrade() -> None:
    op.drop_index("ix_pix_webhook_event_txid", table_name="pix_webhook_events")
    op.drop_table("pix_webhook_events")
