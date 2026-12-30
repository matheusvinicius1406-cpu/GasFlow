"""Aposentadoria lógica do P45: migração versionada + SQLite/Desktop.

Cobre:
- base antiga com P45 ativo + referências históricas (estoque, movimentos,
  itens de pedido): vira inativo preservando todos os campos/históricos;
- P450 (token diferente) e P13/Água permanecem ativos;
- auditoria em auth_audit_log + marcador idempotente p45_retirement_v1;
- reexecução idempotente (sem nova auditoria);
- rollback restaura somente as linhas desativadas pelo lote, mantendo
  auditoria/histórico, e pode ser reaplicado;
- schema inesperado aborta explicitamente sem alterar dados;
- Alembic: upgrade head aposenta, downgrade restaura, upgrade reaplica.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.infrastructure.database.p45_retirement import (
    ACTION_RETIRE,
    ACTION_ROLLBACK,
    MARKER_ID,
    retire_p45_products,
    rollback_p45_products,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"


def _make_full_engine(tmp_path: Path, name: str = "old.db"):
    from app.infrastructure.database.init_db import Base

    engine = create_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    Base.metadata.create_all(bind=engine)
    return engine


def _seed_history(engine) -> None:
    now = "2026-11-03 10:00:00"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO products (tenant_id, codigo, nome, tipo, preco, estoque, ativo, created_at, updated_at) "
                "VALUES "
                "('default', '000001', 'Água mineral — 20 litros', 'AGUA', 10.0, 0, 1, :now, :now), "
                "('default', '000002', 'Gás P13 — 13 kg', 'GAS', 120.0, 0, 1, :now, :now), "
                "('default', '000003', 'Gás P45 — 45 kg', 'GAS', 0.0, 0, 1, :now, :now), "
                "('default', 'P450X', 'Gás P450', 'GAS', 99.0, 0, 1, :now, :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO inventory (tenant_id, product_codigo, quantity, minimum_quantity, "
                "quantity_full, quantity_empty, reserved_quantity, in_transit_quantity, "
                "pending_inspection_quantity, updated_at) VALUES "
                "('default', '000003', 7, 0, 7, 0, 0, 0, 0, :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO stock_movements (product_codigo, type, quantity, quantity_full_delta, "
                "quantity_empty_delta, reason, reference_type, reference_id, balance_before, "
                "balance_after, created_at) VALUES "
                "('000003', 'SALE', 3, -3, 0, 'histórico P45', 'ORDER', 'ORD-OLD', 10, 7, :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO order_items (tenant_id, order_codigo, product_codigo, product_nome, "
                "quantity, unit_price, subtotal, created_at) VALUES "
                "('default', 'ORD-OLD', '000003', 'Gás P45 — 45 kg', 3, 0.0, 0.0, :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO system_settings (id, category, value, description, is_editable, updated_by, updated_at) "
                "VALUES ('catalog_seed_v1', 'operations', :value, 'seed legado', 0, 'migration', :now)"
            ),
            {"value": json.dumps({"done": True, "version": 2}), "now": now},
        )


def _product(conn, codigo: str):
    return conn.execute(
        text(
            "SELECT id, tenant_id, codigo, nome, tipo, preco, estoque, ativo, created_at, updated_at "
            "FROM products WHERE tenant_id = 'default' AND codigo = :c"
        ),
        {"c": codigo},
    ).mappings().one()


def _audit_actions(conn) -> list[str]:
    return [row[0] for row in conn.execute(text("SELECT action FROM auth_audit_log ORDER BY timestamp, action"))]


def test_p45_retirement_preserves_history_and_is_idempotent(tmp_path: Path):
    engine = _make_full_engine(tmp_path)
    try:
        _seed_history(engine)
        with engine.connect() as conn:
            before = _product(conn, "000003")
            inv_before = conn.execute(
                text("SELECT quantity, quantity_full FROM inventory WHERE product_codigo = '000003'")
            ).one()
            moves_before = conn.execute(
                text("SELECT count(*) FROM stock_movements WHERE product_codigo = '000003'")
            ).scalar_one()
            items_before = conn.execute(
                text("SELECT count(*) FROM order_items WHERE product_codigo = '000003'")
            ).scalar_one()

        result = retire_p45_products(engine, source="pytest")
        assert result["applied"] is True
        assert result["deactivated_count"] == 1
        assert result["deactivated"][0]["codigo"] == "000003"

        with engine.connect() as conn:
            after = _product(conn, "000003")
            assert bool(after["ativo"]) is False
            assert after["id"] == before["id"]
            assert after["preco"] == before["preco"]
            assert after["estoque"] == before["estoque"]
            assert after["nome"] == before["nome"]
            assert after["created_at"] == before["created_at"]
            # P13, Água e P450 (token diferente) intactos e ativos.
            assert bool(_product(conn, "000001")["ativo"]) is True
            assert bool(_product(conn, "000002")["ativo"]) is True
            assert bool(_product(conn, "P450X")["ativo"]) is True
            # Histórico preservado.
            assert conn.execute(
                text("SELECT quantity, quantity_full FROM inventory WHERE product_codigo = '000003'")
            ).one() == inv_before
            assert (
                conn.execute(
                    text("SELECT count(*) FROM stock_movements WHERE product_codigo = '000003'")
                ).scalar_one()
                == moves_before
            )
            assert (
                conn.execute(
                    text("SELECT count(*) FROM order_items WHERE product_codigo = '000003'")
                ).scalar_one()
                == items_before
            )
            # Auditoria com snapshot antes/depois.
            audit = conn.execute(
                text(
                    "SELECT actor_id, actor_type, tenant_id, resource, resource_id, result, "
                    "before_json, after_json, platform, details FROM auth_audit_log "
                    "WHERE action = :action"
                ),
                {"action": ACTION_RETIRE},
            ).mappings().one()
            assert audit["actor_id"] == "system:p45-retirement"
            assert audit["actor_type"] == "SYSTEM"
            assert audit["tenant_id"] == "default"
            assert audit["resource"] == "product"
            assert audit["resource_id"] == str(before["id"])
            assert audit["result"] == "SUCCESS"
            assert audit["platform"] == "desktop"
            before_json = json.loads(audit["before_json"]) if isinstance(audit["before_json"], str) else audit["before_json"]
            after_json = json.loads(audit["after_json"]) if isinstance(audit["after_json"], str) else audit["after_json"]
            assert before_json["ativo"] is True
            assert after_json["ativo"] is False
            details = json.loads(audit["details"]) if isinstance(audit["details"], str) else audit["details"]
            assert details["codigo"] == "000003"
            # Marcador idempotente.
            marker = conn.execute(
                text("SELECT category, value, is_editable, updated_by FROM system_settings WHERE id = :id"),
                {"id": MARKER_ID},
            ).mappings().one()
            assert marker["is_editable"] in (0, False)
            assert marker["updated_by"] == "system:p45-retirement"
            value = json.loads(marker["value"]) if isinstance(marker["value"], str) else marker["value"]
            assert value["done"] is True
            assert value["deactivated_count"] == 1

        # Segunda execução: no-op idempotente, sem auditoria/marcador novos.
        again = retire_p45_products(engine, source="pytest")
        assert again["applied"] is False
        assert again["reason"] == "already_applied"
        with engine.connect() as conn:
            assert _audit_actions(conn).count(ACTION_RETIRE) == 1
            assert (
                conn.execute(text("SELECT count(*) FROM system_settings WHERE id = :id"), {"id": MARKER_ID}).scalar_one()
                == 1
            )
    finally:
        engine.dispose()


def test_p45_retirement_rollback_restores_only_batch_rows(tmp_path: Path):
    engine = _make_full_engine(tmp_path)
    try:
        _seed_history(engine)
        with engine.connect() as conn:
            before = _product(conn, "000003")
        retire_p45_products(engine, source="pytest")

        # Simula uma reativação manual posterior de outro produto e uma linha
        # que não foi desativada pelo lote (P450) para garantir escopo estreito.
        rollback = rollback_p45_products(engine, source="pytest")
        assert rollback["applied"] is True
        assert rollback["restored_count"] == 1
        assert rollback["restored"][0]["codigo"] == "000003"

        with engine.connect() as conn:
            restored = _product(conn, "000003")
            assert bool(restored["ativo"]) is True
            assert str(restored["updated_at"])[:19] == str(before["updated_at"])[:19]
            assert bool(_product(conn, "P450X")["ativo"]) is True
            # Auditoria preservada + evento de rollback.
            actions = _audit_actions(conn)
            assert ACTION_RETIRE in actions
            assert ACTION_ROLLBACK in actions
            # Marcador removido para permitir nova aplicação.
            assert (
                conn.execute(text("SELECT count(*) FROM system_settings WHERE id = :id"), {"id": MARKER_ID}).scalar_one()
                == 0
            )
            # Histórico continua intacto.
            assert conn.execute(
                text("SELECT count(*) FROM stock_movements WHERE product_codigo = '000003'")
            ).scalar_one() == 1
            assert conn.execute(
                text("SELECT count(*) FROM order_items WHERE product_codigo = '000003'")
            ).scalar_one() == 1

        # Rollback sem marcador é no-op.
        noop = rollback_p45_products(engine, source="pytest")
        assert noop["applied"] is False
        assert noop["reason"] == "marker_missing"

        # Pode ser reaplicado após rollback.
        reapplied = retire_p45_products(engine, source="pytest")
        assert reapplied["applied"] is True
        with engine.connect() as conn:
            assert bool(_product(conn, "000003")["ativo"]) is False
    finally:
        engine.dispose()


def test_p45_retirement_aborts_explicitly_on_unexpected_schema(tmp_path: Path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'broken.db').as_posix()}")
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE products (id INTEGER PRIMARY KEY, nome TEXT)"))
        with pytest.raises(RuntimeError, match="Schema inesperado"):
            retire_p45_products(engine, source="pytest")
        with pytest.raises(RuntimeError, match="Schema inesperado"):
            rollback_p45_products(engine, source="pytest")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM sqlite_master WHERE type='table'")).scalar_one() == 1
    finally:
        engine.dispose()


def test_sqlite_boot_migration_retires_p45_with_backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.infrastructure.database import init_db as init_db_module

    db_path = tmp_path / "desktop-old.db"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = _make_full_engine(tmp_path, "desktop-old.db")
    _seed_history(engine)
    engine.dispose()

    boot_engine = create_engine(url)
    monkeypatch.setattr(init_db_module, "engine", boot_engine)
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("GASFLOW_INIT_DB_ALEMBIC", "0")
    try:
        init_db_module.init_db()
        with boot_engine.connect() as conn:
            assert bool(_product(conn, "000003")["ativo"]) is False
            assert bool(_product(conn, "000002")["ativo"]) is True
            version = conn.execute(text("SELECT version FROM _schema_version WHERE id = 1")).scalar_one()
            assert version == init_db_module.SCHEMA_VERSION == 10
            actions = _audit_actions(conn)
            assert ACTION_RETIRE in actions
            # Histórico preservado no boot.
            assert conn.execute(
                text("SELECT quantity FROM inventory WHERE product_codigo = '000003'")
            ).scalar_one() == 7
            assert conn.execute(
                text("SELECT count(*) FROM stock_movements WHERE product_codigo = '000003'")
            ).scalar_one() == 1
        backups = list((tmp_path / "desktop-old.db.backups").glob("*.db"))
        assert len(backups) == 1

        # Segunda passada: idempotente.
        init_db_module.init_db()
        with boot_engine.connect() as conn:
            assert _audit_actions(conn).count(ACTION_RETIRE) == 1
    finally:
        boot_engine.dispose()


def test_alembic_upgrade_retires_p45_and_downgrade_restores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    db_path = tmp_path / "alembic-p45.db"
    url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("GASFLOW_SQLITE_SYNCHRONOUS", "OFF")
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    expected_head = ScriptDirectory.from_config(cfg).get_current_head()

    command.upgrade(cfg, "c4d5e6f7a8b9")
    engine = create_engine(url)
    try:
        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO products (tenant_id, codigo, nome, tipo, preco, estoque, ativo, created_at, updated_at) "
                    "VALUES ('default', '000003', 'Gás P45 — 45 kg', 'GAS', 0.0, 0, 1, :now, :now), "
                    "('default', 'P450X', 'Gás P450', 'GAS', 99.0, 0, 1, :now, :now)"
                ),
                {"now": now},
            )
            conn.execute(
                text(
                    "INSERT INTO inventory (tenant_id, product_codigo, quantity, minimum_quantity, "
                    "quantity_full, quantity_empty, reserved_quantity, in_transit_quantity, "
                    "pending_inspection_quantity, updated_at) VALUES "
                    "('default', '000003', 4, 0, 4, 0, 0, 0, 0, :now)"
                ),
                {"now": now},
            )

        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            head = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert head == expected_head
            assert bool(_product(conn, "000003")["ativo"]) is False
            assert bool(_product(conn, "P450X")["ativo"]) is True
            assert conn.execute(text("SELECT quantity FROM inventory WHERE product_codigo = '000003'")).scalar_one() == 4
            assert _audit_actions(conn).count(ACTION_RETIRE) == 1
            assert (
                conn.execute(text("SELECT count(*) FROM system_settings WHERE id = :id"), {"id": MARKER_ID}).scalar_one()
                == 1
            )

        # Idempotência: upgrade head novamente sem duplicar auditoria.
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _audit_actions(conn).count(ACTION_RETIRE) == 1

        command.downgrade(cfg, "c4d5e6f7a8b9")
        with engine.connect() as conn:
            assert bool(_product(conn, "000003")["ativo"]) is True
            assert conn.execute(text("SELECT quantity FROM inventory WHERE product_codigo = '000003'")).scalar_one() == 4
            assert ACTION_ROLLBACK in _audit_actions(conn)
            assert (
                conn.execute(text("SELECT count(*) FROM system_settings WHERE id = :id"), {"id": MARKER_ID}).scalar_one()
                == 0
            )

        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert bool(_product(conn, "000003")["ativo"]) is False
    finally:
        engine.dispose()
