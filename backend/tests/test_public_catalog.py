"""Catálogo público (Sprint 2.1) — Vitrine sem dados internos."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.whatsapp_limits import reset_whatsapp_limit_store
from app.domain.product.entity import Product
from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _isolated_limit_store():
    reset_whatsapp_limit_store()
    yield
    reset_whatsapp_limit_store()


def _code(prefix: str = "K") -> str:
    return (prefix + uuid.uuid4().hex)[:6].upper()


def _seed_product(db, *, codigo: str, preco: str = "100.00", stock: int = 0, ativo: bool = True,
                  tenant_id: str = "default", cartao: bool = False, nome: str = "GLP 13kg"):
    repo = SQLAlchemyProductRepository(db, tenant_id)
    product = Product(
        codigo=codigo,
        nome=nome,
        tipo="GAS",
        preco=preco,
        estoque=stock,
        ativo=ativo,
        cartao_habilitado=cartao,
        preco_cartao_1x="105.00" if cartao else None,
        preco_cartao_2x="110.00" if cartao else None,
    )
    repo.criar(product)
    if stock > 0:
        SQLAlchemyInventoryRepository(db, tenant_id).add_stock_atomic(
            codigo, stock, reason="seed teste catálogo"
        )
    return codigo


class TestPublicCatalog:
    def test_lista_apenas_ativos_com_campos_publicos(self, client):
        db = SessionLocal()
        try:
            disponivel = _seed_product(db, codigo=_code(), preco="120.50", stock=7, cartao=True)
            esgotado = _seed_product(db, codigo=_code(), preco="80.00", stock=0)
            inativo = _seed_product(db, codigo=_code(), preco="99.00", stock=5, ativo=False)
            outro_tenant = _seed_product(
                db, codigo=_code(), preco="55.00", stock=9, tenant_id="outra_empresa"
            )
            # Produto com estoque no cadastro, mas sem linha de inventário:
            # o pedido também recusaria, então a vitrine não pode prometer.
            sem_inventario = _seed_product(db, codigo=_code(), preco="70.00", stock=0)
        finally:
            db.close()

        res = client.get("/public/catalog/products")
        assert res.status_code == 200, res.text
        body = res.json()
        assert isinstance(body, list)

        by_code = {p["codigo"]: p for p in body}
        assert disponivel in by_code
        assert esgotado in by_code
        assert inativo not in by_code
        assert outro_tenant not in by_code
        assert sem_inventario in by_code

        item = by_code[disponivel]
        assert set(item.keys()) == {
            "codigo",
            "nome",
            "tipo",
            "preco",
            "disponivel",
            "cartao_habilitado",
            "preco_cartao_1x",
            "preco_cartao_2x",
        }
        assert item["nome"] == "GLP 13kg"
        assert item["tipo"] == "GAS"
        assert item["preco"] == 120.5
        assert item["disponivel"] is True
        assert item["cartao_habilitado"] is True
        assert item["preco_cartao_1x"] == 105.0
        assert item["preco_cartao_2x"] == 110.0

        assert by_code[esgotado]["disponivel"] is False
        assert by_code[sem_inventario]["disponivel"] is False
        # Nenhum campo interno vaza em qualquer item.
        for p in body:
            assert "tenant_id" not in p
            assert "estoque" not in p
            assert "id" not in p
            assert "created_at" not in p

    def test_rota_publica_nao_exige_auth(self, client):
        res = client.get("/public/catalog/products")
        assert res.status_code == 200

    def test_espelho_v1_e_embutido_disponiveis(self, client):
        v1 = client.get("/api/v1/public/catalog/products")
        assert v1.status_code == 200, v1.text

    def test_rate_limit_por_ip(self, client, monkeypatch):
        from app.presentation.api import public_catalog

        monkeypatch.setattr(public_catalog, "CATALOG_IP_LIMIT", 2)
        reset_whatsapp_limit_store()

        assert client.get("/public/catalog/products").status_code == 200
        assert client.get("/public/catalog/products").status_code == 200
        third = client.get("/public/catalog/products")
        assert third.status_code == 429
