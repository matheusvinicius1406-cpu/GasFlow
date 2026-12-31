"""
Cliente HTTP interno para o GasFlow Pay Core (Rust) — contrato ``internal/v1``.

Estado: DESLIGADO por padrão (``PAY_CORE_ENABLED=false``). Nenhuma rota de
produção usa este cliente ainda; ele existe para integração incremental e
testes de contrato sem rede real (via ``httpx.MockTransport``).

Segurança:
- serviço interno em loopback/rede privada, autenticado por
  ``X-Internal-Token`` (nunca expor à internet);
- nenhuma operação financeira real: sem PSP real configurado, o núcleo opera
  com provider mock/estado em memória.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import httpx

from app.core.config import settings

PAY_CORE_CONTRACT_VERSION = "internal/v1"


class PayCoreError(Exception):
    """Erro genérico do contrato interno."""

    def __init__(self, message: str, status_code: Optional[int] = None, code: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class PayCoreDisabled(PayCoreError):
    """Núcleo Rust desligado ou sem token de serviço."""


class PayCoreClient:
    """Cliente síncrono do contrato interno versionado."""

    def __init__(
        self,
        base_url: str,
        internal_token: str,
        timeout: float = 5.0,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        if not base_url:
            raise ValueError("base_url obrigatória")
        if not internal_token:
            raise ValueError("internal_token obrigatório")
        self.base_url = base_url.rstrip("/")
        self.internal_token = internal_token
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers={
                "X-Internal-Token": self.internal_token,
                "X-GasFlow-Contract": PAY_CORE_CONTRACT_VERSION,
            },
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PayCoreClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _request(self, method: str, path: str, json: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            response = self._client.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise PayCoreError(f"falha de transporte no pay-core: {exc}") from exc
        try:
            payload = response.json() if response.content else {}
        except ValueError:
            payload = {}
        if response.status_code >= 400:
            code = str(payload.get("error", "")) if isinstance(payload, dict) else ""
            message = str(payload.get("message", "")) if isinstance(payload, dict) else ""
            raise PayCoreError(
                message or f"pay-core HTTP {response.status_code}",
                status_code=response.status_code,
                code=code,
            )
        return payload if isinstance(payload, dict) else {}

    def health(self) -> Dict[str, Any]:
        # Health é o único endpoint sem token no núcleo; envia mesmo assim.
        return self._request("GET", "/internal/v1/health")

    def build_brcode(
        self,
        *,
        amount_cents: int,
        key: str,
        key_type: str,
        merchant_name: str = "GasFlow",
        merchant_city: str = "SAO PAULO",
        description: str = "",
        txid: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/internal/v1/brcode",
            {
                "amount_cents": int(amount_cents),
                "key": key,
                "key_type": key_type,
                "merchant_name": merchant_name,
                "merchant_city": merchant_city,
                "description": description,
                "txid": txid,
            },
        )

    def validate_brcode(self, payload: str) -> Dict[str, Any]:
        return self._request("POST", "/internal/v1/brcode/validate", {"payload": payload})

    def create_payment(
        self,
        *,
        tenant_id: str,
        order_id: str,
        amount_cents: int,
        method: str,
        pix_key: str = "",
        pix_txid: str = "",
        idempotency_key: str = "",
        provider: str = "",
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/internal/v1/payments",
            {
                "tenant_id": tenant_id,
                "order_id": order_id,
                "amount_cents": int(amount_cents),
                "method": method,
                "pix_key": pix_key,
                "pix_txid": pix_txid,
                "idempotency_key": idempotency_key,
                "provider": provider,
            },
        )

    def get_payment(self, payment_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/internal/v1/payments/{payment_id}")

    def confirm_payment(self, payment_id: str, confirmed_by: str, notes: str = "") -> Dict[str, Any]:
        return self._request(
            "POST",
            f"/internal/v1/payments/{payment_id}/confirm",
            {"confirmed_by": confirmed_by, "notes": notes},
        )

    def cancel_payment(self, payment_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/internal/v1/payments/{payment_id}/cancel", {})

    def refund_payment(self, payment_id: str, reason: str, provider_confirmed: bool) -> Dict[str, Any]:
        return self._request(
            "POST",
            f"/internal/v1/payments/{payment_id}/refund",
            {"reason": reason, "provider_confirmed": bool(provider_confirmed)},
        )


def get_pay_core_client(transport: Optional[httpx.BaseTransport] = None) -> PayCoreClient:
    """Cria o cliente apenas se ``PAY_CORE_ENABLED=true`` e token presentes."""
    if not getattr(settings, "pay_core_enabled", False):
        raise PayCoreDisabled("GasFlow Pay Core desligado (PAY_CORE_ENABLED=false)")
    token = getattr(settings, "pay_core_internal_token", "")
    if not token:
        raise PayCoreDisabled("PAY_CORE_INTERNAL_TOKEN ausente")
    return PayCoreClient(
        base_url=getattr(settings, "pay_core_url", "http://127.0.0.1:8091"),
        internal_token=token,
        timeout=float(getattr(settings, "pay_core_timeout_seconds", 5)),
        transport=transport,
    )
