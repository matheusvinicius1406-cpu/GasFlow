"""reparo da retenção do WhatsApp (d2_004) em banco carimbado sem DDL

Revision ID: d2_006
Revises: d2_005
Create Date: 2026-12-10

Achado em produção (Home Server, 2026-12-10): `alembic_version` já dizia
`d2_004`, mas nada do que a migration criou existia — sem
`whatsapp_message_archive`, sem os três índices e sem
`whatsapp_conversations.retention_purged_at`. Como o model já lê a coluna, a
lista de conversas do WhatsApp devolvia HTTP 500
(`UndefinedColumn: retention_purged_at`).

A causa é um carimbo sem execução (banco marcado como migrado sem aplicar o
DDL). Reexecutar `d2_004` não é opção — o carimbo impede. Esta migration aplica
o MESMO DDL de forma **idempotente**: confere o catálogo antes de cada passo,
então serve tanto para banco novo (onde `d2_004` já rodou e nada acontece aqui)
quanto para banco carimbado errado (onde o que falta é criado).

Não remove nem altera nada existente: `downgrade` é no-op de propósito, porque
derrubar tabela/coluna de retenção perderia histórico.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d2_006"
down_revision: Union[str, Sequence[str], None] = "d2_005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ARCHIVE_TABLE = "whatsapp_message_archive"
_INDEXES = (
    ("ix_wa_archive_tenant", ["tenant_id"]),
    ("ix_wa_archive_conversation", ["conversation_id"]),
    ("ix_wa_archive_batch", ["batch_id"]),
)


def _create_archive_table() -> None:
    op.create_table(
        _ARCHIVE_TABLE,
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


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _ARCHIVE_TABLE not in set(inspector.get_table_names()):
        _create_archive_table()

    existing_indexes = {index["name"] for index in inspector.get_indexes(_ARCHIVE_TABLE)}
    for name, columns in _INDEXES:
        if name not in existing_indexes:
            op.create_index(name, _ARCHIVE_TABLE, columns)

    conversation_columns = {
        column["name"] for column in inspector.get_columns("whatsapp_conversations")
    }
    if "retention_purged_at" not in conversation_columns:
        op.add_column(
            "whatsapp_conversations",
            sa.Column("retention_purged_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    # Reparo não destrutivo: desfazer removeria histórico de retenção.
    pass
