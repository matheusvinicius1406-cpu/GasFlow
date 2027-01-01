"""
GasFlow — Application Configuration

Environment-specific settings loaded from environment variables.
Defaults are safe for development. Production must override via env vars.
"""

import os
from pathlib import Path
from pydantic import BaseModel
from typing import List


def _carregar_env() -> None:
    """Carrega os ``.env`` do projeto ANTES de qualquer ``os.getenv``.

    Dois arquivos, nesta ordem de precedência:

    1. ``backend/.env`` — o mais perto deste arquivo (é o que o
       ``load_dotenv()`` de ``infrastructure/database/connection.py`` já acha);
    2. ``<raiz do projeto>/.env`` — onde o ``.env.example`` da raiz e o
       ``start-dev.sh`` mandam: é lá que vivem ``ADMIN_PASSWORD``,
       ``WHATSAPP_SERVICE_URL`` e ``MARCOS_GAS_API_KEY``.

    Sem o passo 2 o backend **não sobe fora do start-dev.sh**: o
    ``ADMIN_PASSWORD`` é obrigatório (``Settings.from_env``) e o
    ``backend/.env`` é só o exemplo de 4 chaves — quem roda
    ``uvicorn app.main:app`` ou um script de ``scripts/`` batia em
    ``ValueError`` na importação.

    ``override=False`` nos dois: o que já está no ambiente (docker, CI,
    ``export``, start-dev.sh) sempre vence, então a produção continua sem
    depender de arquivo nenhum.

    A chamada é no TOPO do módulo, antes do ``class Settings``: os defaults dos
    campos (``admin_password``, ``viacep_enabled``, ``entre_ruas_provider``…)
    são avaliados na execução do corpo da classe, e carregar o arquivo depois
    deixaria metade das configurações sem enxergar o ``.env``.
    """
    from dotenv import load_dotenv

    load_dotenv()  # backend/.env (mais perto vence)
    raiz = Path(__file__).resolve().parents[3] / ".env"
    if raiz.is_file():
        load_dotenv(dotenv_path=raiz, override=False)


_carregar_env()


def env_flag(name: str, default: bool) -> bool:
    """Lê uma env booleana: ausente/vazia → ``default``; senão on/off."""
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


class Settings(BaseModel):
    app_name: str = "GasFlow"
    app_version: str = "1.4.2"

    # Environment
    environment: str = os.getenv("ENVIRONMENT", "development")
    debug: bool = os.getenv("DEBUG", "false").lower() in ("true", "1", "yes")
    # Swagger/ReDoc/OpenAPI públicos expõem o mapa completo da API.
    # Ligados fora de produção (desenvolvimento/local); em produção ficam
    # FORA por padrão e DOCS_ENABLED=1 força reabrir.
    docs_enabled: bool = env_flag("DOCS_ENABLED", os.getenv("ENVIRONMENT", "development") != "production")

    # /metrics do Prometheus expoe volume de requisicoes/erros por rota.
    # Fechado por padrao (matriz de rotas 2026-10-09): quem escanear a porta
    # nao le a metrica sem METRICS_PUBLIC=1 (rede interna do compose) ou sem
    # a chave de servico (X-GasFlow-Key / Authorization Bearer).
    metrics_public: bool = env_flag("METRICS_PUBLIC", False)
    # Credencial dedicada do /metrics (opcional). Quando definida, substitui
    # o uso da chave de serviço compartilhada (`whatsapp_service_key`).
    metrics_key: str = os.getenv("METRICS_KEY", "")

    # /webhooks/alerts (receiver do Alertmanager) exige o segredo no header
    # `X-Alert-Secret` ou `Authorization: Bearer` quando definido. Sem
    # segredo, produção responde 503 (fail-closed) e dev/rede interna segue
    # (matriz de rotas 2026-10-09; ver alerts_webhook.py).
    alerts_webhook_secret: str = os.getenv("ALERTS_WEBHOOK_SECRET", "")

    # Database
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./gasflow.db")

    # Auth / Security
    admin_password: str = os.getenv("ADMIN_PASSWORD", "")
    # Gate de troca de senha no 1º acesso do admin bootstrap. Fica ligado por
    # padrão; só o stack E2E (admin com senha fixa, sessão única compartilhada)
    # desliga explicitamente.
    admin_bootstrap_require_password_change: bool = env_flag(
        "ADMIN_BOOTSTRAP_REQUIRE_PASSWORD_CHANGE", True
    )
    # Secret HS256 do access token do app do entregador (mini-JWT 15 min).
    # OBRIGATÓRIO em produção (ver app/presentation/api/driver_mobile_auth.py):
    # env MOBILE_JWT_SECRET (≥32 bytes) ou MOBILE_JWT_SECRET_FILE. Sem nada,
    # dev gera/persiste um secret aleatório fora do repo; produção falha alto.
    mobile_jwt_secret: str = os.getenv("MOBILE_JWT_SECRET", "")
    # Secret HS256 do access token do OPERADOR (B5). Dedicado e distinto do
    # mobile: um token do app do entregador nunca é assinado com a chave do
    # console. Mesma regra de resolução e de produção do mobile
    # (env OPERATOR_JWT_SECRET ou OPERATOR_JWT_SECRET_FILE, ≥32 bytes).
    operator_jwt_secret: str = os.getenv("OPERATOR_JWT_SECRET", "")
    session_ttl_minutes: int = int(os.getenv("SESSION_TTL_MINUTES", "60"))
    max_failed_attempts: int = int(os.getenv("MAX_FAILED_ATTEMPTS", "5"))
    lockout_minutes: int = int(os.getenv("LOCKOUT_MINUTES", "15"))

    # CORS
    cors_origins: List[str] = []
    cors_methods: List[str] = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    cors_headers: List[str] = ["Authorization", "Content-Type", "Accept"]
    # F10.2: origem extra da página pública de cadastro (Vercel). Separada de
    # CORS_ORIGINS (apis admin) para poder liberar só o domínio público.
    public_signup_origins: List[str] = [
        o.strip() for o in os.getenv("PUBLIC_SIGNUP_ORIGINS", "").split(",") if o.strip()
    ]
    # Sprint 2.1: link opcional de WhatsApp exibido em /atendimento. Vazio =
    # não exibe botão (nunca inventa número); aceita somente https://.
    public_contact_whatsapp_url: str = os.getenv("PUBLIC_CONTACT_WHATSAPP_URL", "").strip()

    # External Services
    whatsapp_service_url: str = os.getenv("WHATSAPP_SERVICE_URL", "http://localhost:3000")
    # Chave compartilhada service-to-service (whatsapp → backend). Aceita
    # MARCOS_GAS_API_KEY (legado) ou WHATSAPP_SERVICE_KEY. Vazio = chamadas
    # de serviço desabilitadas (apenas usuários autenticados via Bearer).
    whatsapp_service_key: str = os.getenv("WHATSAPP_SERVICE_KEY", os.getenv("MARCOS_GAS_API_KEY", ""))

    # ── AI (LLM) ────────────────────────────────────────────
    # Provider ativo: multi | openrouter | openai | hf | mock.
    # O default é o orquestrador multi-provedor de custo zero. Ollama foi
    # removido da operação: não há inferência local no computador do usuário.
    ai_provider: str = os.getenv("AI_PROVIDER", "multi")
    # Kill switch de emergência via env (o toggle do admin vive no quadro de
    # configurações — system_settings chave ai.enabled, default True). O env
    # só é consultado quando o quadro não está disponível.
    ai_enabled: bool = os.getenv("AI_ENABLED", "true").strip().lower() in ("1", "true", "yes")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    ai_timeout_seconds: int = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))
    ai_max_tokens: int = int(os.getenv("AI_MAX_TOKENS", "2048"))
    ai_temperature: float = float(os.getenv("AI_TEMPERATURE", "0.3"))

    # ── GasFlow AI — OpenRouter (orçamento US$ 0) ───────────
    # Só modelos gratuitos da allowlist: preço é validado na OpenRouter antes
    # da primeira chamada e o provider recusa qualquer modelo fora da lista.
    openrouter_base_url: str = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "").strip()
    openrouter_primary_model: str = os.getenv("OPENROUTER_PRIMARY_MODEL", "nvidia/nemotron-3.5-lightning:free")
    openrouter_advanced_model: str = os.getenv("OPENROUTER_ADVANCED_MODEL", "nvidia/nemotron-3.5-super-vl:free")
    openrouter_referer: str = os.getenv("OPENROUTER_REFERER", "https://gasflow.local")
    openrouter_app_title: str = os.getenv("OPENROUTER_APP_TITLE", "GasFlow AI")
    # Garantia técnica de custo zero: allowlist + preço 0 + sem fallback pago.
    ai_zero_cost_only: bool = os.getenv("AI_ZERO_COST_ONLY", "true").strip().lower() in ("1", "true", "yes")
    ai_allow_paid_models: bool = os.getenv("AI_ALLOW_PAID_MODELS", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    openrouter_free_fallback_models: List[str] = [
        m.strip() for m in os.getenv("OPENROUTER_FREE_FALLBACK_MODELS", "").split(",") if m.strip()
    ]
    ai_global_daily_limit: int = int(os.getenv("AI_GLOBAL_DAILY_LIMIT", "40"))
    ai_user_daily_limit: int = int(os.getenv("AI_USER_DAILY_LIMIT", "10"))
    ai_global_rpm_limit: int = int(os.getenv("AI_GLOBAL_RPM_LIMIT", "5"))
    ai_max_concurrent_requests: int = int(os.getenv("AI_MAX_CONCURRENT_REQUESTS", "2"))
    ai_max_output_tokens: int = int(os.getenv("AI_MAX_OUTPUT_TOKENS", "800"))
    # Nemotron Lightning é modelo de raciocínio: sem teto ele gasta o
    # `max_tokens` inteiro em `reasoning` e devolve `content` vazio
    # (AI_EMPTY_RESPONSE). Medido em 2026-12-10: 96 tokens de raciocínio já
    # bastam para classificar intenção; 0 desliga o teto.
    ai_reasoning_max_tokens: int = int(os.getenv("AI_REASONING_MAX_TOKENS", "128"))
    ai_max_tool_rounds: int = int(os.getenv("AI_MAX_TOOL_ROUNDS", "2"))
    ai_max_tools_per_request: int = int(os.getenv("AI_MAX_TOOLS_PER_REQUEST", "5"))
    ai_cross_model_review: bool = os.getenv("AI_CROSS_MODEL_REVIEW", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    ai_history_retention_days: int = int(os.getenv("AI_HISTORY_RETENTION_DAYS", "30"))
    # Cooldown do circuit breaker após falhas consecutivas do provedor.
    ai_circuit_failure_threshold: int = int(os.getenv("AI_CIRCUIT_FAILURE_THRESHOLD", "3"))
    ai_circuit_cooldown_seconds: int = int(os.getenv("AI_CIRCUIT_COOLDOWN_SECONDS", "120"))

    # ── GasFlow AI — multi-provedor (orçamento US$ 0) ────────
    # Ordem de preferência. Só provedores elegíveis (ver Cost Guard) entram.
    ai_provider_priority: List[str] = [
        p.strip().lower()
        for p in os.getenv(
            "AI_PROVIDER_PRIORITY",
            "openrouter,groq,zai,gemini,sambanova,cohere",
        ).split(",")
        if p.strip()
    ]
    # Google Gemini. Default DESLIGADO e NÃO VERIFICADO: o operador precisa
    # conferir o plano/conta e marcar GEMINI_FREE_VERIFIED=true.
    gemini_enabled: bool = env_flag("GEMINI_ENABLED", False)
    gemini_free_verified: bool = env_flag("GEMINI_FREE_VERIFIED", False)
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "").strip()
    gemini_base_url: str = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com").rstrip("/")
    gemini_daily_limit: int = int(os.getenv("GEMINI_DAILY_LIMIT", "20"))
    gemini_supports_vision: bool = env_flag("GEMINI_SUPPORTS_VISION", True)


    # SambaNova Cloud (OpenAI-compatible).
    sambanova_enabled: bool = env_flag("SAMBANOVA_ENABLED", False)
    sambanova_free_verified: bool = env_flag("SAMBANOVA_FREE_VERIFIED", False)
    sambanova_api_key: str = os.getenv("SAMBANOVA_API_KEY", "").strip()
    sambanova_model: str = os.getenv("SAMBANOVA_MODEL", "").strip()
    sambanova_base_url: str = os.getenv("SAMBANOVA_BASE_URL", "https://api.sambanova.ai/v1").rstrip("/")
    sambanova_daily_limit: int = int(os.getenv("SAMBANOVA_DAILY_LIMIT", "20"))

    # GroqCloud Free Plan (OpenAI-compatible).
    groq_enabled: bool = env_flag("GROQ_ENABLED", False)
    groq_free_verified: bool = env_flag("GROQ_FREE_VERIFIED", False)
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_model: str = os.getenv("GROQ_MODEL", "").strip()
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    groq_daily_limit: int = int(os.getenv("GROQ_DAILY_LIMIT", "20"))
    groq_rpm_limit: int = int(os.getenv("GROQ_RPM_LIMIT", "5"))

    # Z.AI (OpenAI-compatible). Só modelos GLM declarados gratuitos na
    # allowlist de domínio podem ser configurados. Default DESLIGADO e NÃO
    # VERIFICADO: exige ZAI_FREE_VERIFIED=true após conferir a conta no Z.AI.
    zai_enabled: bool = env_flag("ZAI_ENABLED", False)
    zai_free_verified: bool = env_flag("ZAI_FREE_VERIFIED", False)
    zai_api_key: str = os.getenv("ZAI_API_KEY", "").strip()
    zai_model: str = os.getenv("ZAI_MODEL", "").strip()
    zai_base_url: str = os.getenv("ZAI_BASE_URL", "https://api.z.ai/api/paas/v4").rstrip("/")
    zai_daily_limit: int = int(os.getenv("ZAI_DAILY_LIMIT", "20"))

    # Cohere Freedom Trial — classificado como TRIAL: exige validade explícita.
    cohere_enabled: bool = env_flag("COHERE_ENABLED", False)
    cohere_free_verified: bool = env_flag("COHERE_FREE_VERIFIED", False)
    cohere_api_key: str = os.getenv("COHERE_API_KEY", "").strip()
    cohere_model: str = os.getenv("COHERE_MODEL", "").strip()
    cohere_base_url: str = os.getenv("COHERE_BASE_URL", "https://api.cohere.com/v2").rstrip("/")
    cohere_daily_limit: int = int(os.getenv("COHERE_DAILY_LIMIT", "10"))
    # ISO-8601. Vazio = trial sem validade conhecida = BLOQUEADO.
    cohere_trial_expiration: str = os.getenv("COHERE_TRIAL_EXPIRATION", "").strip()

    # ── Renomeador de contatos com IA (híbrido) ─────────────
    # Camada OPCIONAL sobre o parser determinístico (que continua obrigatório
    # e é a fonte primária). Default off: sem IA o renomeador funciona igual.
    renomeador_ia: bool = os.getenv("RENOMEADOR_IA", "false").strip().lower() in ("1", "true", "yes", "on")
    # hf (Hugging Face, opt-in) | vazio/qualquer outro = IA desligada.
    # Ollama local foi removido: sem provider AI o renomeador usa apenas o
    # parser determinístico (degradação graciosa, nunca exceção).
    renomeador_ia_provider: str = os.getenv("RENOMEADOR_IA_PROVIDER", "").strip().lower()
    renomeador_ia_lote: int = int(os.getenv("RENOMEADOR_IA_LOTE", "8"))
    # Hugging Face (opt-in). O token vem do env HF_TOKEN e NUNCA é logado.
    hf_api_token: str = os.getenv("HF_TOKEN", "").strip()
    hf_model: str = os.getenv("HF_MODEL", "Qwen/Qwen3-8B")
    hf_base_url: str = os.getenv("HF_BASE_URL", "https://router.huggingface.co/v1").rstrip("/")
    hf_timeout: int = int(os.getenv("HF_TIMEOUT", "30"))

    # ── Speech-to-Text / Text-to-Speech ─────────────────────
    # STT: mock | whisper (CLI) | faster_whisper (local, biblioteca Python).
    # TTS: mock | piper (CLI) | piper_local (in-process) | kokoro (ONNX local).
    stt_provider: str = os.getenv("STT_PROVIDER", "mock")
    tts_provider: str = os.getenv("TTS_PROVIDER", "mock")
    whisper_model: str = os.getenv("WHISPER_MODEL", "base")
    piper_voice: str = os.getenv("PIPER_VOICE", "pt_BR-faber-medium")
    piper_executable: str = os.getenv("PIPER_EXECUTABLE", "/usr/local/bin/piper")
    piper_models_dir: str = os.getenv("PIPER_MODELS_DIR", "/models")

    # Faster-Whisper local (CPU por padrão; sem transferência de áudio para a nuvem).
    faster_whisper_model: str = os.getenv("FASTER_WHISPER_MODEL", "base")
    faster_whisper_compute_type: str = os.getenv("FASTER_WHISPER_COMPUTE_TYPE", "int8")
    faster_whisper_cpu_threads: int = int(os.getenv("FASTER_WHISPER_CPU_THREADS", "2"))
    faster_whisper_ffmpeg: str = os.getenv("FASTER_WHISPER_FFMPEG", "ffmpeg")

    # Kokoro 82M ONNX local (Apache-2.0; vozes pt-BR pf_dora, pm_alex, pm_santa).
    kokoro_model_path: str = os.getenv("KOKORO_MODEL_PATH", "/models/kokoro/kokoro-v1.0.onnx")
    kokoro_voices_path: str = os.getenv("KOKORO_VOICES_PATH", "/models/kokoro/voices-v1.0.bin")
    kokoro_voice: str = os.getenv("KOKORO_VOICE", "pf_dora")
    kokoro_speed: float = float(os.getenv("KOKORO_SPEED", "1.0"))

    # ── Voz em tempo real (Gemini Live — classificado FREE_SANDBOX_ONLY) ──
    # Default DESLIGADO. Exige opt-in explícito de duas flags para evitar que
    # áudio real de cliente chegue ao nível gratuito (dados usados pelo Google
    # para melhorar produtos). Só dados sintéticos em sandbox.
    gemini_live_enabled: bool = env_flag("GEMINI_LIVE_ENABLED", False)
    gemini_live_allow_sandbox: bool = env_flag("GEMINI_LIVE_ALLOW_SANDBOX", False)
    gemini_live_model: str = os.getenv("GEMINI_LIVE_MODEL", "gemini-live-1").strip()
    gemini_live_voice: str = os.getenv("GEMINI_LIVE_VOICE", "Kore").strip()
    # Código de idioma do áudio falado (ex.: pt-BR). Sem ele, vozes pré-definidas
    # assumem condicionamento en-US e podem sobrepor o sotaque do prompt.
    gemini_live_language_code: str = os.getenv("GEMINI_LIVE_LANGUAGE_CODE", "pt-BR").strip()
    gemini_live_timeout_seconds: float = float(os.getenv("GEMINI_LIVE_TIMEOUT_SECONDS", "30"))
    # VAD manual (activityStart/activityEnd) para turnos fechados. Medido em
    # 2026-12-30: gemini-live-1 OK; gemini-4-live deu timeout com VAD manual e
    # funcionou com VAD automático — use false se optar por gemini-4-live.
    gemini_live_manual_activity: bool = env_flag("GEMINI_LIVE_MANUAL_ACTIVITY", True)
    gemini_live_ws_url: str = os.getenv(
        "GEMINI_LIVE_WS_URL",
        "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent",
    ).strip()

    # ── PIX PSP ──────────────────────────────────────────────
    # Provedor de pagamentos PIX: mock (default) | gerencianet | pagseguro |
    # mercadopago. Providers reais exigem PSP_API_URL + PSP_API_KEY.
    psp_provider: str = os.getenv("PSP_PROVIDER", "mock")
    psp_api_url: str = os.getenv("PSP_API_URL", "")
    psp_api_key: str = os.getenv("PSP_API_KEY", "")
    psp_client_id: str = os.getenv("PSP_CLIENT_ID", "")
    psp_client_secret: str = os.getenv("PSP_CLIENT_SECRET", "")
    # Secret compartilhado p/ assinar/verificar webhooks do PSP. Vazio =
    # webhook PIX desabilitado (503) — nunca aceitar confirmação sem assinatura.
    psp_webhook_secret: str = os.getenv("PSP_WEBHOOK_SECRET", "")
    # Janela máxima (segundos) do timestamp assinado no corpo do webhook.
    psp_webhook_max_age_seconds: int = int(os.getenv("PSP_WEBHOOK_MAX_AGE_SECONDS", "300"))

    # Núcleo Rust interno (services/gasflow-pay-core). DESLIGADO por padrão;
    # nenhuma rota de produção o utiliza até aprovação do Gate P.
    pay_core_enabled: bool = os.getenv("PAY_CORE_ENABLED", "false").lower() == "true"
    pay_core_url: str = os.getenv("PAY_CORE_URL", "http://127.0.0.1:8091")
    pay_core_internal_token: str = os.getenv("PAY_CORE_INTERNAL_TOKEN", "")
    pay_core_timeout_seconds: float = float(os.getenv("PAY_CORE_TIMEOUT_SECONDS", "5"))

    # ── Scaling / Rate Limiting ─────────────────────────────
    # backend do rate limiter: memory (default, single worker) |
    # redis (compartilhado entre workers/instâncias — produção).
    rate_limit_mode: str = os.getenv("RATE_LIMIT_MODE", "memory")
    rate_limit_redis_url: str = os.getenv("RATE_LIMIT_REDIS_URL", "redis://localhost:6379/0")
    # Confiar em X-Forwarded-For como identidade do cliente. Default OFF:
    # sem proxy reverso na frente, qualquer cliente poderia se passar por
    # outro IP e fugir do rate limit. Só ligue atrás de proxy confiável
    # (que SOBRESCREVE o header — senão o atacante ainda escolhe o IP).
    rate_limit_trust_proxy: bool = env_flag("RATE_LIMIT_TRUST_PROXY", False)

    # ── Approval queue (automações de alto risco) ───────────
    # backend da fila de aprovações: memory (default, single worker) |
    # redis (compartilhado entre workers/instâncias — produção).
    # Aprovações pendentes não podem desaparecer num restart nem ficar
    # presas no worker que as criou (ver policy.py / automation.py).
    approval_queue_mode: str = os.getenv("APPROVAL_QUEUE_MODE", "memory")
    approval_queue_redis_url: str = os.getenv(
        "APPROVAL_QUEUE_REDIS_URL",
        os.getenv("RATE_LIMIT_REDIS_URL", "redis://localhost:6379/0"),
    )

    # ── Realtime (WebSocket cross-worker) ──────────────────
    # propagação entre workers: memory (default, 1 worker/processo) |
    # redis (compartilha eventos entre workers via pub/sub — multi-worker).
    realtime_backend: str = os.getenv("REALTIME_BACKEND", "memory")
    # Herda a URL do rate limiter quando REALTIME_REDIS_URL não é definida —
    # evita o default localhost silencioso em produção (lição do GOLDEN).
    realtime_redis_url: str = os.getenv(
        "REALTIME_REDIS_URL",
        os.getenv("RATE_LIMIT_REDIS_URL", "redis://localhost:6379/0"),
    )

    # ── Entrega inteligente (Fases 8–10) ───────────────────
    # Fase 8 — sequenciamento de rota (OR-Tools). Desligada (default), o
    # endpoint POST /delivery/route/optimize responde 409 em vez de silenciar:
    # quem pediu algo desligado precisa saber que está desligado.
    delivery_smart_routing_enabled: bool = os.getenv("DELIVERY_SMART_ROUTING_ENABLED", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    # Fase 9 — score de despacho extraído (DispatchScorer). Desligada (default),
    # /delivery/dispatch/suggest mantém exatamente o cálculo inline de hoje.
    delivery_smart_dispatch_enabled: bool = os.getenv("DELIVERY_SMART_DISPATCH_ENABLED", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    # Fase 10 — provedor de roteamento: haversine (default, zero infra, em
    # memória) | osrm (opt-in, self-hosted, ver docs/routing/osrm.md).
    routing_provider: str = os.getenv("ROUTING_PROVIDER", "haversine").strip().lower()
    osrm_base_url: str = os.getenv("OSRM_BASE_URL", "").strip()
    # Timeout curto: o provider é otimização, não caminho crítico.
    osrm_timeout_seconds: float = float(os.getenv("OSRM_TIMEOUT_SECONDS", "2"))
    # Circuit breaker: após N falhas seguidas o OSRM fica de fora por M segundos
    # (evita pagar o timeout em toda request quando o serviço está caído).
    osrm_breaker_failures: int = int(os.getenv("OSRM_BREAKER_FAILURES", "3"))
    osrm_breaker_cooldown_s: int = int(os.getenv("OSRM_BREAKER_COOLDOWN_S", "60"))
    # Velocidade média assumida quando não há provedor de malha viária (km/h).
    # Mesmo valor do fallback do ETA (Fase 7.1) para as duas estimativas
    # contarem a mesma história.
    routing_default_speed_kmh: float = float(os.getenv("ROUTING_DEFAULT_SPEED_KMH", "28"))
    # Pesos do DispatchScorer (Fase 9). Rebalanceados na hora do score, então
    # mudar um peso não exige mexer nos outros.
    dispatch_weight_proximity: float = float(os.getenv("DISPATCH_WEIGHT_PROXIMITY", "0.45"))
    dispatch_weight_load: float = float(os.getenv("DISPATCH_WEIGHT_LOAD", "0.25"))
    dispatch_weight_deadline: float = float(os.getenv("DISPATCH_WEIGHT_DEADLINE", "0.20"))
    dispatch_weight_fairness: float = float(os.getenv("DISPATCH_WEIGHT_FAIRNESS", "0.10"))
    # Fase 9: entregas concorrentes que "enchem" o entregador (denominador do
    # load). Configurável para calibrar à realidade da frota sem misturar unidades
    # (não usa capacidade de estoque aqui — isso já é gate de elegibilidade).
    dispatch_load_full_deliveries: float = float(os.getenv("DISPATCH_LOAD_FULL_DELIVERIES", "4"))

    # ── Geocoding de contatos (.vcf) — Fase 2 §7 / ADR-0004 ───────
    # Liga/desliga o renomeador inteiro (D13). Desligado, os endpoints
    # respondem 409 em vez de silenciar: quem pediu algo desligado precisa
    # saber que está desligado (mesma regra do smart routing, Fase 8).
    contact_renamer_enabled: bool = os.getenv("CONTACT_RENAMER_ENABLED", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    geocoding_enabled: bool = os.getenv("GEOCODING_ENABLED", "true").strip().lower() in ("1", "true", "yes")
    # nominatim (default, público e sem chave) | photon (self-host) | mock.
    geocoding_provider: str = os.getenv("GEOCODING_PROVIDER", "nominatim").strip().lower()
    geocoding_base_url: str = os.getenv("GEOCODING_BASE_URL", "https://nominatim.openstreetmap.org").strip()
    geocoding_timeout_s: float = float(os.getenv("GEOCODING_TIMEOUT_S", "10"))
    # O Nominatim público EXIGE User-Agent identificando a aplicação (política
    # de uso); sem ele a própria instância bloqueia as requisições.
    geocoding_user_agent: str = os.getenv("GEOCODING_USER_AGENT", "GasFlow/1.1.7 (contatos .vcf)")
    # Teto da política do Nominatim público: 1 requisição por segundo.
    geocoding_rate_limit_s: float = float(os.getenv("GEOCODING_RATE_LIMIT_S", "1.0"))
    geocoding_max_attempts: int = int(os.getenv("GEOCODING_MAX_ATTEMPTS", "3"))
    # Circuit breaker: MESMA classe do OSRM (infrastructure/routing/circuit_breaker.py)
    # — provedor público fora do ar não pode fazer cada rua pagar o timeout
    # inteiro de novo. Defaults espelham os do OSRM de propósito.
    geocoding_breaker_failures: int = int(os.getenv("GEOCODING_BREAKER_FAILURES", "3"))
    geocoding_breaker_cooldown_s: int = int(os.getenv("GEOCODING_BREAKER_COOLDOWN_S", "60"))
    # ViaCEP só como fallback de CEP, e só quando houver cidade/uf (é indexado
    # por CEP, não por endereço).
    # (busca por endereço → CEP; abre a cadeia do fallback de CEP abaixo)
    viacep_enabled: bool = os.getenv("VIACEP_ENABLED", "true").strip().lower() in ("1", "true", "yes")
    viacep_base_url: str = os.getenv("VIACEP_BASE_URL", "https://viacep.com.br").strip()
    # ── Fallback de CEP → endereço/coordenada (etapa 9) ────────────
    # Segundo elo do geocode (D2): quando o provedor NÃO conhece o logradouro,
    # o CEP ainda resolve endereço e coordenada. Cadeia fixa, testada no
    # endereço de aceite (CEP 66811-120): BrasilAPI (MIT, keyless, devolve
    # `location.coordinates`) → PontoFato (keyless, lat/lon do CNEFE/IBGE).
    # Sem chave comercial e sem Overpass.
    cep_fallback_enabled: bool = os.getenv("CEP_FALLBACK_ENABLED", "true").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    brasilapi_enabled: bool = os.getenv("BRASILAPI_ENABLED", "true").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    brasilapi_base_url: str = os.getenv("BRASILAPI_BASE_URL", "https://brasilapi.com.br").strip()
    pontofato_enabled: bool = os.getenv("PONTOFATO_ENABLED", "true").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    pontofato_base_url: str = os.getenv("PONTOFATO_BASE_URL", "https://pontofato.com").strip()
    # Raio (metros) da busca das vias que cruzam o logradouro (etapa 6/Overpass).
    entre_ruas_radius_m: int = int(os.getenv("ENTRE_RUAS_RADIUS_M", "150"))
    # ── Overpass — passe próprio (D14: FORA do geocode frio) ───────
    # NÃO é o mesmo host do Nominatim nem o mesmo orçamento: cada rua paga um
    # passe a parte (etapa 8), com contagem e retomada próprias.
    overpass_base_url: str = os.getenv("OVERPASS_BASE_URL", "https://overpass-api.de/api/interpreter").strip()
    overpass_enabled: bool = os.getenv("OVERPASS_ENABLED", "true").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    overpass_timeout_s: float = float(os.getenv("OVERPASS_TIMEOUT_S", "30"))
    # O Overpass público devolve 504/429 em rajada (medido no spike §8.0): o
    # retry importa mais aqui do que o número de ruas.
    overpass_max_attempts: int = int(os.getenv("OVERPASS_MAX_ATTEMPTS", "3"))
    overpass_rate_limit_s: float = float(os.getenv("OVERPASS_RATE_LIMIT_S", "1.0"))

    # ── IBGE — "entre ruas" por dados oficiais (Fase 3, ADR-0008) ──
    # Qual provedor preenche `geocode_cache.intersecoes` no passe da etapa 8.
    # `overpass` continua sendo o default DURANTE a Fase 3: o gate D20 (concordância
    # CNEFE x Overpass) é quem decide se `ibge` vira default — trocar antes de
    # medir seria mudar o comportamento sem prova.
    entre_ruas_provider: str = os.getenv("ENTRE_RUAS_PROVIDER", "overpass").strip().lower()
    # Município coberto pela ingestão (D18): carga offline, por município.
    ibge_cod_municipio: str = os.getenv("IBGE_COD_MUNICIPIO", "1501402").strip()

    # Logging
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    @classmethod
    def from_env(cls):
        """Load settings from environment variables."""
        origins_str = os.getenv("CORS_ORIGINS", "")
        if origins_str:
            origins = [o.strip() for o in origins_str.split(",") if o.strip()]
        else:
            origins = [
                "http://localhost",
                "http://localhost:3000",
                "http://localhost:3001",
                "http://localhost:5173",
                "http://localhost:8080",
                "http://127.0.0.1",
                "http://127.0.0.1:3000",
                "http://127.0.0.1:3001",
                "http://127.0.0.1:5173",
                "http://127.0.0.1:8080",
            ]

        env = os.getenv("ENVIRONMENT", "development")
        admin_pw = os.getenv("ADMIN_PASSWORD", "")
        if not admin_pw:
            raise ValueError(
                "ADMIN_PASSWORD environment variable is required. "
                "Set it to a strong password before starting the server. "
                "Example: export ADMIN_PASSWORD=your_secure_password"
            )

        return cls(
            environment=env,
            debug=os.getenv("DEBUG", "false").lower() in ("true", "1", "yes"),
            database_url=os.getenv("DATABASE_URL", "sqlite:///./gasflow.db"),
            admin_password=admin_pw,
            admin_bootstrap_require_password_change=env_flag(
                "ADMIN_BOOTSTRAP_REQUIRE_PASSWORD_CHANGE", True
            ),
            cors_origins=origins,
            # F10.4: mesmo campo documentado acima — explícito aqui para o
            # valor seguir CORS_ORIGINS no from_env (e não só no default).
            public_signup_origins=[o.strip() for o in os.getenv("PUBLIC_SIGNUP_ORIGINS", "").split(",") if o.strip()],
            public_contact_whatsapp_url=os.getenv("PUBLIC_CONTACT_WHATSAPP_URL", "").strip(),
            whatsapp_service_url=os.getenv("WHATSAPP_SERVICE_URL", "http://localhost:3000"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            session_ttl_minutes=int(os.getenv("SESSION_TTL_MINUTES", "60")),
        )


settings = Settings.from_env()
