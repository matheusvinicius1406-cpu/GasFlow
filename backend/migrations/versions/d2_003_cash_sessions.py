"""cash_sessions — sessão de caixa (gaveta) com conferência cega (FASE 9)

Revision ID: d2_003
Revises: d2_002
Create Date: 2026-11-17

Cria a tabela `cash_sessions`, que materializa o conceito de "uma gaveta por
tenant, uma sessão OPEN por vez". Campos:

- opening_balance: fundo de abertura;
- expected_balance / counted_balance / difference: conferência cega no
  fechamento (`difference = counted_balance - expected_balance`);
- status: OPEN | CLOSED;
- opened_at / closed_at, opened_by / closed_by, opening_notes / closing_notes.

A diferença apurada no fechamento vira um movimento ADJUSTMENT no livro caixa
(`cash_movements`) para que o saldo passe a refletir o dinheiro real da gaveta;
o saldo não é zerado. A unicidade de "uma sessão OPEN por tenant" é garantida
pela regra de aplicação (`OpenCashSessionUseCase`) e acelerada pelo índice
`ix_cash_sessions_tenant_status`.

Aditiva e idempotente em bancos legados: `init_db()` (create_all) cria a mesma
tabela a partir do modelo; a cadeia versionada passa a gerenciá-la aqui.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d2_003"
down_revision: Union[str, Sequence[str], None] = "d2_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "cash_sessions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="OPEN"),
        sa.Column("opening_balance", sa.Numeric(10, 2), nullable=False),
        sa.Column("expected_balance", sa.Numeric(10, 2), nullable=True),
        sa.Column("counted_balance", sa.Numeric(10, 2), nullable=True),
        sa.Column("difference", sa.Numeric(10, 2), nullable=True),
        sa.Column("opened_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("opened_by", sa.String(), nullable=True),
        sa.Column("closed_by", sa.String(), nullable=True),
        sa.Column("opening_notes", sa.Text(), nullable=True),
        sa.Column("closing_notes", sa.Text(), nullable=True),
    )
    op.create_index("ix_cash_sessions_tenant_id", "cash_sessions", ["tenant_id"])
    op.create_index("ix_cash_sessions_id", "cash_sessions", ["id"])
    op.create_index("ix_cash_sessions_tenant_status", "cash_sessions", ["tenant_id", "status"])
    op.create_index("ix_cash_sessions_opened", "cash_sessions", ["opened_at"])


def downgrade() -> None:
    op.drop_index("ix_cash_sessions_opened", table_name="cash_sessions")
    op.drop_index("ix_cash_sessions_tenant_status", table_name="cash_sessions")
    op.drop_index("ix_cash_sessions_id", table_name="cash_sessions")
    op.drop_index("ix_cash_sessions_tenant_id", table_name="cash_sessions")
    op.drop_table("cash_sessions")