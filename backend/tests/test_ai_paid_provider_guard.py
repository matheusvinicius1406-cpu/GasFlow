"""Guarda de autorização explícita para providers potencialmente faturáveis.

Cobre a regra central: ``openai``, ``hf`` e o renomeador ``hf`` só podem ser
construídos quando ``AI_ZERO_COST_ONLY=false`` E ``AI_ALLOW_PAID_MODELS=true``.
Nenhum teste faz inferência real nem usa credenciais reais.
"""

from __future__ import annotations

import pytest

from app.application.ai import provider_factory
from app.infrastructure.ai.huggingface_provider import HuggingFaceProvider
from app.infrastructure.ai.null_provider import NullProvider
from app.infrastructure.ai.openai_provider import OpenAIProvider


@pytest.fixture(autouse=True)
def _ai_enabled_true(monkeypatch):
    monkeypatch.setattr(provider_factory, "_ai_enabled", lambda: True)


@pytest.mark.parametrize(
    ("zero_cost_only", "allow_paid", "expected"),
    [
        (True, False, False),
        (True, True, False),
        (False, False, False),
        (False, True, True),
    ],
)
def test_paid_authorization_requires_both_flags(monkeypatch, zero_cost_only, allow_paid, expected):
    monkeypatch.setattr(provider_factory.settings, "ai_zero_cost_only", zero_cost_only)
    monkeypatch.setattr(provider_factory.settings, "ai_allow_paid_models", allow_paid)
    assert provider_factory.paid_providers_explicitly_authorized() is expected


def _set_flags(monkeypatch, *, zero_cost_only: bool, allow_paid: bool) -> None:
    monkeypatch.setattr(provider_factory.settings, "ai_zero_cost_only", zero_cost_only)
    monkeypatch.setattr(provider_factory.settings, "ai_allow_paid_models", allow_paid)


def _forbid(monkeypatch, name: str) -> None:
    def _fail(*args, **kwargs):  # pragma: no cover — falha se for instanciado
        raise AssertionError(f"{name} não deveria ser construído")

    monkeypatch.setattr(provider_factory, name, _fail)


# ── OpenAI ───────────────────────────────────────────────────


def test_openai_blocked_under_zero_cost_policy(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "openai")
    monkeypatch.setattr(provider_factory.settings, "openai_api_key", "sk-fake-test-key")
    _set_flags(monkeypatch, zero_cost_only=True, allow_paid=False)
    _forbid(monkeypatch, "OpenAIProvider")

    assert isinstance(provider_factory.get_llm_provider(), NullProvider)


def test_openai_requires_both_flags_opt_in(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "openai")
    monkeypatch.setattr(provider_factory.settings, "openai_api_key", "sk-fake-test-key")
    _set_flags(monkeypatch, zero_cost_only=True, allow_paid=True)
    _forbid(monkeypatch, "OpenAIProvider")

    assert isinstance(provider_factory.get_llm_provider(), NullProvider)


def test_openai_built_when_explicitly_authorized(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "openai")
    monkeypatch.setattr(provider_factory.settings, "openai_api_key", "sk-fake-test-key")
    _set_flags(monkeypatch, zero_cost_only=False, allow_paid=True)

    provider = provider_factory.get_llm_provider()

    assert isinstance(provider, OpenAIProvider)


# ── Hugging Face — provider principal ────────────────────────


def test_hf_blocked_under_zero_cost_policy(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "hf")
    monkeypatch.setattr(provider_factory.settings, "hf_api_token", "hf_fake_test_token")
    _set_flags(monkeypatch, zero_cost_only=True, allow_paid=False)
    _forbid(monkeypatch, "HuggingFaceProvider")

    assert isinstance(provider_factory.get_llm_provider(), NullProvider)


def test_hf_requires_both_flags_opt_in(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "hf")
    monkeypatch.setattr(provider_factory.settings, "hf_api_token", "hf_fake_test_token")
    _set_flags(monkeypatch, zero_cost_only=False, allow_paid=False)
    _forbid(monkeypatch, "HuggingFaceProvider")

    assert isinstance(provider_factory.get_llm_provider(), NullProvider)


def test_hf_built_when_explicitly_authorized(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "hf")
    monkeypatch.setattr(provider_factory.settings, "hf_api_token", "hf_fake_test_token")
    _set_flags(monkeypatch, zero_cost_only=False, allow_paid=True)

    provider = provider_factory.get_llm_provider()

    assert isinstance(provider, HuggingFaceProvider)


# ── Hugging Face — renomeador ────────────────────────────────


def test_renamer_hf_blocked_under_zero_cost_policy(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "renomeador_ia", True)
    monkeypatch.setattr(provider_factory.settings, "renomeador_ia_provider", "hf")
    monkeypatch.setattr(provider_factory.settings, "hf_api_token", "hf_fake_test_token")
    _set_flags(monkeypatch, zero_cost_only=True, allow_paid=False)
    _forbid(monkeypatch, "HuggingFaceProvider")

    assert provider_factory.get_renamer_provider() is None


def test_renamer_hf_requires_both_flags_opt_in(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "renomeador_ia", True)
    monkeypatch.setattr(provider_factory.settings, "renomeador_ia_provider", "hf")
    monkeypatch.setattr(provider_factory.settings, "hf_api_token", "hf_fake_test_token")
    _set_flags(monkeypatch, zero_cost_only=False, allow_paid=False)
    _forbid(monkeypatch, "HuggingFaceProvider")

    assert provider_factory.get_renamer_provider() is None


def test_renamer_hf_built_when_explicitly_authorized(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "renomeador_ia", True)
    monkeypatch.setattr(provider_factory.settings, "renomeador_ia_provider", "hf")
    monkeypatch.setattr(provider_factory.settings, "hf_api_token", "hf_fake_test_token")
    _set_flags(monkeypatch, zero_cost_only=False, allow_paid=True)

    assert isinstance(provider_factory.get_renamer_provider(), HuggingFaceProvider)


# ── Regressões de degradação ─────────────────────────────────


def test_unknown_provider_still_falls_back_to_null(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "xpto")
    assert isinstance(provider_factory.get_llm_provider(), NullProvider)


def test_ollama_still_not_available(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "ai_provider", "ollama")
    assert isinstance(provider_factory.get_llm_provider(), NullProvider)
