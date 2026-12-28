"""Pedidos e acompanhamento públicos (Sprint 2.1).

Cobre contrato, reuso de regras de pedido/estoque/preço, idempotência
(replay/ conflito / expiração), consentimento LGPD auditável, honeypot, rate
limit por telefone/IP, isolamento entre tenants e acompanhamento mínimo sem
PII (token dedicado vs. token de entregador).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.application.tracking import public_order_tracking as pot
from app.application.tracking.public_tracking import (
    issue_public_tracking_token,
    verify_public_tracking_token,
)
from app.core.whatsapp_limits import reset_whatsapp_limit_store
from app.domain.client.entity import Client
from app.domain.product.entity import Product
from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.client_model import ClientModel
from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
from app.infrastructure.repositories.delivery_persistence_model import IdempotencyKeyRecord
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.payment_model import PaymentMethodRecord
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.infrastructure.repositories.settings_model import SystemSettingModel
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


def _ensure_payment_pix(db) -> PaymentMethodRecord:
    row = (
        db.query(PaymentMethodRecord)
        .filter(
            PaymentMethodRecord.tenant_id == "default",
            PaymentMethodRecord.code == "PIX",
        )
        .first()
    )
    if row is None:
        row = PaymentMethodRecord(
            id=str(uuid.uuid4()),
            tenant_id="default",
            code="PIX",
            name="PIX",
            payment_type="PIX",
            enabled=True,
            display_order=0,
        )
        db.add(row)
    else:
        row.enabled = True
    db.commit()
    return row


def _configure_commerce(db, **overrides) -> None:
    from app.application.settings.settings_service import SettingsService

    svc = SettingsService(db, "default")
    svc.seed_defaults()
    values = dict(_COMMERCE_BASELINE)
    values.update(overrides)
    for key, value in values.items():
        svc.update(key, value, updated_by="test")
    _ensure_payment_pix(db)


@pytest.fixture(autouse=True)
def _baseline_commercial_config():
    # Baseline comercial válida para o módulo; cada teste pode sobrescrever.
    db = SessionLocal()
    try:
        _configure_commerce(db)
    finally:
        db.close()
    yield


@pytest.fixture(scope="module", autouse=True)
def _restore_commercial_config():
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
            PaymentMethodRecord.code == "PIX",
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _code(prefix: str = "P") -> str:
    return (prefix + uuid.uuid4().hex)[:6].upper()


def _phone() -> str:
    return "119" + f"{uuid.uuid4().int % 100_000_000:08d}"


def _key() -> str:
    return f"test-key-{uuid.uuid4()}"


def _seed_product(
    db,
    *,
    codigo: str,
    preco: str = "95.50",
    stock: int = 10,
    ativo: bool = True,
    tenant_id: str = "default",
    nome: str = "GLP 13kg",
):
    SQLAlchemyProductRepository(db, tenant_id).criar(
        Product(
            codigo=codigo,
            nome=nome,
            tipo="GAS",
            preco=preco,
            estoque=stock,
            ativo=ativo,
        )
    )
    if stock > 0:
        SQLAlchemyInventoryRepository(db, tenant_id).add_stock_atomic(
            codigo, stock, reason="seed teste pedido público"
        )
    return codigo


def _payload(
    product_codigo: str,
    *,
    phone: str | None = None,
    quantity: int = 2,
    lgpd: bool = True,
    **overrides,
) -> dict:
    data = {
        "customer": {
            "nome": "Maria Teste",
            "telefone": phone or _phone(),
            "rua": "Rua das Flores",
            "numero": "120",
            "bairro": "Centro",
            "complemento": "Apto 2",
            "referencia": "Perto da praça",
        },
        "items": [{"product_codigo": product_codigo, "quantity": quantity}],
        "payment_method": "PIX",
        "notes": "Entregar na portaria",
        "lgpdConsent": lgpd,
    }
    data.update(overrides)
    return data


def _post_order(client, payload: dict, key: str | None = None):
    return client.post(
        "/public/orders",
        json=payload,
        headers={"Idempotency-Key": key or _key()},
    )


class TestCreatePublicOrder:
    def test_cria_pedido_com_regras_do_backend_e_prova_lgpd(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="95.50", stock=10)
        finally:
            db.close()

        phone = _phone()
        key = _key()
        payload = _payload(code, phone=phone, quantity=2)

        res = _post_order(client, payload, key=key)
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["order_codigo"].isdigit() and len(body["order_codigo"]) == 6
        assert body["status"] == "PENDING"
        assert body["payment_status"] == "PENDING"
        assert body["payment_method"] == "PIX"
        assert body["subtotal"] == 191.0
        assert body["delivery_fee"] == 0.0
        assert body["discount"] == 0.0
        assert body["total"] == 191.0
        assert body["tracking_token"]
        assert body["tracking_expires_in"] == 7 * 24 * 3600

        # Resposta de criação não devolve PII do cliente.
        assert phone not in res.text
        assert "Maria Teste" not in res.text
        assert "Rua das Flores" not in res.text

        db = SessionLocal()
        try:
            order = (
                db.query(OrderModel)
                .filter(
                    OrderModel.tenant_id == "default",
                    OrderModel.codigo == body["order_codigo"],
                )
                .one()
            )
            assert order.source == "WEB"
            assert order.status == "PENDING"
            assert order.total == Decimal("191.00")
            assert order.address_snapshot == (
                "Rua das Flores, 120 - Centro (Apto 2) - Ref: Perto da praça"
            )

            client_row = (
                db.query(ClientModel)
                .filter(
                    ClientModel.tenant_id == "default",
                    ClientModel.telefone == phone,
                )
                .one()
            )
            assert client_row.nome == "Maria Teste"
            assert client_row.tipo == "CONSUMER"
            assert client_row.ativo is True
            assert order.client_codigo == client_row.codigo

            item = (
                db.query(OrderItemModel)
                .filter(
                    OrderItemModel.tenant_id == "default",
                    OrderItemModel.order_codigo == body["order_codigo"],
                )
                .one()
            )
            assert item.product_codigo == code
            assert item.product_nome == "GLP 13kg"
            assert item.quantity == 2
            assert item.unit_price == Decimal("95.50")
            assert item.subtotal == Decimal("191.00")

            record = (
                db.query(IdempotencyKeyRecord)
                .filter(
                    IdempotencyKeyRecord.tenant_id == "default",
                    IdempotencyKeyRecord.key == f"public_order:{key}",
                )
                .one()
            )
            assert record.expires_at is not None
            assert record.expires_at > datetime.utcnow() + timedelta(hours=23)

            audit = (
                db.query(AuthAuditModel)
                .filter(
                    AuthAuditModel.action == "LGPD_PRIVACY_NOTICE_ACK",
                    AuthAuditModel.resource == "order",
                    AuthAuditModel.resource_id == body["order_codigo"],
                )
                .one()
            )
            assert audit.actor_type == "CUSTOMER"
            assert audit.details == {
                "notice_version": "1.0",
                "channel": "public_order",
            }
            # A prova de ciência não carrega PII.
            details_text = json.dumps(audit.details, ensure_ascii=False)
            assert phone not in details_text
            assert "Maria" not in details_text
            assert "Rua das Flores" not in details_text
        finally:
            db.close()

    def test_replay_mesma_chave_e_mesmo_payload_devolve_mesmo_pedido(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        phone = _phone()
        key = _key()
        payload = _payload(code, phone=phone, quantity=1)

        first = _post_order(client, payload, key=key)
        assert first.status_code == 201, first.text
        second = _post_order(client, payload, key=key)
        assert second.status_code == 201, second.text

        assert second.json()["order_codigo"] == first.json()["order_codigo"]
        assert second.json()["tracking_token"] == first.json()["tracking_token"]

        db = SessionLocal()
        try:
            client_row = (
                db.query(ClientModel)
                .filter(ClientModel.tenant_id == "default", ClientModel.telefone == phone)
                .one()
            )
            orders = (
                db.query(OrderModel)
                .filter(
                    OrderModel.tenant_id == "default",
                    OrderModel.client_codigo == client_row.codigo,
                )
                .all()
            )
            assert len(orders) == 1
            audits = (
                db.query(AuthAuditModel)
                .filter(
                    AuthAuditModel.action == "LGPD_PRIVACY_NOTICE_ACK",
                    AuthAuditModel.resource_id == first.json()["order_codigo"],
                )
                .all()
            )
            assert len(audits) == 1
        finally:
            db.close()

    def test_mesma_chave_com_payload_diferente_conflita_409(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        phone = _phone()
        key = _key()
        payload = _payload(code, phone=phone, quantity=1)
        first = _post_order(client, payload, key=key)
        assert first.status_code == 201, first.text

        changed = _payload(code, phone=phone, quantity=1)
        changed["notes"] = "Outro pedido com a mesma chave"
        conflict = _post_order(client, changed, key=key)
        assert conflict.status_code == 409, conflict.text

        db = SessionLocal()
        try:
            client_row = (
                db.query(ClientModel)
                .filter(ClientModel.tenant_id == "default", ClientModel.telefone == phone)
                .one()
            )
            count = (
                db.query(OrderModel)
                .filter(
                    OrderModel.tenant_id == "default",
                    OrderModel.client_codigo == client_row.codigo,
                )
                .count()
            )
            assert count == 1
        finally:
            db.close()

    def test_chave_expirada_permite_novo_pedido(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        phone = _phone()
        key = _key()
        first = _post_order(client, _payload(code, phone=phone, quantity=1), key=key)
        assert first.status_code == 201, first.text

        db = SessionLocal()
        try:
            record = (
                db.query(IdempotencyKeyRecord)
                .filter(
                    IdempotencyKeyRecord.tenant_id == "default",
                    IdempotencyKeyRecord.key == f"public_order:{key}",
                )
                .one()
            )
            record.expires_at = datetime.utcnow() - timedelta(minutes=1)
            db.commit()
        finally:
            db.close()

        changed = _payload(code, phone=phone, quantity=2)
        second = _post_order(client, changed, key=key)
        assert second.status_code == 201, second.text
        assert second.json()["order_codigo"] != first.json()["order_codigo"]

    def test_sem_idempotency_key_422(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        phone = _phone()
        res = client.post("/public/orders", json=_payload(code, phone=phone))
        assert res.status_code == 422
        db = SessionLocal()
        try:
            assert (
                db.query(ClientModel)
                .filter(ClientModel.telefone == phone)
                .count()
                == 0
            )
        finally:
            db.close()

    def test_sem_consentimento_lgpd_422(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        phone = _phone()
        res = _post_order(client, _payload(code, phone=phone, lgpd=False))
        assert res.status_code == 422
        assert client.get("/public/catalog/products").status_code == 200
        db = SessionLocal()
        try:
            assert db.query(OrderModel).filter(OrderModel.source == "WEB").count() >= 0
            assert (
                db.query(ClientModel)
                .filter(ClientModel.telefone == phone)
                .count()
                == 0
            )
        finally:
            db.close()

    def test_honeypot_rejeitado_400(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        phone = _phone()
        payload = _payload(code, phone=phone)
        payload["website"] = "http://bot.example"
        res = _post_order(client, payload)
        assert res.status_code == 400
        db = SessionLocal()
        try:
            assert (
                db.query(ClientModel)
                .filter(ClientModel.telefone == phone)
                .count()
                == 0
            )
        finally:
            db.close()

    @pytest.mark.parametrize(
        "mutation",
        [
            lambda p: p.update({"client_codigo": "000001"}),
            lambda p: p.update({"delivery_fee": 0}),
            lambda p: p.update({"discount": 0}),
            lambda p: p.update({"source": "MANUAL"}),
            lambda p: p["items"][0].update({"unit_price": 0.01}),
            lambda p: p["items"][0].update({"quantity": True}),
            lambda p: p["customer"].update({"id": 1}),
        ],
    )
    def test_campos_internos_proibidos_422(self, client, mutation):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        payload = _payload(code, phone=_phone())
        mutation(payload)
        res = _post_order(client, payload)
        assert res.status_code == 422, res.text[:400]

    def test_produto_inativo_inexistente_outro_tenant_ou_sem_estoque_422_sem_criar_cliente(
        self, client
    ):
        db = SessionLocal()
        try:
            inativo = _seed_product(db, codigo=_code(), stock=5, ativo=False)
            sem_estoque = _seed_product(db, codigo=_code(), stock=1)
            outro = _seed_product(db, codigo=_code(), stock=5, tenant_id="outra_empresa")
        finally:
            db.close()

        cases = [
            (_payload(inativo, phone=_phone()), "desativado"),
            (_payload(_code("X"), phone=_phone()), "não encontrado"),
            (_payload(outro, phone=_phone()), "não encontrado"),
            (_payload(sem_estoque, phone=_phone(), quantity=2), "Estoque insuficiente"),
        ]
        for payload, expected in cases:
            phone = payload["customer"]["telefone"]
            res = _post_order(client, payload)
            assert res.status_code == 422, res.text
            assert expected in res.json()["detail"]
            db = SessionLocal()
            try:
                assert (
                    db.query(ClientModel)
                    .filter(ClientModel.telefone == phone)
                    .count()
                    == 0
                )
            finally:
                db.close()

    def test_mesmo_telefone_em_outro_tenant_nao_vaza_cliente(self, client):
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
            phone = _phone()
            SQLAlchemyClientRepository(db, "outra_empresa").criar(
                Client(
                    codigo="900001",
                    nome="Cliente da Outra Empresa",
                    telefone=phone,
                    rua="Rua Alheia",
                    numero="1",
                    bairro="Bairro Alheio",
                    tipo="CONSUMER",
                    ativo=True,
                )
            )
        finally:
            db.close()

        payload = _payload(code, phone=phone, quantity=1)
        res = _post_order(client, payload)
        assert res.status_code == 201, res.text

        db = SessionLocal()
        try:
            default_client = (
                db.query(ClientModel)
                .filter(ClientModel.tenant_id == "default", ClientModel.telefone == phone)
                .one()
            )
            assert default_client.nome == "Maria Teste"
            other_client = (
                db.query(ClientModel)
                .filter(ClientModel.tenant_id == "outra_empresa", ClientModel.telefone == phone)
                .one()
            )
            assert other_client.nome == "Cliente da Outra Empresa"
            assert other_client.codigo == "900001"
        finally:
            db.close()

    def test_rate_limit_por_telefone(self, client, monkeypatch):
        from app.presentation.api import public_orders

        monkeypatch.setattr(public_orders, "ORDER_PHONE_LIMIT", 2)
        reset_whatsapp_limit_store()

        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        phone = _phone()
        payload = _payload(code, phone=phone, quantity=1)
        assert _post_order(client, payload).status_code == 201
        assert _post_order(client, payload).status_code == 201
        third = _post_order(client, payload)
        assert third.status_code == 429
        assert "telefone" in third.json()["detail"].lower()

    def test_rate_limit_por_ip(self, client, monkeypatch):
        from app.presentation.api import public_orders

        monkeypatch.setattr(public_orders, "ORDER_IP_LIMIT", 2)
        reset_whatsapp_limit_store()

        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="40.00", stock=10)
        finally:
            db.close()

        for _ in range(2):
            res = _post_order(client, _payload(code, phone=_phone(), quantity=1))
            assert res.status_code == 201, res.text
        third = _post_order(client, _payload(code, phone=_phone(), quantity=1))
        assert third.status_code == 429
        assert "endereço" in third.json()["detail"].lower()


class TestPublicOrderTracking:
    def _create(self, client) -> tuple[dict, str]:
        db = SessionLocal()
        try:
            code = _seed_product(db, codigo=_code(), preco="50.00", stock=10)
        finally:
            db.close()
        phone = _phone()
        res = _post_order(client, _payload(code, phone=phone, quantity=1))
        assert res.status_code == 201, res.text
        return res.json(), phone

    def test_acompanhamento_por_token_resposta_minima_sem_pii(self, client):
        created, phone = self._create(client)
        res = client.post(
            "/public/orders/track-by-token",
            json={"token": created["tracking_token"]},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert set(body.keys()) == {
            "order_codigo",
            "status",
            "payment_status",
            "total",
            "created_at",
            "updated_at",
        }
        assert body["order_codigo"] == created["order_codigo"]
        assert body["status"] == "PENDING"
        assert body["total"] == 50.0
        assert phone not in res.text
        assert "Maria Teste" not in res.text
        assert "Rua das Flores" not in res.text
        assert "client_codigo" not in res.text
        assert "items" not in res.text

    def test_token_adulterado_ou_expirado_404(self, client):
        created, _ = self._create(client)
        token = created["tracking_token"]

        body_part, _, sig = token.partition(".")
        tampered = f"{body_part}.{sig[:-1]}{'A' if sig[-1] != 'A' else 'B'}"
        assert (
            client.post(
                "/public/orders/track-by-token", json={"token": tampered}
            ).status_code
            == 404
        )

        expired_body = pot._b64e(
            json.dumps(
                {
                    "t": "default",
                    "o": created["order_codigo"],
                    "exp": 1,
                    "scope": pot.PUBLIC_ORDER_TRACKING_SCOPE,
                }
            ).encode()
        )
        expired = f"{expired_body}.{pot._sign(expired_body)}"
        assert (
            client.post(
                "/public/orders/track-by-token", json={"token": expired}
            ).status_code
            == 404
        )

    def test_escopo_de_token_dedicado_nao_cruza_com_entregador(self, client):
        created, _ = self._create(client)
        order_token = created["tracking_token"]

        # Token de pedido não valida no escopo de entregador...
        assert verify_public_tracking_token(order_token) is None
        assert client.get(f"/public/tracking/{order_token}").status_code == 401

        # ...e token de entregador não vale no acompanhamento de pedido.
        driver_token = issue_public_tracking_token(
            tenant_id="default", driver_id="driver-1", ttl_seconds=3600
        )
        res = client.post(
            "/public/orders/track-by-token", json={"token": driver_token}
        )
        assert res.status_code == 404

    def test_acompanhamento_por_codigo_e_telefone(self, client):
        created, phone = self._create(client)
        res = client.post(
            "/public/orders/track",
            json={"orderCodigo": created["order_codigo"], "telefone": phone},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["order_codigo"] == created["order_codigo"]
        assert body["status"] == "PENDING"
        assert body["tracking_token"]
        assert body["tracking_expires_in"] > 0
        assert phone not in res.text
        assert "Rua das Flores" not in res.text

        # Telefone divergente e código inexistente têm a mesma resposta (não
        # confirma existência do pedido a terceiros).
        wrong_phone = client.post(
            "/public/orders/track",
            json={"orderCodigo": created["order_codigo"], "telefone": _phone()},
        )
        missing = client.post(
            "/public/orders/track",
            json={"orderCodigo": "999999", "telefone": phone},
        )
        assert wrong_phone.status_code == 404
        assert missing.status_code == 404
        assert wrong_phone.json()["detail"] == missing.json()["detail"]

        invalid = client.post(
            "/public/orders/track",
            json={"orderCodigo": "ABC", "telefone": phone},
        )
        assert invalid.status_code == 422

    def test_rate_limit_acompanhamento_por_ip(self, client, monkeypatch):
        from app.presentation.api import public_orders

        created, phone = self._create(client)
        monkeypatch.setattr(public_orders, "TRACK_IP_LIMIT", 2)
        reset_whatsapp_limit_store()

        for _ in range(2):
            res = client.post(
                "/public/orders/track",
                json={"orderCodigo": created["order_codigo"], "telefone": phone},
            )
            assert res.status_code == 200, res.text
        third = client.post(
            "/public/orders/track",
            json={"orderCodigo": created["order_codigo"], "telefone": phone},
        )
        assert third.status_code == 429

        reset_whatsapp_limit_store()
        for _ in range(2):
            res = client.post(
                "/public/orders/track-by-token",
                json={"token": created["tracking_token"]},
            )
            assert res.status_code == 200, res.text
        third_tok = client.post(
            "/public/orders/track-by-token",
            json={"token": created["tracking_token"]},
        )
        assert third_tok.status_code == 429


def _configure_with(**overrides) -> None:
    db = SessionLocal()
    try:
        _configure_commerce(db, **overrides)
    finally:
        db.close()


class TestPublicOrderCommercialRules:
    def _code_product(self, client, *, preco="40.00", stock=10, nome="GLP 13kg", quantity=1):
        db = SessionLocal()
        try:
            code = _seed_product(
                db,
                codigo=_code(),
                preco=preco,
                stock=stock,
                nome=nome,
            )
        finally:
            db.close()
        return code

    def test_loja_sem_recebimento_bloqueia_422(self, client):
        code = self._code_product(client)
        _configure_with(**{"commerce.orders_enabled": False})
        res = _post_order(client, _payload(code, phone=_phone(), quantity=1))
        assert res.status_code == 422, res.text
        assert "ainda n\u00e3o est\u00e1 recebendo pedidos" in res.json()["detail"]

    def test_p45_bloqueado_para_novas_vendas(self, client):
        blocked = self._code_product(client, nome="G\u00e1s P45 45kg")
        allowed = self._code_product(client, nome="G\u00e1s P450")
        phone = _phone()

        res = _post_order(client, _payload(blocked, phone=phone, quantity=1))
        assert res.status_code == 422, res.text
        assert "bloqueado" in res.json()["detail"].lower()

        db = SessionLocal()
        try:
            assert (
                db.query(ClientModel)
                .filter(ClientModel.tenant_id == "default", ClientModel.telefone == phone)
                .first()
                is None
            )
        finally:
            db.close()

        ok = _post_order(client, _payload(allowed, phone=phone, quantity=1))
        assert ok.status_code == 201, ok.text

    @pytest.mark.parametrize("terms", [[], None, ["OUTRO"]])
    def test_p45_nao_liberavel_por_configuracao(self, client, terms):
        code = self._code_product(client, nome="G\u00e1s P45 45kg")
        phone = _phone()
        _configure_with(**{"commerce.blocked_product_terms": terms})
        res = _post_order(client, _payload(code, phone=phone, quantity=1))
        assert res.status_code == 422, res.text
        assert "bloqueado" in res.json()["detail"].lower()
        db = SessionLocal()
        try:
            assert (
                db.query(ClientModel)
                .filter(ClientModel.tenant_id == "default", ClientModel.telefone == phone)
                .first()
                is None
            )
        finally:
            db.close()

    def test_p45_bloqueado_sem_chave_de_configuracao(self, client):
        code = self._code_product(client, nome="G\u00e1s P45 45kg")
        db = SessionLocal()
        try:
            _configure_commerce(db)
            row = db.get(SystemSettingModel, "commerce.blocked_product_terms")
            if row is not None:
                db.delete(row)
                db.commit()
        finally:
            db.close()
        res = _post_order(client, _payload(code, phone=_phone(), quantity=1))
        assert res.status_code == 422, res.text
        assert "bloqueado" in res.json()["detail"].lower()

    def test_p13_e_agua_continuam_vendaveis_e_p450_nao_bloqueia(self, client):
        p13 = self._code_product(client, nome="G\u00e1s P13 — 13 kg")
        agua = self._code_product(client, nome="\u00c1gua mineral — 20 litros")
        p450 = self._code_product(client, nome="G\u00e1s P450")
        _configure_with(**{"commerce.blocked_product_terms": []})
        for code in (p13, agua, p450):
            res = _post_order(client, _payload(code, phone=_phone(), quantity=1))
            assert res.status_code == 201, res.text

    def test_preco_zero_bloqueia_venda(self, client):
        code = self._code_product(client, preco="0.00")
        res = _post_order(client, _payload(code, phone=_phone(), quantity=1))
        assert res.status_code == 422, res.text
        assert "pre\u00e7o" in res.json()["detail"].lower()

    def test_pagamento_invalido_ou_ausente_bloqueia(self, client):
        code = self._code_product(client)
        bad = _post_order(
            client,
            _payload(code, phone=_phone(), quantity=1, payment_method="BOLETO"),
        )
        assert bad.status_code == 422, bad.text
        assert "pagamento" in bad.json()["detail"].lower()

        payload = _payload(code, phone=_phone(), quantity=1)
        payload.pop("payment_method")
        missing = _post_order(client, payload)
        assert missing.status_code == 422, missing.text
        assert "pagamento" in missing.json()["detail"].lower()

    def test_bairro_nao_atendido_bloqueia(self, client):
        code = self._code_product(client)
        payload = _payload(code, phone=_phone(), quantity=1)
        payload["customer"]["bairro"] = "Bairro Longe"
        res = _post_order(client, payload)
        assert res.status_code == 422, res.text
        assert "Bairro Longe" in res.json()["detail"]

    def test_horario_fechado_bloqueia(self, client, monkeypatch):
        from datetime import datetime as _dt

        import app.application.order.public_order_service as pos

        code = self._code_product(client)
        _configure_with(**{"commerce.opening_hours": {"start": "08:00", "end": "18:00"}})
        monkeypatch.setattr(pos, "now_in_timezone", lambda tz="America/Sao_Paulo": _dt(2026, 12, 22, 3, 0))
        res = _post_order(client, _payload(code, phone=_phone(), quantity=1))
        assert res.status_code == 422, res.text
        assert "fechada" in res.json()["detail"].lower()

    def test_pedido_minimo_bloqueia_e_libera(self, client):
        code = self._code_product(client, preco="40.00", stock=10)
        _configure_with(**{"commerce.minimum_order": 100.0})

        low = _post_order(client, _payload(code, phone=_phone(), quantity=1))
        assert low.status_code == 422, low.text
        assert "m\u00ednimo" in low.json()["detail"].lower()

        ok = _post_order(client, _payload(code, phone=_phone(), quantity=3))
        assert ok.status_code == 201, ok.text
        body = ok.json()
        assert body["subtotal"] == 120.0
        assert body["delivery_fee"] == 0.0
        assert body["total"] == 120.0

    def test_taxa_de_entrega_aplicada_pelo_backend(self, client):
        code = self._code_product(client, preco="40.00", stock=10)
        _configure_with(**{"commerce.delivery_fee": 10.5})
        res = _post_order(client, _payload(code, phone=_phone(), quantity=2))
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["subtotal"] == 80.0
        assert body["delivery_fee"] == 10.5
        assert body["total"] == 90.5

    def test_pedido_reserva_estoque_na_confirmacao(self, client):
        from app.application.order.use_cases import UpdateOrderStatusUseCase
        from app.infrastructure.repositories.inventory_model import (
            InventoryModel,
            StockReservationModel,
        )
        from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
        from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository
        from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

        code = self._code_product(client, preco="40.00", stock=10)
        res = _post_order(client, _payload(code, phone=_phone(), quantity=2))
        assert res.status_code == 201, res.text
        order_codigo = res.json()["order_codigo"]

        db = SessionLocal()
        try:
            inv = (
                db.query(InventoryModel)
                .filter(
                    InventoryModel.tenant_id == "default",
                    InventoryModel.product_codigo == code,
                )
                .one()
            )
            # Criação (PENDING) não reserva; confirmação reserva.
            assert inv.quantity == 10
            assert inv.reserved_quantity == 0
            assert (
                db.query(StockReservationModel)
                .filter(
                    StockReservationModel.tenant_id == "default",
                    StockReservationModel.order_codigo == order_codigo,
                )
                .count()
                == 0
            )
            UpdateOrderStatusUseCase(
                repository=SQLAlchemyOrderRepository(db, "default"),
                inventory_repo=SQLAlchemyInventoryRepository(db, "default"),
                order_item_repo=SQLAlchemyOrderItemRepository(db, "default"),
            ).execute(order_codigo, "CONFIRMED")
            db.expire_all()
            inv = (
                db.query(InventoryModel)
                .filter(
                    InventoryModel.tenant_id == "default",
                    InventoryModel.product_codigo == code,
                )
                .one()
            )
            assert inv.quantity == 10
            assert inv.reserved_quantity == 2
            reservation = (
                db.query(StockReservationModel)
                .filter(
                    StockReservationModel.tenant_id == "default",
                    StockReservationModel.order_codigo == order_codigo,
                    StockReservationModel.product_codigo == code,
                )
                .one()
            )
            assert reservation.quantity == 2
            assert reservation.status == "RESERVED"
        finally:
            db.close()

    def test_confirmacao_impede_venda_dupla_do_disponivel(self, client):
        from app.application.order.use_cases import UpdateOrderStatusUseCase
        from app.infrastructure.repositories.inventory_model import InventoryModel
        from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
        from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository
        from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

        code = self._code_product(client, preco="40.00", stock=3)
        first = _post_order(client, _payload(code, phone=_phone(), quantity=2))
        assert first.status_code == 201, first.text
        order_codigo = first.json()["order_codigo"]

        db = SessionLocal()
        try:
            UpdateOrderStatusUseCase(
                repository=SQLAlchemyOrderRepository(db, "default"),
                inventory_repo=SQLAlchemyInventoryRepository(db, "default"),
                order_item_repo=SQLAlchemyOrderItemRepository(db, "default"),
            ).execute(order_codigo, "CONFIRMED")
        finally:
            db.close()

        # Disponível agora é 1: novo pedido de 2 é recusado na criação.
        second = _post_order(client, _payload(code, phone=_phone(), quantity=2))
        assert second.status_code == 422, second.text
        assert "insuficiente" in second.json()["detail"].lower()

        db = SessionLocal()
        try:
            inv = (
                db.query(InventoryModel)
                .filter(
                    InventoryModel.tenant_id == "default",
                    InventoryModel.product_codigo == code,
                )
                .one()
            )
            assert (inv.quantity, inv.reserved_quantity) == (3, 2)
        finally:
            db.close()
