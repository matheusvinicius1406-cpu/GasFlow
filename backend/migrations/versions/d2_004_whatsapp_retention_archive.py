"""whatsapp retention — arquivo reversível de mensagens (P0 proteção de dados)

Revision ID: d2_004
Revises: d2_003
Create Date: 2026-12-08

A limpeza de conversas encerradas precisa ser **reversível e auditável**.
Esta migration cria `whatsapp_message_archive` (cópia íntegra da mensagem
antes da remoção, com lote e motivo) e adiciona
`whatsapp_conversations.retention_purged_at`, que torna a limpeza
idempotente.

Aditiva: nenhuma coluna/tabela existente é alterada de forma destrutiva e
o downgrade apenas remove o que esta migration criou.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d2_004"
down_revision: Union[str, Sequence[str], None] = "d2_003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_message_archive",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.String(100), nullable=False, server_default="default"),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("provider_message_id", sa.String(200), nullable=True),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("sender", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("message_type", sa.String(20), nullable=True),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("message_created_at", sa.DateTime(), nullable=True),
        sa.Column("archived_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("batch_id", sa.String(36), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False, server_default=""),
    )
    op.create_index("ix_wa_archive_tenant", "whatsapp_message_archive", ["tenant_id"])
    op.create_index("ix_wa_archive_conversation", "whatsapp_message_archive", ["conversation_id"])
    op.create_index("ix_wa_archive_batch", "whatsapp_message_archive", ["batch_id"])
    op.add_column(
        "whatsapp_conversations",
        sa.Column("retention_purged_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("whatsapp_conversations", "retention_purged_at")
    op.drop_index("ix_wa_archive_batch", table_name="whatsapp_message_archive")
    op.drop_index("ix_wa_archive_conversation", table_name="whatsapp_message_archive")
    op.drop_index("ix_wa_archive_tenant", table_name="whatsapp_message_archive")
    op.drop_table("whatsapp_message_archive")
