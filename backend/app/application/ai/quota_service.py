"""Cotas, limite de concorrência e circuit breaker do GasFlow AI.

Orçamento de IA = US$ 0. As cotas internas são deliberadamente menores que as
cotas gratuitas do provedor (a política inicial usa 40/dia global e 10/dia por
usuário) para sobrar margem para testes e para falhas que também consomem a
cota externa.

Garantias desta camada:

* uma requisição só sai depois de RESERVAR cota (insere um evento
  ``reserved``; se o processo morrer no meio, o evento continua contando);
* tentativas malsucedidas também contam (o provedor as consome);
* o limite de requisições por minuto é conferido no banco, então vale entre
  workers;
* o limite de chamadas simultâneas é por processo (semântica documentada);
* após N falhas consecutivas o circuit breaker abre e a IA degrada sem
  tentar novas chamadas até o cooldown terminar.
"""

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

logger = logging.getLogger("gasflow.ai.quota")


class AIQuotaExceeded(Exception):
    """Requisição recusada pela política de cota/disponibilidade."""

    def __init__(self, code: str, message: str, retry_after: Optional[int] = None):
        self.code = code
        self.message = message
        self.retry_after = retry_after
        super().__init__(message)


@dataclass(frozen=True)
class Reservation:
    """Cota reservada para uma tentativa de chamada ao provedor."""

    event_id: int
    user_id: str
    tenant_id: str
    module: Optional[str]
    created_at: datetime


@dataclass(frozen=True)
class QuotaLimits:
    global_daily: int
    user_daily: int
    rpm: int
    max_concurrent: int
    failure_threshold: int
    cooldown_seconds: int

    @classmethod
    def from_settings(cls) -> "QuotaLimits":
        from app.core.config import settings

        return cls(
            global_daily=int(settings.ai_global_daily_limit),
            user_daily=int(settings.ai_user_daily_limit),
            rpm=int(settings.ai_global_rpm_limit),
            max_concurrent=int(settings.ai_max_concurrent_requests),
            failure_threshold=int(settings.ai_circuit_failure_threshold),
            cooldown_seconds=int(settings.ai_circuit_cooldown_seconds),
        )


# ── Estado de processo (semântica: por worker) ─────────────────
_lock = threading.Lock()
_semaphore: Optional[threading.BoundedSemaphore] = None
_semaphore_limit: int = 0
_circuit: Dict[str, Any] = {
    "consecutive_failures": 0,
    "open_until": 0.0,
    "last_error": None,
}


def _get_semaphore(limit: int) -> threading.BoundedSemaphore:
    global _semaphore, _semaphore_limit
    with _lock:
        if _semaphore is None or _semaphore_limit != limit:
            _semaphore = threading.BoundedSemaphore(max(1, limit))
            _semaphore_limit = limit
        return _semaphore


def reset_runtime_state() -> None:
    """Limpa estado em memória (usado em testes e ao mudar configuração)."""
    global _semaphore, _semaphore_limit
    with _lock:
        _semaphore = None
        _semaphore_limit = 0
        _circuit["consecutive_failures"] = 0
        _circuit["open_until"] = 0.0
        _circuit["last_error"] = None


def circuit_snapshot() -> Dict[str, Any]:
    with _lock:
        remaining = max(0.0, _circuit["open_until"] - time.monotonic())
        return {
            "open": remaining > 0,
            "consecutive_failures": int(_circuit["consecutive_failures"]),
            "cooldown_remaining_seconds": round(remaining, 1),
            "last_error": _circuit["last_error"],
        }


def _circuit_is_open() -> bool:
    with _lock:
        return _circuit["open_until"] > time.monotonic()


def _record_failure(error_code: str, limits: QuotaLimits) -> None:
    with _lock:
        _circuit["consecutive_failures"] += 1
        _circuit["last_error"] = error_code
        if _circuit["consecutive_failures"] >= max(1, limits.failure_threshold):
            _circuit["open_until"] = time.monotonic() + max(1, limits.cooldown_seconds)
            logger.warning(
                "ai.circuit_open failures=%s cooldown_s=%s last_error=%s",
                _circuit["consecutive_failures"],
                limits.cooldown_seconds,
                error_code,
            )


def _record_success() -> None:
    with _lock:
        _circuit["consecutive_failures"] = 0
        _circuit["open_until"] = 0.0
        _circuit["last_error"] = None


class AIQuotaService:
    """Reserva/registra consumo de IA e aplica os limites gratuitos."""

    def __init__(
        self,
        session_factory: Optional[Callable[[], Session]] = None,
        limits: Optional[QuotaLimits] = None,
    ) -> None:
        self._session_factory = session_factory or _default_session_factory
        self.limits = limits or QuotaLimits.from_settings()

    # ── helpers ──────────────────────────────────────────
    def _session(self) -> Session:
        return self._session_factory()

    @staticmethod
    def _day_start(now: Optional[datetime] = None) -> datetime:
        current = now or datetime.utcnow()
        return current.replace(hour=0, minute=0, second=0, microsecond=0)

    # ── reserva ──────────────────────────────────────────
    def reserve(
        self,
        *,
        user_id: str,
        tenant_id: str,
        module: Optional[str] = None,
        provider: str = "openrouter",
    ) -> Reservation:
        from app.infrastructure.ai.models import AIUsageEventModel

        if _circuit_is_open():
            snapshot = circuit_snapshot()
            raise AIQuotaExceeded(
                "AI_CIRCUIT_OPEN",
                "IA temporariamente indisponível após falhas consecutivas.",
                retry_after=int(snapshot["cooldown_remaining_seconds"]) or 1,
            )

        now = datetime.utcnow()
        day_start = self._day_start(now)
        minute_start = now - timedelta(minutes=1)

        db = self._session()
        try:
            base = db.query(func.count(AIUsageEventModel.id)).filter(AIUsageEventModel.created_at >= day_start)
            global_count = int(base.scalar() or 0)
            if global_count >= self.limits.global_daily:
                raise AIQuotaExceeded(
                    "AI_QUOTA_EXCEEDED",
                    "Limite diário de uso da IA atingido. Tente novamente amanhã.",
                )

            user_count = int(
                db.query(func.count(AIUsageEventModel.id))
                .filter(
                    AIUsageEventModel.created_at >= day_start,
                    AIUsageEventModel.user_id == user_id,
                )
                .scalar()
                or 0
            )
            if user_count >= self.limits.user_daily:
                raise AIQuotaExceeded(
                    "AI_USER_QUOTA_EXCEEDED",
                    "Limite diário de uso da IA para este usuário atingido.",
                )

            rpm_count = int(
                db.query(func.count(AIUsageEventModel.id)).filter(AIUsageEventModel.created_at >= minute_start).scalar()
                or 0
            )
            if rpm_count >= self.limits.rpm:
                raise AIQuotaExceeded(
                    "AI_RATE_LIMITED",
                    "Muitas solicitações de IA em pouco tempo. Aguarde um instante.",
                    retry_after=60,
                )

            event = AIUsageEventModel(
                tenant_id=tenant_id,
                user_id=user_id,
                module=module,
                status="reserved",
                provider=provider,
                created_at=now,
            )
            db.add(event)
            db.commit()
            event_id = int(event.id)
        except AIQuotaExceeded:
            db.rollback()
            raise
        except Exception as exc:  # banco indisponível: fail-closed
            db.rollback()
            logger.error("ai.quota.reserve_failed error=%s", type(exc).__name__)
            raise AIQuotaExceeded(
                "AI_QUOTA_UNAVAILABLE",
                "Não foi possível verificar a cota de IA agora. O restante do sistema segue funcionando.",
            ) from exc
        finally:
            db.close()

        semaphore = _get_semaphore(self.limits.max_concurrent)
        if not semaphore.acquire(blocking=False):
            self._mark_event(event_id, status="rejected", error_code="AI_BUSY")
            raise AIQuotaExceeded("AI_BUSY", "A IA está processando outras solicitações. Tente novamente.")

        return Reservation(
            event_id=event_id,
            user_id=user_id,
            tenant_id=tenant_id,
            module=module,
            created_at=now,
        )

    def release(self, _reservation: Optional[Reservation] = None) -> None:
        """Libera o slot de concorrência (idempotente por segurança)."""
        global _semaphore
        with _lock:
            semaphore = _semaphore
        if semaphore is None:
            return
        try:
            semaphore.release()
        except ValueError:  # pragma: no cover — release a mais não deve explodir
            pass

    # ── registro ─────────────────────────────────────────
    def _mark_event(self, event_id: int, *, status: str, error_code: Optional[str] = None) -> None:
        from app.infrastructure.ai.models import AIUsageEventModel

        db = self._session()
        try:
            event = db.get(AIUsageEventModel, event_id)
            if event is None:
                return
            event.status = status
            event.error_code = error_code
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("ai.usage.mark_failed event=%s", event_id, exc_info=True)
        finally:
            db.close()

    def record(
        self,
        reservation: Reservation,
        *,
        requested_model: str,
        response_model: Optional[str] = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: Optional[int] = None,
        status: str = "success",
        error_code: Optional[str] = None,
        task_kind: Optional[str] = None,
        redacted_kinds: Optional[List[str]] = None,
    ) -> None:
        """Grava o resultado da tentativa e alimenta o circuit breaker."""
        from app.infrastructure.ai.models import AIUsageEventModel

        db = self._session()
        try:
            event = db.get(AIUsageEventModel, reservation.event_id)
            if event is not None:
                event.requested_model = requested_model
                event.response_model = response_model
                event.input_tokens = max(0, int(input_tokens or 0))
                event.output_tokens = max(0, int(output_tokens or 0))
                event.latency_ms = int(latency_ms) if latency_ms is not None else None
                event.status = status
                event.error_code = error_code
                event.task_kind = task_kind
                event.redacted_kinds = ",".join(redacted_kinds or [])[:200] or None
                if reservation.module and not event.module:
                    event.module = reservation.module
                db.commit()
        except Exception:
            db.rollback()
            logger.warning("ai.usage.record_failed event=%s", reservation.event_id, exc_info=True)
        finally:
            db.close()

        if status == "success":
            _record_success()
        elif status in ("error", "blocked"):
            _record_failure(error_code or "AI_ERROR", self.limits)

    def record_blocked(
        self,
        *,
        user_id: str,
        tenant_id: str,
        module: Optional[str],
        model_id: str,
        error_code: str,
        provider: str = "openrouter",
    ) -> None:
        """Registra bloqueio anterior a qualquer chamada externa.

        Não consome a cota diária do provedor (nada saiu), mas fica auditável
        para o painel administrativo e alimenta o circuit breaker apenas em
        falhas do provedor — bloqueio de privacidade não é falha de rede.
        """
        from app.infrastructure.ai.models import AIUsageEventModel

        db = self._session()
        try:
            db.add(
                AIUsageEventModel(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    module=module,
                    requested_model=model_id,
                    provider=provider,
                    status="blocked",
                    error_code=error_code,
                    created_at=datetime.utcnow(),
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("ai.usage.blocked_record_failed", exc_info=True)
        finally:
            db.close()

    # ── leitura ──────────────────────────────────────────
    def snapshot(
        self,
        *,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> Dict[str, object]:
        """Resumo do dia (global, opcionalmente por tenant/usuário)."""
        from app.infrastructure.ai.models import AIUsageEventModel

        day_start = self._day_start()
        db = self._session()
        try:
            base = db.query(AIUsageEventModel).filter(AIUsageEventModel.created_at >= day_start)
            if tenant_id:
                base = base.filter(AIUsageEventModel.tenant_id == tenant_id)
            if user_id:
                base = base.filter(AIUsageEventModel.user_id == user_id)
            if provider:
                base = base.filter(AIUsageEventModel.provider == provider)
            events = base.all()

            total = len(events)
            succeeded = sum(1 for e in events if e.status == "success")
            failed = sum(1 for e in events if e.status in ("error", "blocked", "rejected"))
            input_tokens = sum(e.input_tokens or 0 for e in events)
            output_tokens = sum(e.output_tokens or 0 for e in events)

            per_model: Dict[str, int] = {}
            for event in events:
                if event.requested_model:
                    per_model[event.requested_model] = per_model.get(event.requested_model, 0) + 1

            # Cota global do dia (sem filtro de usuário/provedor) para o painel
            # administrativo mostrar usado/restante sem expor conteúdo.
            global_query = db.query(func.count(AIUsageEventModel.id)).filter(
                AIUsageEventModel.created_at >= day_start
            )
            if tenant_id:
                global_query = global_query.filter(AIUsageEventModel.tenant_id == tenant_id)
            global_used = int(global_query.scalar() or 0)
            user_used = total if user_id else None
            daily_limit = self.limits.user_daily if user_id else self.limits.global_daily

            return {
                "date": day_start.date().isoformat(),
                "total_attempts": total,
                "succeeded": succeeded,
                "failed": failed,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "per_model": per_model,
                "daily_used": total,
                "daily_limit": daily_limit,
                "daily_remaining": max(0, int(daily_limit) - total),
                "global_used": global_used,
                "global_remaining": max(0, int(self.limits.global_daily) - global_used),
                "user_used": user_used,
                "user_remaining": (
                    max(0, int(self.limits.user_daily) - user_used) if user_used is not None else None
                ),
                "limits": {
                    "global_daily": self.limits.global_daily,
                    "user_daily": self.limits.user_daily,
                    "rpm": self.limits.rpm,
                    "max_concurrent": self.limits.max_concurrent,
                },
                "circuit": circuit_snapshot(),
            }
        finally:
            db.close()


def _default_session_factory() -> Session:
    from app.infrastructure.database.connection import SessionLocal

    return SessionLocal()
