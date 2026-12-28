"""Operação idempotente e reversível do estoque principal (tenant `default`)."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.infrastructure.database.main_stock_bootstrap import (
    ACTION_APPLY,
    ACTION_ROLLBACK,
    ensure_main_stock,
    rollback_main_stock,
)
from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.inventory_model import (
    InventoryModel,
    StockConferenceItemModel,
    StockConferenceModel,
    StockMovementModel,
    StockReservationModel,
    StockReturnModel,
)
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.product_model import ProductModel

_TABLES = [
    ProductModel.__table__,
    InventoryModel.__table__,
    AuthAuditModel.__table__,
    StockMovementModel.__table__,
    StockReservationModel.__table__,
    StockReturnModel.__table__,
    StockConferenceModel.__table__,
    StockConferenceItemModel.__table__,
    OrderItemModel.__table__,
]


@pytest.fixture()
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{(tmp_path / 'main-stock.db').as_posix()}")
    for table in _TABLES:
        table.create(bind=eng, checkfirst=True)
    yield eng
    eng.dispose()


def _seed_legacy(engine) -> None:
    with Session(engine) as db:
        db.add_all(
            [
                ProductModel(
                    tenant_id="default",
                    codigo="000001",
                    nome="Galao de Agua 20L",
                    tipo="AGUA",
                    preco=10.0,
                    estoque=0,
                    ativo=True,
                    cartao_habilitado=False,
                    created_at=datetime(2026, 9, 17),
                    updated_at=datetime(2026, 9, 17),
                ),
                ProductModel(
                    tenant_id="default",
                    codigo="000002",
                    nome="Botijao de Gas P13 (13kg)",
                    tipo="GAS",
                    preco=120.0,
                    estoque=0,
                    ativo=True,
                    cartao_habilitado=True,
                    preco_cartao_1x=125.0,
                    preco_cartao_2x=130.0,
                    created_at=datetime(2026, 9, 17),
                    updated_at=datetime(2026, 9, 17),
                ),
            ]
        )
        db.commit()


def _products(engine, tenant_id="default"):
    with Session(engine) as db:
        return (
            db.query(ProductModel)
            .filter(ProductModel.tenant_id == tenant_id)
            .order_by(ProductModel.codigo)
            .all()
        )


def _inventory(engine, tenant_id="default"):
    with Session(engine) as db:
        return (
            db.query(InventoryModel)
            .filter(InventoryModel.tenant_id == tenant_id)
            .order_by(InventoryModel.product_codigo)
            .all()
        )


def _audits(engine):
    with Session(engine) as db:
        return db.query(AuthAuditModel).order_by(AuthAuditModel.timestamp).all()


def test_dry_run_nao_altera_nada(engine):
    _seed_legacy(engine)
    result = ensure_main_stock(engine, apply=False)
    assert result["dry_run"] is True
    assert result["changed"] is True
    assert result["applied"] is False
    assert [p.nome for p in _products(engine)] == [
        "Galao de Agua 20L",
        "Botijao de Gas P13 (13kg)",
    ]
    assert _inventory(engine) == []
    assert _audits(engine) == []


def test_apply_reutiliza_legados_e_cria_so_ausente(engine):
    _seed_legacy(engine)
    result = ensure_main_stock(engine, apply=True, source="pytest")

    assert result["applied"] is True
    assert result["changed"] is True

    products = _products(engine)
    assert [p.codigo for p in products] == ["000001", "000002"]
    assert [p.nome for p in products] == [
        "Água mineral — 20 litros",
        "Gás P13 — 13 kg",
    ]
    # Legados preservam preço/cartão; P45 não é criado em instalação nova.
    assert products[0].preco == 10.0
    assert products[1].preco == 120.0
    assert products[1].cartao_habilitado is True
    assert products[1].preco_cartao_1x == 125.0
    assert products[1].preco_cartao_2x == 130.0

    inv = _inventory(engine)
    assert [i.product_codigo for i in inv] == ["000001", "000002"]
    for row in inv:
        assert row.quantity == 0
        assert row.reserved_quantity == 0
        assert row.in_transit_quantity == 0
        assert row.pending_inspection_quantity == 0
        assert row.quantity_full == 0
        assert row.quantity_empty == 0

    audits = _audits(engine)
    assert len(audits) == 1
    assert audits[0].action == ACTION_APPLY
    assert audits[0].tenant_id == "default"
    assert audits[0].resource_id == result["batch_id"]
    assert audits[0].actor_type == "SYSTEM"

    # Idempotência: segunda execução não cria/renomeia/duplica nem audita.
    again = ensure_main_stock(engine, apply=True, source="pytest")
    assert again["applied"] is False
    assert again["changed"] is False
    assert again["changes_count"] == 0
    assert len(_products(engine)) == 2
    assert len(_inventory(engine)) == 2
    assert len(_audits(engine)) == 1


def test_apply_em_tenant_vazio_cria_dois_produtos_e_inventario_zero(engine):
    result = ensure_main_stock(engine, apply=True, source="pytest")
    assert result["applied"] is True
    products = _products(engine)
    assert [p.codigo for p in products] == ["000001", "000002"]
    assert [p.nome for p in products] == [
        "Água mineral — 20 litros",
        "Gás P13 — 13 kg",
    ]
    assert [p.preco for p in products] == [10.0, 120.0]
    assert len(_inventory(engine)) == 2
    assert all(i.quantity == 0 for i in _inventory(engine))


def test_rollback_restaura_estado_anterior(engine):
    _seed_legacy(engine)
    applied = ensure_main_stock(engine, apply=True, source="pytest")
    journal = applied["journal"]

    rollback = rollback_main_stock(engine, journal, source="pytest")
    assert rollback["applied"] is True
    assert rollback["changed"] is True

    products = _products(engine)
    assert [p.codigo for p in products] == ["000001", "000002"]
    assert [p.nome for p in products] == [
        "Galao de Agua 20L",
        "Botijao de Gas P13 (13kg)",
    ]
    assert _inventory(engine) == []

    audits = _audits(engine)
    assert [a.action for a in audits] == [ACTION_APPLY, ACTION_ROLLBACK]
    assert audits[1].result == "SUCCESS"

    # Pode ser aplicado novamente após o rollback (continua idempotente).
    reapplied = ensure_main_stock(engine, apply=True, source="pytest")
    assert reapplied["applied"] is True
    assert [p.nome for p in _products(engine)] == [
        "Água mineral — 20 litros",
        "Gás P13 — 13 kg",
    ]
    assert len(_inventory(engine)) == 2


def test_rollback_recusa_quando_estoque_ja_foi_movimentado(engine):
    applied = ensure_main_stock(engine, apply=True, source="pytest")
    with Session(engine) as db:
        inv = (
            db.query(InventoryModel)
            .filter(
                InventoryModel.tenant_id == "default",
                InventoryModel.product_codigo == "000002",
            )
            .one()
        )
        inv.quantity = 1
        inv.quantity_full = 1
        db.add(
            StockMovementModel(
                product_codigo="000002",
                type="ENTRY",
                quantity=1,
                reason="teste rollback bloqueado",
                reference_type="TEST",
                reference_id="rollback-block",
                balance_before=0,
                balance_after=1,
                created_at=datetime.utcnow(),
            )
        )
        db.commit()

    with pytest.raises(ValueError, match="Rollback recusado"):
        rollback_main_stock(engine, applied["journal"], source="pytest")

    # Nada foi parcialmente removido.
    assert len(_products(engine)) == 2
    assert len(_inventory(engine)) == 2
    assert [a.action for a in _audits(engine)] == [ACTION_APPLY]


def test_nao_toca_outro_tenant(engine):
    with Session(engine) as db:
        db.add(
            ProductModel(
                tenant_id="gasflow_home_server_lab",
                codigo="000001",
                nome="Gas P13 (lab)",
                tipo="GAS",
                preco=100.0,
                estoque=0,
                ativo=True,
            )
        )
        db.add(
            InventoryModel(
                tenant_id="gasflow_home_server_lab",
                product_codigo="000001",
                quantity=50,
                minimum_quantity=0,
                quantity_full=50,
                quantity_empty=0,
                reserved_quantity=0,
                in_transit_quantity=0,
                pending_inspection_quantity=0,
            )
        )
        db.commit()

    ensure_main_stock(engine, apply=True, source="pytest")

    lab_products = _products(engine, "gasflow_home_server_lab")
    assert len(lab_products) == 1
    assert lab_products[0].nome == "Gas P13 (lab)"
    assert lab_products[0].preco == 100.0
    lab_inv = _inventory(engine, "gasflow_home_server_lab")
    assert len(lab_inv) == 1
    assert lab_inv[0].quantity == 50


def test_ambiguidade_de_produto_falha_sem_alterar(engine):
    _seed_legacy(engine)
    with Session(engine) as db:
        db.add(
            ProductModel(
                tenant_id="default",
                codigo="000009",
                nome="Água mineral 20L duplicada",
                tipo="AGUA",
                preco=11.0,
                estoque=0,
                ativo=True,
            )
        )
        db.commit()

    with pytest.raises(ValueError, match="Mais de um produto candidato"):
        ensure_main_stock(engine, apply=True, source="pytest")
    assert len(_products(engine)) == 3
    assert _inventory(engine) == []
    assert _audits(engine) == []


def test_apply_preserva_p45_historico_e_nao_reutiliza_codigo_000003(engine):
    with Session(engine) as db:
        db.add(
            ProductModel(
                tenant_id="default",
                codigo="000001",
                nome="Água mineral — 20 litros",
                tipo="AGUA",
                preco=10.0,
                estoque=0,
                ativo=True,
            )
        )
        db.add(
            ProductModel(
                tenant_id="default",
                codigo="000003",
                nome="Gás P45 — 45 kg",
                tipo="GAS",
                preco=0.0,
                estoque=5,
                ativo=True,
            )
        )
        db.commit()

    # Só o P13 está ausente: o código 000003 é reservado ao histórico do P45
    # e não pode ser reutilizado por um produto novo.
    result = ensure_main_stock(engine, apply=True, source="pytest")
    assert result["applied"] is True
    products = _products(engine)
    assert [p.codigo for p in products] == ["000001", "000003", "000004"]
    p45 = next(p for p in products if p.codigo == "000003")
    assert p45.nome == "Gás P45 — 45 kg"
    assert p45.ativo is True  # bootstrap não altera nem remove histórico
    assert p45.estoque == 5


def test_allocate_code_pula_codigo_retirado_000003():
    from app.infrastructure.database.main_stock_bootstrap import _allocate_code

    used = {"000001", "000002"}
    assert _allocate_code(used) == "000004"
    assert "000004" in used
    assert _allocate_code(used) == "000005"
