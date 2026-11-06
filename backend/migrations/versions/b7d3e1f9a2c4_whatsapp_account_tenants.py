"""whatsapp_accounts — associação autoritativa conta → tenant (P0 multiempresa)

Por que esta tabela existe
--------------------------
O gateway WhatsApp autenticava em `POST /whatsapp/incoming` e
`POST /whatsapp/contacts/sync-batch` com **uma** chave global
(`WHATSAPP_SERVICE_KEY`), e `dependencies.py` traduzia essa chave em um
`TenantContext` fixo com `tenant_id="default"`. Consequência: em qualquer deploy
com mais de uma empresa, contatos e conversas de todas elas eram gravados no CRM
do tenant de bootstrap — vazamento cruzado silencioso.

A correção exige uma fonte de verdade para "de quem é esta conta". Ela vive no
banco (`whatsapp_accounts`), porque tenant é um conceito que só o backend tem.
`account_id` é único globalmente: uma sessão do gateway pertence a exatamente um
tenant, então a resolução conta → tenant nunca é ambígua.

Migração do deploy existente (Marcos Gás)
-----------------------------------------
A instalação atual tem **uma** chave compartilhada e nenhuma noção de tenant.
Para não quebrá-la, esta migração faz o **mapeamento explícito** da(s) conta(s)
legada(s) para o tenant de bootstrap:

- `WHATSAPP_LEGACY_ACCOUNTS` (default `primary,secondary`) — conta(s) a mapear.
- `WHATSAPP_LEGACY_TENANT_ID` (default `default`) — tenant proprietário.
- a credencial inicial é o **hash** de `WHATSAPP_SERVICE_KEY`/`MARCOS_GAS_API_KEY`
  do ambiente no momento da migração.

Isto é um mapeamento registrado em banco, não um fallback em código: se a chave
não estiver no ambiente, as linhas são criadas com um hash-sentinela que **nunca**
autentica, e o operador precisa rotacionar a credencial
(`python -m scripts.whatsapp_accounts rotate <account_id>`). Não existe caminho
que aceite uma conta sem linha nesta tabela, nem que derive `tenant_id="default"`
fora deste mapeamento.

Revision ID: b7d3e1f9a2c4
Revises: a4b5c6d7e8f9
Create Date: 2026-11-06
"""

from alembic import op
import sqlalchemy as sa
from typing import Union
import hashlib
import os


revision: str = "b7d3e1f9a2c4"
down_revision: Union[str, None] = "a4b5c6d7e8f9"
branch_labels = None
depends_on = None


#: Hash que não corresponde a nenhuma chave plausível (SHA-256 tem 64 hex).
#: `verify_service_key` compara com o hash calculado da chave apresentada, então
#: este valor nunca autentica — a conta existe, mas nasce sem credencial válida.
_UNUSABLE_HASH = "!"


def _legacy_service_key() -> str:
    return os.getenv("WHATSAPP_SERVICE_KEY") or os.getenv("MARCOS_GAS_API_KEY") or ""


def _legacy_account_ids() -> list[str]:
    raw = os.getenv("WHATSAPP_LEGACY_ACCOUNTS", "primary,secondary")
    return [a.strip() for a in raw.split(",") if a.strip()]


def upgrade() -> None:
    op.create_table(
        "whatsapp_accounts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("account_id", sa.String(length=50), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="ACTIVE"),
        sa.Column("phone_number", sa.String(length=20), nullable=True),
        sa.Column("key_hash", sa.String(length=128), nullable=False),
        sa.Column("key_prefix", sa.String(length=12), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        # Unicidade GLOBAL (não por tenant): a resolução conta → tenant precisa
        # ser inequívoca. Duas empresas com o mesmo account_id é exatamente o
        # cenário que esta tabela existe para tornar impossível.
        sa.UniqueConstraint("account_id", name="uq_wa_account_account_id"),
    )
    op.create_index("ix_whatsapp_accounts_tenant_id", "whatsapp_accounts", ["tenant_id"])
    op.create_index("ix_whatsapp_accounts_account_id", "whatsapp_accounts", ["account_id"])
    op.create_index("ix_wa_account_tenant_status", "whatsapp_accounts", ["tenant_id", "status"])

    # ── Mapeamento explícito da instalação legada ──────────────────────────
    key = _legacy_service_key()
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest() if key else _UNUSABLE_HASH
    key_prefix = key[:12] if key else None
    tenant_id = os.getenv("WHATSAPP_LEGACY_TENANT_ID", "default")

    accounts_table = sa.table(
        "whatsapp_accounts",
        sa.column("tenant_id", sa.String),
        sa.column("account_id", sa.String),
        sa.column("label", sa.String),
        sa.column("status", sa.String),
        sa.column("key_hash", sa.String),
        sa.column("key_prefix", sa.String),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )

    rows = []
    for account_id in _legacy_account_ids():
        rows.append(
            {
                "tenant_id": tenant_id,
                "account_id": account_id,
                "label": "Conta legada (migração P0 multiempresa)",
                "status": "ACTIVE",
                "key_hash": key_hash,
                "key_prefix": key_prefix,
                "created_at": None,
                "updated_at": None,
            }
        )
    if rows:
        op.bulk_insert(accounts_table, rows)


def downgrade() -> None:
    op.drop_index("ix_wa_account_tenant_status", table_name="whatsapp_accounts")
    op.drop_index("ix_whatsapp_accounts_account_id", table_name="whatsapp_accounts")
    op.drop_index("ix_whatsapp_accounts_tenant_id", table_name="whatsapp_accounts")
    op.drop_table("whatsapp_accounts")
