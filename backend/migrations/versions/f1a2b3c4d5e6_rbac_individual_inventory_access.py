"""RBAC: acesso a estoque por override individual (sem herança de papel)

Revision ID: f1a2b3c4d5e6
Revises: d7f3b5a9c1e2
Create Date: 2026-12-23

- Novas permissões no catálogo: `inventory.conference`, `inventory.return_inspect`.
- Remove grants herdados de `inventory.*` dos papéis não-admin (MANAGER,
  OPERATOR, VIEWER, DRIVER, CUSTOMER). O acesso a estoque de funcionário passa a
  exigir `user_permissions_override` individual (granted=True).
- Admin continua com `admin.*`.
- Idempotente. Downgrade restaura os grants padrão anteriores.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "d7f3b5a9c1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    from app.infrastructure.database.rbac_seed import ROLE_MATRIX, seed_rbac

    seed_rbac(bind)

    # Remove heranças de estoque de papéis não-admin que não estejam na matriz
    # nova (o seed já remove; este DELETE cobre bancos onde o seed rodou antes
    # de a matriz ser corrigida e garante idempotência).
    for role_name in ("MANAGER", "OPERATOR", "VIEWER", "DRIVER", "CUSTOMER"):
        desired = [c for c in ROLE_MATRIX.get(role_name, []) if c.startswith("inventory.")]
        role_row = bind.execute(
            sa.text("SELECT id FROM auth_roles WHERE name = :name"), {"name": role_name}
        ).fetchone()
        if role_row is None:
            continue
        if desired:
            placeholders = ", ".join(f":p{i}" for i in range(len(desired)))
            bind.execute(
                sa.text(
                    "DELETE FROM role_permissions WHERE role_id = :rid "
                    "AND permission_id IN (SELECT id FROM permissions WHERE code LIKE 'inventory.%') "
                    f"AND permission_id NOT IN (SELECT id FROM permissions WHERE code IN ({placeholders}))"
                ),
                {"rid": role_row.id, **{f"p{i}": c for i, c in enumerate(desired)}},
            )
        else:
            bind.execute(
                sa.text(
                    "DELETE FROM role_permissions WHERE role_id = :rid "
                    "AND permission_id IN (SELECT id FROM permissions WHERE code LIKE 'inventory.%')"
                ),
                {"rid": role_row.id},
            )


def downgrade() -> None:
    bind = op.get_bind()
    restore = {
        "MANAGER": ["inventory.*"],
        "OPERATOR": ["inventory.read"],
        "VIEWER": ["inventory.read"],
    }
    for role_name, codes in restore.items():
        role_row = bind.execute(
            sa.text("SELECT id FROM auth_roles WHERE name = :name"), {"name": role_name}
        ).fetchone()
        if role_row is None:
            continue
        for code in codes:
            perm_row = bind.execute(
                sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
            ).fetchone()
            if perm_row is None:
                continue
            bind.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "VALUES (:rid, :pid) ON CONFLICT DO NOTHING"
                ),
                {"rid": role_row.id, "pid": perm_row.id},
            )
