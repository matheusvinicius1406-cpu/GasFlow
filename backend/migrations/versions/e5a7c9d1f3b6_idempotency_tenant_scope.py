"""idempotency_keys — unicidade escopada por tenant (P1 §12)

Problema
--------
`idempotency_keys` tinha `UniqueConstraint("key")` e o repositório consultava
`exists(key)` sem tenant. Dois efeitos reais:

1. **Interferência entre empresas.** Se a empresa A já tivesse processado a
   chave `abc`, a ação repetida pela empresa B com a mesma chave era tratada
   como replay: o app do entregador recebia sucesso e a entrega não acontecia.
   É falha silenciosa — o pior tipo, porque o operador acha que está registrado.
2. **Registro no tenant errado.** `record()` era chamado sem `tenant_id`, então
   tudo ia para `default`.

Correção
--------
A unicidade passa a ser `(tenant_id, key)`. A migração é aditiva no sentido que
importa: nenhuma linha é apagada e nenhum dado muda de tenant. As linhas
existentes estão todas em `default` com chaves únicas, logo continuam válidas
sob a nova restrição.

Revision ID: e5a7c9d1f3b6
Revises: c9e1f3b5d7a8
Create Date: 2026-11-06
"""

from alembic import op
from typing import Union


revision: str = "e5a7c9d1f3b6"
down_revision: Union[str, None] = "c9e1f3b5d7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `batch_alter_table` funciona nos dois dialetos: no SQLite a tabela é
    # recriada com a nova restrição (dados preservados); no PostgreSQL é um
    # ALTER TABLE comum.
    with op.batch_alter_table("idempotency_keys", schema=None) as batch:
        batch.drop_constraint("uq_idempotency_key", type_="unique")
        batch.create_unique_constraint("uq_idempotency_tenant_key", ["tenant_id", "key"])

    op.create_index(
        "ix_idempotency_tenant_key",
        "idempotency_keys",
        ["tenant_id", "key"],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_idempotency_tenant_key", table_name="idempotency_keys")
    with op.batch_alter_table("idempotency_keys", schema=None) as batch:
        batch.drop_constraint("uq_idempotency_tenant_key", type_="unique")
        batch.create_unique_constraint("uq_idempotency_key", ["key"])
