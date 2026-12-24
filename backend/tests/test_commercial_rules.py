"""FASE 7 — Regras comerciais: frete por distância, água, pagamento e preços."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.application.commerce.rules import (
    PaymentRuleError,
    RouteUnavailableError,
    StreetRouteClient,
    apply_water_distance_rule,
    delivery_fee_for_distance,
    split_installments,
    unit_price_for_payment,
    validate_payment_choice,
    water_allowed_for_distance,
)
from app.application.order import public_order_service as pos_module
from app.domain.product.entity import Product
from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.inventory_model import InventoryModel
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.order_item_model import OrderItemModel
from app.infrastructure.repositories.payment_model import PaymentMethodRecord
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.main import app


def _p13(**overrides) -> Product:
    base = dict(
        codigo="P13X01",
        nome="Gás P13",
        tipo="GAS",
        preco=Decimal("120.00"),
        estoque=10,
        cartao_habilitado=True,
        preco_cartao_1x=Decimal("125.00"),
        preco_cartao_2x=Decimal("130.00"),
    )
    base.update(overrides)
    return Product(**base)


def _water(**overrides) -> Product:
    base = dict(
        codigo="AG20X1",
        nome="Água Mineral 20L",
        tipo="AGUA",
        preco=Decimal("10.00"),
        estoque=10,
        cartao_habilitado=True,
        preco_cartao_1x=Decimal("12.00"),
        preco_cartao_2x=None,
    )
    base.update(overrides)
    return Product(**base)


# ── Frete / distância ────────────────────────────────────


@pytest.mark.parametrize(
    "km,expected",
    [
        ("2.799", "0"),
        ("2.8", "0"),
        ("2.801", "0"),
        ("3.5", "0"),
        ("4", "0"),
        ("4.001", "5.00"),
        ("5", "5.00"),
    ],
)
def test_delivery_fee_boundaries(km, expected):
    assert delivery_fee_for_distance(km) == Decimal(expected)


@pytest.mark.parametrize(
    "km,expected",
    [("2.799", True), ("2.8", True), ("2.801", False), ("3.5", False), ("5", False)],
)
def test_water_allowed_boundaries(km, expected):
    assert water_allowed_for_distance(km) is expected


def test_mixed_order_above_water_limit_removes_only_water():
    p13, water = _p13(), _water()
    kept, warnings = apply_water_distance_rule("2.801", [(p13, 1), (water, 2)])
    assert [(p.codigo, q) for p, q in kept] == [("P13X01", 1)]
    assert warnings and "2,8 km" in warnings[0]

    kept_only, warnings_only = apply_water_distance_rule("2.801", [(water, 2)])
    assert kept_only == []
    assert warnings_only

    kept_ok, warnings_ok = apply_water_distance_rule("2.8", [(p13, 1), (water, 2)])
    assert [(p.codigo, q) for p, q in kept_ok] == [("P13X01", 1), ("AG20X1", 2)]
    assert warnings_ok == []


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class _FakeHttp:
    def __init__(self, response=None, exc=None, payload=None):
        self.response = response
        self.exc = exc
        self.payload = payload
        self.calls = []

    def get(self, url, params=None):
        self.calls.append((url, params))
        if self.exc:
            raise self.exc
        if self.response is not None:
            return self.response
        return _FakeResponse(self.payload)


def test_street_route_is_real_osrm_without_fallback():
    http = _FakeHttp(payload={"code": "Ok", "routes": [{"distance": 4200.0}]})
    client = StreetRouteClient("http://osrm.local", http_client=http)
    assert client.route_distance_km((-1.45, -48.45), (-1.40, -48.40)) == Decimal("4.200")
    assert "/route/v1/driving/" in http.calls[0][0]

    # Falha HTTP não cai para linha reta: bloqueia.
    failing = StreetRouteClient("http://osrm.local", http_client=_FakeHttp(response=_FakeResponse({}, 503)))
    with pytest.raises(RouteUnavailableError):
        failing.route_distance_km((-1.45, -48.45), (-1.40, -48.40))

    # Sem rota/erro de resposta também bloqueia.
    no_route = StreetRouteClient("http://osrm.local", http_client=_FakeHttp(payload={"code": "NoRoute"}))
    with pytest.raises(RouteUnavailableError):
        no_route.route_distance_km((-1.45, -48.45), (-1.40, -48.40))

    # Sem OSRM configurado bloqueia (não presume distância).
    with pytest.raises(RouteUnavailableError):
        StreetRouteClient("", http_client=_FakeHttp(payload={})).route_distance_km(
            (-1.45, -48.45), (-1.40, -48.40)
        )

    # Exceção de rede propaga como indisponibilidade de rota.
    boom = StreetRouteClient("http://osrm.local", http_client=_FakeHttp(exc=RuntimeError("down")))
    with pytest.raises(Exception):
        boom.route_distance_km((-1.45, -48.45), (-1.40, -48.40))


# ── Pagamento / preço ────────────────────────────────────


def test_payment_timing_rules():
    assert validate_payment_choice("PREPAID", "PIX")["timing"] == "PREPAID"
    with pytest.raises(PaymentRuleError):
        validate_payment_choice("PREPAID", "DINHEIRO")
    with pytest.raises(PaymentRuleError):
        validate_payment_choice("PREPAID", "CREDITO")

    assert validate_payment_choice(None, "DINHEIRO")["timing"] == "ON_DELIVERY"
    assert validate_payment_choice("ON_DELIVERY", "DÉBITO")["method"] == "DEBITO"
    assert validate_payment_choice("ON_DELIVERY", "CRÉDITO", installments=2)["installments"] == 2
    with pytest.raises(PaymentRuleError):
        validate_payment_choice("ON_DELIVERY", "BOLETO")
    with pytest.raises(PaymentRuleError):
        validate_payment_choice("ON_DELIVERY", "CREDITO", installments=3)
    with pytest.raises(PaymentRuleError):
        validate_payment_choice("ON_DELIVERY", "CREDITO", installments=2, is_water_only=True)
    # Método precisa estar habilitado.
    with pytest.raises(PaymentRuleError):
        validate_payment_choice("ON_DELIVERY", "DEBITO", enabled_codes=["PIX"])


def test_price_table_and_installments():
    p13, water = _p13(), _water()
    assert unit_price_for_payment(p13, method="PIX") == Decimal("120.00")
    assert unit_price_for_payment(p13, method="DINHEIRO") == Decimal("120.00")
    assert unit_price_for_payment(p13, method="DEBITO") == Decimal("125.00")
    assert unit_price_for_payment(p13, method="CREDITO", installments=1) == Decimal("125.00")
    total_2x = unit_price_for_payment(p13, method="CREDITO", installments=2)
    assert total_2x == Decimal("130.00")
    assert split_installments(total_2x, 2) == [Decimal("65.00"), Decimal("65.00")]

    assert unit_price_for_payment(water, method="PIX") == Decimal("10.00")
    assert unit_price_for_payment(water, method="CREDITO", installments=1) == Decimal("12.00")
    with pytest.raises(PaymentRuleError):
        unit_price_for_payment(water, method="CREDITO", installments=2)

    # Cartão desabilitado no produto não pode ser vendido no cartão.
    no_card = _p13(cartao_habilitado=False)
    with pytest.raises(PaymentRuleError):
        unit_price_for_payment(no_card, method="CREDITO")


# ── Integração API pública ───────────────────────────────


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


_BASELINE = {
    "commerce.orders_enabled": True,
    "commerce.delivery_fee": 0.0,
    "commerce.minimum_order": 0.0,
    "commerce.opening_hours": {"start": "00:00", "end": "23:59"},
    "commerce.working_days": [0, 1, 2, 3, 4, 5, 6],
    "commerce.delivery_neighborhoods": ["Centro"],
    "commerce.blocked_product_terms": ["P45"],
    "commerce.cancellation_policy": "",
    "timezone": "America/Belem",
}


def _configure(db) -> None:
    from app.application.settings.settings_service import SettingsService

    svc = SettingsService(db, "default")
    svc.seed_defaults()
    for key, value in _BASELINE.items():
        svc.update(key, value, updated_by="test")
    for code, name in [
        ("PIX", "PIX"),
        ("DINHEIRO", "Dinheiro"),
        ("DEBITO", "Débito"),
        ("CREDITO", "Crédito"),
    ]:
        row = (
            db.query(PaymentMethodRecord)
            .filter(PaymentMethodRecord.tenant_id == "default", PaymentMethodRecord.code == code)
            .first()
        )
        if row is None:
            db.add(
                PaymentMethodRecord(
                    id=str(uuid.uuid4()),
                    tenant_id="default",
                    code=code,
                    name=name,
                    payment_type="CARD" if code in ("DEBITO", "CREDITO") else code,
                    enabled=True,
                    display_order=0,
                )
            )
        else:
            row.enabled = True
    db.commit()


@pytest.fixture(autouse=True)
def _commercial_baseline():
    db = SessionLocal()
    try:
        _configure(db)
    finally:
        db.close()
    yield
    # Não deixa os métodos de pagamento criados aqui vazarem para módulos
    # seguintes (ex.: test_public_catalog espera somente o PIX ativo).
    db = SessionLocal()
    try:
        db.query(PaymentMethodRecord).filter(
            PaymentMethodRecord.tenant_id == "default",
            PaymentMethodRecord.code.in_(["PIX", "DINHEIRO", "DEBITO", "CREDITO"]),
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _phone() -> str:
    return "119" + f"{uuid.uuid4().int % 100_000_000:08d}"


def _seed(db, product: Product) -> str:
    repo = SQLAlchemyProductRepository(db, "default")
    repo.criar(product)
    SQLAlchemyInventoryRepository(db, "default").add_stock_atomic(
        product.codigo, product.estoque, reason="seed teste comercial"
    )
    return product.codigo


def _post(client, payload):
    return client.post(
        "/public/orders",
        json=payload,
        headers={"Idempotency-Key": f"k-{uuid.uuid4()}"},
    )


def _payload(items, *, method="PIX", timing=None, installments=None, extra_customer=None):
    customer = {
        "nome": "Maria Teste",
        "telefone": _phone(),
        "rua": "Rua das Flores",
        "numero": "120",
        "bairro": "Centro",
    }
    if extra_customer:
        customer.update(extra_customer)
    data = {
        "customer": customer,
        "items": items,
        "payment_method": method,
        "lgpdConsent": True,
    }
    if timing is not None:
        data["paymentTiming"] = timing
    if installments is not None:
        data["installments"] = installments
    return data


def _cleanup_products(codes):
    db = SessionLocal()
    try:
        for code in codes:
            db.query(OrderItemModel).filter(OrderItemModel.product_codigo == code).delete(
                synchronize_session=False
            )
            db.query(InventoryModel).filter(
                InventoryModel.tenant_id == "default", InventoryModel.product_codigo == code
            ).delete(synchronize_session=False)
            from app.infrastructure.repositories.product_model import ProductModel

            db.query(ProductModel).filter(
                ProductModel.tenant_id == "default", ProductModel.codigo == code
            ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_public_order_card_2x_snapshots_total_and_installments(client):
    suffix = uuid.uuid4().hex[:5].upper()
    code = f"C{suffix}"
    db = SessionLocal()
    try:
        _seed(db, _p13(codigo=code))
    finally:
        db.close()
    try:
        res = _post(
            client,
            _payload(
                [{"product_codigo": code, "quantity": 1}],
                method="CREDITO",
                timing="ON_DELIVERY",
                installments=2,
            ),
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["payment_method"] == "CREDITO"
        assert body["payment_timing"] == "ON_DELIVERY"
        assert body["installments"] == 2
        assert body["subtotal"] == 130.0
        assert body["total"] == 130.0
        assert body["installments_amount"] == 65.0

        db = SessionLocal()
        try:
            order = db.query(OrderModel).filter(OrderModel.codigo == body["order_codigo"]).one()
            assert order.payment_timing == "ON_DELIVERY"
            assert order.installments == 2
            item = (
                db.query(OrderItemModel)
                .filter(OrderItemModel.order_codigo == body["order_codigo"])
                .one()
            )
            assert str(item.unit_price) == "130" or float(item.unit_price) == 130.0
        finally:
            db.close()
    finally:
        _cleanup_products([code])


def test_public_order_rejects_prepaid_non_pix_and_card_water_installments(client):
    suffix = uuid.uuid4().hex[:5].upper()
    code = f"W{suffix}"
    db = SessionLocal()
    try:
        _seed(db, _water(codigo=code))
    finally:
        db.close()
    try:
        res = _post(
            client,
            _payload([{"product_codigo": code, "quantity": 1}], method="DINHEIRO", timing="PREPAID"),
        )
        assert res.status_code == 422, res.text
        assert "PIX" in res.json()["detail"]

        res = _post(
            client,
            _payload(
                [{"product_codigo": code, "quantity": 1}],
                method="CREDITO",
                timing="ON_DELIVERY",
                installments=2,
            ),
        )
        assert res.status_code == 422, res.text
        assert "parcel" in res.json()["detail"].lower()

        res = _post(
            client,
            _payload([{"product_codigo": code, "quantity": 1}], method="BOLETO"),
        )
        assert res.status_code == 422, res.text
    finally:
        _cleanup_products([code])


def test_public_order_route_above_water_limit_removes_water_and_recalculates(client, monkeypatch):
    suffix = uuid.uuid4().hex[:5].upper()
    gas_code = f"G{suffix}"
    water_code = f"A{suffix}"
    db = SessionLocal()
    try:
        _seed(db, _p13(codigo=gas_code))
        _seed(db, _water(codigo=water_code))
    finally:
        db.close()

    monkeypatch.setenv("COMMERCIAL_DEPOT_LAT", "-1.4500")
    monkeypatch.setenv("COMMERCIAL_DEPOT_LNG", "-48.4500")
    monkeypatch.setattr(
        pos_module.StreetRouteClient,
        "route_distance_km",
        lambda self, origin, dest: Decimal("2.801"),
    )
    try:
        res = _post(
            client,
            _payload(
                [
                    {"product_codigo": gas_code, "quantity": 1},
                    {"product_codigo": water_code, "quantity": 2},
                ],
                method="PIX",
                timing="ON_DELIVERY",
                extra_customer={"latitude": -1.44, "longitude": -48.44},
            ),
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["subtotal"] == 120.0
        assert body["delivery_fee"] == 0.0
        assert body["total"] == 120.0
        assert body["route_distance_km"] == 2.801
        assert body["warnings"]
        assert "2,8 km" in body["warnings"][0]

        # Somente água acima de 2,8 km -> bloqueia com mensagem clara.
        only_water = _post(
            client,
            _payload(
                [{"product_codigo": water_code, "quantity": 1}],
                method="PIX",
                timing="ON_DELIVERY",
                extra_customer={"latitude": -1.44, "longitude": -48.44},
            ),
        )
        assert only_water.status_code == 422, only_water.text
        assert "2,8 km" in only_water.json()["detail"]
    finally:
        _cleanup_products([gas_code, water_code])


def test_public_order_above_4km_charges_fixed_fee_per_order(client, monkeypatch):
    suffix = uuid.uuid4().hex[:5].upper()
    gas_code = f"F{suffix}"
    db = SessionLocal()
    try:
        _seed(db, _p13(codigo=gas_code))
    finally:
        db.close()
    monkeypatch.setenv("COMMERCIAL_DEPOT_LAT", "-1.4500")
    monkeypatch.setenv("COMMERCIAL_DEPOT_LNG", "-48.4500")
    monkeypatch.setattr(
        pos_module.StreetRouteClient,
        "route_distance_km",
        lambda self, origin, dest: Decimal("4.001"),
    )
    try:
        res = _post(
            client,
            _payload(
                [{"product_codigo": gas_code, "quantity": 2}],
                method="PIX",
                timing="PREPAID",
                extra_customer={"latitude": -1.44, "longitude": -48.44},
            ),
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["subtotal"] == 240.0
        assert body["delivery_fee"] == 5.0  # fixo por pedido, não por produto
        assert body["total"] == 245.0
        assert body["payment_timing"] == "PREPAID"
    finally:
        _cleanup_products([gas_code])


def test_public_order_route_unavailable_blocks(client, monkeypatch):
    suffix = uuid.uuid4().hex[:5].upper()
    gas_code = f"R{suffix}"
    db = SessionLocal()
    try:
        _seed(db, _p13(codigo=gas_code))
    finally:
        db.close()
    monkeypatch.setenv("COMMERCIAL_DEPOT_LAT", "-1.4500")
    monkeypatch.setenv("COMMERCIAL_DEPOT_LNG", "-48.4500")

    def _boom(self, origin, dest):
        raise RouteUnavailableError("Roteamento por ruas indisponível no momento.")

    monkeypatch.setattr(pos_module.StreetRouteClient, "route_distance_km", _boom)
    try:
        res = _post(
            client,
            _payload(
                [{"product_codigo": gas_code, "quantity": 1}],
                method="PIX",
                timing="ON_DELIVERY",
                extra_customer={"latitude": -1.44, "longitude": -48.44},
            ),
        )
        assert res.status_code == 422, res.text
        assert "roteamento" in res.json()["detail"].lower()
    finally:
        _cleanup_products([gas_code])

def test_public_catalog_version_changes_after_commit(client):
    first = client.get("/public/catalog/version")
    assert first.status_code == 200, first.text
    v1 = first.json()["version"]
    again = client.get("/public/catalog/version")
    assert again.json()["version"] == v1

    suffix = uuid.uuid4().hex[:5].upper()
    code = f"V{suffix}"
    db = SessionLocal()
    try:
        _seed(db, _p13(codigo=code))
    finally:
        db.close()
    try:
        second = client.get("/public/catalog/version")
        assert second.status_code == 200
        assert second.json()["version"] != v1
    finally:
        _cleanup_products([code])
