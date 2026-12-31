"""Classificação centralizada de provedores/modelos do GasFlow AI (missão).

A missão exige uma classificação única e explícita para cada provedor e modelo,
independente do painel administrativo. Esta camada é pura (sem I/O) e serve
como a fonte de verdade da política de custo zero/privacidade: só
``FREE_PRODUCTION`` pode receber dados reais de clientes.

Classificações (conforme missão §3.2):

- ``FREE_PRODUCTION`` — gratuito permanente, sem cartão, sem cobrança,
  tratamento de dados compatível. Pode ser habilitado em produção.
- ``FREE_SANDBOX_ONLY`` — gratuito, mas com limitações de privacidade/
  confidencialidade/uso. Apenas dados sintéticos e testes.
- ``FREE_CONDITIONAL`` — plano gratuito, mas exige confirmação de limites,
  cartão ou termos. Bloqueado até resolver.
- ``TRIAL_ONLY`` — créditos iniciais ou período de teste. Não integrar.
- ``PAID`` — cobrança por uso/assinatura. Rejeitado.
- ``UNVERIFIED`` — termos/preço/disponibilidade não comprovados. Bloqueado.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Sequence

from app.domain.ai.provider_policy import BillingClass, ProviderProfile


class ProviderClassification(str, Enum):
    FREE_PRODUCTION = "FREE_PRODUCTION"
    FREE_SANDBOX_ONLY = "FREE_SANDBOX_ONLY"
    FREE_CONDITIONAL = "FREE_CONDITIONAL"
    TRIAL_ONLY = "TRIAL_ONLY"
    PAID = "PAID"
    UNVERIFIED = "UNVERIFIED"


# Provedores que o GasFlow trata como sandbox-only por política de privacidade
# (nível gratuito que pode usar entradas/saídas para melhoria do produto, com
# possível revisão humana). A decisão é humana e registrada aqui; não pode ser
# alterada por um agente em runtime.
SANDBOX_ONLY_PROVIDERS: frozenset[str] = frozenset({"gemini"})

# billing_class cujo nível gratuito é considerado compatível com produção quando
# verificado (recurring_free sem cartão).
PRODUCTION_ELIGIBLE_BILLING: frozenset[str] = frozenset({"recurring_free"})


def _classify_trial(profile: ProviderProfile, now: datetime) -> ProviderClassification:
    if profile.trial_expiration is None:
        return ProviderClassification.UNVERIFIED
    expiration = profile.trial_expiration
    if expiration.tzinfo is None:
        expiration = expiration.replace(tzinfo=timezone.utc)
    current = now
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    if current >= expiration:
        return ProviderClassification.UNVERIFIED
    return ProviderClassification.TRIAL_ONLY


def _is_basic_ok(profile: ProviderProfile) -> bool:
    return bool(profile.billing_verified and profile.enabled and profile.models)


def classify_provider(
    profile: ProviderProfile,
    *,
    now: Optional[datetime] = None,
    production_verified: bool = False,
) -> ProviderClassification:
    """Classifica um provedor a partir de sua ficha e da verificação humana."""
    if profile.billing_class is BillingClass.PAID:
        return ProviderClassification.PAID

    if profile.billing_class is BillingClass.TRIAL:
        current = now or datetime.now(timezone.utc)
        return _classify_trial(profile, current)

    if profile.kind.value in SANDBOX_ONLY_PROVIDERS:
        return ProviderClassification.FREE_SANDBOX_ONLY

    if not _is_basic_ok(profile):
        return ProviderClassification.FREE_CONDITIONAL
    current = now or datetime.now(timezone.utc)
    if profile.block_reason(current) is not None:
        return ProviderClassification.FREE_CONDITIONAL
    if not production_verified:
        return ProviderClassification.FREE_CONDITIONAL
    if profile.billing_class.value in PRODUCTION_ELIGIBLE_BILLING:
        return ProviderClassification.FREE_PRODUCTION
    return ProviderClassification.FREE_CONDITIONAL


def allows_real_customer_data(classification: ProviderClassification) -> bool:
    """Apenas FREE_PRODUCTION pode receber dados reais de clientes."""
    return classification is ProviderClassification.FREE_PRODUCTION


@dataclass(frozen=True)
class ModelCatalogEntry:
    """Ficha consolidada de um modelo no catálogo centralizado."""

    model_id: str
    provider: str
    classification: ProviderClassification
    supports_images: bool = False
    supports_tools: bool = True
    supports_json: bool = True
    strict_privacy: bool = False
    tier: str = "fast"
    daily_limit: int = 0
    rpm_limit: int = 0
    eligible: bool = False
    block_reason: Optional[str] = None
    last_verified_at: Optional[datetime] = None
    last_error: Optional[str] = None
    quota_remaining: Optional[int] = None
    circuit_open: bool = False
    notes: str = ""


@dataclass
class ProviderCatalogEntry:
    """Ficha consolidada de um provedor no catálogo centralizado."""

    provider: str
    classification: ProviderClassification
    billing_class: str
    enabled: bool
    billing_verified: bool
    free_only: bool
    models: Sequence[str] = field(default_factory=tuple)
    daily_limit: int = 0
    rpm_limit: int = 0
    supports_vision: bool = False
    eligible: bool = False
    block_reason: Optional[str] = None
    allows_real_customer_data: bool = False
    priority: int = 100
    advanced_priority: int = 100
    trial_expiration: Optional[datetime] = None
    last_verified_at: Optional[datetime] = None
    last_error: Optional[str] = None
    quota_remaining: Optional[int] = None
    circuit_open: bool = False
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "classification": self.classification.value,
            "billing_class": self.billing_class,
            "enabled": self.enabled,
            "billing_verified": self.billing_verified,
            "free_only": self.free_only,
            "models": list(self.models),
            "daily_limit": self.daily_limit,
            "rpm_limit": self.rpm_limit,
            "supports_vision": self.supports_vision,
            "eligible": self.eligible,
            "block_reason": self.block_reason,
            "allows_real_customer_data": self.allows_real_customer_data,
            "priority": self.priority,
            "advanced_priority": self.advanced_priority,
            "trial_expiration": self.trial_expiration.isoformat() if self.trial_expiration else None,
            "last_verified_at": self.last_verified_at.isoformat() if self.last_verified_at else None,
            "last_error": self.last_error,
            "quota_remaining": self.quota_remaining,
            "circuit_open": self.circuit_open,
            "notes": self.notes,
        }
