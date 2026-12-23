"""FASE 7 — Regras comerciais determinísticas (entrega, pagamento, preço).

Decisões implementadas (sem presumir as pendências documentadas):
- Entrega: até 4 km (inclusive) R$ 0,00; acima de 4 km adicional fixo de
  R$ 5,00 por pedido (não por km, não por produto).
- Água: permitida até 2,8 km (inclusive); acima bloqueada. Em pedido misto
  acima de 2,8 km somente a água é removida (P13 permanece), com mensagem
  clara e recálculo de subtotal/taxa.
- Rota real por ruas (OSRM) sem fallback Haversine: indisponibilidade do
  roteamento bloqueia o pedido que depende de distância.
- Pagamento: PREPAID somente PIX; ON_DELIVERY aceita PIX, dinheiro, débito e
  crédito. Parcelamento: cartão de crédito em até 2x; água sem parcelamento.
- Preço: backend recalcula sempre a partir do produto (tabela editável no
  Desktop); nunca usa preço enviado pelo cliente; valores em Decimal/centavos.
"""

from __future__ import annotations

import os
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.domain.money import ZERO, money_to_json_number, non_negative_money, quantize_money

# ── Distância / frete ────────────────────────────────────

FREE_DELIVERY_MAX_KM = Decimal("4.0")
ABOVE_4KM_FEE = Decimal("5.00")
WATER_MAX_KM = Decimal("2.8")

# Distâncias de fronteira cobertas por testes: 2.799, 2.8, 2.801, 3.5,
# 4, 4.001, 5 km.
DEFAULT_DEPOT_LAT_ENV = "COMMERCIAL_DEPOT_LAT"
DEFAULT_DEPOT_LNG_ENV = "COMMERCIAL_DEPOT_LNG"
OSRM_BASE_URL_ENV = "OSRM_BASE_URL"


class RouteUnavailableError(Exception):
    """Roteamento real indisponível — pedido dependente de distância bloqueia."""


def _to_decimal_km(value: Any) -> Decimal:
    try:
        km = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise RouteUnavailableError("Distância de rota inválida.") from exc
    if not km.is_finite() or km < 0:
        raise RouteUnavailableError("Distância de rota inválida.")
    return km


def delivery_fee_for_distance(distance_km: Any) -> Decimal:
    """Até 4 km inclusive R$ 0; acima de 4 km R$ 5,00 fixos por pedido."""
    km = _to_decimal_km(distance_km)
    if km <= FREE_DELIVERY_MAX_KM:
        return ZERO
    return ABOVE_4KM_FEE


def water_allowed_for_distance(distance_km: Any) -> bool:
    """Água permitida até 2,8 km inclusive; acima bloqueada."""
    return _to_decimal_km(distance_km) <= WATER_MAX_KM


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.upper().strip()


def is_water_product(product: Any) -> bool:
    """Detecta água pelo nome/tipo/código (ex.: 'Água 20L', tipo 'AGUA')."""
    haystack = " ".join(
        _norm(getattr(product, field, "")) for field in ("nome", "tipo", "codigo")
    )
    tokens = set(haystack.replace("-", " ").replace("_", " ").split())
    return bool(tokens & {"AGUA", "WATER"})


@dataclass(frozen=True)
class CommercialItem:
    product_codigo: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal


def apply_water_distance_rule(
    distance_km: Any,
    items: Iterable[Tuple[Any, int]],
) -> Tuple[List[Tuple[Any, int]], List[str]]:
    """Remove somente a água quando a rota excede 2,8 km.

    Devolve (itens_mantidos, avisos). Se restar apenas água acima do limite,
    o pedido fica sem itens e o chamador deve bloquear com mensagem clara.
    """
    km = _to_decimal_km(distance_km)
    if km <= WATER_MAX_KM:
        return list(items), []
    kept: List[Tuple[Any, int]] = []
    removed = 0
    for product, qty in items:
        if is_water_product(product):
            removed += int(qty)
            continue
        kept.append((product, qty))
    warnings: List[str] = []
    if removed:
        warnings.append(
            "Água não está disponível para entregas acima de 2,8 km. "
            "O item foi removido do pedido; confira o novo subtotal e a taxa de entrega."
        )
    return kept, warnings


# ── Roteamento real (OSRM) sem fallback ──────────────────


class StreetRouteClient:
    """Cliente OSRM estrito para distância de entrega.

    Não faz fallback para linha reta/Haversine: qualquer falha levanta
    `RouteUnavailableError`, bloqueando o pedido dependente de distância.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        *,
        timeout_s: float = 5.0,
        http_client: Any = None,
    ) -> None:
        self._base = (base_url or os.getenv(OSRM_BASE_URL_ENV) or "").rstrip("/")
        self._timeout = timeout_s
        self._client = http_client

    @property
    def configured(self) -> bool:
        return bool(self._base)

    def _get(self, url: str, params: Dict[str, str]) -> Dict[str, Any]:
        if self._client is not None:
            response = self._client.get(url, params=params)
        else:
            import httpx

            with httpx.Client(timeout=self._timeout) as client:
                response = client.get(url, params=params)
        if getattr(response, "status_code", 500) >= 400:
            raise RouteUnavailableError("Roteamento indisponível no momento.")
        try:
            payload = response.json()
        except Exception as exc:
            raise RouteUnavailableError("Resposta inválida do roteamento.") from exc
        return payload if isinstance(payload, dict) else {}

    def route_distance_km(self, origin: Tuple[float, float], destination: Tuple[float, float]) -> Decimal:
        if not self._base:
            raise RouteUnavailableError(
                "Roteamento por ruas indisponível. Não é possível calcular a entrega."
            )
        coords = f"{origin[1]:.6f},{origin[0]:.6f};{destination[1]:.6f},{destination[0]:.6f}"
        url = f"{self._base}/route/v1/driving/{coords}"
        payload = self._get(url, {"overview": "false", "steps": "false", "alternatives": "false"})
        if payload.get("code") not in (None, "Ok"):
            raise RouteUnavailableError("Roteamento não encontrou rota para o endereço.")
        routes = payload.get("routes") or []
        if not routes or "distance" not in routes[0]:
            raise RouteUnavailableError("Roteamento não retornou distância.")
        try:
            meters = Decimal(str(routes[0]["distance"]))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise RouteUnavailableError("Distância inválida retornada pelo roteamento.") from exc
        if meters < 0:
            raise RouteUnavailableError("Distância inválida retornada pelo roteamento.")
        return (meters / Decimal("1000")).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def resolve_depot_coordinates() -> Optional[Tuple[float, float]]:
    """Coordenadas oficiais do depósito (pendência: não presumir).

    Só existem quando configuradas explicitamente via env; sem elas a regra
    de distância não pode ser aplicada.
    """
    lat = os.getenv(DEFAULT_DEPOT_LAT_ENV)
    lng = os.getenv(DEFAULT_DEPOT_LNG_ENV)
    if lat is None or lng is None or not str(lat).strip() or not str(lng).strip():
        return None
    try:
        return float(lat), float(lng)
    except ValueError:
        return None


# ── Pagamento e preço ────────────────────────────────────

PAYMENT_TIMINGS = ("PREPAID", "ON_DELIVERY")
TIMING_ALLOWED_METHODS = {
    "PREPAID": {"PIX"},
    "ON_DELIVERY": {"PIX", "DINHEIRO", "DEBITO", "CREDITO"},
}
METHOD_ALIASES = {
    "PIX": "PIX",
    "DINHEIRO": "DINHEIRO",
    "CASH": "DINHEIRO",
    "DEBITO": "DEBITO",
    "DEBIT": "DEBITO",
    "CARTAO_DEBITO": "DEBITO",
    "CREDITO": "CREDITO",
    "CREDIT": "CREDITO",
    "CARTAO_CREDITO": "CREDITO",
    "CARTAO": "CREDITO",
}
MAX_INSTALLMENTS = 2


class PaymentRuleError(ValueError):
    """Pagamento incompatível com a regra comercial."""


def normalize_payment_timing(value: Any) -> str:
    timing = _norm(value or "ON_DELIVERY").replace(" ", "_")
    if timing in ("", "ON_DELIVERY", "DELIVERY", "NA_ENTREGA", "ENTREGA"):
        return "ON_DELIVERY"
    if timing in ("PREPAID", "ANTECIPADO", "PAGO") :
        return "PREPAID"
    raise PaymentRuleError("Momento de pagamento inválido.")


def normalize_payment_method(value: Any) -> str:
    raw = _norm(value).replace(" ", "_").replace("-", "_")
    if raw in METHOD_ALIASES:
        return METHOD_ALIASES[raw]
    return raw


def payment_method_canonical(value: Any, enabled_codes: Iterable[str]) -> Optional[str]:
    """Código canônico da forma de pagamento habilitada, ou None."""
    normalized = normalize_payment_method(value)
    for code in enabled_codes:
        if normalize_payment_method(code) == normalized:
            return str(code)
    return None


def validate_payment_choice(  # noqa: C901
    timing: Any,
    method: Any,
    *,
    installments: Any = None,
    enabled_codes: Optional[Iterable[str]] = None,
    is_water_only: bool = False,
) -> Dict[str, Any]:
    """Valida timing × método × parcelas. Nunca aceita combinações inexistentes."""
    normalized_timing = normalize_payment_timing(timing)
    normalized_method = normalize_payment_method(method)
    if not normalized_method:
        raise PaymentRuleError("Informe a forma de pagamento.")
    allowed = TIMING_ALLOWED_METHODS[normalized_timing]
    if normalized_method not in allowed:
        if normalized_timing == "PREPAID":
            raise PaymentRuleError(
                "Pagamento antecipado aceita somente PIX. Escolha PIX ou pagamento na entrega."
            )
        raise PaymentRuleError("Forma de pagamento indisponível.")
    if enabled_codes is not None:
        enabled = {normalize_payment_method(code) for code in enabled_codes}
        if normalized_method not in enabled:
            raise PaymentRuleError("Forma de pagamento indisponível.")

    try:
        parsed_installments = 1 if installments in (None, "") else int(installments)
    except (TypeError, ValueError) as exc:
        raise PaymentRuleError("Número de parcelas inválido.") from exc
    if isinstance(installments, bool) or parsed_installments < 1 or parsed_installments > MAX_INSTALLMENTS:
        raise PaymentRuleError("Parcelamento permitido somente em até 2x no cartão de crédito.")
    if parsed_installments > 1:
        if normalized_method != "CREDITO":
            raise PaymentRuleError("Parcelamento permitido somente no cartão de crédito.")
        if is_water_only:
            raise PaymentRuleError("Água não pode ser parcelada.")
    return {
        "timing": normalized_timing,
        "method": normalized_method,
        "installments": parsed_installments,
    }


def unit_price_for_payment(
    product: Any,
    *,
    method: str,
    installments: int = 1,
    is_water: Optional[bool] = None,
) -> Decimal:
    """Recalcula o preço unitário no backend a partir do cadastro do produto.

    - PIX/dinheiro: preço padrão (`product.preco`).
    - Débito/crédito 1x: `preco_cartao_1x` (produto precisa de cartão habilitado).
    - Crédito 2x: `preco_cartao_2x` é o TOTAL da linha (2 parcelas iguais);
      retornamos o total por unidade e o chamador divide em parcelas.
    """
    normalized_method = normalize_payment_method(method)
    water = is_water_product(product) if is_water is None else bool(is_water)
    if installments > 1 and water:
        raise PaymentRuleError("Água não pode ser parcelada.")
    if normalized_method in ("PIX", "DINHEIRO"):
        return non_negative_money(product.preco)
    if normalized_method in ("DEBITO", "CREDITO"):
        if not bool(getattr(product, "cartao_habilitado", False)):
            raise PaymentRuleError("Pagamento no cartão não está habilitado para este produto.")
        if normalized_method == "CREDITO" and installments == 2:
            if not water and bool(getattr(product, "cartao_habilitado", False)):
                raw = getattr(product, "preco_cartao_2x", None)
                if raw is None:
                    raise PaymentRuleError("Parcelamento em 2x não está configurado para este produto.")
                return non_negative_money(raw)
            raise PaymentRuleError("Parcelamento em 2x não está disponível para este produto.")
        raw = getattr(product, "preco_cartao_1x", None)
        if raw is None:
            raise PaymentRuleError("Preço no cartão não está configurado para este produto.")
        return non_negative_money(raw)
    raise PaymentRuleError("Forma de pagamento indisponível.")


def split_installments(total: Decimal, installments: int) -> List[Decimal]:
    """Divide um total em parcelas iguais em centavos, ajustando o resto na 1ª."""
    if installments <= 0:
        raise PaymentRuleError("Número de parcelas inválido.")
    cents = int((quantize_money(total) * 100).to_integral_value())
    base = cents // installments
    remainder = cents - base * installments
    parts: List[Decimal] = []
    for index in range(installments):
        value_cents = base + (remainder if index == 0 else 0)
        parts.append(Decimal(value_cents) / Decimal("100"))
    return parts


__all__ = [
    "ABOVE_4KM_FEE",
    "DEFAULT_DEPOT_LAT_ENV",
    "DEFAULT_DEPOT_LNG_ENV",
    "FREE_DELIVERY_MAX_KM",
    "MAX_INSTALLMENTS",
    "OSRM_BASE_URL_ENV",
    "PaymentRuleError",
    "RouteUnavailableError",
    "StreetRouteClient",
    "WATER_MAX_KM",
    "apply_water_distance_rule",
    "delivery_fee_for_distance",
    "is_water_product",
    "money_to_json_number",
    "normalize_payment_method",
    "normalize_payment_timing",
    "payment_method_canonical",
    "resolve_depot_coordinates",
    "split_installments",
    "unit_price_for_payment",
    "validate_payment_choice",
    "water_allowed_for_distance",
]
