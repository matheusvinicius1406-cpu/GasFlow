"""Testes da auditoria PIX (hardening 2026-12-31).

Cobre:
- BR Code: ponto decimal no campo 54, TLV estrito, CRC, limites, ASCII,
  TXID e rejeição de payload com vírgula.
- Webhook: event_id, timestamp, amount, currency, recipient_key, tenant,
  limite de corpo, replay idempotente.
- API: validação de chave, mascaramento, RBAC, rota /summary, refund PIX
  bloqueado, método inexistente/desabilitado.
"""

import json
import time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.domain.payment.models import PaymentStatus, PixConfig, PixKeyType
from app.domain.payment.pix_service import (
    PixService,
    build_pix_copy_paste,
    parse_br_code,
    parse_tlv,
    validate_br_code,
    validate_pix_key,
)
from app.domain.payment.service import PaymentService
from app.infrastructure.payment.psp_gateway import compute_webhook_signature


# ── BR Code ──────────────────────────────────────────────────────────────


class TestBrCodeConformance:
    def test_field_54_uses_dot(self):
        code = build_pix_copy_paste(
            key="loja@teste.com",
            key_type="EMAIL",
            amount=Decimal("150.50"),
            txid="PEDIDO1",
        )
        info = parse_br_code(code)
        assert info["amount"] == Decimal("150.50")
        assert "5406150.50" in code
        assert "," not in code
        assert validate_br_code(code) is True

    def test_comma_payload_is_rejected_even_with_recomputed_crc(self):
        from app.domain.payment.pix_service import _crc16_ccitt

        # Monta manualmente um payload com vírgula (formato antigo) e CRC
        # correto: o CRC sozinho não pode validar o payload.
        body = (
            "000201"
            "26360014br.gov.bcb.pix0114loja@teste.com"
            "52040000"
            "5303986"
            "5406150,50"
            "5802BR"
            "5908GasFlowX"
            "6009SAO PAULO"
            "62070503***"
            "6304"
        )
        payload = body + f"{_crc16_ccitt(body):04X}"
        with pytest.raises(ValueError, match="ponto decimal"):
            validate_br_code(payload)
        # O gerador continua válido com ponto.
        ok = build_pix_copy_paste(
            key="loja@teste.com", key_type="EMAIL", amount="150.50"
        )
        validate_br_code(ok)

    @pytest.mark.parametrize(
        "mutator",
        [
            lambda p: p[:-1] + ("0" if p[-1] != "0" else "1"),  # CRC errado
            lambda p: p + "00",  # lixo no fim
            lambda p: p.replace("000201", "000202", 1),  # PFI inválido
            lambda p: p.replace("5303986", "5303840", 1),  # moeda errada
            lambda p: p.replace("5802BR", "5802US", 1),  # país errado
        ],
    )
    def test_tampered_payloads_rejected(self, mutator):
        code = build_pix_copy_paste(
            key="loja@teste.com", key_type="EMAIL", amount="10.00", txid="X1"
        )
        with pytest.raises(ValueError):
            validate_br_code(mutator(code))

    def test_tlv_malformed_rejected(self):
        with pytest.raises(ValueError):
            parse_tlv("00020199")
        with pytest.raises(ValueError):
            parse_tlv("00AA01")
        with pytest.raises(ValueError):
            parse_tlv("0002é1")  # não ASCII

    def test_non_ascii_merchant_is_normalized_to_ascii(self):
        code = build_pix_copy_paste(
            key="loja@teste.com",
            key_type="EMAIL",
            merchant_name="Açaí do Zé",
            merchant_city="São Paulo",
            amount="10.00",
        )
        assert all(ord(c) < 128 for c in code)
        info = parse_br_code(code)
        assert info["merchant_city"] == "Sao Paulo"

    def test_merchant_limits_enforced(self):
        with pytest.raises(ValueError):
            build_pix_copy_paste(
                key="loja@teste.com",
                key_type="EMAIL",
                merchant_name="   ",
                merchant_city="SAO PAULO",
                amount="10.00",
            )
        # Nome/cidade longos são truncados aos limites do BR Code no gerador.
        code = build_pix_copy_paste(
            key="loja@teste.com",
            key_type="EMAIL",
            merchant_name="X" * 40,
            merchant_city="Y" * 30,
            amount="10.00",
        )
        info = parse_br_code(code)
        assert len(info["merchant_name"]) <= 25
        assert len(info["merchant_city"]) <= 15

    def test_txid_rules(self):
        code = build_pix_copy_paste(
            key="loja@teste.com", key_type="EMAIL", txid="abc-123!"
        )
        info = parse_br_code(code)
        assert info["txid"] == "ABC123"

    def test_key_validation_hardened(self):
        with pytest.raises(ValueError):
            validate_pix_key("sem-arroba", "EMAIL")
        with pytest.raises(ValueError):
            validate_pix_key("a@b", "EMAIL")
        with pytest.raises(ValueError):
            validate_pix_key("123", "RANDOM")
        with pytest.raises(ValueError):
            validate_pix_key("chave\x00", "EMAIL")
        with pytest.raises(ValueError):
            validate_pix_key("123", "TIPO_DESCONHECIDO")
        validate_pix_key("123e4567-e89b-12d3-a456-426614174000", "RANDOM")

    def test_pix_service_payload_has_no_key_in_parse_issue(self):
        result = PixService().generate_payload(
            amount="99.90",
            key="loja@teste.com",
            key_type="EMAIL",
            txid="PED42",
        )
        validate_br_code(result["br_code"])
        assert result["txid"] == "PED42"


class TestSharedRustPythonVectors:
    """Mesmos vetores usados pelo teste Rust (leitor independente)."""

    def _vectors(self):
        import json
        from pathlib import Path

        path = (
            Path(__file__).resolve().parents[2]
            / "services"
            / "gasflow-pay-core"
            / "contracts"
            / "pix-brcode-vectors.json"
        )
        return json.loads(path.read_text(encoding="utf-8"))

    def test_python_accepts_valid_and_rejects_invalid_shared_vectors(self):
        vectors = self._vectors()
        assert vectors["valid"] and vectors["invalid"]
        for v in vectors["valid"]:
            info = parse_br_code(v["payload"])
            assert info["pix_key"] == v["key"]
            assert info["amount"] == (
                None if v["amount_cents"] is None else Decimal(v["amount_cents"]) / 100
            )
            assert validate_br_code(v["payload"]) is True
        for v in vectors["invalid"]:
            with pytest.raises(ValueError):
                validate_br_code(v["payload"])


# ── DTO / masking ────────────────────────────────────────────────────────


class TestPixConfigMasking:
    def test_public_dict_masks_key_document_and_copy_paste(self):
        cfg = PixConfig(
            key="123e4567-e89b-12d3-a456-426614174000",
            key_type=PixKeyType.RANDOM,
            holder_name="Loja",
            holder_document="12345678901",
            copy_paste_code="00020126...",
        )
        public = cfg.to_public_dict()
        assert public["key"] != cfg.key
        assert public["key"].startswith("123e") and "***" in public["key"]
        assert public["holder_document"] != cfg.holder_document
        assert "***" in public["holder_document"]
        assert public["copy_paste_code"] == ""
        # to_dict administrativo permanece completo
        assert cfg.to_dict()["key"] == cfg.key


# ── Webhook ──────────────────────────────────────────────────────────────


def _make_client():
    from fastapi import FastAPI
    from app.presentation.api.finance.payments import router as payments_router

    app = FastAPI()
    app.include_router(payments_router)
    return TestClient(app)


def _setup(monkeypatch, secret="segredo"):
    import app.presentation.api.finance.payments as payments_module
    from app.core.config import settings

    monkeypatch.setattr(settings, "psp_webhook_secret", secret)
    budget = {"max_age": 300}
    monkeypatch.setattr(
        settings, "psp_webhook_max_age_seconds", budget["max_age"], raising=False
    )
    service = PaymentService()
    monkeypatch.setattr(payments_module, "get_payment_service", lambda *a, **k: service)
    return service, _make_client()


def _payment(service, txid="GASTX1", amount=150.0, key="loja@teste.com", tenant="t1"):
    return service.create_payment(
        tenant_id=tenant,
        order_id="ord-1",
        order_codigo="000001",
        customer_codigo="000001",
        amount=amount,
        method_code="PIX",
        external_id=txid,
        pix_key_used=key,
    )


def _body(event_id="evt-1", txid="GASTX1", amount="150.00", currency="BRL",
          recipient_key="loja@teste.com", ts=None, status="CONFIRMED", **extra):
    payload = {
        "event_id": event_id,
        "timestamp": int(time.time()) if ts is None else ts,
        "txid": txid,
        "status": status,
        "amount": amount,
        "currency": currency,
        "recipient_key": recipient_key,
    }
    payload.update(extra)
    return json.dumps(payload).encode()


def _post(client, body, secret="segredo", sig=None, extra_headers=None):
    headers = {"X-Pix-Signature": sig or compute_webhook_signature(body, secret)}
    if extra_headers:
        headers.update(extra_headers)
    return client.post("/payments/webhook/pix", content=body, headers=headers)


class TestWebhookHardening:
    def test_oversized_body_rejected(self, monkeypatch):
        _service, client = _setup(monkeypatch)
        body = b"x" * (64 * 1024 + 1)
        r = _post(client, body)
        assert r.status_code == 413

    def test_missing_event_id_rejected(self, monkeypatch):
        _service, client = _setup(monkeypatch)
        body = _body()
        data = json.loads(body)
        data.pop("event_id")
        raw = json.dumps(data).encode()
        r = _post(client, raw)
        assert r.status_code == 400

    def test_stale_timestamp_rejected(self, monkeypatch):
        _service, client = _setup(monkeypatch)
        r = _post(client, _body(ts=int(time.time()) - 10000))
        assert r.status_code == 400

    def test_amount_mismatch_never_confirms(self, monkeypatch):
        service, client = _setup(monkeypatch)
        payment = _payment(service, amount=150.0)
        r = _post(client, _body(amount="149.99"))
        assert r.status_code == 400
        assert service.get_payment(payment.id, "t1").status == PaymentStatus.PENDING

    def test_currency_mismatch_never_confirms(self, monkeypatch):
        service, client = _setup(monkeypatch)
        payment = _payment(service)
        r = _post(client, _body(currency="USD"))
        assert r.status_code == 400
        assert service.get_payment(payment.id, "t1").status == PaymentStatus.PENDING

    def test_recipient_mismatch_never_confirms(self, monkeypatch):
        service, client = _setup(monkeypatch)
        payment = _payment(service)
        r = _post(client, _body(recipient_key="outra@chave.com"))
        assert r.status_code == 400
        assert service.get_payment(payment.id, "t1").status == PaymentStatus.PENDING

    def test_tenant_mismatch_never_confirms(self, monkeypatch):
        service, client = _setup(monkeypatch)
        payment = _payment(service, tenant="t1")
        r = _post(client, _body(tenant_id="t2"))
        assert r.status_code == 400
        assert service.get_payment(payment.id, "t1").status == PaymentStatus.PENDING

    def test_valid_confirms_once_and_replay_is_duplicate(self, monkeypatch):
        service, client = _setup(monkeypatch)
        payment = _payment(service)
        body = _body(event_id="evt-ok-1")
        r = _post(client, body)
        assert r.status_code == 200
        assert r.json()["success"] is True
        assert service.get_payment(payment.id, "t1").status == PaymentStatus.CONFIRMED

        replay = _post(client, body)
        assert replay.status_code == 200
        assert replay.json()["duplicate"] is True
        assert service.get_payment(payment.id, "t1").status == PaymentStatus.CONFIRMED

    def test_webhook_persists_event_id_in_db(self, monkeypatch):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session as DBSession
        from sqlalchemy.pool import StaticPool
        from app.infrastructure.database.base import Base

        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        db = DBSession(bind=engine)
        try:
            service = PaymentService(db=db)
            payment = service.create_payment(
                tenant_id="t1",
                order_id="o1",
                order_codigo="000001",
                customer_codigo="c1",
                amount=150.0,
                method_code="PIX",
                external_id="GASTXDB",
                pix_key_used="loja@teste.com",
            )
            assert service.webhook_event_seen("evt-db-1") is False
            assert service.record_webhook_event(
                "evt-db-1", "GASTXDB", payment.id, "t1", "hash", "CONFIRMED"
            ) is True
            assert service.webhook_event_seen("evt-db-1") is True
            assert service.record_webhook_event(
                "evt-db-1", "GASTXDB", payment.id, "t1", "hash", "CONFIRMED"
            ) is False
        finally:
            db.close()
            engine.dispose()


# ── Endpoints / estado ───────────────────────────────────────────────────


@pytest.fixture()
def app_client(monkeypatch):
    import app.presentation.api.finance.payments as payments_module

    service = PaymentService()
    monkeypatch.setattr(payments_module, "get_payment_service", lambda *a, **k: service)
    # service é importado por referência em outros módulos; garante o mesmo.
    from app.main import app

    with TestClient(app) as client:
        resp = client.post(
            "/auth/login",
            json={"username": "admin", "password": "test_password_123"},
        )
        assert resp.status_code == 200
        yield client, {"Authorization": f"Bearer {resp.json()['token']}"}, service


class TestPaymentEndpointsHardening:
    def test_invalid_pix_key_rejected(self, app_client):
        client, headers, _ = app_client
        r = client.post(
            "/payments/pix",
            json={"key": "invalida", "key_type": "EMAIL"},
            headers=headers,
        )
        assert r.status_code == 400

    def test_summary_route_not_shadowed_by_id(self, app_client):
        client, headers, _ = app_client
        r = client.get("/payments/summary", headers=headers)
        assert r.status_code == 200
        assert "total_received" in r.json()

    def test_create_payment_rejects_disabled_method(self, app_client):
        client, headers, service = app_client
        method = service.create_method("default", "PIX", "PIX", "PIX")
        service.toggle_method(method.id, "default")
        r = client.post(
            "/payments/",
            json={
                "order_id": "o1",
                "order_codigo": "ORD-1",
                "amount": 10.0,
                "method_code": "PIX",
            },
            headers=headers,
        )
        assert r.status_code == 400

    def test_pix_refund_blocked_locally(self, app_client):
        from tests.order_fixtures import create_persisted_order

        client, headers, service = app_client
        service.create_method("default", "PIX", "PIX", "PIX")
        service.create_pix_config("default", "loja@teste.com", "EMAIL", "Loja")
        order_codigo, _ = create_persisted_order(client, headers, total=25.0)
        pay = client.post(
            "/payments/",
            json={"order_codigo": order_codigo, "method_code": "PIX"},
            headers=headers,
        )
        assert pay.status_code == 200, pay.text
        payment_id = pay.json()["payment"]["id"]
        confirm = client.post(
            f"/payments/{payment_id}/confirm",
            json={"notes": "manual"},
            headers=headers,
        )
        assert confirm.status_code == 200
        refund = client.post(f"/payments/{payment_id}/refund", headers=headers)
        assert refund.status_code == 409
        assert service.get_payment(payment_id, "default").status == PaymentStatus.CONFIRMED

    def test_confirmed_payment_cannot_be_cancelled(self, app_client):
        from tests.order_fixtures import create_persisted_order

        client, headers, service = app_client
        service.create_method("default", "CASH", "Dinheiro", "CASH")
        order_codigo, _ = create_persisted_order(client, headers, total=10.0)
        pay = client.post(
            "/payments/",
            json={"order_codigo": order_codigo, "method_code": "CASH"},
            headers=headers,
        )
        assert pay.status_code == 200, pay.text
        payment_id = pay.json()["payment"]["id"]
        client.post(
            f"/payments/{payment_id}/confirm",
            json={"notes": "ok"},
            headers=headers,
        )
        cancel = client.post(f"/payments/{payment_id}/cancel", headers=headers)
        assert cancel.status_code == 404
        assert service.get_payment(payment_id, "default").status == PaymentStatus.CONFIRMED
