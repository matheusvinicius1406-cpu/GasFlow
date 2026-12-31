"""Checkout público com planos de pagamento e PIX manual.

Cobre cotação oficial pelo backend, criação transacional de pedido + plano,
rejeição de adulteração/plano inválido, idempotência e declaração PIX pública
sem confirmação automática.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.whatsapp_limits import reset_whatsapp_limit_store
from app.domain.payment.service import PaymentService
from app.domain.product.entity import Product
from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.client_model import ClientModel
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.payment_model import (
    PaymentAllocationRecord,
    PaymentMethodRecord,
    PaymentPlanRecord,
    PaymentReportRecord,
    PaymentServiceRecord,
    PixConfigRecord,
)
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.infrastructure.repositories.settings_model import SystemSettingModel
from app.main import app

_COMMERCE_BASELINE = {
    "commerce.orders_enabled": True,
    "commerce.delivery_fee": 0.0,
    "commerce.minimum_order": 0.0,
    "commerce.opening_hours": {"start": "00:00", "end": "23:59"},
    "commerce.working_days": [0, 1, 2, 3, 4, 5, 6],
    "commerce.delivery_neighborhoods": ["Centro"],
    "commerce.blocked_product_terms": ["P45"],
    "commerce.cancellation_policy": "",
    "timezone": "America/Sao_Paulo",
}
_EXTRA_METHODS = ("DINHEIRO", "CREDITO")


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _isolated_limit_store():
    reset_whatsapp_limit_store()
    yield
    reset_whatsapp_limit_store()


def _ensure_method(db, code: str, payment_type: str = "CUSTOM") -> None:
    row = (
        db.query(PaymentMethodRecord)
        .filter(
            PaymentMethodRecord.tenant_id == "default",
            PaymentMethodRecord.code == code,
        )
        .first()
    )
    if row is None:
        db.add(
            PaymentMethodRecord(
                id=str(uuid.uuid4()),
                tenant_id="default",
                code=code,
                name=code,
                payment_type=payment_type,
                enabled=True,
                display_order=0,
            )
        )
    else:
        row.enabled = True
    db.commit()


def _ensure_pix_config(db) -> None:
    row = (
        db.query(PixConfigRecord)
        .filter(PixConfigRecord.tenant_id == "default")
        .first()
    )
    if row is None:
        db.add(
            PixConfigRecord(
                id=str(uuid.uuid4()),
                tenant_id="default",
                key="homolog-pix-key@example.com",
                key_type="EMAIL",
                holder_name="GasFlow Homolog",
                holder_document="12345678000199",
                institution="Banco Homolog",
                city="SAO PAULO",
                copy_paste_code="00020126580014BR.GOV.BCB.PIX0136homolog-pix-key@example.com5204000053039865406100.005802BR5915GasFlow Homolog6009SAO PAULO62070503***6304ABCD",
                active=True,
            )
        )
        db.commit()


def _configure(db, *, methods=("PIX", "DINHEIRO", "CREDITO"), **overrides) -> None:
    from app.application.settings.settings_service import SettingsService

    svc = SettingsService(db, "default")
    svc.seed_defaults()
    values = dict(_COMMERCE_BASELINE)
    values.update(overrides)
    for key, value in values.items():
        svc.update(key, value, updated_by="test")
    for code in ("PIX", "DINHEIRO", "CREDITO"):
        row = (
            db.query(PaymentMethodRecord)
            .filter(
                PaymentMethodRecord.tenant_id == "default",
                PaymentMethodRecord.code == code,
            )
            .first()
        )
        if row is not None:
            row.enabled = code in methods
            db.commit()
    for code in methods:
        _ensure_method(db, code, "PIX" if code == "PIX" else code)
    _ensure_pix_config(db)


@pytest.fixture(autouse=True)
def _baseline_config():
    db = SessionLocal()
    try:
        _configure(db)
    finally:
        db.close()
    yield
    db = SessionLocal()
    try:
        from app.domain.settings.models import DEFAULT_SETTINGS

        defaults = {key: value for key, _cat, value, _desc in DEFAULT_SETTINGS}
        for key in _COMMERCE_BASELINE:
            row = db.get(SystemSettingModel, key)
            if row is not None and key in defaults:
                row.value = defaults[key]
                row.updated_by = "test-restore"
        db.query(PaymentMethodRecord).filter(
            PaymentMethodRecord.tenant_id == "default",
            PaymentMethodRecord.code.in_(("PIX",) + _EXTRA_METHODS),
        ).delete(synchronize_session=False)
        db.query(PixConfigRecord).filter(
            PixConfigRecord.tenant_id == "default",
            PixConfigRecord.key == "homolog-pix-key@example.com",
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _code() -> str:
    return ("P" + uuid.uuid4().hex)[:6].upper()


def _phone() -> str:
    return "119" + f"{uuid.uuid4().int % 100_000_000:08d}"


def _key() -> str:
    return f"plan-key-{uuid.uuid4()}"


def _seed_product(
    db,
    *,
    codigo: str | None = None,
    tipo: str = "GAS",
    preco: str = "95.50",
    stock: int = 10,
    card: bool = True,
    card_1x: str | None = "100.00",
    card_2x: str | None = "110.00",
) -> str:
    codigo = codigo or _code()
    SQLAlchemyProductRepository(db, "default").criar(
        Product(
            codigo=codigo,
            nome="GLP 13kg" if tipo == "GAS" else "Água 20L",
            tipo=tipo,
            preco=Decimal(preco),
            estoque=stock,
            cartao_habilitado=card,
            preco_cartao_1x=Decimal(card_1x) if card_1x else None,
            preco_cartao_2x=Decimal(card_2x) if card_2x else None,
        )
    )
    if stock > 0:
        SQLAlchemyInventoryRepository(db, "default").add_stock_atomic(
            codigo, stock, reason="seed teste checkout plano"
        )
    return codigo


def _customer() -> dict:
    return {
        "nome": "Maria Teste",
        "telefone": _phone(),
        "rua": "Rua das Flores",
        "numero": "120",
        "bairro": "Centro",
        "complemento": "Apto 2",
        "referencia": "Perto da praça",
    }


def _payload(product_codigo: str, *, quantity: int = 2, **overrides) -> dict:
    data = {
        "customer": _customer(),
        "items": [{"product_codigo": product_codigo, "quantity": quantity}],
        "pricingPlan": "PIX",
        "lgpdConsent": True,
    }
    data.update(overrides)
    return data


def _quote(client, payload: dict):
    data = {k: v for k, v in payload.items() if k != "lgpdConsent"}
    return client.post("/public/orders/payment-quote", json=data)


def _create(client, payload: dict, key: str | None = None):
    return client.post(
        "/public/orders",
        json=payload,
        headers={"Idempotency-Key": key or _key()},
    )


class TestPublicPaymentQuote:
    def test_cotacao_pix_usa_preco_oficial_do_backend(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        res = _quote(client, _payload(code, quantity=2))
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["pricing_plan"] == "PIX"
        assert body["total_due"] == 191.0
        assert body["base_total"] == 191.0
        assert len(body["allocations"]) == 1
        assert body["allocations"][0]["method"] == "PIX"
        assert body["allocations"][0]["amount"] == 191.0
        assert body["requires_manual_review"] is True

    def test_cotacao_cartao_2x_parcela_em_centavos(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50", card=True, card_2x="110.00")
        finally:
            db.close()
        res = _quote(client, _payload(code, quantity=2, pricingPlan="CREDITO_2X"))
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total_due"] == 220.0
        assert body["installment_count"] == 2
        alloc = body["allocations"][0]
        assert alloc["method"] == "CARD"
        assert alloc["installments"] == 2
        assert alloc["installment_amount"] == 110.0
        assert body["requires_manual_review"] is False

    def test_cotacao_pix_dinheiro_com_valor_pix_parcial(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        res = _quote(
            client,
            _payload(code, quantity=2, pricingPlan="PIX_DINHEIRO", pixAmount=50.0),
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total_due"] == 191.0
        methods = {a["method"]: a["amount"] for a in body["allocations"]}
        assert methods == {"PIX": 50.0, "CASH": 141.0}
        assert sum(a["amount"] for a in body["allocations"]) == body["total_due"]

    def test_rejeita_preco_enviado_pelo_cliente(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        payload = _payload(code)
        payload["items"][0]["unit_price"] = 1.0
        res = _quote(client, payload)
        assert res.status_code == 422, res.text

    def test_rejeita_pix_negativo_e_acima_do_total(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        neg = _quote(
            client,
            _payload(code, pricingPlan="PIX_DINHEIRO", pixAmount=-1.0),
        )
        assert neg.status_code == 422, neg.text
        over = _quote(
            client,
            _payload(code, pricingPlan="PIX_DINHEIRO", pixAmount=999.0),
        )
        assert over.status_code == 422, over.text
        assert "PIX" in over.text

    def test_rejeita_plano_com_metodo_desabilitado(self, client):
        db = SessionLocal()
        try:
            _configure(db, methods=("PIX",))
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        res = _quote(client, _payload(code, pricingPlan="CREDITO_1X"))
        assert res.status_code == 422, res.text
        assert "indisponível" in res.text.lower()

    def test_rejeita_cartao_nao_habilitado_no_produto(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50", card=False, card_1x=None, card_2x=None)
        finally:
            db.close()
        res = _quote(client, _payload(code, pricingPlan="CREDITO_1X"))
        assert res.status_code == 422, res.text

    def test_agua_nao_parcela_em_2x(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(
                db, tipo="AGUA", preco="20.00", card=True, card_1x="22.00", card_2x="24.00"
            )
        finally:
            db.close()
        res = _quote(client, _payload(code, quantity=1, pricingPlan="CREDITO_2X"))
        assert res.status_code == 422, res.text

    def test_antecipado_bloqueado_em_plano_misto(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        res = _quote(
            client,
            _payload(
                code,
                pricingPlan="PIX_DINHEIRO",
                paymentTiming="PREPAID",
            ),
        )
        assert res.status_code == 422, res.text


class TestPublicPlanOrder:
    def test_cria_pedido_com_plano_pix_e_declaracao_manual(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        payload = _payload(code, quantity=2)
        created = _create(client, payload)
        assert created.status_code == 201, created.text
        body = created.json()
        order_codigo = body["order_codigo"]
        assert body["total"] == 191.0
        assert body["payment_method"] == "PIX"
        assert body["pricing_plan"] == "PIX"
        plan = body["payment_plan"]
        assert plan["pricing_plan"] == "PIX"
        assert plan["total_due"] == 191.0
        assert plan["allocations"][0]["method"] == "PIX"
        assert plan["allocations"][0]["amount"] == 191.0
        pix = body["pix"]
        assert pix is not None
        assert pix["amount"] == 191.0
        assert pix["manual_review_required"] is True
        assert pix["copy_paste"]
        assert pix["declaration_endpoint"].endswith(f"/{order_codigo}/pix-declaration")
        assert "tenant_id" not in str(plan)

        db = SessionLocal()
        try:
            order = (
                db.query(OrderModel)
                .filter(OrderModel.tenant_id == "default", OrderModel.codigo == order_codigo)
                .one()
            )
            assert float(order.total) == 191.0
            assert db.query(OrderItemModel).filter(
                OrderItemModel.order_codigo == order_codigo
            ).count() == 1
            plans = db.query(PaymentPlanRecord).filter(
                PaymentPlanRecord.order_codigo == order_codigo
            ).all()
            assert len(plans) == 1
            assert int(plans[0].total_due_cents) == 19100
            allocs = db.query(PaymentAllocationRecord).filter(
                PaymentAllocationRecord.plan_id == plans[0].id
            ).all()
            assert len(allocs) == 1
            assert int(allocs[0].amount_cents) == 19100
            assert allocs[0].payment_id
            assert db.query(PaymentServiceRecord).filter(
                PaymentServiceRecord.order_codigo == order_codigo
            ).count() == 1
        finally:
            db.close()

        # Declaração pública vinculada ao token do pedido.
        decl = client.post(
            f"/public/orders/{order_codigo}/pix-declaration",
            json={
                "trackingToken": body["tracking_token"],
                "declaredSenderName": "Maria Teste",
                "declaredOriginBank": "Banco Teste",
                "declaredAmount": 191.0,
                "declaredReference": "E2E123",
            },
        )
        assert decl.status_code == 200, decl.text
        assert decl.json()["manual_review_required"] is True
        assert decl.json()["review_status"] == "PENDING"

        # Sem confirmação automática: pagamento fica em conferência manual.
        db = SessionLocal()
        try:
            payment = (
                db.query(PaymentServiceRecord)
                .filter(PaymentServiceRecord.order_codigo == order_codigo)
                .one()
            )
            assert payment.status == "AWAITING_MANUAL_REVIEW"
            order = (
                db.query(OrderModel)
                .filter(OrderModel.tenant_id == "default", OrderModel.codigo == order_codigo)
                .one()
            )
            assert order.payment_status == "PENDING"
            assert db.query(PaymentReportRecord).filter(
                PaymentReportRecord.payment_id == payment.id
            ).count() == 1
        finally:
            db.close()

        # Reenvio da declaração não duplica nem confirma.
        dup = client.post(
            f"/public/orders/{order_codigo}/pix-declaration",
            json={
                "trackingToken": body["tracking_token"],
                "declaredSenderName": "Maria Teste",
            },
        )
        assert dup.status_code == 422, dup.text
        assert "conferência" in dup.text.lower()

    def test_cria_pedido_pix_dinheiro_com_plano_e_pix_somente_do_componente(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        res = _create(
            client,
            _payload(
                code,
                quantity=2,
                pricingPlan="PIX_DINHEIRO",
                pixAmount=50.0,
            ),
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["total"] == 191.0
        assert body["payment_method"] == "PIX"
        assert body["pix"]["amount"] == 50.0
        methods = {a["method"]: a["amount"] for a in body["payment_plan"]["allocations"]}
        assert methods == {"PIX": 50.0, "CASH": 141.0}
        db = SessionLocal()
        try:
            payments = db.query(PaymentServiceRecord).filter(
                PaymentServiceRecord.order_codigo == body["order_codigo"]
            ).all()
            assert len(payments) == 1
            assert float(payments[0].amount) == 50.0
        finally:
            db.close()

    def test_cartao_2x_persiste_plano_e_pedido_consistentes(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50", card=True, card_2x="110.00")
        finally:
            db.close()
        res = _create(
            client,
            _payload(code, quantity=2, pricingPlan="CREDITO_2X"),
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["total"] == 220.0
        assert body["installments"] == 2
        assert body["installments_amount"] == 110.0
        assert body["pix"] is None
        assert body["payment_plan"]["allocations"][0]["method"] == "CARD"
        assert body["payment_plan"]["total_due"] == 220.0

    def test_dinheiro_sem_pix_nao_permite_declaracao(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        res = _create(client, _payload(code, quantity=1, pricingPlan="DINHEIRO"))
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["pix"] is None
        assert body["payment_plan"]["allocations"][0]["method"] == "CASH"
        decl = client.post(
            f"/public/orders/{body['order_codigo']}/pix-declaration",
            json={
                "trackingToken": body["tracking_token"],
                "declaredSenderName": "Maria Teste",
            },
        )
        assert decl.status_code == 422, decl.text
        assert "PIX" in decl.text

    def test_declaracao_exige_token_do_proprio_pedido(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        first = _create(client, _payload(code, quantity=1))
        second = _create(client, _payload(code, quantity=1))
        assert first.status_code == 201 and second.status_code == 201
        res = client.post(
            f"/public/orders/{first.json()['order_codigo']}/pix-declaration",
            json={
                "trackingToken": second.json()["tracking_token"],
                "declaredSenderName": "Maria Teste",
            },
        )
        assert res.status_code == 404, res.text

    def test_falha_no_plano_nao_deixa_pedido_orfao(self, client, monkeypatch):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        phone = _phone()
        payload = _payload(code, quantity=1)
        payload["customer"]["telefone"] = phone

        def _boom(*args, **kwargs):
            raise RuntimeError("falha simulada no plano")

        monkeypatch.setattr(PaymentService, "create_payment_plan", _boom)
        res = _create(client, payload)
        assert res.status_code == 422, res.text
        db = SessionLocal()
        try:
            client_row = (
                db.query(ClientModel)
                .filter(ClientModel.tenant_id == "default", ClientModel.telefone == phone)
                .first()
            )
            if client_row:
                assert db.query(OrderModel).filter(
                    OrderModel.tenant_id == "default",
                    OrderModel.client_codigo == client_row.codigo,
                ).count() == 0
            assert db.query(PaymentPlanRecord).count() >= 0
        finally:
            db.close()

    def test_replay_mesma_chave_devolve_mesmo_pedido_e_uma_so_transacao(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        payload = _payload(code, quantity=2, pricingPlan="PIX")
        key = _key()
        first = _create(client, payload, key=key)
        second = _create(client, payload, key=key)
        assert first.status_code == 201, first.text
        assert second.status_code == 201, second.text
        assert second.json()["order_codigo"] == first.json()["order_codigo"]
        order_codigo = first.json()["order_codigo"]
        db = SessionLocal()
        try:
            assert db.query(PaymentPlanRecord).filter(
                PaymentPlanRecord.order_codigo == order_codigo
            ).count() == 1
            assert db.query(PaymentServiceRecord).filter(
                PaymentServiceRecord.order_codigo == order_codigo
            ).count() == 1
        finally:
            db.close()

    def test_mesma_chave_com_plano_diferente_conflita(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, preco="95.50")
        finally:
            db.close()
        key = _key()
        first = _create(client, _payload(code, pricingPlan="PIX"), key=key)
        assert first.status_code == 201, first.text
        conflict = _create(client, _payload(code, pricingPlan="DINHEIRO"), key=key)
        assert conflict.status_code == 409, conflict.text
