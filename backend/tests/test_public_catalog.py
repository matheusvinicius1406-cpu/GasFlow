"""Cat├ílogo p├║blico (Sprint 2.1) ÔÇö Vitrine sem dados internos."""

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
                  tenant_id: str = "default", cartao: bool = False, nome: str = "GLP 13kg",
                  descricao: str | None = None, unidade: str = "UN",
                  imagem_url: str | None = None):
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
        descricao=descricao,
        unidade=unidade,
        imagem_url=imagem_url,
    )
    repo.criar(product)
    if stock > 0:
        SQLAlchemyInventoryRepository(db, tenant_id).add_stock_atomic(
            codigo, stock, reason="seed teste cat├ílogo"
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
            # Produto com estoque no cadastro, mas sem linha de invent├írio:
            # o pedido tamb├®m recusaria, ent├úo a vitrine n├úo pode prometer.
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
            "descricao",
            "unidade",
            "imagem_url",
        }
        assert item["descricao"] is None
        assert item["unidade"] == "UN"
        assert item["imagem_url"] is None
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

    def test_expoe_campos_de_vitrine(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(
                db,
                codigo=_code(),
                stock=2,
                descricao="Botij\u00e3o de 13kg",
                unidade="CILINDRO",
                imagem_url="https://cdn.example/glp13.png",
            )
        finally:
            db.close()

        res = client.get("/public/catalog/products")
        assert res.status_code == 200, res.text
        item = {p["codigo"]: p for p in res.json()}[code]
        assert item["descricao"] == "Botij\u00e3o de 13kg"
        assert item["unidade"] == "CILINDRO"
        assert item["imagem_url"] == "https://cdn.example/glp13.png"

    def test_produto_bloqueado_p45_fica_fora_da_vitrine(self, client):
        db = SessionLocal()
        try:
            blocked = _seed_product(db, codigo=_code(), stock=5, nome="G\u00e1s P45 45kg")
            allowed = _seed_product(db, codigo=_code(), stock=5, nome="G\u00e1s P450")
        finally:
            db.close()

        res = client.get("/public/catalog/products")
        assert res.status_code == 200, res.text
        codes = {p["codigo"] for p in res.json()}
        assert blocked not in codes
        assert allowed in codes

    def test_disponibilidade_desconta_reserva_de_pedido(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), stock=5)
            SQLAlchemyInventoryRepository(db, "default").reserve_order_stock(
                f"order-{code}", {code: 5}
            )
        finally:
            db.close()

        res = client.get("/public/catalog/products")
        assert res.status_code == 200, res.text
        item = {p["codigo"]: p for p in res.json()}[code]
        assert item["disponivel"] is False

    def test_endpoint_config_expoe_regras_comerciais(self, client):
        from app.application.settings.settings_service import SettingsService
        from app.domain.settings.models import DEFAULT_SETTINGS
        from app.infrastructure.repositories.payment_model import PaymentMethodRecord
        from app.infrastructure.repositories.settings_model import SystemSettingModel

        values = {
            "commerce.orders_enabled": True,
            "commerce.delivery_fee": 12.5,
            "commerce.minimum_order": 40.0,
            "commerce.opening_hours": {"start": "08:00", "end": "18:00"},
            "commerce.working_days": [0, 1, 2, 3, 4],
            "commerce.delivery_neighborhoods": ["Centro", "Batista Campos"],
            "commerce.cancellation_policy": "Cancelamento at\u00e9 10 min antes.",
        }
        db = SessionLocal()
        try:
            svc = SettingsService(db, "default")
            svc.seed_defaults()
            for key, value in values.items():
                svc.update(key, value, updated_by="test")
            pix = db.query(PaymentMethodRecord).filter(
                PaymentMethodRecord.tenant_id == "default",
                PaymentMethodRecord.code == "PIX",
            ).first()
            if pix is None:
                db.add(
                    PaymentMethodRecord(
                        id=str(uuid.uuid4()),
                        tenant_id="default",
                        code="PIX",
                        name="PIX",
                        payment_type="PIX",
                        enabled=True,
                        display_order=0,
                    )
                )
            else:
                pix.enabled = True
            db.commit()

            res = client.get("/public/catalog/config")
            assert res.status_code == 200, res.text
            body = res.json()
            assert body["ordering_enabled"] is True
            assert body["message"] is None
            assert body["delivery_fee"] == 12.5
            assert body["minimum_order"] == 40.0
            assert body["opening_hours"] == {"start": "08:00", "end": "18:00"}
            assert body["working_days"] == [0, 1, 2, 3, 4]
            assert body["delivery_neighborhoods"] == ["Centro", "Batista Campos"]
            assert body["payment_methods"] == [{"code": "PIX", "name": "PIX"}]
            assert body["cancellation_policy"] == "Cancelamento at\u00e9 10 min antes."

            # Desligar pedidos reflete imediatamente no site com motivo.
            svc.update("commerce.orders_enabled", False, updated_by="test")
            disabled = client.get("/public/catalog/config").json()
            assert disabled["ordering_enabled"] is False
            assert disabled["message"]
        finally:
            defaults = {k: v for k, _c, v, _d in DEFAULT_SETTINGS}
            for key in values:
                row = db.get(SystemSettingModel, key)
                if row is not None:
                    row.value = defaults[key]
                    row.updated_by = "test-restore"
            db.query(PaymentMethodRecord).filter(
                PaymentMethodRecord.tenant_id == "default",
                PaymentMethodRecord.code == "PIX",
            ).delete(synchronize_session=False)
            db.commit()
            db.close()
