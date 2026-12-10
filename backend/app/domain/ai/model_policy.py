"""Política de modelos do GasFlow AI (Fase 1).

Regras de domínio, sem I/O: quais modelos existem, qual é a allowlist gratuita
e como uma solicitação é encaminhada para o modelo rápido ou avançado.

A regra financeira do projeto é US$ 0. Por isso o domínio NÃO trata o sufixo
``:free`` como prova de gratuidade: a validação de preço acontece na
infraestrutura (metadados da OpenRouter) e só a allowlist declarada aqui pode
ser usada. Qualquer identificador fora dela é recusado.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Sequence


class ModelTier(str, Enum):
    """Papel do modelo na arquitetura híbrida."""

    FAST = "fast"  # Nemotron 3.5 Lightning — conversa, CRM, classificação
    ADVANCED = "advanced"  # Nemotron 3.5 Super VL — análise, visão, revisão


class TaskKind(str, Enum):
    """Classificação determinística da solicitação (sem gastar chamada)."""

    CONVERSATION = "conversation"
    CRM = "crm"
    MESSAGE_DRAFT = "message_draft"
    SUMMARY = "summary"
    CLASSIFICATION = "classification"
    OPERATIONAL_QUERY = "operational_query"
    ANALYSIS = "analysis"
    VISION = "vision"
    DOCUMENT = "document"
    REVIEW = "review"


# Allowlist inicial e exclusiva. Nenhum outro modelo pode ser configurado sem
# alteração de código + revisão de preço; variáveis de ambiente só escolhem
# QUAL destes é o principal/avançado, nunca introduzem um terceiro.
ALLOWED_FREE_MODELS: tuple[str, ...] = (
    "nvidia/nemotron-3.5-lightning:free",
    "nvidia/nemotron-3.5-super-vl:free",
    # Mantido só por compatibilidade de configuração (ver MODEL_SPECS): a
    # OpenRouter removeu o modelo gratuito do catálogo e o cost guard o recusa,
    # então ele nunca é chamado — a IA cai no fallback validado.
    "baidu/ernie-5.5-flash-preview:free",
)

# Modelos que exigem conteúdo estritamente não confidencial. O endpoint
# gratuito do Nemotron informa que as sessões são registradas para segurança e
# melhoria do serviço, então ele é tratado como o mais restritivo.
STRICT_PRIVACY_MODELS: frozenset[str] = frozenset({"nvidia/nemotron-3.5-super-vl:free"})

# Z.AI (GLM): a página oficial de preços lista estes modelos como Free. Todos
# os demais GLM (GLM-5.x, GLM-4.7, GLM-4.6, GLM-4.5, Air/X/FlashX etc.) são
# pagos e NÃO entram na allowlist. O valor indica se o modelo aceita imagem.
# Fonte: docs.z.ai/guides/overview/pricing (consultado em 2026-12-03).
ZAI_FREE_MODELS: dict[str, bool] = {
    "glm-4.7-flash": False,
    "glm-4.6v-flash": True,
    "glm-4.5-flash": False,
}


def is_zai_free_model(model_id: str) -> bool:
    """Só modelos GLM com gratuidade declarada oficialmente."""
    return model_id in ZAI_FREE_MODELS


def zai_supports_vision(model_id: str) -> bool:
    return ZAI_FREE_MODELS.get(model_id, False)


@dataclass(frozen=True)
class ModelSpec:
    """Ficha do modelo aprovado."""

    id: str
    tier: ModelTier
    supports_images: bool = False
    supports_tools: bool = True
    supports_json: bool = True
    strict_privacy: bool = False


MODEL_SPECS: dict[str, ModelSpec] = {
    "nvidia/nemotron-3.5-lightning:free": ModelSpec(
        id="nvidia/nemotron-3.5-lightning:free",
        tier=ModelTier.FAST,
    ),
    "nvidia/nemotron-3.5-super-vl:free": ModelSpec(
        id="nvidia/nemotron-3.5-super-vl:free",
        tier=ModelTier.ADVANCED,
        supports_images=True,
        strict_privacy=True,
    ),
    # Legado, NÃO é o padrão. Verificado em 2026-12-10 no catálogo da OpenRouter:
    # não existe mais a variante `:free` (só a paga, 0.00000028/0.00000113),
    # então o cost guard sempre recusa este id. A ficha fica aqui apenas para
    # que uma configuração antiga (`OPENROUTER_PRIMARY_MODEL` apontando para
    # ele) ainda resolva no roteador e caia no fallback validado do provider em
    # vez de estourar `ModelNotAllowedError` e derrubar toda a IA.
    "baidu/ernie-5.5-flash-preview:free": ModelSpec(
        id="baidu/ernie-5.5-flash-preview:free",
        tier=ModelTier.FAST,
    ),
}


class ModelNotAllowedError(ValueError):
    """Identificador fora da allowlist gratuita."""


def is_allowed_model(model_id: str) -> bool:
    return model_id in MODEL_SPECS


def get_model_spec(model_id: str) -> ModelSpec:
    spec = MODEL_SPECS.get(model_id)
    if spec is None:
        raise ModelNotAllowedError(f"modelo fora da allowlist: {model_id}")
    return spec


def resolve_model(model_id: str, *, primary: str, advanced: str, fallbacks: Sequence[str] = ()) -> str:
    """Garante que a configuração aponta para um modelo permitido.

    ``primary``/``advanced`` vêm do ambiente. Se um deles estiver fora da
    allowlist, a resolução falha em vez de silenciosamente usar outro modelo —
    trocar de modelo sem decisão explícita também seria quebrar a política.
    """
    if not is_allowed_model(model_id):
        raise ModelNotAllowedError(f"modelo fora da allowlist: {model_id}")
    allowed_configured = {primary, advanced, *fallbacks}
    if model_id not in allowed_configured:
        raise ModelNotAllowedError(f"modelo {model_id} não está configurado para uso")
    return model_id


def allowed_models_for_config(primary: str, advanced: str, fallbacks: Sequence[str] = ()) -> list[str]:
    """Lista efetiva usada pelo catálogo (só entradas válidas e sem duplicatas)."""
    ordered = [primary, advanced, *fallbacks]
    seen: set[str] = set()
    result: list[str] = []
    for model_id in ordered:
        if model_id and model_id not in seen and is_allowed_model(model_id):
            seen.add(model_id)
            result.append(model_id)
    return result


@dataclass(frozen=True)
class RoutingDecision:
    """Decisão do roteador, com justificativa auditável."""

    model_id: str
    task_kind: TaskKind
    tier: ModelTier
    reason: str


def select_model_for_task(
    task_kind: TaskKind,
    *,
    has_images: bool = False,
    primary: str,
    advanced: str,
    fallbacks: Sequence[str] = (),
) -> RoutingDecision:
    """Seleção determinística — nunca gasta uma chamada para decidir o modelo.

    Regras (tabela do plano mestre):
      * imagem → modelo avançado (se configurado e permitido);
      * análise/documento/revisão → avançado;
      * todo o resto (conversa, CRM, resumo, classificação) → rápido.
    """
    if has_images or task_kind in (TaskKind.VISION, TaskKind.ANALYSIS, TaskKind.DOCUMENT, TaskKind.REVIEW):
        chosen = resolve_model(advanced, primary=primary, advanced=advanced, fallbacks=fallbacks)
        spec = get_model_spec(chosen)
        if has_images and not spec.supports_images:
            raise ModelNotAllowedError(f"modelo {chosen} não aceita imagens")
        return RoutingDecision(
            model_id=chosen,
            task_kind=TaskKind.VISION if has_images else task_kind,
            tier=spec.tier,
            reason="tarefa avançada" if not has_images else "entrada multimodal",
        )

    chosen = resolve_model(primary, primary=primary, advanced=advanced, fallbacks=fallbacks)
    return RoutingDecision(
        model_id=chosen,
        task_kind=task_kind,
        tier=get_model_spec(chosen).tier,
        reason="tarefa rápida/frequente",
    )


def fallback_model(
    requested: str,
    *,
    primary: str,
    advanced: str,
    fallbacks: Sequence[str] = (),
) -> Optional[str]:
    """Alternativa gratuita quando o modelo principal está indisponível.

    Só devolve modelos da allowlist configurada; nunca um modelo pago e nunca
    repete o modelo que falhou.
    """
    candidates = allowed_models_for_config(primary, advanced, fallbacks)
    for candidate in candidates:
        if candidate != requested:
            return candidate
    return None
