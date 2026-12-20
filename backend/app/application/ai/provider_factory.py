"""Factory de providers LLM — IA sem Ollama e sem inferência local.

Ordem de resolução:
    1. ai.enabled == false     → NullProvider (IA desligada pelo admin)
    2. AI_PROVIDER=multi       → orquestrador multi-provedor de custo zero
    3. AI_PROVIDER=openrouter  → núcleo OpenRouter (allowlist :free)
    4. openai/hf/mock          → caminhos explícitos (opt-in)
    5. qualquer outro valor    → NullProvider + log (degradação graciosa)

Não há mais health check nem pull do Ollama: o computador do usuário não
executa inferência local. Provedores gratuitos são decididos pelo Cost Guard.
"""

import logging
from functools import lru_cache

from app.core.config import settings
from app.domain.ai.provider import LLMProvider
from app.infrastructure.ai.huggingface_provider import HuggingFaceProvider
from app.infrastructure.ai.mock_provider import MockLLMProvider
from app.infrastructure.ai.null_provider import NullProvider
from app.infrastructure.ai.openai_provider import OpenAIProvider

logger = logging.getLogger(__name__)


def paid_providers_explicitly_authorized() -> bool:
    """Regra única para providers potencialmente faturáveis (openai/hf).

    A autorização exige os DOIS flags explicitamente: política de custo zero
    desligada e modelos pagos permitidos. Qualquer outra combinação bloqueia.
    """
    return settings.ai_zero_cost_only is False and settings.ai_allow_paid_models is True


def _ai_enabled() -> bool:
    """Toggle admin da IA.

    Fonte da verdade é o quadro de configurações (system_settings, chave
    ai.enabled, default True) para que o admin possa desligar a IA em runtime
    sem restart. Se o quadro não estiver disponível (ex.: tabela ainda não
    criada em testes unitários puros), cai no env AI_ENABLED (default on).
    """
    env_flag = getattr(settings, "ai_enabled", True)
    try:
        from app.infrastructure.database.connection import SessionLocal

        session = SessionLocal()
        try:
            from app.application.settings.settings_service import SettingsService

            value = SettingsService(session).get_value("ai.enabled", env_flag)
        finally:
            session.close()
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() not in ("0", "false", "no", "off")
    except Exception:  # pragma: no cover — fallback silencioso para o env
        logger.debug("provider_factory: ai.enabled via env (settings indisponível)")
    return env_flag


def build_openrouter_provider() -> LLMProvider:
    """Monta o núcleo OpenRouter (Fase 1) a partir do ambiente.

    A allowlist é derivada do domínio; variáveis de ambiente só escolhem qual
    modelo gratuito é o principal/avançado. Configuração inválida degrada para
    NullProvider em vez de chamar um modelo não autorizado.
    """
    from app.application.ai.model_catalog import ModelCatalog
    from app.application.ai.model_router import ModelRouter
    from app.application.ai.quota_service import AIQuotaService
    from app.domain.ai.model_policy import allowed_models_for_config
    from app.infrastructure.ai.openrouter_client import OpenRouterClient
    from app.infrastructure.ai.openrouter_provider import OpenRouterProvider

    if not settings.ai_zero_cost_only:
        logger.error("ai.openrouter_refused AI_ZERO_COST_ONLY desligado — proteção de custo é obrigatória")
        return NullProvider()
    if settings.ai_allow_paid_models:
        logger.error("ai.openrouter_refused AI_ALLOW_PAID_MODELS=true — modelos pagos não são permitidos")
        return NullProvider()

    model_ids = allowed_models_for_config(
        settings.openrouter_primary_model,
        settings.openrouter_advanced_model,
        settings.openrouter_free_fallback_models,
    )
    if not model_ids:
        logger.error("ai.openrouter_refused nenhum modelo da allowlist configurado")
        return NullProvider()

    client = OpenRouterClient(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        timeout=settings.ai_timeout_seconds,
        referer=settings.openrouter_referer,
        app_title=settings.openrouter_app_title,
    )
    catalog = ModelCatalog(
        client.list_models,
        base_url=settings.openrouter_base_url,
        model_ids=model_ids,
    )
    router = ModelRouter(
        primary=settings.openrouter_primary_model,
        advanced=settings.openrouter_advanced_model,
        fallbacks=settings.openrouter_free_fallback_models,
    )
    return OpenRouterProvider(
        client=client,
        router=router,
        catalog=catalog,
        quota=AIQuotaService(),
        max_output_tokens=settings.ai_max_output_tokens,
        reasoning_max_tokens=settings.ai_reasoning_max_tokens,
    )


def _parse_expiration(raw: str):
    if not raw:
        return None
    from datetime import datetime

    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        logger.error("ai.multi.invalid_trial_expiration — provedor ficará bloqueado")
        return None


def build_provider_profiles():
    """Fichas das seis integrações, a partir do ambiente.

    Nenhuma é habilitada por padrão e nenhuma é considerada gratuita sem a
    confirmação explícita do operador (``*_FREE_VERIFIED=true``).
    """
    from app.domain.ai.model_policy import (
        allowed_models_for_config,
        is_zai_free_model,
        zai_supports_vision,
    )
    from app.domain.ai.provider_policy import BillingClass, ProviderKind, ProviderProfile

    openrouter_models = tuple(
        allowed_models_for_config(
            settings.openrouter_primary_model,
            settings.openrouter_advanced_model,
            settings.openrouter_free_fallback_models,
        )
    )
    # Z.AI: o modelo configurado só entra se estiver na allowlist gratuita.
    # Qualquer outro GLM (pago) deixa o provedor sem modelo e, portanto,
    # bloqueado — não há caminho silencioso para um modelo faturável.
    if settings.zai_model and not is_zai_free_model(settings.zai_model):
        logger.error(
            "ai.zai.model_not_free model=%s — provedor bloqueado",
            settings.zai_model,
        )
    zai_model = settings.zai_model if is_zai_free_model(settings.zai_model) else ""

    def models(*items: str) -> tuple:
        return tuple(item for item in items if item)

    return [
        ProviderProfile(
            kind=ProviderKind.OPENROUTER,
            billing_class=BillingClass.RECURRING_FREE,
            enabled=bool(settings.openrouter_api_key) and bool(openrouter_models),
            free_only=True,
            # Preço é validado em runtime no catálogo, não presumido pelo env.
            billing_verified=True,
            models=openrouter_models,
            daily_limit=settings.ai_global_daily_limit,
            rpm_limit=settings.ai_global_rpm_limit,
            supports_vision=True,
            priority=1,
            advanced_priority=1,
        ),
        ProviderProfile(
            kind=ProviderKind.GEMINI,
            billing_class=BillingClass.CAPPED_FREE,
            enabled=bool(settings.gemini_enabled and settings.gemini_api_key and settings.gemini_model),
            free_only=True,
            billing_verified=bool(settings.gemini_free_verified),
            models=models(settings.gemini_model),
            daily_limit=settings.gemini_daily_limit,
            supports_vision=settings.gemini_supports_vision,
            priority=3,
            advanced_priority=2,
        ),
        ProviderProfile(
            kind=ProviderKind.CLOUDFLARE,
            billing_class=BillingClass.CAPPED_FREE,
            enabled=bool(
                settings.cloudflare_enabled
                and settings.cloudflare_api_token
                and settings.cloudflare_ai_model
                and (settings.cloudflare_ai_worker_url or settings.cloudflare_account_id)
            ),
            free_only=True,
            billing_verified=bool(settings.cloudflare_free_verified),
            models=models(settings.cloudflare_ai_model),
            daily_limit=settings.cloudflare_daily_limit,
            priority=4,
            advanced_priority=5,
        ),
        ProviderProfile(
            kind=ProviderKind.SAMBANOVA,
            billing_class=BillingClass.CAPPED_FREE,
            enabled=bool(settings.sambanova_enabled and settings.sambanova_api_key and settings.sambanova_model),
            free_only=True,
            billing_verified=bool(settings.sambanova_free_verified),
            models=models(settings.sambanova_model),
            daily_limit=settings.sambanova_daily_limit,
            priority=5,
            advanced_priority=4,
        ),
        ProviderProfile(
            kind=ProviderKind.GROQ,
            billing_class=BillingClass.CAPPED_FREE,
            enabled=bool(settings.groq_enabled and settings.groq_api_key and settings.groq_model),
            free_only=True,
            billing_verified=bool(settings.groq_free_verified),
            models=models(settings.groq_model),
            daily_limit=settings.groq_daily_limit,
            rpm_limit=settings.groq_rpm_limit,
            priority=2,
            advanced_priority=3,
        ),
        ProviderProfile(
            kind=ProviderKind.ZAI,
            # Modelos GLM Flash listados como Free na página oficial de preços.
            billing_class=BillingClass.CAPPED_FREE,
            # Não depende do modelo: um GLM pago configurado deve aparecer no
            # painel como PROVIDER_NO_MODEL, não como provedor simplesmente
            # desligado.
            enabled=bool(settings.zai_enabled and settings.zai_api_key),
            free_only=True,
            billing_verified=bool(settings.zai_free_verified),
            models=models(zai_model),
            daily_limit=settings.zai_daily_limit,
            supports_vision=zai_supports_vision(zai_model),
            priority=7,
            advanced_priority=7,
        ),
        ProviderProfile(
            kind=ProviderKind.COHERE,
            billing_class=BillingClass.TRIAL,
            enabled=bool(settings.cohere_enabled and settings.cohere_api_key and settings.cohere_model),
            free_only=True,
            billing_verified=bool(settings.cohere_free_verified),
            models=models(settings.cohere_model),
            daily_limit=settings.cohere_daily_limit,
            trial_expiration=_parse_expiration(settings.cohere_trial_expiration),
            priority=8,
            advanced_priority=8,
        ),
    ]


def _build_adapter(profile) -> tuple:
    """Devolve ``(provider, self_managed_quota)`` para uma ficha habilitada."""
    from app.domain.ai.provider_policy import ProviderKind
    from app.infrastructure.ai.cloudflare_provider import CloudflareAIProvider
    from app.infrastructure.ai.gemini_provider import GeminiProvider
    from app.infrastructure.ai.openai_compatible_provider import (
        OpenAICompatibleProvider,
    )
    from app.infrastructure.ai.openrouter_provider import OpenRouterProvider

    kind = profile.kind
    common = {
        "timeout": settings.ai_timeout_seconds,
        "max_output_tokens": settings.ai_max_output_tokens,
    }

    if kind is ProviderKind.OPENROUTER:
        built = build_openrouter_provider()
        if isinstance(built, OpenRouterProvider):
            return built, True
        return None, False
    if kind is ProviderKind.GEMINI:
        return (
            GeminiProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                base_url=settings.gemini_base_url,
                **common,
            ),
            False,
        )
    if kind is ProviderKind.CLOUDFLARE:
        return (
            CloudflareAIProvider(
                api_token=settings.cloudflare_api_token,
                account_id=settings.cloudflare_account_id,
                model=settings.cloudflare_ai_model,
                worker_url=settings.cloudflare_ai_worker_url,
                **common,
            ),
            False,
        )
    if kind is ProviderKind.SAMBANOVA:
        return (
            OpenAICompatibleProvider(
                provider_name="sambanova",
                base_url=settings.sambanova_base_url,
                api_key=settings.sambanova_api_key,
                model=settings.sambanova_model,
                **common,
            ),
            False,
        )
    if kind is ProviderKind.GROQ:
        return (
            OpenAICompatibleProvider(
                provider_name="groq",
                base_url=settings.groq_base_url,
                api_key=settings.groq_api_key,
                model=settings.groq_model,
                **common,
            ),
            False,
        )
    if kind is ProviderKind.ZAI:
        # API OpenAI-compatible: POST {base}/chat/completions com Bearer.
        # O modelo vem da ficha (já validado contra a allowlist gratuita).
        return (
            OpenAICompatibleProvider(
                provider_name="zai",
                base_url=settings.zai_base_url,
                api_key=settings.zai_api_key,
                model=profile.models[0],
                **common,
            ),
            False,
        )
    if kind is ProviderKind.COHERE:
        return (
            OpenAICompatibleProvider(
                provider_name="cohere",
                base_url=settings.cohere_base_url,
                api_key=settings.cohere_api_key,
                model=settings.cohere_model,
                chat_path="/chat",
                parser="cohere",
                **common,
            ),
            False,
        )
    return None, False


def build_multi_provider() -> LLMProvider:
    """Monta o orquestrador com todos os provedores configurados.

    Provedores sem credencial/modelo simplesmente não entram na lista de
    candidatos; continuam aparecendo no painel com o motivo do bloqueio.
    """
    from app.application.ai.cost_guard import CostGuard
    from app.application.ai.multi_provider import (
        MultiProviderOrchestrator,
        ProviderCandidate,
    )
    from app.application.ai.provider_health import ProviderHealthTracker
    from app.application.ai.provider_router import ProviderRouter
    from app.application.ai.quota_service import AIQuotaService

    if not settings.ai_zero_cost_only or settings.ai_allow_paid_models:
        logger.error("ai.multi_refused proteção de custo desligada — nenhum provedor externo será usado")
        return NullProvider()

    profiles = build_provider_profiles()
    health = ProviderHealthTracker(
        failure_threshold=settings.ai_circuit_failure_threshold,
        cooldown_seconds=settings.ai_circuit_cooldown_seconds,
    )
    guard = CostGuard(profiles, health=health)
    candidates = []

    for profile in profiles:
        if not profile.enabled:
            continue
        provider, self_managed = _build_adapter(profile)
        if provider is None:
            continue
        candidates.append(
            ProviderCandidate(
                profile=profile,
                provider=provider,
                self_managed_quota=self_managed,
            )
        )

    router = ProviderRouter(
        profiles,
        priority=settings.ai_provider_priority,
        cost_guard=guard,
    )
    logger.info(
        "ai.multi configured=%s eligible=%s",
        [c.profile.kind.value for c in candidates],
        [p.kind.value for p in profiles if p.is_eligible],
    )
    return MultiProviderOrchestrator(
        candidates=candidates,
        cost_guard=guard,
        router=router,
        quota=AIQuotaService(),
        health=health,
        max_output_tokens=settings.ai_max_output_tokens,
        priority=settings.ai_provider_priority,
    )


def get_multi_provider() -> LLMProvider:
    """Instância única por processo (preserva circuit breakers em memória)."""
    return _cached_multi_provider()


def get_multi_provider_status() -> list[dict]:
    """Status do painel a partir do orquestrador já instanciado neste worker."""
    provider = _cached_multi_provider()
    if hasattr(provider, "provider_status"):
        return provider.provider_status()
    return []


@lru_cache(maxsize=1)
def _cached_multi_provider() -> LLMProvider:
    return build_multi_provider()


def is_openrouter_healthy() -> bool:
    """Health check barato: allowlist + preço validados e sem circuit aberto."""
    provider = build_openrouter_provider()
    try:
        return provider.health_check()
    except Exception:  # pragma: no cover — status nunca derruba o endpoint
        return False


def get_llm_provider() -> LLMProvider:
    """Retorna o provider LLM ativo conforme toggle + saúde do provider."""
    if not _ai_enabled():
        return NullProvider()

    provider = settings.ai_provider

    if provider == "openrouter":
        return build_openrouter_provider()
    if provider == "multi":
        return _cached_multi_provider()
    if provider == "openai":
        if not paid_providers_explicitly_authorized():
            logger.error(
                "ai.paid_provider_blocked provider=openai — exige AI_ZERO_COST_ONLY=false e AI_ALLOW_PAID_MODELS=true"
            )
            return NullProvider()
        return OpenAIProvider(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            timeout=settings.ai_timeout_seconds,
            max_tokens=settings.ai_max_tokens,
            temperature=settings.ai_temperature,
        )

    if provider == "hf":
        if not paid_providers_explicitly_authorized():
            logger.error(
                "ai.paid_provider_blocked provider=hf — exige AI_ZERO_COST_ONLY=false e AI_ALLOW_PAID_MODELS=true"
            )
            return NullProvider()
        return HuggingFaceProvider(
            api_token=settings.hf_api_token,
            model=settings.hf_model,
            base_url=settings.hf_base_url,
            timeout=settings.hf_timeout,
            max_tokens=settings.ai_max_tokens,
            temperature=settings.ai_temperature,
        )

    if provider == "mock":
        # Mock é dev/testes apenas — mantém comportamento determinístico.
        return MockLLMProvider()

    # Nenhum fallback externo implícito — degradação graciosa com log.
    logger.warning("ai_provider_unavailable provider=%s — IA desabilitada (Ollama foi removido)", provider)
    return NullProvider()


def get_renamer_provider() -> LLMProvider | None:
    """Provider da camada de IA do renomeador; ``None`` = IA desligada.

    Independente do ``AI_PROVIDER`` global: o renomeador decide pelo próprio
    env (``RENOMEADOR_IA_PROVIDER``), então dá para ter a IA do app desligada e
    o renomeador rodando (ou vice-versa).

    O Ollama local foi removido. Só o operador que setar
    ``RENOMEADOR_IA_PROVIDER=hf`` habilita IA; sem token, a chamada é recusada
    e o renomeador segue só com o parser determinístico (degradação graciosa,
    nunca exceção).
    """
    if not getattr(settings, "renomeador_ia", False):
        return None

    escolha = getattr(settings, "renomeador_ia_provider", "")

    if escolha == "hf":
        if not paid_providers_explicitly_authorized():
            logger.error(
                "renomeador_ia.paid_provider_blocked provider=hf — exige AI_ZERO_COST_ONLY=false e AI_ALLOW_PAID_MODELS=true"
            )
            return None
        if not getattr(settings, "hf_api_token", ""):
            logger.warning("renomeador_ia: RENOMEADOR_IA_PROVIDER=hf sem HF_TOKEN — IA ignorada")
            return None
        return HuggingFaceProvider(
            api_token=settings.hf_api_token,
            model=settings.hf_model,
            base_url=settings.hf_base_url,
            timeout=settings.hf_timeout,
            max_tokens=900,
            temperature=0.1,
        )

    logger.info(
        "renomeador_ia: provider=%r sem suporte (Ollama removido) — renomeando apenas com o parser determinístico",
        escolha,
    )
    return None
