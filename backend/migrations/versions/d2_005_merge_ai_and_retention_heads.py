"""merge heads — GasFlow AI + retenção do WhatsApp

A linha de IA terminou em `c3d4e5f6a7b8` (merge de IA + caixa) e a linha de
retenção do WhatsApp terminou em `d2_004`. Como as duas avançaram em paralelo,
o repositório ficou com dois heads e `alembic upgrade head` (bootstrap de banco
novo e upgrade do exe desktop) falhava com `Multiple head revisions`.

Revisão vazia por natureza: não cria, altera nem remove tabela. Serve para uma
instalação que já aplicou qualquer um dos lados avançar para o head único.

Revision ID: d2_005
Revises: c3d4e5f6a7b8, d2_004
Create Date: 2026-12-09
"""

from typing import Union

revision: str = "d2_005"
down_revision: Union[str, tuple[str, ...], None] = ("c3d4e5f6a7b8", "d2_004")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
