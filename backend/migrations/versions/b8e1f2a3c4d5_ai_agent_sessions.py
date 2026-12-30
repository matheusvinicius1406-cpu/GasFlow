"""Sessões do orquestrador de IA persistidas por tenant/usuário/conversa.

Revision ID: b8e1f2a3c4d5
Revises: f7a8b9c0d1e2
Create Date: 2026-12-30

- Cria ``ai_agent_sessions`` com chave única
  ``(tenant_id, user_id, conversation_id)`` para isolar o estado da conversa
  entre tenants, usuários e workers.
- Migração aditiva e reversível: não altera tabelas existentes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b8e1f2a3c4d5"
down_revision: Union[str, None] = "f7a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_agent_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("conversation_id", sa.String(length=80), nullable=False),
        sa.Column("state_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "user_id", "conversation_id",
            name="uq_ai_agent_session_scope",
        ),
    )
    op.create_index("ix_ai_agent_sessions_tenant_id", "ai_agent_sessions", ["tenant_id"])
    op.create_index("ix_ai_agent_sessions_user_id", "ai_agent_sessions", ["user_id"])
    op.create_index("ix_ai_agent_sessions_conversation_id", "ai_agent_sessions", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_ai_agent_sessions_conversation_id", table_name="ai_agent_sessions")
    op.drop_index("ix_ai_agent_sessions_user_id", table_name="ai_agent_sessions")
    op.drop_index("ix_ai_agent_sessions_tenant_id", table_name="ai_agent_sessions")
    op.drop_table("ai_agent_sessions")
