"""ai_tool_executions + ai_actions — ferramentas e aprovações (Fase 2)

- `ai_tool_executions`: uma linha por tentativa de ferramenta (nome, risco,
  status, latência, hash dos argumentos e resumo do resultado — nunca conteúdo).
- `ai_actions`: propostas que exigem aprovação humana, com estado, prazo,
  aprovador e hash dos argumentos para revalidar antes de executar.

Aditiva. Não altera tabelas existentes nem duplica entidades de negócio.

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-03
"""

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a8"
down_revision: Union[str, None] = "a1b2c3d4e5f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_tool_executions",
        sa.Column("tenant_id", sa.String(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("tool_name", sa.String(length=80), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("risk_level", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("arguments_hash", sa.String(length=64), nullable=True),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_ai_tool_executions_tenant_id", "ai_tool_executions", ["tenant_id"])
    op.create_index("ix_ai_tool_executions_user_id", "ai_tool_executions", ["user_id"])
    op.create_index("ix_ai_tool_executions_tool_name", "ai_tool_executions", ["tool_name"])
    op.create_index("ix_ai_tool_executions_status", "ai_tool_executions", ["status"])
    op.create_index("ix_ai_tool_executions_created_at", "ai_tool_executions", ["created_at"])
    op.create_index("ix_ai_tool_executions_idempotency_key", "ai_tool_executions", ["idempotency_key"])

    op.create_table(
        "ai_actions",
        sa.Column("tenant_id", sa.String(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("tool_name", sa.String(length=80), nullable=False),
        sa.Column("risk_level", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("arguments_json", sa.Text(), nullable=True),
        sa.Column("arguments_hash", sa.String(length=64), nullable=True),
        sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("rejected_by", sa.String(length=64), nullable=True),
        sa.Column("rejected_at", sa.DateTime(), nullable=True),
        sa.Column("executed_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_actions_tenant_id", "ai_actions", ["tenant_id"])
    op.create_index("ix_ai_actions_user_id", "ai_actions", ["user_id"])
    op.create_index("ix_ai_actions_tool_name", "ai_actions", ["tool_name"])
    op.create_index("ix_ai_actions_status", "ai_actions", ["status"])


def downgrade() -> None:
    op.drop_index("ix_ai_actions_status", table_name="ai_actions")
    op.drop_index("ix_ai_actions_tool_name", table_name="ai_actions")
    op.drop_index("ix_ai_actions_user_id", table_name="ai_actions")
    op.drop_index("ix_ai_actions_tenant_id", table_name="ai_actions")
    op.drop_table("ai_actions")

    op.drop_index("ix_ai_tool_executions_idempotency_key", table_name="ai_tool_executions")
    op.drop_index("ix_ai_tool_executions_created_at", table_name="ai_tool_executions")
    op.drop_index("ix_ai_tool_executions_status", table_name="ai_tool_executions")
    op.drop_index("ix_ai_tool_executions_tool_name", table_name="ai_tool_executions")
    op.drop_index("ix_ai_tool_executions_user_id", table_name="ai_tool_executions")
    op.drop_index("ix_ai_tool_executions_tenant_id", table_name="ai_tool_executions")
    op.drop_table("ai_tool_executions")
