"""Testes do catálogo centralizado de provedores/modelos (missão §3.2).

Tudo hermético: sem rede, sem chave real. A classificação é conservadora e
determinística a partir das fichas de provedor.
"""

from datetime import datetime, timedelta, timezone

from app.domain.ai.provider_policy import (
    BillingClass,
    ProviderKind,
    ProviderProfile,
)
from app.domain.ai.provider_catalog import (
    ProviderClassification,
    allows_real_customer_data,
    classify_provider,
)
from app.application.ai.provider_catalog_service import ProviderCatalogService


def _profile(kind=ProviderKind.OPENROUTER, **overrides):
    defaults = dict(
        kind=kind,
        billing_class=BillingClass.RECURRING_FREE,
        enabled=True,
        free_only=True,
        billing_verified=True,
        models=("test-model",),
        daily_limit=100,
        priority=1,
        advanced_priority=1,
    )
    defaults.update(overrides)
    return ProviderProfile(**defaults)


# ── classificação ───────────────────────────────────────────


def test_paid_provider_is_paid():
    p = _profile(billing_class=BillingClass.PAID)
    assert classify_provider(p) is ProviderClassification.PAID
    assert not allows_real_customer_data(ProviderClassification.PAID)


def test_trial_provider_is_trial_only():
    p = _profile(
        kind=ProviderKind.COHERE,
        billing_class=BillingClass.TRIAL,
        trial_expiration=datetime.now(timezone.utc) + timedelta(days=1),
    )
    assert classify_provider(p) is ProviderClassification.TRIAL_ONLY


def test_trial_without_expiration_is_unverified():
    p = _profile(
        kind=ProviderKind.COHERE,
        billing_class=BillingClass.TRIAL,
        trial_expiration=None,
    )
    assert classify_provider(p) is ProviderClassification.UNVERIFIED


def test_trial_expired_is_unverified():
    p = _profile(
        kind=ProviderKind.COHERE,
        billing_class=BillingClass.TRIAL,
        trial_expiration=datetime.now(timezone.utc) - timedelta(days=1),
    )
    assert classify_provider(p) is ProviderClassification.UNVERIFIED


def test_gemini_is_sandbox_only_even_when_verified():
    p = _profile(kind=ProviderKind.GEMINI, billing_verified=True)
    assert classify_provider(p) is ProviderClassification.FREE_SANDBOX_ONLY
    assert not allows_real_customer_data(ProviderClassification.FREE_SANDBOX_ONLY)


def test_unverified_billing_is_conditional():
    p = _profile(billing_verified=False)
    assert classify_provider(p) is ProviderClassification.FREE_CONDITIONAL


def test_disabled_provider_is_conditional():
    p = _profile(enabled=False)
    assert classify_provider(p) is ProviderClassification.FREE_CONDITIONAL


def test_no_models_is_conditional():
    p = _profile(models=())
    assert classify_provider(p) is ProviderClassification.FREE_CONDITIONAL


def test_openrouter_verified_is_conditional_without_production_flag():
    # Sem verificação humana explícita de produção, mesmo verified fica condicional.
    p = _profile(kind=ProviderKind.OPENROUTER, billing_verified=True)
    assert classify_provider(p) is ProviderClassification.FREE_CONDITIONAL


def test_openrouter_verified_with_production_flag_is_free_production():
    p = _profile(kind=ProviderKind.OPENROUTER, billing_verified=True)
    assert (
        classify_provider(p, production_verified=True)
        is ProviderClassification.FREE_PRODUCTION
    )
    assert allows_real_customer_data(ProviderClassification.FREE_PRODUCTION)


def test_capped_free_verified_is_conditional_even_with_production_flag():
    # capped_free nunca vira FREE_PRODUCTION automaticamente — exige decisão humana
    # de tratamento de dados compatível.
    p = _profile(kind=ProviderKind.GROQ, billing_class=BillingClass.CAPPED_FREE, billing_verified=True)
    assert (
        classify_provider(p, production_verified=True)
        is ProviderClassification.FREE_CONDITIONAL
    )


# ── serviço ─────────────────────────────────────────────────


def test_service_snapshot_has_summary_and_providers():
    profiles = [_profile(kind=ProviderKind.OPENROUTER)]
    service = ProviderCatalogService(profiles=profiles, production_verified_providers=["openrouter"])
    snap = service.snapshot()
    assert "summary" in snap
    assert "providers" in snap
    assert "models" in snap
    assert snap["summary"]["total_providers"] == 1
    assert snap["summary"]["free_production"] == 1
    assert snap["providers"][0]["classification"] == "FREE_PRODUCTION"
    assert snap["providers"][0]["allows_real_customer_data"] is True


def test_service_never_exposes_secrets():
    profiles = [_profile(kind=ProviderKind.OPENROUTER)]
    service = ProviderCatalogService(profiles=profiles)
    serialized = str(service.snapshot())
    assert "api_key" not in serialized.lower()
    assert "sk-" not in serialized


def test_service_models_list_not_empty():
    service = ProviderCatalogService(profiles=[_profile(kind=ProviderKind.OPENROUTER)])
    snap = service.snapshot()
    assert snap["summary"]["total_models"] >= 1
    for m in snap["models"]:
        assert "model_id" in m
        assert "classification" in m
        assert "allows_real_customer_data" in m


def test_provider_entry_to_dict():
    profiles = [_profile(kind=ProviderKind.GEMINI)]
    service = ProviderCatalogService(profiles=profiles)
    entries = service.provider_entries()
    assert len(entries) == 1
    d = entries[0].to_dict()
    assert d["provider"] == "gemini"
    assert d["classification"] == "FREE_SANDBOX_ONLY"
    assert d["allows_real_customer_data"] is False
