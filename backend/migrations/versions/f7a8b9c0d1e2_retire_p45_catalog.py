"""Catálogo: aposentadoria lógica do P45 (não destrutiva, auditável).

Revision ID: f7a8b9c0d1e2
Revises: c4d5e6f7a8b9
Create Date: 2026-12-28

- Marca ``products.ativo = False`` apenas nos produtos que casam com o termo
  obrigatório P45 (código/nome/tipo, token exato — P450 não é afetado).
- Preserva linha, PK, código 000003, preço, estoque, movimentações, pedidos e
  qualquer outro histórico.
- Grava auditoria em ``auth_audit_log`` e marcador ``p45_retirement_v1`` em
  ``system_settings`` (idempotente).
- Aborta explicitamente se o schema obrigatório estiver ausente.
- Rollback reativa apenas as linhas desativadas por este lote, sem tocar no
  histórico/auditoria.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.infrastructure.database.p45_retirement import (
    retire_p45_products,
    rollback_p45_products,
)

revision: str = "f7a8b9c0d1e2"
down_revision: Union[str, None] = "c4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    retire_p45_products(bind, source="alembic:f7a8b9c0d1e2")


def downgrade() -> None:
    bind = op.get_bind()
    rollback_p45_products(bind, source="alembic:f7a8b9c0d1e2")
