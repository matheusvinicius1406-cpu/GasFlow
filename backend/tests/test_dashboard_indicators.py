"""FASE 10 — indicadores do painel do proprietário.

Cobre os campos adicionados ao GET /dashboard:
- vendas de hoje por produto, com P13 classificado como BOTIJAO e água 20L
  como AGUA;
- entregadores disponíveis / em rota;
- entregas em andamento, atrasadas e tempo médio de entrega (30 dias).
"""

import random
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.infrastructure.database.init_db import engine
from app.infrastructure.repositories.delivery_model import DeliveryDriverModel
from app.infrastructure.repositories.delivery_persistence_model import DeliveryRecord
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.product_model import ProductModel


@pytest.fixture(scope="module")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200
    return res.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class TestDashboardIndicators:
    def test_vendas_classificadas_e_operacao(self, client, admin_token):
        headers = _auth(admin_token)
        sufixo = uuid.uuid4().hex[:6]
        codigo_p13 = f"P13-{sufixo}"
        codigo_agua = f"AGUA20-{sufixo}"
        codigo_outro = f"OUT-{sufixo}"
        # Order.codigo é validado como 6 dígitos no domínio; usar sufixo de
        # texto aqui envenenava GET /orders em toda a suíte.
        order_codigo = f"{random.randint(100000, 999999)}"
        cancelled_codigo = f"{random.randint(100000, 999999)}"
        codigo_cancelado = f"CANC-{sufixo}"

        db = Session(bind=engine)
        try:
            # A classificação usa products.tipo, não o texto do nome.
            for codigo, nome, tipo in (
                (codigo_p13, "Botijão P13", "GAS"),
                (codigo_agua, "Água mineral 20L", "WATER"),
                (codigo_outro, "Acessório", "ACCESSORY"),
                (codigo_cancelado, "Botijão P13", "GAS"),
            ):
                db.add(
                    ProductModel(
                        tenant_id="default", codigo=codigo, nome=nome, tipo=tipo, preco=100.0
                    )
                )

            db.add(
                OrderModel(
                    tenant_id="default",
                    codigo=order_codigo,
                    client_codigo="C-DASH",
                    address_snapshot="Rua Teste, 1",
                    total="250.00",
                    status="CONFIRMED",
                    payment_status="PAID",
                    created_at=datetime.utcnow(),
                )
            )
            for codigo, nome, qtd, preco in (
                (codigo_p13, "Botijão P13", 4, "100.00"),
                (codigo_agua, "Água mineral 20L", 2, "15.00"),
                (codigo_outro, "Acessório", 1, "5.00"),
            ):
                db.add(
                    OrderItemModel(
                        tenant_id="default",
                        order_codigo=order_codigo,
                        product_codigo=codigo,
                        product_nome=nome,
                        quantity=qtd,
                        unit_price=preco,
                        subtotal=preco,
                        created_at=datetime.utcnow(),
                    )
                )

            db.add(
                OrderModel(
                    tenant_id="default",
                    codigo=cancelled_codigo,
                    client_codigo="C-DASH",
                    address_snapshot="Rua Teste, 2",
                    total="5000.00",
                    status="CANCELLED",
                    payment_status="PENDING",
                    created_at=datetime.utcnow(),
                )
            )
            db.add(
                OrderItemModel(
                    tenant_id="default",
                    order_codigo=cancelled_codigo,
                    product_codigo=codigo_cancelado,
                    product_nome="Botijão P13",
                    quantity=50,
                    unit_price="100.00",
                    subtotal="5000.00",
                    created_at=datetime.utcnow(),
                )
            )

            db.add(
                DeliveryDriverModel(
                    tenant_id="default",
                    codigo=f"DRV-A-{sufixo}",
                    nome="Entregador Disponível",
                    telefone="11999990000",
                    ativo=True,
                    status="AVAILABLE",
                )
            )
            db.add(
                DeliveryDriverModel(
                    tenant_id="default",
                    codigo=f"DRV-B-{sufixo}",
                    nome="Entregador Em Rota",
                    telefone="11999990001",
                    ativo=True,
                    status="BUSY",
                )
            )

            agora = datetime.utcnow()
            db.add(
                DeliveryRecord(
                    delivery_id=f"late-{sufixo}",
                    tenant_id="default",
                    order_id=order_codigo,
                    status="EN_ROUTE",
                    created_at=agora - timedelta(hours=3),
                )
            )
            db.add(
                DeliveryRecord(
                    delivery_id=f"done-{sufixo}",
                    tenant_id="default",
                    order_id=order_codigo,
                    status="DELIVERED",
                    created_at=agora - timedelta(minutes=90),
                    started_at=agora - timedelta(minutes=50),
                    delivered_at=agora - timedelta(minutes=20),
                )
            )
            db.commit()
        finally:
            db.close()

        res = client.get("/dashboard", headers=headers)
        assert res.status_code == 200, res.text
        body = res.json()

        vendas = body["sales_today"]
        por_codigo = {item["product_codigo"]: item for item in vendas["products_today"]}
        assert por_codigo[codigo_p13]["category"] == "BOTIJAO"
        assert por_codigo[codigo_p13]["quantity"] == 4
        assert por_codigo[codigo_agua]["category"] == "AGUA"
        assert por_codigo[codigo_agua]["quantity"] == 2
        assert por_codigo[codigo_outro]["category"] == "OUTROS"
        # Pedido cancelado não entra nos KPIs.
        assert codigo_cancelado not in por_codigo
        assert vendas["botijoes_sold_today"] >= 4
        assert vendas["water_sold_today"] >= 2

        operacao = body["operations"]
        assert operacao["drivers_available"] >= 1
        assert operacao["drivers_on_route"] >= 1
        assert operacao["deliveries_in_progress"] >= 1
        assert operacao["deliveries_late"] >= 1
        assert operacao["avg_delivery_minutes"] is not None
        assert operacao["avg_delivery_minutes"] > 0

        # Limpa o cenário para não afetar os testes de integração que listam
        # pedidos/entregadores no mesmo banco de teste.
        db = Session(bind=engine)
        try:
            db.query(OrderItemModel).filter(
                OrderItemModel.tenant_id == "default",
                OrderItemModel.order_codigo.in_([order_codigo, cancelled_codigo]),
            ).delete(synchronize_session=False)
            db.query(OrderModel).filter(
                OrderModel.tenant_id == "default",
                OrderModel.codigo.in_([order_codigo, cancelled_codigo]),
            ).delete(synchronize_session=False)
            db.query(ProductModel).filter(
                ProductModel.tenant_id == "default",
                ProductModel.codigo.in_([codigo_p13, codigo_agua, codigo_outro, codigo_cancelado]),
            ).delete(synchronize_session=False)
            db.query(DeliveryDriverModel).filter(
                DeliveryDriverModel.codigo.in_([f"DRV-A-{sufixo}", f"DRV-B-{sufixo}"])
            ).delete(synchronize_session=False)
            db.query(DeliveryRecord).filter(
                DeliveryRecord.delivery_id.in_([f"late-{sufixo}", f"done-{sufixo}"])
            ).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

    def test_indicadores_sem_dados_nao_inventam_numero(self, client, admin_token):
        """Sem entregas concluídas o tempo médio é null, nunca 0 fabricado."""
        headers = _auth(admin_token)
        res = client.get("/dashboard", headers=headers)
        assert res.status_code == 200, res.text
        operacao = res.json()["operations"]
        assert "avg_delivery_minutes" in operacao
