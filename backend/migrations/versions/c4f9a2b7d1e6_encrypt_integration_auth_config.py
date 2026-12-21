"""integrations: cifra em repouso de auth_config (AES-256-GCM)

Revision ID: c4f9a2b7d1e6
Revises: b3e7f1a5c9d2
Create Date: 2026-12-21

As credenciais do site da revenda (`auth_config`) eram JSON em texto claro.
Agora são persistidas como `enc:v1:<key_id>:<base64url>` (ver
`app/core/credential_cipher.py`).

- A chave vem de `INTEGRATION_AUTH_CONFIG_KEY` (base64 de 32 bytes), nunca do
  banco nem do Git. Chaves anteriores para rotação podem ficar em
  `INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS`.
- Backfill: cada `auth_config` legado em texto claro é cifrado. Valores já
  cifrados são ignorados (migration idempotente).
- Se existir algum registro legado e a chave não estiver configurada, a
  migration falha alto (não grava credencial em claro nem perde dado).
- Downgrade: decifra os valores de volta para dict usando o keyring
  configurado; se a chave necessária não estiver disponível, falha alto.
"""

import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.credential_cipher import (
    CredentialCipherError,
    decrypt_auth_config,
    encrypt_auth_config,
    is_encrypted_auth_config,
)

revision: str = "c4f9a2b7d1e6"
down_revision: Union[str, None] = "b3e7f1a5c9d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_integrations = sa.table(
    "integrations",
    sa.column("id", sa.String),
    sa.column("auth_config", sa.JSON),
)


def _coerce_value(raw):
    """Normaliza o retorno da coluna JSON em SQLite/PostgreSQL."""
    if isinstance(raw, str):
        if is_encrypted_auth_config(raw):
            return raw
        try:
            return json.loads(raw)
        except Exception:  # noqa: BLE001
            return raw
    return raw


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, auth_config FROM integrations")).fetchall()
    for row in rows:
        row_id, current = row[0], _coerce_value(row[1])
        if current is None or is_encrypted_auth_config(current):
            continue
        if not isinstance(current, dict):
            raise RuntimeError(f"auth_config inválido na integração {row_id}")
        if not current:
            sealed = None
        else:
            try:
                sealed = encrypt_auth_config(current)
            except CredentialCipherError as exc:
                raise RuntimeError(
                    "INTEGRATION_AUTH_CONFIG_KEY ausente/inválida; backfill de "
                    "credenciais abortado sem alterar dados."
                ) from exc
        conn.execute(
            _integrations.update()
            .where(_integrations.c.id == row_id)
            .values(auth_config=sealed)
        )


def downgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, auth_config FROM integrations")).fetchall()
    for row in rows:
        row_id, current = row[0], _coerce_value(row[1])
        if current is None or not is_encrypted_auth_config(current):
            continue
        try:
            plain = decrypt_auth_config(current)
        except CredentialCipherError as exc:
            raise RuntimeError(
                f"Chave necessária para decifrar auth_config da integração {row_id} "
                "não está disponível; downgrade abortado."
            ) from exc
        conn.execute(
            _integrations.update()
            .where(_integrations.c.id == row_id)
            .values(auth_config=plain)
        )
