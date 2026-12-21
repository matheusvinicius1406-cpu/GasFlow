"""Smoke de migration com dados existentes em PostgreSQL descartável (CI).

Fluxo:
1. cria um banco separado (`gasflow_migration_backfill`) no serviço Postgres do CI;
2. sobe até `a9d4e2f7c1b0` (schema anterior ao hash do token) e insere
   integrações legadas com `import_token` em texto claro e `auth_config` em
   texto claro;
3. aplica `upgrade head` e confirma:
   - token virou hash SHA-256 + prefixo (coluna antiga removida);
   - auth_config ficou cifrado (AES-GCM) e decifra para o valor original;
   - nenhum segredo em claro ficou no banco;
4. testa downgrade/re-upgrade:
   - downgrade até `b3e7f1a5c9d2` devolve auth_config em claro (dict);
   - upgrade head volta a cifrar;
   - downgrade até `a9d4e2f7c1b0` gera tokens novos (hash é irreversível);
   - upgrade head hasheia os tokens novos.

Só roda contra PostgreSQL. O banco alvo é criado/descartado por este script;
nunca aponte `DATABASE_URL` para o banco operacional.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TARGET_DB = "gasflow_migration_backfill"
LEGACY_REV = "a9d4e2f7c1b0"
TOKEN_REV = "b3e7f1a5c9d2"


def _alembic_config():
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["configure_logger"] = False
    return cfg


def _coerce_json(raw):
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return raw
        if isinstance(parsed, str):
            return parsed
        return parsed
    return raw


def _create_fresh_db(base_url: str):
    url = make_url(base_url)
    admin_engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :db AND pid <> pg_backend_pid()"
            ),
            {"db": TARGET_DB},
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TARGET_DB}"'))
        conn.execute(text(f'CREATE DATABASE "{TARGET_DB}"'))
    admin_engine.dispose()
    return url.set(database=TARGET_DB)


def main() -> None:
    raw_url = os.environ.get("DATABASE_URL", "")
    if not raw_url.startswith("postgresql"):
        raise SystemExit("ci_migration_backfill exige DATABASE_URL PostgreSQL (serviço do CI).")

    target_url = _create_fresh_db(raw_url)
    os.environ["DATABASE_URL"] = target_url.render_as_string(hide_password=False)
    os.environ.setdefault("ADMIN_PASSWORD", "ci_backfill_password")
    os.environ.setdefault("ENVIRONMENT", "test")
    os.environ["INTEGRATION_AUTH_CONFIG_KEY"] = base64.b64encode(b"ci" * 16).decode()
    os.environ.pop("INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS", None)

    from alembic import command
    from app.core.credential_cipher import decrypt_auth_config

    cfg = _alembic_config()
    command.upgrade(cfg, LEGACY_REV)

    token_plain = "legacy-agent-token-" + "A" * 30
    token_plain_2 = "legacy-agent-token-" + "B" * 30
    creds_basic = {"username": "revenda", "password": "senha-legado-basic-123"}
    creds_token = {"token": "token-revenda-legado-456"}

    engine = create_engine(target_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO integrations (id, tenant_id, name, base_url, auth_type, "
                "auth_config, import_token, field_mapping, selectors, orders_path, "
                "sync_interval_minutes, is_active, created_at) VALUES "
                "(:id, 'default', :name, 'https://revenda.example', :auth_type, "
                "CAST(:cfg AS JSON), :token, NULL, NULL, '/pedidos', 5, true, now())"
            ),
            [
                {
                    "id": "legacy-basic",
                    "name": "Legado Basic",
                    "auth_type": "basic",
                    "cfg": json.dumps(creds_basic),
                    "token": token_plain,
                },
                {
                    "id": "legacy-token",
                    "name": "Legado Token",
                    "auth_type": "token",
                    "cfg": json.dumps(creds_token),
                    "token": token_plain_2,
                },
            ],
        )

    # ── upgrade head: backfill do token + cifra das credenciais ──
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        cols = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'integrations'"
                )
            )
        }
        assert "import_token" not in cols, "coluna import_token deveria ter sido removida"
        assert {"import_token_hash", "import_token_prefix"} <= cols

        rows = conn.execute(
            text(
                "SELECT id, import_token_hash, import_token_prefix, auth_config "
                "FROM integrations ORDER BY id"
            )
        ).fetchall()
        by_id = {row[0]: row for row in rows}
        basic = by_id["legacy-basic"]
        token = by_id["legacy-token"]

        assert basic[1] == hashlib.sha256(token_plain.encode()).hexdigest()
        assert basic[2] == token_plain[:10]
        assert token[1] == hashlib.sha256(token_plain_2.encode()).hexdigest()
        assert token[2] == token_plain_2[:10]

        stored_basic = _coerce_json(basic[3])
        stored_token = _coerce_json(token[3])
        assert isinstance(stored_basic, str) and stored_basic.startswith("enc:v1:")
        assert isinstance(stored_token, str) and stored_token.startswith("enc:v1:")
        assert "senha-legado-basic-123" not in stored_basic
        assert "token-revenda-legado-456" not in stored_token
        assert decrypt_auth_config(stored_basic) == creds_basic
        assert decrypt_auth_config(stored_token) == creds_token

        # nenhum segredo legado em claro sobrou em nenhuma coluna
        dump = conn.execute(
            text("SELECT row_to_json(i)::text FROM integrations i")
        ).scalars().all()
        joined = "\n".join(dump)
        assert "senha-legado-basic-123" not in joined
        assert "token-revenda-legado-456" not in joined
        assert token_plain not in joined
        assert token_plain_2 not in joined

    # ── downgrade 1 passo (cifra) + re-upgrade ──
    command.downgrade(cfg, TOKEN_REV)
    with engine.connect() as conn:
        raw = conn.execute(
            text("SELECT auth_config FROM integrations WHERE id = 'legacy-basic'")
        ).scalar_one()
        plain = _coerce_json(raw)
        assert plain == creds_basic

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        raw = conn.execute(
            text("SELECT auth_config FROM integrations WHERE id = 'legacy-basic'")
        ).scalar_one()
        stored = _coerce_json(raw)
        assert isinstance(stored, str) and stored.startswith("enc:v1:")
        assert decrypt_auth_config(stored) == creds_basic

    # ── downgrade total (token em claro, novos tokens) + re-upgrade ──
    command.downgrade(cfg, LEGACY_REV)
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT import_token, auth_config FROM integrations "
                "WHERE id = 'legacy-basic'"
            )
        ).one()
        new_token = row[0]
        assert isinstance(new_token, str) and len(new_token) >= 32
        assert new_token != token_plain  # hash é irreversível
        assert _coerce_json(row[1]) == creds_basic

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT import_token_hash, import_token_prefix, auth_config "
                "FROM integrations WHERE id = 'legacy-basic'"
            )
        ).one()
        assert row[0] == hashlib.sha256(new_token.encode()).hexdigest()
        assert row[1] == new_token[:10]
        stored = _coerce_json(row[2])
        assert isinstance(stored, str) and stored.startswith("enc:v1:")
        assert decrypt_auth_config(stored) == creds_basic

    engine.dispose()
    print("ci_migration_backfill: OK (upgrade, backfill, encriptação, downgrade, re-upgrade)")


if __name__ == "__main__":
    main()
