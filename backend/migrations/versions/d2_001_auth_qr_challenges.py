"""auth_qr_challenges table for QR Code device binding

Revision ID: d2_001
Revises: f3a9c1e7d204
Create Date: 2026-11-10
"""

from alembic import op
import sqlalchemy as sa
from typing import Union


revision: str = "d2_001"
down_revision: Union[str, None] = "f3a9c1e7d204"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_qr_challenges",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("challenge_id", sa.String(36), nullable=False),
        sa.Column("code_hash", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(100), nullable=False),
        sa.Column("driver_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(), nullable=True),
        sa.Column("consumed_by_session_id", sa.String(36), nullable=True),
        sa.Column("device_name", sa.String(200), nullable=True),
        sa.Column("app_installation_id", sa.String(100), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("code_hash", name="uq_auth_qr_challenge_hash"),
        sa.UniqueConstraint("challenge_id", name="uq_auth_qr_challenge_id"),
        sa.Index("ix_auth_qr_challenge_tenant", "tenant_id"),
        sa.Index("ix_auth_qr_challenge_driver", "driver_id"),
        sa.Index("ix_auth_qr_challenge_status", "status"),
        sa.Index("ix_auth_qr_challenge_expires", "expires_at"),
    )


def downgrade() -> None:
    op.drop_index("ix_auth_qr_challenge_expires", table_name="auth_qr_challenges")
    op.drop_index("ix_auth_qr_challenge_status", table_name="auth_qr_challenges")
    op.drop_index("ix_auth_qr_challenge_driver", table_name="auth_qr_challenges")
    op.drop_index("ix_auth_qr_challenge_tenant", table_name="auth_qr_challenges")
    op.drop_table("auth_qr_challenges")