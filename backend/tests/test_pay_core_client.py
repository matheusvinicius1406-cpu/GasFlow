"""Contrato Python ↔ GasFlow Pay Core (Rust) via httpx.MockTransport."""

import json

import httpx
import pytest

from app.infrastructure.payment.pay_core_client import (
    PayCoreClient,
    PayCoreDisabled,
    PayCoreError,
    get_pay_core_client,
)


def _client(handler):
    return PayCoreClient(
        base_url="http://127.0.0.1:8091",
        internal_token="tok-teste",
        transport=httpx.MockTransport(handler),
    )


def test_disabled_by_default(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "pay_core_enabled", False)
    with pytest.raises(PayCoreDisabled):
        get_pay_core_client()
    monkeypatch.setattr(settings, "pay_core_enabled", True)
    monkeypatch.setattr(settings, "pay_core_internal_token", "")
    with pytest.raises(PayCoreDisabled):
        get_pay_core_client()


def test_build_brcode_sends_token_and_contract_version():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["token"] = request.headers.get("X-Internal-Token")
        seen["contract"] = request.headers.get("X-GasFlow-Contract")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"br_code": "000201...", "amount_cents": 15050})

    with _client(handler) as c:
        out = c.build_brcode(
            amount_cents=15050,
            key="loja@teste.com",
            key_type="EMAIL",
            merchant_name="GasFlow",
            merchant_city="SAO PAULO",
            txid="GAS1",
        )
    assert out["br_code"].startswith("000201")
    assert seen["path"] == "/internal/v1/brcode"
    assert seen["token"] == "tok-teste"
    assert seen["contract"] == "internal/v1"
    assert seen["body"]["amount_cents"] == 15050


def test_refund_propagates_409_as_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={"error": "REFUND_REQUIRES_PROVIDER", "message": "estorno exige confirmação"},
        )

    with _client(handler) as c:
        with pytest.raises(PayCoreError) as exc:
            c.refund_payment("pay-1", "motivo", provider_confirmed=False)
    assert exc.value.status_code == 409
    assert exc.value.code == "REFUND_REQUIRES_PROVIDER"


def test_webhook_flow_through_client_contract():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/internal/v1/payments"
        return httpx.Response(
            200,
            json={
                "payment": {
                    "id": "pay-00000001",
                    "status": "PENDING",
                    "amount_cents": 15000,
                },
                "duplicate": False,
            },
        )

    with _client(handler) as c:
        created = c.create_payment(
            tenant_id="t1",
            order_id="ORD-1",
            amount_cents=15000,
            method="PIX",
            pix_key="loja@teste.com",
            idempotency_key="idem-1",
        )
    assert created["payment"]["status"] == "PENDING"
