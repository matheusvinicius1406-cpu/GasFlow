"""Cost Guard — barreira central de custo zero antes de qualquer provedor.

Nenhuma chamada externa sai sem passar por aqui. O guard combina:

1. classificação da franquia (domínio);
2. verificação explícita de gratuidade (configuração humana);
3. limite diário local por provedor (margem conservadora);
4. circuit breaker por provedor;
5. contagem de tentativas do dia já persistida em ``ai_usage_events``.

O contador inclui tentativas reservadas e falhas: uma chamada que o provedor
cobra mas devolve erro continua consumindo a franquia. Se o banco não puder
ser lido, a política é fail-closed.
"""

import logging
from datetime import datetime
from typing import Callable, Dict, Iterable, Optional

from app.domain.ai.provider_policy import (
    BLOCK_DAILY,
    ProviderKind,
    ProviderProfile,
)

logger = logging.getLogger("gasflow.ai.cost_guard")


def _count_usage_today(provider: str) -> int:
    from app.infrastructure.ai.models import AIUsageEventModel
    from app.infrastructure.database.connection import SessionLocal

    start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    db = SessionLocal()
    try:
        return int(
            db.query(AIUsageEventModel)
            .filter(
                AIUsageEventModel.provider == provider,
                AIUsageEventModel.created_at >= start,
            )
            .count()
        )
    finally:
        db.close()


class CostGuard:
    def __init__(
        self,
        profiles: Iterable[ProviderProfile],
        *,
        count_usage: Callable[[str], int] = _count_usage_today,
        health=None,
    ) -> None:
        self._profiles: Dict[str, ProviderProfile] = {profile.kind.value: profile for profile in profiles}
        self._count_usage = count_usage
        self._health = health

    def profile(self, kind: ProviderKind) -> Optional[ProviderProfile]:
        return self._profiles.get(kind.value)

    def reason_to_block(self, kind: ProviderKind) -> Optional[str]:
        """Devolve o motivo do bloqueio, ou ``None`` quando a chamada é segura."""
        return self.reason_for_profile(self._profiles.get(kind.value))

    def reason_for_profile(
        self,
        profile: Optional[ProviderProfile],
        *,
        used: Optional[int] = None,
        usage_failed: bool = False,
    ) -> Optional[str]:
        if profile is None:
            return "PROVIDER_UNKNOWN"
        reason = profile.block_reason()
        if reason:
            return reason
        if profile.daily_limit > 0:
            if usage_failed:
                return "PROVIDER_USAGE_UNAVAILABLE"
            if used is None:
                try:
                    used = self._count_usage(profile.kind.value)
                except Exception as exc:  # banco indisponível → não arrisca cobrança
                    logger.error(
                        "ai.cost_guard.usage_unavailable provider=%s error=%s",
                        profile.kind.value,
                        type(exc).__name__,
                    )
                    return "PROVIDER_USAGE_UNAVAILABLE"
            if used >= profile.daily_limit:
                return BLOCK_DAILY
        if self._health is not None and self._health.is_open(profile.kind.value):
            return "PROVIDER_CIRCUIT_OPEN"
        return None

    def is_allowed(self, kind: ProviderKind) -> bool:
        return self.reason_to_block(kind) is None

    def snapshot(self) -> list[dict]:
        result = []
        for profile in self._profiles.values():
            data = profile.safe_dict()
            used: Optional[int] = None
            usage_failed = False
            if profile.daily_limit > 0:
                try:
                    used = max(0, int(self._count_usage(profile.kind.value)))
                except Exception as exc:  # banco indisponível → não arrisca cobrança
                    usage_failed = True
                    logger.error(
                        "ai.cost_guard.usage_unavailable provider=%s error=%s",
                        profile.kind.value,
                        type(exc).__name__,
                    )
            reason = self.reason_for_profile(profile, used=used, usage_failed=usage_failed)
            data["eligible"] = reason is None
            data["block_reason"] = reason
            if profile.daily_limit > 0 and used is not None:
                data["daily_used"] = used
                data["daily_remaining"] = max(0, int(profile.daily_limit) - used)
            else:
                data["daily_used"] = None
                data["daily_remaining"] = None
            result.append(data)
        return sorted(result, key=lambda item: (item["priority"], item["provider"]))
