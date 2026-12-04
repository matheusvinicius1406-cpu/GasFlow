"""ai_usage_events — registro de consumo do GasFlow AI (Fase 1)

Cada tentativa de chamada aos modelos gratuitos vira uma linha. Serve para:

- aplicar cotas diárias global/por usuário e o limite por minuto no banco
  (vale entre workers, não só no processo);
- auditar modelo pedido x modelo respondido, tokens e latência;
- detectar custo inesperado (`status=error`, `error_code=AI_PAID_USAGE_DETECTED`).

Não guarda prompt, resposta nem qualquer conteúdo de cliente.

Revision ID: a1b2c3d4e5f7
Revises: b9c7d5e3f1a2
Create Date: 2026-12-03

Obs.: o repositório já tinha múltiplos heads antes desta migração
(d2_001/d2_003 e b9c7d5e3f1a2). Esta revisão encadeia no head mais recente da
linha principal para não reescrever a cadeia existente.
"""

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f7"
down_revision: Union[str, None] = "b9c7d5e3f1a2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_usage_events",
        sa.Column("tenant_id", sa.String(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("module", sa.String(length=50), nullable=True),
        sa.Column("task_kind", sa.String(length=40), nullable=True),
        sa.Column("requested_model", sa.String(length=120), nullable=True),
        sa.Column("response_model", sa.String(length=120), nullable=True),
        sa.Column("provider", sa.String(length=30), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="success"),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("redacted_kinds", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_usage_events_tenant_id", "ai_usage_events", ["tenant_id"])
    op.create_index("ix_ai_usage_events_user_id", "ai_usage_events", ["user_id"])
    op.create_index("ix_ai_usage_events_status", "ai_usage_events", ["status"])
    op.create_index("ix_ai_usage_events_created_at", "ai_usage_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_usage_events_created_at", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_events_status", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_events_user_id", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_events_tenant_id", table_name="ai_usage_events")
    op.drop_table("ai_usage_events")
