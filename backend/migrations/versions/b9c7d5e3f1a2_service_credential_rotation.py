"""service_credentials — janela controlada de rotação

A rotação até aqui trocava o hash e invalidava a chave anterior na hora. Sem
janela de transição, rotacionar exige parar o agente ou aceitar 401 até o
Desktop receber a chave nova. As colunas abaixo guardam o hash ANTERIOR e o
instante em que ele deixa de valer:

- `previous_key_hash`       — hash da chave substituída (nunca a chave);
- `previous_key_expires_at` — fim da janela; `NULL` = sem grace (o valor
  anterior já não vale, que é o comportamento fail-closed de sempre).

A janela é curta e explícita (`grace_minutes` na rotação). Passado o prazo, o
hash anterior deixa de autenticar mesmo que ninguém o limpe, porque a
resolução compara `previous_key_expires_at > now`.

Revision ID: b9c7d5e3f1a2
Revises: a8b6c4d2e9f7
Create Date: 2026-11-09
"""

from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = "b9c7d5e3f1a2"
down_revision: Union[str, None] = "a8b6c4d2e9f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "service_credentials",
        sa.Column("previous_key_hash", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "service_credentials",
        sa.Column("previous_key_expires_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("service_credentials", "previous_key_expires_at")
    op.drop_column("service_credentials", "previous_key_hash")
