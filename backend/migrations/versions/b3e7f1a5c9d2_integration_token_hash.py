"""integrations: token de importação só em hash (SHA-256) + prefixo

Revision ID: b3e7f1a5c9d2
Revises: a9d4e2f7c1b0
Create Date: 2026-12-21

O token de importação (`X-Integration-Token`, canal público do agente) era
armazenado em texto claro e devolvido pela API. Agora:
- `import_token_hash`: SHA-256 (hex) do token, único; o /integrations/import
  compara o hash em tempo constante.
- `import_token_prefix`: 10 primeiros caracteres, apenas para identificação
  na tela.
- a coluna `import_token` é removida.

Backfill: cada token existente é transformado em hash/prefixo antes da coluna
antiga ser removida — agentes já configurados continuam funcionando.

Downgrade: restaura a coluna `import_token` com tokens NOVOS aleatórios
(o hash é irreversível; não é possível recuperar o valor original). Os
agentes precisam ser reconfigurados após um downgrade.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import hashlib
import secrets


revision: str = "b3e7f1a5c9d2"
down_revision: Union[str, None] = "a9d4e2f7c1b0"
branch_labels: Union[str, "Sequence[str]", None] = None
depends_on: Union[str, "Sequence[str]", None] = None


def upgrade() -> None:
    with op.batch_alter_table("integrations") as batch_op:
        batch_op.add_column(sa.Column("import_token_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("import_token_prefix", sa.String(length=16), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, import_token FROM integrations")).fetchall()
    for row in rows:
        token = (row[1] or "").strip()
        if not token:
            # Registro legado sem token utilizável: gera um valor aleatório só
            # para o hash ficar único; o agente precisa rotacionar depois.
            token = secrets.token_urlsafe(32)
        conn.execute(
            sa.text(
                "UPDATE integrations SET import_token_hash = :h, import_token_prefix = :p WHERE id = :i"
            ),
            {
                "h": hashlib.sha256(token.encode("utf-8")).hexdigest(),
                "p": token[:10],
                "i": row[0],
            },
        )

    with op.batch_alter_table("integrations") as batch_op:
        batch_op.alter_column(
            "import_token_hash", existing_type=sa.String(length=64), nullable=False
        )
        batch_op.alter_column(
            "import_token_prefix", existing_type=sa.String(length=16), nullable=False
        )
        batch_op.drop_column("import_token")
        batch_op.create_index(
            "ix_integrations_import_token_hash", ["import_token_hash"], unique=True
        )


def downgrade() -> None:
    with op.batch_alter_table("integrations") as batch_op:
        batch_op.add_column(sa.Column("import_token", sa.String(length=64), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id FROM integrations")).fetchall()
    for row in rows:
        conn.execute(
            sa.text("UPDATE integrations SET import_token = :t WHERE id = :i"),
            {"t": secrets.token_urlsafe(32), "i": row[0]},
        )

    with op.batch_alter_table("integrations") as batch_op:
        batch_op.drop_index("ix_integrations_import_token_hash")
        batch_op.drop_column("import_token_hash")
        batch_op.drop_column("import_token_prefix")
        batch_op.alter_column(
            "import_token", existing_type=sa.String(length=64), nullable=False
        )
        batch_op.create_unique_constraint("uq_integrations_import_token", ["import_token"])
