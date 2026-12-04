"""Seleção determinística de provedor para o GasFlow AI.

O roteador não faz chamadas: recebe a classificação local da tarefa, o catálogo
de fichas e devolve a ordem de tentativa. A decisão é reproduzível e pode ser
explicada no log/painel (``reason``), o que importa para auditar custo.

Regras:

* tarefas com imagem/documento exigem provedor multimodal configurado;
* análise/relatórios usam ``advanced_priority``;
* conversa/classificação/resumo usam ``priority``;
* só entram provedores sem bloqueio de custo/franquia/circuito;
* se nenhum for elegível, o orquestrador NÃO chama ninguém e devolve
  ``AI_NO_FREE_PROVIDER`` (nunca há fallback pago).
"""

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from app.domain.ai.model_policy import TaskKind
from app.domain.ai.provider_policy import ProviderKind, ProviderProfile


@dataclass(frozen=True)
class ProviderDecision:
    ordered: Tuple[ProviderKind, ...]
    reason: str
    excluded: Tuple[Tuple[str, str], ...] = ()  # (provider, block_reason)

    @property
    def empty(self) -> bool:
        return not self.ordered


_ADVANCED_TASKS = {
    TaskKind.ANALYSIS,
    TaskKind.REVIEW,
    TaskKind.DOCUMENT,
}


class ProviderRouter:
    def __init__(
        self,
        profiles: Iterable[ProviderProfile],
        *,
        priority: Sequence[str] = (),
        cost_guard=None,
    ) -> None:
        self._profiles: Dict[str, ProviderProfile] = {p.kind.value: p for p in profiles}
        self._priority = [str(item).strip().lower() for item in priority if item.strip()]
        self._cost_guard = cost_guard

    def _eligible_reason(self, profile: ProviderProfile) -> Optional[str]:
        if self._cost_guard is not None:
            return self._cost_guard.reason_for_profile(profile)
        return profile.block_reason()

    def _rank(self, profile: ProviderProfile, advanced: bool) -> Tuple[int, int, str]:
        configured = (
            self._priority.index(profile.kind.value)
            if profile.kind.value in self._priority
            else len(self._priority) + 1
        )
        task_priority = profile.advanced_priority if advanced else profile.priority
        return (configured, task_priority, profile.kind.value)

    def decide(
        self,
        task_kind: TaskKind,
        *,
        has_images: bool = False,
        is_document: bool = False,
    ) -> ProviderDecision:
        advanced = task_kind in _ADVANCED_TASKS
        needs_vision = has_images or task_kind is TaskKind.VISION
        eligible: List[ProviderProfile] = []
        excluded: List[Tuple[str, str]] = []

        for profile in self._profiles.values():
            reason = self._eligible_reason(profile)
            if reason:
                excluded.append((profile.kind.value, reason))
                continue
            if needs_vision and not profile.supports_vision:
                excluded.append((profile.kind.value, "PROVIDER_NO_VISION"))
                continue
            if is_document and not profile.supports_vision:
                excluded.append((profile.kind.value, "PROVIDER_NO_DOCUMENT"))
                continue
            eligible.append(profile)

        eligible.sort(key=lambda p: self._rank(p, advanced))

        if not eligible:
            return ProviderDecision(
                ordered=(),
                reason="AI_NO_FREE_PROVIDER",
                excluded=tuple(excluded),
            )

        mode = "advanced" if advanced else "fast"
        if needs_vision:
            mode = "vision"
        ordered = tuple(p.kind for p in eligible)
        return ProviderDecision(
            ordered=ordered,
            reason=f"task={task_kind.value};mode={mode};providers={','.join(k.value for k in ordered)}",
            excluded=tuple(excluded),
        )

    def profiles(self) -> List[ProviderProfile]:
        return list(self._profiles.values())
