"""Configuração comercial da operação (single-company, tenant `default`).

Reúne as regras que bloqueiam o recebimento de pedidos quando a operação
ainda não foi configurada pelo responsável. Nenhum valor comercial real é
inventado: chaves ausentes/neutras contam como "não configurado".

Chaves em `system_settings` (seed em `domain/settings/models.py`):

- `commerce.orders_enabled`       — liga/desliga o recebimento de pedidos
- `commerce.delivery_fee`         — taxa fixa de entrega (número >= 0) ou null
- `commerce.minimum_order`        — pedido mínimo em R$ (>= 0) ou null
- `commerce.opening_hours`        — {"start": "HH:MM", "end": "HH:MM"}
- `commerce.working_days`         — lista de dias (0=segunda .. 6=domingo)
- `commerce.delivery_neighborhoods` — lista de bairros atendidos
- `commerce.blocked_product_terms` — termos adicionais bloqueados para venda
  (o P45 é bloqueio obrigatório e não pode ser removido por configuração)
- `commerce.cancellation_policy`  — texto informativo (opcional)

Formas de pagamento aceitas vêm da tabela `payment_methods` (tenant atual,
`enabled=True`) — a API pública valida contra ela, nunca texto livre.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.application.settings.settings_service import SettingsService
from app.domain.product.retired import MANDATORY_BLOCKED_PRODUCT_TERMS
from app.infrastructure.repositories.payment_model import PaymentMethodRecord

# P45 fica fora do escopo comercial por tempo indeterminado. O bloqueio é
# obrigatório (`MANDATORY_BLOCKED_PRODUCT_TERMS`) e não pode ser removido pela
# configuração: `commerce.blocked_product_terms` só adiciona outros termos.
DEFAULT_BLOCKED_PRODUCT_TERMS: tuple[str, ...] = MANDATORY_BLOCKED_PRODUCT_TERMS
DEFAULT_TIMEZONE = "America/Belem"
# Horário padrão decidido para a operação (por dia da semana,
# 0=segunda .. 6=domingo). Usado quando `commerce.weekly_schedule` tem a chave.
DEFAULT_WEEKLY_SCHEDULE: Dict[int, Optional[Dict[str, str]]] = {
    0: {"start": "07:00", "end": "20:00"},
    1: {"start": "07:00", "end": "20:00"},
    2: {"start": "07:00", "end": "20:00"},
    3: {"start": "07:00", "end": "20:00"},
    4: {"start": "07:00", "end": "20:00"},
    5: {"start": "07:00", "end": "20:00"},
    6: {"start": "07:00", "end": "13:00"},
}

_TERM_SPLIT_RE = re.compile(r"[^A-Z0-9]+")


def _norm_text(value: Any) -> str:
    """Maiúsculas sem acento, para comparação estável de bairro/termo."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.upper().strip()


def _tokenize(value: Any) -> List[str]:
    return [t for t in _TERM_SPLIT_RE.split(_norm_text(value)) if t]


def product_matches_blocked_terms(product: Any, blocked_terms: List[str]) -> bool:
    """True quando código/nome/tipo do produto contém um termo bloqueado.

    Compara também token exato para evitar falso positivo em palavras maiores
    (ex.: termo `P45` casa com `Gás P45`, `P45`, `GLP-P45`, mas não com
    `P450`/`XP45Y`).
    """
    haystacks = [
        _norm_text(getattr(product, "codigo", "")),
        _norm_text(getattr(product, "nome", "")),
        _norm_text(getattr(product, "tipo", "")),
    ]
    tokens = set()
    for value in haystacks:
        tokens.update(_tokenize(value))
    effective_terms = [
        *MANDATORY_BLOCKED_PRODUCT_TERMS,
        *(blocked_terms or []),
    ]
    for raw_term in effective_terms:
        term = _norm_text(raw_term)
        if not term:
            continue
        term_tokens = _tokenize(term)
        if term in haystacks:
            return True
        if len(term_tokens) == 1:
            if term_tokens[0] in tokens:
                return True
        elif all(token in tokens for token in term_tokens):
            return True
    return False


def normalize_code(value: Any) -> str:
    """Normaliza forma de pagamento para comparação estável."""
    return _norm_text(value).replace(" ", "_")


@dataclass
class PaymentMethodOption:
    code: str
    name: str


@dataclass
class CommercialConfig:
    ordering_enabled: bool = False
    delivery_fee: Optional[float] = None
    minimum_order: Optional[float] = None
    opening_hours_start: str = ""
    opening_hours_end: str = ""
    working_days: List[int] = field(default_factory=list)
    delivery_neighborhoods: List[str] = field(default_factory=list)
    blocked_product_terms: List[str] = field(default_factory=lambda: list(DEFAULT_BLOCKED_PRODUCT_TERMS))
    cancellation_policy: str = ""
    weekly_schedule: Dict[int, Optional[Dict[str, str]]] = field(default_factory=dict)
    timezone: str = DEFAULT_TIMEZONE
    payment_methods: List[PaymentMethodOption] = field(default_factory=list)
    missing_config: List[str] = field(default_factory=list)

    def block_reason(self) -> Optional[str]:
        """Primeiro motivo que impede aceitar pedidos, ou None se liberado."""
        if not self.ordering_enabled:
            return "A loja ainda não está recebendo pedidos pelo site."
        if not self.payment_methods:
            return "Nenhuma forma de pagamento ativa foi configurada para a loja."
        if self.delivery_fee is None:
            return "A taxa de entrega ainda não foi configurada."
        if self.minimum_order is None:
            return "O pedido mínimo ainda não foi configurado."
        if not self.working_days:
            return "Os dias de funcionamento ainda não foram configurados."
        if not self._hours_valid():
            return "O horário de funcionamento ainda não foi configurado."
        if not self.delivery_neighborhoods:
            return "As regiões atendidas ainda não foram configuradas."
        return None

    def _hours_valid(self) -> bool:
        return bool(
            re.match(r"^\d{2}:\d{2}$", self.opening_hours_start or "")
            and re.match(r"^\d{2}:\d{2}$", self.opening_hours_end or "")
        )

    def is_open_at(self, now: datetime) -> bool:
        if self.weekly_schedule:
            day_cfg = self.weekly_schedule.get(now.weekday())
            if not day_cfg:
                return False
            start = str(day_cfg.get("start") or "")
            end = str(day_cfg.get("end") or "")
            if not (re.match(r"^\d{2}:\d{2}$", start) and re.match(r"^\d{2}:\d{2}$", end)):
                return False
            current = now.strftime("%H:%M")
            if start <= end:
                return start <= current <= end
            return current >= start or current <= end
        if not self.working_days or not self._hours_valid():
            return False
        if now.weekday() not in self.working_days:
            return False
        current = now.strftime("%H:%M")
        start = self.opening_hours_start
        end = self.opening_hours_end
        if start <= end:
            return start <= current <= end
        # Travessia de meia-noite (ex.: 18:00 às 02:00).
        return current >= start or current <= end

    def serves_neighborhood(self, bairro: str) -> bool:
        target = _norm_text(bairro)
        if not target:
            return False
        return any(_norm_text(item) == target for item in self.delivery_neighborhoods)

    def allowed_payment_codes(self) -> List[str]:
        return [normalize_code(option.code) for option in self.payment_methods]

    def to_public_dict(self) -> Dict[str, Any]:
        reason = self.block_reason()
        return {
            "ordering_enabled": reason is None,
            "message": reason,
            "delivery_fee": self.delivery_fee,
            "minimum_order": self.minimum_order,
            "opening_hours": {
                "start": self.opening_hours_start,
                "end": self.opening_hours_end,
            },
            "working_days": self.working_days,
            "weekly_schedule": {
                str(day): cfg for day, cfg in sorted(self.weekly_schedule.items())
            },
            "delivery_neighborhoods": self.delivery_neighborhoods,
            "payment_methods": [
                {"code": option.code, "name": option.name}
                for option in self.payment_methods
            ],
            "cancellation_policy": self.cancellation_policy,
        }


def _as_float_or_none(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    return None


def _as_int_list(value: Any) -> List[int]:
    if not isinstance(value, list):
        return []
    result: List[int] = []
    for item in value:
        if isinstance(item, bool):
            continue
        try:
            day = int(item)
        except (TypeError, ValueError):
            continue
        if 0 <= day <= 6 and day not in result:
            result.append(day)
    return sorted(result)


def _as_str_list(value: Any) -> List[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item or "").strip()]


def _as_hours(value: Any) -> tuple[str, str]:
    if isinstance(value, dict):
        return str(value.get("start") or "").strip(), str(value.get("end") or "").strip()
    return "", ""


def _as_weekly_schedule(value: Any) -> Dict[int, Optional[Dict[str, str]]]:
    if not isinstance(value, dict) or not value:
        return {}
    result: Dict[int, Optional[Dict[str, str]]] = {}
    for raw_day, raw_cfg in value.items():
        try:
            day = int(raw_day)
        except (TypeError, ValueError):
            continue
        if day < 0 or day > 6:
            continue
        if raw_cfg is None or raw_cfg is False:
            result[day] = None
            continue
        if not isinstance(raw_cfg, dict):
            continue
        start = str(raw_cfg.get("start") or "").strip()
        end = str(raw_cfg.get("end") or "").strip()
        if not (re.match(r"^\d{2}:\d{2}$", start) and re.match(r"^\d{2}:\d{2}$", end)):
            continue
        result[day] = {"start": start, "end": end}
    return result


def merge_blocked_terms(configured: List[str]) -> List[str]:
    """Termos obrigatórios sempre presentes + termos adicionais configurados."""
    merged: List[str] = []
    seen: set[str] = set()
    for term in [*MANDATORY_BLOCKED_PRODUCT_TERMS, *configured]:
        text = str(term or "").strip()
        if not text:
            continue
        key = _norm_text(text)
        if key in seen:
            continue
        seen.add(key)
        merged.append(text)
    return merged


def load_blocked_product_terms(db: Session, tenant_id: str = "default") -> List[str]:
    """Termos bloqueados para novas vendas.

    A configuração `commerce.blocked_product_terms` só acrescenta termos: o
    bloqueio obrigatório do P45 (`MANDATORY_BLOCKED_PRODUCT_TERMS`) sempre
    permanece, mesmo com chave ausente, nula ou lista vazia.
    """
    raw = SettingsService(db, tenant_id).get_value("commerce.blocked_product_terms")
    if isinstance(raw, list):
        return merge_blocked_terms(_as_str_list(raw))
    return merge_blocked_terms([])


def load_commercial_config(db: Session, tenant_id: str = "default") -> CommercialConfig:
    """Lê configuração comercial + formas de pagamento ativas do tenant."""
    service = SettingsService(db, tenant_id)
    values: Dict[str, Any] = {}
    for key in (
        "commerce.orders_enabled",
        "commerce.delivery_fee",
        "commerce.minimum_order",
        "commerce.opening_hours",
        "commerce.working_days",
        "commerce.delivery_neighborhoods",
        "commerce.blocked_product_terms",
        "commerce.cancellation_policy",
        "commerce.weekly_schedule",
        "commerce.depot_latitude",
        "commerce.depot_longitude",
        "timezone",
    ):
        values[key] = service.get_value(key)

    start, end = _as_hours(values.get("commerce.opening_hours"))
    raw_blocked = values.get("commerce.blocked_product_terms")
    blocked_terms = merge_blocked_terms(_as_str_list(raw_blocked) if isinstance(raw_blocked, list) else [])
    config = CommercialConfig(
        ordering_enabled=bool(values.get("commerce.orders_enabled")),
        delivery_fee=_as_float_or_none(values.get("commerce.delivery_fee")),
        minimum_order=_as_float_or_none(values.get("commerce.minimum_order")),
        opening_hours_start=start,
        opening_hours_end=end,
        working_days=_as_int_list(values.get("commerce.working_days")),
        delivery_neighborhoods=_as_str_list(values.get("commerce.delivery_neighborhoods")),
        blocked_product_terms=blocked_terms,
        cancellation_policy=str(values.get("commerce.cancellation_policy") or "").strip(),
        weekly_schedule=_as_weekly_schedule(values.get("commerce.weekly_schedule")),
        timezone=str(values.get("timezone") or DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE,
    )

    rows = (
        db.query(PaymentMethodRecord)
        .filter(
            PaymentMethodRecord.tenant_id == tenant_id,
            PaymentMethodRecord.enabled == True,  # noqa: E712
        )
        .order_by(PaymentMethodRecord.display_order.asc(), PaymentMethodRecord.code.asc())
        .all()
    )
    config.payment_methods = [
        PaymentMethodOption(code=str(row.code), name=str(row.name or row.code))
        for row in rows
        if str(row.code or "").strip()
    ]

    # Lista de pendências para o operador (diagnóstico no painel/relatório).
    if not config.ordering_enabled:
        config.missing_config.append("commerce.orders_enabled")
    if not config.payment_methods:
        config.missing_config.append("payment_methods")
    if config.delivery_fee is None:
        config.missing_config.append("commerce.delivery_fee")
    if config.minimum_order is None:
        config.missing_config.append("commerce.minimum_order")
    if not config.working_days:
        config.missing_config.append("commerce.working_days")
    if not config._hours_valid():
        config.missing_config.append("commerce.opening_hours")
    if not config.delivery_neighborhoods:
        config.missing_config.append("commerce.delivery_neighborhoods")
    return config


def now_in_timezone(tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    try:
        return datetime.now(ZoneInfo(tz_name or DEFAULT_TIMEZONE))
    except Exception:
        return datetime.now()
