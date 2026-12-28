"""Seed inicial do catálogo separado da reorg destrutiva (regressão PR #104).

O gate `GASFLOW_REORG_CLEANUP_V4` desligou o wipe do boot, mas o INSERT do
catálogo real vivia dentro do `_reorg_cleanup`: instalação SQLite nova
nascia sem produtos. Contrato do `_seed_catalog_if_needed`:

- banco novo (sem marcadores, catálogo vazio) ganha água 20 L e gás P13 +
  linhas de inventário zeradas, uma única vez (`catalog_seed_v1`);
- P45 não é semeado em instalação nova (fica apenas como histórico em bases
  antigas, aposentado logicamente pela migração);
- apagar os produtos depois não os ressuscita no boot seguinte;
- banco que já passou pela reorg, ou que já tem produto do tenant
  `default`, não é re-seedado nem alterado — só adota o marcador;
- tabelas ausentes: no-op, sem exceção (não derruba o boot).
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text

from app.infrastructure.database import init_db as init_db_module

_PRODUCTS_DDL = """
CREATE TABLE products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id VARCHAR(100) NOT NULL,
    codigo VARCHAR(100) NOT NULL,
    nome VARCHAR(255) NOT NULL,
    tipo VARCHAR(50) NOT NULL,
    preco FLOAT NOT NULL,
    cartao_habilitado INTEGER NOT NULL DEFAULT 0,
    preco_cartao_1x FLOAT,
    preco_cartao_2x FLOAT,
    estoque INTEGER NOT NULL DEFAULT 0,
    ativo INTEGER NOT NULL DEFAULT 1,
    created_at DATETIME,
    updated_at DATETIME,
    CONSTRAINT uq_products_tenant_codigo UNIQUE (tenant_id, codigo)
)
"""

_SETTINGS_DDL = """
CREATE TABLE system_settings (
    id VARCHAR(100) PRIMARY KEY,
    category VARCHAR(100),
    value TEXT,
    description TEXT,
    is_editable INTEGER NOT NULL DEFAULT 1,
    updated_by VARCHAR(100),
    updated_at DATETIME
)
"""

_INVENTORY_DDL = """
CREATE TABLE inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id VARCHAR(100),
    product_codigo VARCHAR(100) NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    minimum_quantity INTEGER NOT NULL DEFAULT 0,
    maximum_quantity INTEGER,
    updated_at DATETIME,
    quantity_full INTEGER NOT NULL DEFAULT 0,
    quantity_empty INTEGER NOT NULL DEFAULT 0,
    reserved_quantity INTEGER NOT NULL DEFAULT 0,
    in_transit_quantity INTEGER NOT NULL DEFAULT 0,
    pending_inspection_quantity INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT uq_inventory_tenant_product UNIQUE (tenant_id, product_codigo)
)
"""


@pytest.fixture()
def catalog_engine(tmp_path, monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'catalog.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text(_PRODUCTS_DDL))
        conn.execute(text(_SETTINGS_DDL))
        conn.execute(text(_INVENTORY_DDL))
    monkeypatch.setattr(init_db_module, "engine", engine)
    yield engine
    engine.dispose()


def _codigos(engine) -> list[str]:
    with engine.connect() as conn:
        return [
            row[0]
            for row in conn.execute(
                text("SELECT codigo FROM products WHERE tenant_id = 'default' ORDER BY codigo")
            )
        ]


def _inventory_rows(engine) -> list[tuple]:
    with engine.connect() as conn:
        return [
            tuple(row)
            for row in conn.execute(
                text(
                    "SELECT product_codigo, quantity, quantity_full, quantity_empty, "
                    "reserved_quantity, in_transit_quantity, pending_inspection_quantity "
                    "FROM inventory WHERE tenant_id = 'default' ORDER BY product_codigo"
                )
            )
        ]


def _markers(engine) -> set[str]:
    with engine.connect() as conn:
        return {row[0] for row in conn.execute(text("SELECT id FROM system_settings"))}


def test_banco_novo_ganha_catalogo_uma_unica_vez(catalog_engine):
    init_db_module._seed_catalog_if_needed()
    assert _codigos(catalog_engine) == ["000001", "000002"]
    assert _inventory_rows(catalog_engine) == [
        ("000001", 0, 0, 0, 0, 0, 0),
        ("000002", 0, 0, 0, 0, 0, 0),
    ]
    with catalog_engine.connect() as conn:
        rows = {
            row[0]: (row[1], row[2])
            for row in conn.execute(
                text("SELECT codigo, nome, preco FROM products WHERE tenant_id = 'default'")
            )
        }
    assert rows["000001"] == ("Água mineral — 20 litros", 10.0)
    assert rows["000002"] == ("Gás P13 — 13 kg", 120.0)
    assert "000003" not in rows
    assert "catalog_seed_v1" in _markers(catalog_engine)

    # Idempotência: segunda rodada não duplica nem altera.
    init_db_module._seed_catalog_if_needed()
    assert _codigos(catalog_engine) == ["000001", "000002"]
    assert len(_inventory_rows(catalog_engine)) == 2


def test_apagar_catalogo_nao_ressuscita_no_boot(catalog_engine):
    init_db_module._seed_catalog_if_needed()
    with catalog_engine.begin() as conn:
        conn.execute(text("DELETE FROM products"))

    init_db_module._seed_catalog_if_needed()
    assert _codigos(catalog_engine) == []


def test_banco_pos_reorg_nao_e_reseedado(catalog_engine):
    with catalog_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO system_settings (id, category, value, is_editable)"
                " VALUES ('reorg_cleanup_v4', 'operations', '{\"done\": true}', 0)"
            )
        )

    init_db_module._seed_catalog_if_needed()
    assert _codigos(catalog_engine) == []
    assert "catalog_seed_v1" in _markers(catalog_engine)


def test_catalogo_existente_nao_e_tocado(catalog_engine):
    with catalog_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO products (tenant_id, codigo, nome, tipo, preco)"
                " VALUES ('default', 'P13', 'Botijao do dono', 'GAS', 119.0)"
            )
        )

    init_db_module._seed_catalog_if_needed()
    assert _codigos(catalog_engine) == ["P13"]
    assert "catalog_seed_v1" in _markers(catalog_engine)


def test_tabelas_ausentes_e_noop(tmp_path, monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'vazio.db').as_posix()}")
    monkeypatch.setattr(init_db_module, "engine", engine)
    try:
        assert init_db_module._seed_catalog_if_needed() is None
    finally:
        engine.dispose()


def test_init_db_banco_novo_seeda_sem_ligar_reorg(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """Integração: boot completo em SQLite novo, flag da reorg desligada.

    É o caminho da instalação nova (e do banco de sessão da suíte, que
    importa `app.main` -> `init_db()` na coleta): catálogo presente sem
    nenhum DELETE da reorg.
    """
    from app.infrastructure.database.init_db import Base

    monkeypatch.delenv("GASFLOW_REORG_CLEANUP_V4", raising=False)
    url = f"sqlite:///{(tmp_path / 'fresh.db').as_posix()}"
    engine = create_engine(url)
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(init_db_module, "engine", engine)
    try:
        init_db_module.init_db()
        assert _codigos(engine) == ["000001", "000002"]
        assert len(_inventory_rows(engine)) == 2
        assert "reorg_cleanup_v4" not in _markers(engine)
    finally:
        engine.dispose()
