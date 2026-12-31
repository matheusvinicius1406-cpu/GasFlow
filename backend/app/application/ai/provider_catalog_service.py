"""Serviço de catálogo centralizado de provedores/modelos do GasFlow AI.

Consolida a informação já existente (fichas de provedor, status do cost guard,
metadados de modelo) em uma única visão classificada segundo a missão §3.2.

Não cria provedor novo, não altera a política de custo zero e não expõe
segredos. A classificação de produção exige verificação humana explícita
(``*_FREE_VERIFIED=true``) — nunca é inferida a partir do ambiente.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from app.application.ai.provider_factory import build_provider_profiles
from app.core.config import settings
from app.domain.ai.model_policy import MODEL_SPECS, is_allowed_model
from app.domain.ai.provider_catalog import (
    ProviderCatalogEntry,
    ProviderClassification,
    allows_real_customer_data,
    classify_provider,
)
from app.domain.ai.provider_policy import ProviderProfile

logger = logging.getLogger("gasflow.ai.catalog_service")


class ProviderCatalogService:
    """Monta o catálogo centralizado (provedores + modelos) a partir do ambiente."""

    def __init__(
        self,
        profiles: Optional[Sequence[ProviderProfile]] = None,
        *,
        production_verified_providers: Optional[Sequence[str]] = None,
        model_status: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._profiles = list(profiles) if profiles is not None else build_provider_profiles()
        self._production_verified = {
            str(p).strip().lower() for p in (production_verified_providers or [])
        }
        self._model_status = model_status or {}

    # ── provedores ─────────────────────────────────────────
    def provider_entries(self) -> List[ProviderCatalogEntry]:
        entries: List[ProviderCatalogEntry] = []
        for profile in self._profiles:
            classification = classify_provider(
                profile,
                production_verified=profile.kind.value in self._production_verified,
            )
            block_reason = profile.block_reason()
            entry = ProviderCatalogEntry(
                provider=profile.kind.value,
                classification=classification,
                billing_class=profile.billing_class.value,
                enabled=profile.enabled,
                billing_verified=profile.billing_verified,
                free_only=profile.free_only,
                models=profile.models,
                daily_limit=profile.daily_limit,
                rpm_limit=profile.rpm_limit,
                supports_vision=profile.supports_vision,
                eligible=profile.is_eligible,
                block_reason=block_reason,
                allows_real_customer_data=allows_real_customer_data(classification),
                priority=profile.priority,
                advanced_priority=profile.advanced_priority,
                trial_expiration=profile.trial_expiration,
                last_verified_at=profile.last_verified_at,
                last_error=profile.last_error,
                quota_remaining=profile.quota_remaining,
                circuit_open=profile.circuit_open,
                notes=self._provider_notes(classification),
            )
            entries.append(entry)
        return entries

    def _provider_notes(self, classification: ProviderClassification) -> str:
        if classification is ProviderClassification.FREE_PRODUCTION:
            return "Habilitado para dados reais de clientes (verificação humana registrada)."
        if classification is ProviderClassification.FREE_SANDBOX_ONLY:
            return "Apenas dados sintéticos — nível gratuito pode usar entradas/saídas para melhoria do produto."
        if classification is ProviderClassification.TRIAL_ONLY:
            return "Créditos/período de teste — não integrar à produção."
        if classification is ProviderClassification.PAID:
            return "Cobrança por uso/assinatura — rejeitado pela política de custo zero."
        if classification is ProviderClassification.UNVERIFIED:
            return "Termos/preço/disponibilidade não comprovados — bloqueado."
        return "Condicionado a verificação humana (*_FREE_VERIFIED=true) antes de habilitar."

    # ── modelos ────────────────────────────────────────────
    def model_entries(self) -> List[Dict[str, Any]]:
        """Modelos da allowlist de domínio, com classificação herdada do provedor."""
        provider_classification = {
            entry.provider: entry.classification for entry in self.provider_entries()
        }
        # Mapeamento modelo -> provedor (heurístico, baseado no prefixo).
        result: List[Dict[str, Any]] = []
        for model_id, spec in MODEL_SPECS.items():
            provider = self._infer_provider(model_id)
            classification = provider_classification.get(provider, ProviderClassification.UNVERIFIED)
            # OpenRouter é o provedor dos modelos nvidia/baidu; classificação
            # segue o provedor openrouter (recurring_free).
            if provider == "openrouter":
                classification = provider_classification.get("openrouter", classification)
            result.append(
                {
                    "model_id": model_id,
                    "provider": provider,
                    "classification": classification.value,
                    "tier": spec.tier.value,
                    "supports_images": spec.supports_images,
                    "supports_tools": spec.supports_tools,
                    "supports_json": spec.supports_json,
                    "strict_privacy": spec.strict_privacy,
                    "allowed": is_allowed_model(model_id),
                    "allows_real_customer_data": allows_real_customer_data(classification),
                }
            )
        return result

    def _infer_provider(self, _model_id: str) -> str:
        # Modelos da allowlist são servidos via OpenRouter.
        return "openrouter"

    # ── snapshot completo ──────────────────────────────────
    def snapshot(self) -> Dict[str, Any]:
        providers = [entry.to_dict() for entry in self.provider_entries()]
        models = self.model_entries()
        summary = {
            "total_providers": len(providers),
            "configured": sum(1 for p in providers if p["enabled"]),
            "eligible": sum(1 for p in providers if p["eligible"]),
            "free_production": sum(
                1 for p in providers if p["classification"] == ProviderClassification.FREE_PRODUCTION.value
            ),
            "free_sandbox_only": sum(
                1 for p in providers if p["classification"] == ProviderClassification.FREE_SANDBOX_ONLY.value
            ),
            "free_conditional": sum(
                1 for p in providers if p["classification"] == ProviderClassification.FREE_CONDITIONAL.value
            ),
            "trial_only": sum(
                1 for p in providers if p["classification"] == ProviderClassification.TRIAL_ONLY.value
            ),
            "paid": sum(1 for p in providers if p["classification"] == ProviderClassification.PAID.value),
            "unverified": sum(
                1 for p in providers if p["classification"] == ProviderClassification.UNVERIFIED.value
            ),
            "total_models": len(models),
            "models_free_production": sum(
                1 for m in models if m["classification"] == ProviderClassification.FREE_PRODUCTION.value
            ),
        }
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "policy": {
                "zero_cost_only": bool(settings.ai_zero_cost_only),
                "allow_paid_models": bool(settings.ai_allow_paid_models),
                "real_customer_data_only_free_production": True,
            },
            "summary": summary,
            "providers": providers,
            "models": models,
        }
