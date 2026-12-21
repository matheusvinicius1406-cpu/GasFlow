"""Sequência de códigos de pedidos e clientes (regressão Sprint 2.1/2.3).

O gerador antigo usava a última linha por `id` e `int(codigo) + 1`. Isso
colidia quando existia um código maior inserido antes de outro menor (ex.:
pedidos de teste/legado) ou estourava com código não numérico. Cobre também o
rollback da sessão em falha de unicidade para não deixar a sessão em
`PendingRollbackError`.
"""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.order.entity import Order
from app.infrastructure.repositories.client_model import ClientModel
from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository


def _order_row(codigo: str, tenant_id: str = "default") -> OrderModel:
    return OrderModel(
        tenant_id=tenant_id,
        codigo=codigo,
        client_codigo="000001",
        address_snapshot="Rua das Flores, 120 - Centro",
        status="PENDING",
        subtotal=0,
        delivery_fee=0,
        discount=0,
        total=0,
        payment_status="PENDING",
        source="MANUAL",
    )


def _client_row(codigo: str, telefone: str, tenant_id: str = "default") -> ClientModel:
    return ClientModel(
        tenant_id=tenant_id,
        codigo=codigo,
        nome="Cliente Teste",
        telefone=telefone,
        rua="Rua das Flores",
        numero="120",
        bairro="Centro",
    )


class TestProximoCodigo:
    def test_pedidos_usa_maior_codigo_numerico_e_ignora_legado_ou_outro_tenant(self):
        engine = create_engine("sqlite://")
        OrderModel.__table__.create(engine)
        db = Session(engine)
        try:
            db.add_all(
                [
                    _order_row("999106"),
                    _order_row("999105"),  # id maior, código menor
                    _order_row("LEGADO"),  # não numérico
                    _order_row("999999", tenant_id="outro"),
                ]
            )
            db.commit()
            repo = SQLAlchemyOrderRepository(db, "default")
            assert repo.proximo_codigo() == "999107"
        finally:
            db.close()
            engine.dispose()

    def test_pedidos_sem_registros_comeca_em_000001(self):
        engine = create_engine("sqlite://")
        OrderModel.__table__.create(engine)
        db = Session(engine)
        try:
            assert SQLAlchemyOrderRepository(db, "default").proximo_codigo() == "000001"
        finally:
            db.close()
            engine.dispose()

    def test_clientes_usa_maior_codigo_numerico_e_ignora_legado_ou_outro_tenant(self):
        engine = create_engine("sqlite://")
        ClientModel.__table__.create(engine)
        db = Session(engine)
        try:
            db.add_all(
                [
                    _client_row("000010", "11988887777"),
                    _client_row("000009", "11988887778"),
                    _client_row("LEGADO", "11988887779"),
                    _client_row("999999", "11988887780", tenant_id="outro"),
                ]
            )
            db.commit()
            repo = SQLAlchemyClientRepository(db, "default")
            assert repo.proximo_codigo() == "000011"
        finally:
            db.close()
            engine.dispose()


class TestOrderRepositoryRollback:
    def test_criar_duplicado_faz_rollback_e_sessao_continua_utilizavel(self):
        engine = create_engine("sqlite://")
        OrderModel.__table__.create(engine)
        db = Session(engine)
        try:
            db.add(_order_row("000001"))
            db.commit()
            repo = SQLAlchemyOrderRepository(db, "default")
            duplicate = Order(
                codigo="000001",
                client_codigo="000001",
                address_snapshot="Rua das Flores, 120 - Centro",
            )
            try:
                repo.criar(duplicate)
                raise AssertionError("deveria falhar por código duplicado")
            except IntegrityError:
                pass
            # Antes: PendingRollbackError em qualquer query seguinte.
            assert db.execute(text("SELECT COUNT(*) FROM orders")).scalar_one() == 1
        finally:
            db.close()
            engine.dispose()
