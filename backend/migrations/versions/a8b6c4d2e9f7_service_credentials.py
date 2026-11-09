"""service_credentials — identidades de serviço internas (print, relay)

Por que
-------
`084e0e7` passou a exigir conta+chave em `whatsapp_accounts` para as rotas de
serviço. Isso é correto para o gateway WhatsApp, mas os demais serviços
internos não são WhatsApp:

- o agente de impressão do Desktop herdava a credencial do WhatsApp e, com a
  mudança, passou a receber 401 (regressão real);
- o relay de localização aceitava a chave GLOBAL e o `tenant_id` vindo do
  corpo — o cliente escolhia a empresa.

Cada serviço ganha credencial própria, com tenant registrado no servidor e
escopo explícito (menor privilégio). A tabela é **aditiva**: cria apenas a
tabela e seus índices; nenhuma coluna, tabela ou dado existente é alterado, e
`downgrade` só remove o que esta revisão criou.

O seed das credenciais NÃO acontece aqui (por design): o boot registra as
credenciais a partir de `PRINTER_SERVICE_KEY`/`RELAY_SERVICE_KEY` de forma
idempotente, então o mesmo caminho serve para Alembic e `create_all`, e umachave ausente simplesmente não cria credencial (fail-closed).

Revision ID: a8b6c4d2e9f7
Revises: e5a7c9d1f3b6
Create Date: 2026-11-09
"""

from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = "a8b6c4d2e9f7"
down_revision: Union[str, None] = "e5a7c9d1f3b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_credentials",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("scopes", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("key_hash", sa.String(length=128), nullable=False),
        sa.Column("key_prefix", sa.String(length=12), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_service_credentials_id", "service_credentials", ["id"], unique=False)
    op.create_index("ix_service_credentials_name", "service_credentials", ["name"], unique=True)
    op.create_index("ix_service_credentials_tenant_id", "service_credentials", ["tenant_id"], unique=False)
    op.create_index("ix_service_credentials_key_hash", "service_credentials", ["key_hash"], unique=True)
    op.create_index("ix_service_cred_tenant_status", "service_credentials", ["tenant_id", "status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_service_cred_tenant_status", table_name="service_credentials")
    op.drop_index("ix_service_credentials_key_hash", table_name="service_credentials")
    op.drop_index("ix_service_credentials_tenant_id", table_name="service_credentials")
    op.drop_index("ix_service_credentials_name", table_name="service_credentials")
    op.drop_index("ix_service_credentials_id", table_name="service_credentials")
    op.drop_table("service_credentials")
