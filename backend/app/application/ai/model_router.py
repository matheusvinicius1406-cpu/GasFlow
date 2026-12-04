"""Roteador determinístico de modelos do GasFlow AI.

O roteador existe para NÃO gastar uma requisição da OpenRouter descobrindo qual
modelo usar. Ele olha apenas metadados locais da solicitação (tamanho, palavras
de análise, presença de imagem) e devolve uma decisão justificada.

Não é um classificador semântico: quando a heurística não tem sinal, cai no
modelo rápido, que é o caso de uso dominante (CRM, atendimento, resumos).
"""

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from app.domain.ai.model_policy import (
    ModelTier,
    RoutingDecision,
    TaskKind,
    select_model_for_task,
)

# Termos que sinalizam análise aprofundada (não apenas consulta pontual).
_ANALYSIS_TERMS = (
    "analise",
    "analisar",
    "análise",
    "compare",
    "comparar",
    "comparação",
    "comparacao",
    "tendência",
    "tendencia",
    "por que",
    "porque",
    "explique",
    "relatório completo",
    "relatorio completo",
    "estratégia",
    "estrategia",
    "cenário",
    "cenario",
    "projeção",
    "projecao",
    "risco",
    "recomende",
    "recomendação",
    "recomendacao",
)

_SUMMARY_TERMS = ("resuma", "resumir", "resumo", "sintetize", "sintetizar")

_DRAFT_TERMS = ("prepare uma resposta", "preparar resposta", "escreva", "rascunho", "mensagem para")

_CRM_TERMS = (
    "cliente",
    "clientes",
    "carteira",
    "inativo",
    "inativos",
    "recompra",
    "acompanhamento",
    "relacionamento",
)

_CLASSIFICATION_TERMS = ("classifique", "classificar", "categoria", "intenção", "intencao")

_OPERATIONAL_TERMS = (
    "pedido",
    "pedidos",
    "entrega",
    "entregas",
    "estoque",
    "venda",
    "vendas",
    "caixa",
    "financeiro",
    "rota",
    "rotas",
    "motorista",
)


# Regras em ordem de prioridade: o primeiro grupo que casar define a tarefa.
# (Análise antes de resumo: "resuma e analise" ainda é trabalho avançado.)
_KEYWORD_RULES: tuple[tuple[tuple[str, ...], TaskKind], ...] = (
    (_ANALYSIS_TERMS, TaskKind.ANALYSIS),
    (_SUMMARY_TERMS, TaskKind.SUMMARY),
    (_DRAFT_TERMS, TaskKind.MESSAGE_DRAFT),
    (_CLASSIFICATION_TERMS, TaskKind.CLASSIFICATION),
    (_OPERATIONAL_TERMS, TaskKind.OPERATIONAL_QUERY),
    (_CRM_TERMS, TaskKind.CRM),
)


@dataclass(frozen=True)
class RoutingContext:
    """Metadados que o roteador pode considerar — nada de conteúdo sensível."""

    module: Optional[str] = None
    has_images: bool = False
    is_document: bool = False
    requires_review: bool = False


def classify_task(text: str, context: Optional[RoutingContext] = None) -> TaskKind:
    """Classifica a tarefa por heurística local (determinística e barata)."""
    ctx = context or RoutingContext()
    if ctx.has_images:
        return TaskKind.VISION
    if ctx.is_document:
        return TaskKind.DOCUMENT
    if ctx.requires_review:
        return TaskKind.REVIEW

    lowered = (text or "").strip().lower()

    for terms, kind in _KEYWORD_RULES:
        if any(term in lowered for term in terms):
            return kind
    return TaskKind.CONVERSATION


class ModelRouter:
    """Encapsula a classificação + seleção para uma configuração de modelos."""

    def __init__(self, *, primary: str, advanced: str, fallbacks: Sequence[str] = ()) -> None:
        self.primary = primary
        self.advanced = advanced
        self.fallbacks = tuple(fallbacks)

    def decide(
        self,
        text: str,
        *,
        context: Optional[RoutingContext] = None,
        task_kind: Optional[TaskKind] = None,
    ) -> RoutingDecision:
        ctx = context or RoutingContext()
        kind = task_kind or classify_task(text, ctx)
        return select_model_for_task(
            kind,
            has_images=ctx.has_images,
            primary=self.primary,
            advanced=self.advanced,
            fallbacks=self.fallbacks,
        )

    def decide_for_kind(self, kind: TaskKind, *, has_images: bool = False) -> RoutingDecision:
        return select_model_for_task(
            kind,
            has_images=has_images,
            primary=self.primary,
            advanced=self.advanced,
            fallbacks=self.fallbacks,
        )

    @property
    def advanced_tier(self) -> ModelTier:
        return ModelTier.ADVANCED

    def configured_models(self) -> Iterable[str]:
        seen: set[str] = set()
        for model in (self.primary, self.advanced, *self.fallbacks):
            if model not in seen:
                seen.add(model)
                yield model
