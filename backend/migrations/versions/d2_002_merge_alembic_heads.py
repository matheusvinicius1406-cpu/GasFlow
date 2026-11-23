"""merge heads: service_credential_rotation + auth QR challenges

Revision ID: d2_002
Revises: b9c7d5e3f1a2, d2_001
Create Date: 2026-11-11

Contexto (M2 / B16)
-------------------
Em 11/11/2026 a árvore Alembic tinha dois heads:

* ``b9c7d5e3f1a2`` — fim da cadeia principal (service credential rotation);
* ``d2_001``        — segundo filho de ``f3a9c1e7d204`` que cria
  ``auth_qr_challenges`` para a vinculação QR Code do Driver App.

Os dois ramos alteram objetos **disjuntos**: ``d2_001`` só cria a tabela
``auth_qr_challenges`` (+ índices/constraints próprios); o ramo principal
trata de credenciais de serviço, financeiro, relatórios etc. Não há
dependência lógica entre eles, e nenhum dos dois foi aplicado em banco
real. A resolução correta é uma **migração de merge**, preservando os
dois IDs e as duas funções ``upgrade``/``downgrade`` originais.

Esta migração não altera schema: apenas une os dois ramos em um único head.
"""

from typing import Sequence, Union

revision: str = "d2_002"
down_revision: Union[str, Sequence[str], None] = ("b9c7d5e3f1a2", "d2_001")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Merge puro — nenhuma alteração de schema."""


def downgrade() -> None:
    """Desfaz apenas o merge, restaurando os dois heads originais."""
