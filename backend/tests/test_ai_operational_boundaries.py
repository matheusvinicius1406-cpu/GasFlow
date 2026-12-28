"""Fronteiras operacionais do GasFlow AI.

Garante que:
- o Ollama não existe mais como módulo, provider ou rota da API;
- o Cloudflare foi removido (módulo, provider e configuração);
- o modo multi-provedor é o default e não cai em modelo pago.

Nenhum teste faz chamada real de inferência.
"""

from __future__ import annotations

import importlib.util

from app.application.ai.provider_factory import build_provider_profiles
from app.core.config import settings
from app.domain.ai.provider_policy import ProviderKind


def test_ollama_provider_module_is_gone():
    assert importlib.util.find_spec("app.infrastructure.ai.ollama_provider") is None


def test_no_provider_kind_is_ollama():
    assert all("ollama" not in kind.value for kind in ProviderKind)


def test_no_ai_settings_for_ollama():
    assert not hasattr(settings, "ollama_base_url")
    assert not hasattr(settings, "ollama_model")
    assert not hasattr(settings, "ollama_think")


def test_default_provider_mode_is_multi():
    assert settings.ai_provider == "multi"
    assert settings.ai_zero_cost_only is True
    assert settings.ai_allow_paid_models is False


def test_cloudflare_provider_is_gone():
    assert importlib.util.find_spec("app.infrastructure.ai.cloudflare_provider") is None
    assert all(kind.value != "cloudflare" for kind in ProviderKind)
    assert not hasattr(settings, "cloudflare_api_token")
    assert not hasattr(settings, "cloudflare_enabled")
    assert all(p.kind.value != "cloudflare" for p in build_provider_profiles())


def test_removed_pull_endpoints_are_not_served():
    """Nenhum cliente pode depender dos endpoints de pull do Ollama."""
    from app.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert all(not path.endswith("/ai/model/download") for path in paths)
    assert all(not path.endswith("/ai/model/download-progress") for path in paths)


def test_cohere_stays_blocked_by_default():
    profile = next(p for p in build_provider_profiles() if p.kind is ProviderKind.COHERE)
    assert profile.enabled is False
    assert profile.billing_verified is False
    # trial sem validade comprovada nunca é elegível
    assert profile.is_eligible is False
    assert profile.trial_expiration is None
