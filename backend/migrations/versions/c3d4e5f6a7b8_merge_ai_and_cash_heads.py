"""merge heads — GasFlow AI + cash sessions

A linha de IA (a1b2c3d4e5f7 → b2c3d4e5f6a8) e a linha de caixa
(d2_001 → d2_002 → d2_003) nasceram ambas de b9c7d5e3f1a2, deixando o
repositório com dois heads. Sem este merge, `alembic upgrade head` e o
bootstrap de banco novo falham com `Multiple head revisions`.

Revisão vazia por natureza: não cria, altera nem remove tabela. Também serve
para uma instalação que já aplicou qualquer um dos dois lados avançar para o
head único.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a8, d2_003
Create Date: 2026-12-04
"""

from typing import Union

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, tuple[str, ...], None] = ("b2c3d4e5f6a8", "d2_003")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
