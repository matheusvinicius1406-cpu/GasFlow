"""Política de provedores externos do GasFlow AI (orçamento US$ 0).

Regra central: um provedor só pode ser chamado quando TODAS as condições abaixo
forem verdadeiras e verificáveis localmente:

* está habilitado;
* a classe de cobrança é gratuita (recorrente, com limite, ou trial válido);
* nunca aceita faturamento (``free_only``);
* a gratuidade foi confirmada explicitamente pelo operador
  (``billing_verified``) depois de conferir a documentação oficial;
* existe ao menos um modelo configurado;
* um trial, quando for o caso, tem validade conhecida e não expirada.

"Free tier" na página do fornecedor NÃO é prova: a confirmação é uma decisão
humana registrada em configuração (``*_FREE_VERIFIED=true``) e a ausência de
cobrança observada não a substitui.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Tuple


class ProviderKind(str, Enum):
    OPENROUTER = "openrouter"
    GEMINI = "gemini"
    CLOUDFLARE = "cloudflare"
    SAMBANOVA = "sambanova"
    GROQ = "groq"
    ZAI = "zai"
    COHERE = "cohere"


class BillingClass(str, Enum):
    """Classificação obrigatória da franquia."""

    RECURRING_FREE = "recurring_free"  # gratuito recorrente, sem prazo promocional
    CAPPED_FREE = "capped_free"  # gratuito com limite diário/mensal
    TRIAL = "trial"  # créditos/acesso promocional com validade
    PAID = "paid"  # pode gerar cobrança — sempre bloqueado


# Códigos estáveis de bloqueio (aparecem no painel administrativo).
BLOCK_DISABLED = "PROVIDER_DISABLED"
BLOCK_PAID = "PROVIDER_PAID"
BLOCK_FREE_ONLY = "PROVIDER_NOT_FREE_ONLY"
BLOCK_UNVERIFIED = "PROVIDER_BILLING_UNVERIFIED"
BLOCK_NO_MODEL = "PROVIDER_NO_MODEL"
BLOCK_TRIAL_EXPIRED = "PROVIDER_TRIAL_EXPIRED"
BLOCK_TRIAL_UNKNOWN = "PROVIDER_TRIAL_UNKNOWN"
BLOCK_QUOTA = "PROVIDER_QUOTA_EXHAUSTED"
BLOCK_DAILY = "PROVIDER_DAILY_LIMIT"


@dataclass(frozen=True)
class ProviderProfile:
    """Ficha imutável de um provedor, montada a partir do ambiente."""

    kind: ProviderKind
    billing_class: BillingClass
    enabled: bool
    free_only: bool
    billing_verified: bool
    models: Tuple[str, ...]
    daily_limit: int = 0  # 0 = sem limite local específico
    rpm_limit: int = 0
    supports_vision: bool = False
    trial_expiration: Optional[datetime] = None
    priority: int = 100  # menor = preferido para tarefas rápidas
    advanced_priority: int = 100  # menor = preferido para análise/relatórios
    last_verified_at: Optional[datetime] = None
    last_error: Optional[str] = None
    quota_remaining: Optional[int] = None
    circuit_open: bool = False

    def block_reason(self, now: Optional[datetime] = None) -> Optional[str]:
        """Primeiro motivo que impede a chamada, ou ``None`` se elegível.

        A ordem é deliberada: problemas de configuração/cobrança vêm antes de
        disponibilidade, porque um provedor mal classificado nunca deve ser
        chamado nem para "testar".
        """
        reason = self._billing_block()
        if reason:
            return reason
        reason = self._trial_block(now)
        if reason:
            return reason
        return self._availability_block()

    def _billing_block(self) -> Optional[str]:
        if not self.enabled:
            return BLOCK_DISABLED
        if self.billing_class is BillingClass.PAID:
            return BLOCK_PAID
        if not self.free_only:
            return BLOCK_FREE_ONLY
        if not self.billing_verified:
            return BLOCK_UNVERIFIED
        if not self.models:
            return BLOCK_NO_MODEL
        return None

    def _trial_block(self, now: Optional[datetime]) -> Optional[str]:
        if self.billing_class is not BillingClass.TRIAL:
            return None
        if self.trial_expiration is None:
            return BLOCK_TRIAL_UNKNOWN
        expiration = self.trial_expiration
        if expiration.tzinfo is None:
            expiration = expiration.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        if current >= expiration:
            return BLOCK_TRIAL_EXPIRED
        return None

    def _availability_block(self) -> Optional[str]:
        if self.quota_remaining is not None and self.quota_remaining <= 0:
            return BLOCK_QUOTA
        if self.circuit_open:
            return "PROVIDER_CIRCUIT_OPEN"
        return None

    @property
    def is_eligible(self) -> bool:
        return self.block_reason() is None

    def safe_dict(self) -> dict:
        """Representação para a API — nunca inclui chave nem URL com segredo."""
        return {
            "provider": self.kind.value,
            "billing_class": self.billing_class.value,
            "enabled": self.enabled,
            "free_only": self.free_only,
            "billing_verified": self.billing_verified,
            "models": list(self.models),
            "daily_limit": self.daily_limit,
            "rpm_limit": self.rpm_limit,
            "supports_vision": self.supports_vision,
            "trial_expiration": self.trial_expiration.isoformat() if self.trial_expiration else None,
            "priority": self.priority,
            "advanced_priority": self.advanced_priority,
            "last_verified_at": self.last_verified_at.isoformat() if self.last_verified_at else None,
            "last_error": self.last_error,
            "quota_remaining": self.quota_remaining,
            "circuit_open": self.circuit_open,
            "eligible": self.is_eligible,
            "block_reason": self.block_reason(),
        }


def profile_is_usable(profile: ProviderProfile, now: Optional[datetime] = None) -> bool:
    return profile.block_reason(now) is None
