"""Catálogo único de erros do GasFlow AI.

Centraliza códigos estáveis, categoria e mensagem em português usados pelo
teste rápido, pelo diagnóstico administrativo e pelos logs. Nenhuma mensagem
expõe chave, token, URL assinada ou corpo bruto de resposta do provedor.
"""

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class AIErrorInfo:
    code: str
    category: str
    message: str
    retryable: bool = False


_CATALOG: Dict[str, AIErrorInfo] = {
    "AI_NOT_CONFIGURED": AIErrorInfo(
        "AI_NOT_CONFIGURED",
        "not_configured",
        "Inteligência sem chave configurada no servidor.",
        False,
    ),
    "AI_AUTH_FAILED": AIErrorInfo(
        "AI_AUTH_FAILED",
        "auth",
        "Credencial do provedor recusada. Verifique a chave no servidor.",
        False,
    ),
    "AI_RATE_LIMITED": AIErrorInfo(
        "AI_RATE_LIMITED",
        "rate_limit",
        "Limite gratuito do provedor atingido. Tente novamente em instantes.",
        True,
    ),
    "AI_QUOTA_EXCEEDED": AIErrorInfo(
        "AI_QUOTA_EXCEEDED",
        "quota",
        "Limite diário de uso da IA atingido. Tente novamente amanhã.",
        False,
    ),
    "AI_USER_QUOTA_EXCEEDED": AIErrorInfo(
        "AI_USER_QUOTA_EXCEEDED",
        "quota",
        "Limite diário de uso da IA para este usuário atingido.",
        False,
    ),
    "AI_QUOTA_UNAVAILABLE": AIErrorInfo(
        "AI_QUOTA_UNAVAILABLE",
        "quota",
        "Não foi possível verificar a cota de IA agora. O restante do sistema segue funcionando.",
        True,
    ),
    "AI_BUSY": AIErrorInfo(
        "AI_BUSY",
        "quota",
        "A IA está processando outras solicitações. Tente novamente.",
        True,
    ),
    "AI_CIRCUIT_OPEN": AIErrorInfo(
        "AI_CIRCUIT_OPEN",
        "unavailable",
        "IA temporariamente indisponível após falhas consecutivas.",
        True,
    ),
    "AI_PROVIDER_UNAVAILABLE": AIErrorInfo(
        "AI_PROVIDER_UNAVAILABLE",
        "unavailable",
        "IA temporariamente indisponível.",
        True,
    ),
    "AI_PROVIDER_REFUSED": AIErrorInfo(
        "AI_PROVIDER_REFUSED",
        "unavailable",
        "O provedor recusou a solicitação.",
        True,
    ),
    "AI_TIMEOUT": AIErrorInfo(
        "AI_TIMEOUT",
        "timeout",
        "O provedor demorou demais para responder.",
        True,
    ),
    "AI_INVALID_RESPONSE": AIErrorInfo(
        "AI_INVALID_RESPONSE",
        "invalid_response",
        "O provedor devolveu uma resposta inválida.",
        True,
    ),
    "AI_EMPTY_RESPONSE": AIErrorInfo(
        "AI_EMPTY_RESPONSE",
        "invalid_response",
        "O provedor devolveu uma resposta vazia.",
        True,
    ),
    "AI_RESPONSE_TRUNCATED": AIErrorInfo(
        "AI_RESPONSE_TRUNCATED",
        "invalid_response",
        "A resposta do provedor foi truncada e não foi aceita.",
        True,
    ),
    "AI_MODEL_MISMATCH": AIErrorInfo(
        "AI_MODEL_MISMATCH",
        "invalid_response",
        "O provedor respondeu com um modelo diferente do solicitado.",
        False,
    ),
    "AI_PAYMENT_REQUIRED": AIErrorInfo(
        "AI_PAYMENT_REQUIRED",
        "ineligible",
        "O provedor exigiu pagamento; a chamada foi bloqueada.",
        False,
    ),
    "AI_PAID_USAGE_DETECTED": AIErrorInfo(
        "AI_PAID_USAGE_DETECTED",
        "ineligible",
        "Uso pago detectado; a chamada foi bloqueada.",
        False,
    ),
    "AI_MODEL_PRICE_UNVERIFIED": AIErrorInfo(
        "AI_MODEL_PRICE_UNVERIFIED",
        "ineligible",
        "Modelo sem gratuidade comprovada; a chamada foi bloqueada.",
        False,
    ),
    "AI_MODEL_NOT_ALLOWED": AIErrorInfo(
        "AI_MODEL_NOT_ALLOWED",
        "ineligible",
        "Modelo fora da lista gratuita autorizada.",
        False,
    ),
    "AI_NO_FREE_PROVIDER": AIErrorInfo(
        "AI_NO_FREE_PROVIDER",
        "ineligible",
        "Nenhum provedor gratuito elegível está disponível.",
        False,
    ),
    "AI_DISABLED": AIErrorInfo(
        "AI_DISABLED",
        "unavailable",
        "IA temporariamente indisponível.",
        False,
    ),
    "AI_PRIVACY_BLOCKED": AIErrorInfo(
        "AI_PRIVACY_BLOCKED",
        "privacy",
        "Conteúdo bloqueado pela política de privacidade.",
        False,
    ),
    "AI_CONTENT_BLOCKED": AIErrorInfo(
        "AI_CONTENT_BLOCKED",
        "content",
        "O provedor bloqueou o conteúdo enviado.",
        False,
    ),
    "AI_EMPTY_REQUEST": AIErrorInfo(
        "AI_EMPTY_REQUEST",
        "invalid_request",
        "Pergunta vazia.",
        False,
    ),
    "AI_ROUTING_FAILED": AIErrorInfo(
        "AI_ROUTING_FAILED",
        "unavailable",
        "Não foi possível escolher um modelo gratuito para a tarefa.",
        False,
    ),
    "AI_UNKNOWN_ERROR": AIErrorInfo(
        "AI_UNKNOWN_ERROR",
        "unknown",
        "Não foi possível concluir a consulta à IA.",
        False,
    ),
}

_BLOCK_REASONS: Dict[str, str] = {
    "PROVIDER_DISABLED": "Provedor desabilitado ou sem credencial/modelo configurado.",
    "PROVIDER_PAID": "Provedor classificado como pago; bloqueado pela política de custo zero.",
    "PROVIDER_NOT_FREE_ONLY": "Provedor pode gerar cobrança; bloqueado pela política de custo zero.",
    "PROVIDER_BILLING_UNVERIFIED": "Gratuidade ainda não confirmada pelo operador.",
    "PROVIDER_NO_MODEL": "Nenhum modelo gratuito autorizado configurado.",
    "PROVIDER_TRIAL_EXPIRED": "Período de teste gratuito expirado.",
    "PROVIDER_TRIAL_UNKNOWN": "Validade do período de teste desconhecida.",
    "PROVIDER_QUOTA_EXHAUSTED": "Cota gratuita esgotada.",
    "PROVIDER_DAILY_LIMIT": "Limite diário local do provedor atingido.",
    "PROVIDER_USAGE_UNAVAILABLE": "Não foi possível verificar o consumo diário; bloqueado por segurança.",
    "PROVIDER_CIRCUIT_OPEN": "Provedor em cooldown após falhas consecutivas.",
    "PROVIDER_PAYMENT_REQUIRED": "Provedor exigiu pagamento; bloqueado pelo restante do processo.",
    "PROVIDER_UNKNOWN": "Provedor desconhecido.",
}

_HTTP_STATUS_BY_CODE: Dict[str, int] = {
    "AI_AUTH_FAILED": 401,
    "AI_PAYMENT_REQUIRED": 402,
    "AI_PAID_USAGE_DETECTED": 402,
    "AI_PROVIDER_REFUSED": 403,
    "AI_RATE_LIMITED": 429,
    "AI_PROVIDER_UNAVAILABLE": 503,
}


def normalize_error_code(code: Optional[str]) -> str:
    raw = (code or "").strip()
    return raw or "AI_UNKNOWN_ERROR"


def describe_ai_error(code: Optional[str]) -> AIErrorInfo:
    raw = normalize_error_code(code)
    known = _CATALOG.get(raw)
    if known is not None:
        return known

    if raw.startswith("AI_HTTP_ERROR:"):
        status = raw.split(":", 1)[1].strip() or "desconhecido"
        return AIErrorInfo(
            code=raw,
            category="http_error",
            message=f"O provedor respondeu com erro HTTP {status}.",
            retryable=status.startswith("5"),
        )
    if raw.startswith("AI_MODELS_HTTP_ERROR:"):
        status = raw.split(":", 1)[1].strip() or "desconhecido"
        return AIErrorInfo(
            code=raw,
            category="unavailable",
            message=f"Não foi possível consultar o catálogo gratuito do provedor (HTTP {status}).",
            retryable=True,
        )
    if raw.startswith("AI_MODELS_"):
        return AIErrorInfo(
            code=raw,
            category="unavailable",
            message="Não foi possível consultar o catálogo gratuito do provedor.",
            retryable=True,
        )
    if raw.startswith("LLM_UNAVAILABLE") or raw.startswith("LLM_HTTP_ERROR"):
        return AIErrorInfo(
            code=raw,
            category="unavailable",
            message="IA temporariamente indisponível.",
            retryable=True,
        )
    if raw.startswith(("OPENAI_MISSING", "HF_MISSING")):
        return AIErrorInfo(
            code=raw,
            category="not_configured",
            message="Inteligência sem chave configurada no servidor.",
            retryable=False,
        )
    if raw.startswith(("OPENAI_", "HF_")):
        return AIErrorInfo(
            code=raw,
            category="unavailable",
            message="IA temporariamente indisponível.",
            retryable=True,
        )
    return AIErrorInfo(
        code=raw,
        category="unknown",
        message="Não foi possível concluir a consulta à IA.",
        retryable=False,
    )


def ai_error_message(code: Optional[str]) -> str:
    return describe_ai_error(code).message


def describe_block_reason(reason: Optional[str]) -> Optional[str]:
    if not reason:
        return None
    return _BLOCK_REASONS.get(str(reason), "Provedor bloqueado pela política de custo zero.")


def http_status_from_code(code: Optional[str]) -> Optional[int]:
    """Status HTTP associado ao código, quando derivável de forma segura."""
    raw = normalize_error_code(code)
    if raw in _HTTP_STATUS_BY_CODE:
        return _HTTP_STATUS_BY_CODE[raw]
    if raw.startswith("AI_HTTP_ERROR:"):
        try:
            return int(raw.split(":", 1)[1])
        except (TypeError, ValueError):
            return None
    if raw.startswith("AI_MODELS_HTTP_ERROR:"):
        try:
            return int(raw.split(":", 1)[1])
        except (TypeError, ValueError):
            return None
    return None
