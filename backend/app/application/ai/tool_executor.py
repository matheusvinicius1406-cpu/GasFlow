"""AIToolExecutor — única porta de execução das ferramentas de IA.

Ordem de verificação (nunca reordenar):

1. a ferramenta existe no registro (allowlist);
2. o usuário tem `ai.use` e a permissão de domínio da ferramenta;
3. o papel está entre os papéis permitidos;
4. os argumentos obedecem ao schema;
5. o limite de chamadas por hora não foi excedido;
6. operações de risco >= 2 exigem aprovação humana válida (mesma ferramenta,
   mesmos argumentos, mesmo dono, dentro do prazo);
7. só então o handler é executado, com timeout;
8. o resultado e a auditoria são gravados no banco.

O executor não aceita SQL, comando de sistema, caminho de arquivo nem nome de
função arbitrário: `handler_key` vem de um dicionário fechado.
"""

import concurrent.futures
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Optional

from sqlalchemy.orm import Session

from app.application.ai.action_service import (
    AIActionApprovalService,
    ActionError,
    arguments_hash,
)
from app.application.ai.privacy_guard import AIPrivacyGuard
from app.application.ai.tool_registry import AIToolRegistry, ToolRegistryError
from app.application.ai.tool_runtime import ToolExecutionError, ToolIdentity, ToolRuntime
from app.domain.ai.tool_policy import has_permission

logger = logging.getLogger("gasflow.ai.tools")


@dataclass
class ToolExecutionResult:
    success: bool
    tool: str
    status: str
    risk_level: int
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    message: str = ""
    approval_id: Optional[str] = None
    duplicate: bool = False
    latency_ms: Optional[int] = None
    execution_id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "tool": self.tool,
            "status": self.status,
            "risk_level": self.risk_level,
            "data": self.data,
            "error": self.error,
            "message": self.message,
            "approval_id": self.approval_id,
            "duplicate": self.duplicate,
            "latency_ms": self.latency_ms,
            "execution_id": self.execution_id,
        }


class AIToolExecutor:
    def __init__(
        self,
        *,
        registry: Optional[AIToolRegistry] = None,
        session_factory: Optional[Callable[[], Session]] = None,
        actions: Optional[AIActionApprovalService] = None,
        privacy: Optional[AIPrivacyGuard] = None,
    ) -> None:
        self.registry = registry or AIToolRegistry()
        self._session_factory = session_factory or _default_session_factory
        self.actions = actions or AIActionApprovalService(self._session_factory, registry=self.registry)
        self.privacy = privacy or AIPrivacyGuard()

    # ── execução ─────────────────────────────────────────
    def execute(
        self,
        identity: ToolIdentity,
        name: str,
        arguments: Optional[Dict[str, Any]] = None,
        *,
        conversation_id: Optional[str] = None,
        approval_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> ToolExecutionResult:
        arguments = arguments or {}
        try:
            spec = self.registry.get(name)
        except ToolRegistryError as exc:
            return self._fail(name, 0, exc.code, exc.message)

        denied = self._authorization_error(identity, spec)
        if denied is not None:
            return denied

        errors = self.registry.validate_arguments(name, arguments)
        if errors:
            return self._fail(name, int(spec.risk_level), "AI_INVALID_ARGUMENTS", "; ".join(errors))

        if self._hourly_calls(identity, name) >= spec.max_calls_per_hour:
            return self._fail(name, int(spec.risk_level), "AI_TOOL_RATE_LIMITED", "limite por hora excedido")

        claim_id: Optional[int] = None
        if idempotency_key:
            duplicate, claim_id = self._claim_idempotency(identity, spec, arguments, idempotency_key)
            if duplicate is not None:
                return duplicate

        approval_response = self._approval_gate(
            identity, spec, arguments, conversation_id, approval_id, idempotency_key
        )
        if approval_response is not None:
            if claim_id is not None:
                self._release_claim(
                    claim_id,
                    status=approval_response.status,
                    error_code=approval_response.error,
                )
            return approval_response

        return self._invoke(identity, spec, arguments, approval_id, idempotency_key, claim_id=claim_id)

    # ── autorização ─────────────────────────────────────
    def _authorization_error(self, identity: ToolIdentity, spec) -> Optional[ToolExecutionResult]:
        risk = int(spec.risk_level)
        if not has_permission(set(identity.permissions), identity.role, "ai.use"):
            return self._fail(spec.name, risk, "AI_PERMISSION_DENIED", "permissão ai.use ausente")
        if spec.permission and not has_permission(set(identity.permissions), identity.role, spec.permission):
            return self._fail(spec.name, risk, "AI_PERMISSION_DENIED", f"permissão {spec.permission} ausente")
        if identity.role.upper() not in {r.upper() for r in spec.allowed_roles}:
            return self._fail(
                spec.name,
                risk,
                "AI_ROLE_NOT_ALLOWED",
                f"papel {identity.role} não pode usar esta ferramenta",
            )
        return None

    def _approval_gate(
        self,
        identity: ToolIdentity,
        spec,
        arguments: Dict[str, Any],
        conversation_id: Optional[str],
        approval_id: Optional[str],
        idempotency_key: Optional[str],
    ) -> Optional[ToolExecutionResult]:
        if spec.risk_level.value < 2:
            return None
        if not approval_id:
            action = self.actions.propose(
                identity=identity,
                spec=spec,
                arguments=arguments,
                conversation_id=conversation_id,
                idempotency_key=idempotency_key,
                sanitizer=lambda text: self.privacy.redact(text)[0],
            )
            return ToolExecutionResult(
                success=False,
                tool=spec.name,
                status="pending_approval",
                risk_level=int(spec.risk_level),
                approval_id=action.id,
                message="Ação proposta. Exige aprovação humana antes de executar.",
            )
        try:
            self.actions.validate_for_execution(
                approval_id,
                identity=identity,
                spec=spec,
                arguments=arguments,
                conversation_id=conversation_id,
            )
        except ActionError as exc:
            return self._fail(spec.name, int(spec.risk_level), exc.code, exc.message)
        return None

    # ── execução com timeout ────────────────────────────
    def _invoke(
        self,
        identity: ToolIdentity,
        spec,
        arguments: Dict[str, Any],
        approval_id: Optional[str],
        idempotency_key: Optional[str],
        *,
        claim_id: Optional[int] = None,
    ) -> ToolExecutionResult:
        handler = self.registry.handlers().get(spec.handler_key)
        if handler is None:
            if claim_id is not None:
                self._release_claim(claim_id, status="denied", error_code="AI_TOOL_NOT_WIRED")
            return self._fail(spec.name, int(spec.risk_level), "AI_TOOL_NOT_WIRED", "handler não implementado")

        runtime = ToolRuntime(identity, self._session_factory)
        started = time.monotonic()
        try:
            data = self._run_with_timeout(handler, runtime, arguments, spec.timeout_seconds)
        except concurrent.futures.TimeoutError:
            return self._invoke_failed(
                identity,
                spec,
                arguments,
                approval_id,
                idempotency_key,
                started,
                "AI_TOOL_TIMEOUT",
                "A ferramenta excedeu o tempo limite.",
                claim_id=claim_id,
            )
        except ToolExecutionError as exc:
            return self._invoke_failed(
                identity,
                spec,
                arguments,
                approval_id,
                idempotency_key,
                started,
                exc.code,
                exc.message,
                claim_id=claim_id,
            )
        except Exception:  # noqa: BLE001 — erro de domínio vira resultado seguro
            logger.warning("ai.tool_failed tool=%s", spec.name, exc_info=True)
            return self._invoke_failed(
                identity,
                spec,
                arguments,
                approval_id,
                idempotency_key,
                started,
                "AI_TOOL_ERROR",
                "Não foi possível concluir a consulta.",
                claim_id=claim_id,
            )

        latency = int((time.monotonic() - started) * 1000)
        summary = _summarize_data(data)
        execution_id = self._record(
            identity, spec, arguments, "success", None, idempotency_key, latency, data, existing_id=claim_id
        )
        if spec.risk_level.value >= 2 and approval_id:
            self.actions.mark_executed(approval_id, summary=summary)

        return ToolExecutionResult(
            success=True,
            tool=spec.name,
            status="success",
            risk_level=int(spec.risk_level),
            data=data,
            message="Consulta concluída." if spec.risk_level.value == 0 else "Proposta preparada.",
            latency_ms=latency,
            execution_id=execution_id,
        )

    def _invoke_failed(
        self,
        identity: ToolIdentity,
        spec,
        arguments: Dict[str, Any],
        approval_id: Optional[str],
        idempotency_key: Optional[str],
        started: float,
        error_code: str,
        message: str,
        *,
        claim_id: Optional[int] = None,
    ) -> ToolExecutionResult:
        latency = int((time.monotonic() - started) * 1000)
        status = "timeout" if error_code == "AI_TOOL_TIMEOUT" else "error"
        if claim_id is not None:
            # Falha comum libera a chave. Timeout de operação crítica mantém a
            # chave presa: o handler pode ter concluído em background e não é
            # seguro repetizar automaticamente.
            keep_key = status == "timeout" and int(spec.risk_level) >= 2
            self._release_claim(
                claim_id,
                status=status,
                error_code=error_code,
                latency_ms=latency,
                release_key=not keep_key,
            )
        else:
            self._record(identity, spec, arguments, status, error_code, idempotency_key, latency)
        if spec.risk_level.value >= 2 and approval_id:
            self.actions.mark_failed(approval_id, error_code=error_code)
        return ToolExecutionResult(
            success=False,
            tool=spec.name,
            status="error",
            risk_level=int(spec.risk_level),
            error=error_code,
            message=message,
            latency_ms=latency,
        )

    # ── interno ──────────────────────────────────────────
    @staticmethod
    def _run_with_timeout(handler, runtime, arguments, timeout_seconds):
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-tool")
        future = executor.submit(handler, runtime, arguments)
        try:
            return future.result(timeout=timeout_seconds)
        finally:
            # Não bloqueia o request se o handler estourar o prazo; a thread
            # remanescente só conclui uma leitura e não grava nada.
            executor.shutdown(wait=False, cancel_futures=True)

    def _hourly_calls(self, identity: ToolIdentity, tool: str) -> int:
        from app.infrastructure.ai.models import AIToolExecutionModel

        since = datetime.utcnow() - timedelta(hours=1)
        db = self._session_factory()
        try:
            return (
                db.query(AIToolExecutionModel)
                .filter(
                    AIToolExecutionModel.tenant_id == identity.tenant_id,
                    AIToolExecutionModel.user_id == identity.user_id,
                    AIToolExecutionModel.tool_name == tool,
                    AIToolExecutionModel.created_at >= since,
                )
                .count()
            )
        finally:
            db.close()

    def _claim_idempotency(
        self,
        identity: ToolIdentity,
        spec,
        arguments: Dict[str, Any],
        key: str,
    ) -> tuple[Optional[ToolExecutionResult], Optional[int]]:
        """Reserva atômica da chave de idempotência antes de executar.

        A restrição UNIQUE no banco decide a corrida entre requisições
        concorrentes. Falhas anteriores que liberaram a chave permitem
        retentativa. Reservas ``in_progress`` abandonadas por encerramento
        inesperado do processo são recuperadas após o prazo do timeout, exceto
        quando existe ação crítica já iniciada/concluída (exige reconciliação).
        """
        from sqlalchemy.exc import IntegrityError

        from app.infrastructure.ai.models import AIActionModel, AIToolExecutionModel

        risk = int(spec.risk_level)
        db = self._session_factory()
        try:
            existing = (
                db.query(AIToolExecutionModel)
                .filter(
                    AIToolExecutionModel.tenant_id == identity.tenant_id,
                    AIToolExecutionModel.idempotency_key == key,
                )
                .first()
            )
            if existing is not None:
                stale_after = float(getattr(spec, "timeout_seconds", 20.0) or 20.0) + 60.0
                age = (datetime.utcnow() - existing.created_at).total_seconds() if existing.created_at else 0.0
                stale_in_progress = existing.status == "in_progress" and age > stale_after
                if stale_in_progress:
                    action = (
                        db.query(AIActionModel)
                        .filter(
                            AIActionModel.tenant_id == identity.tenant_id,
                            AIActionModel.idempotency_key == key,
                            AIActionModel.status.in_(("EXECUTING", "EXECUTED", "FAILED")),
                        )
                        .first()
                    )
                    if action is not None:
                        # O efeito de negócio pode ter acontecido. Não repetir
                        # automaticamente: exige reconciliação humana.
                        return (
                            ToolExecutionResult(
                                success=False,
                                tool=spec.name,
                                status="denied",
                                risk_level=risk,
                                error="AI_EXECUTION_REQUIRES_RECONCILIATION",
                                message="Execução anterior precisa de reconciliação; não será repetida automaticamente.",
                                duplicate=True,
                                execution_id=existing.id,
                            ),
                            None,
                        )
                    existing.status = "abandoned"
                    existing.error_code = "STALE_IN_PROGRESS_RECOVERED"
                    existing.idempotency_key = None
                    db.commit()
                    existing = None
                elif existing.status == "in_progress":
                    return (
                        ToolExecutionResult(
                            success=False,
                            tool=spec.name,
                            status="duplicate",
                            risk_level=risk,
                            message="execução em andamento",
                            duplicate=True,
                            execution_id=existing.id,
                        ),
                        None,
                    )
                elif existing.status in ("error", "failed", "denied"):
                    db.delete(existing)
                    db.commit()
                    existing = None
                else:
                    return (
                        ToolExecutionResult(
                            success=existing.status == "success",
                            tool=spec.name,
                            status="duplicate",
                            risk_level=risk,
                            message=existing.result_summary or "execução já realizada",
                            duplicate=True,
                            execution_id=existing.id,
                        ),
                        None,
                    )
            if existing is not None:
                return (
                    ToolExecutionResult(
                        success=False,
                        tool=spec.name,
                        status="duplicate",
                        risk_level=risk,
                        message="execução em andamento",
                        duplicate=True,
                        execution_id=existing.id,
                    ),
                    None,
                )
            model = AIToolExecutionModel(
                tenant_id=identity.tenant_id,
                user_id=identity.user_id,
                conversation_id=identity.conversation_id,
                tool_name=spec.name,
                category=spec.category.value,
                risk_level=risk,
                status="in_progress",
                arguments_hash=arguments_hash(arguments),
                idempotency_key=key,
                created_at=datetime.utcnow(),
            )
            db.add(model)
            db.commit()
            db.refresh(model)
            return None, int(model.id)
        except IntegrityError:
            db.rollback()
            existing = (
                db.query(AIToolExecutionModel)
                .filter(
                    AIToolExecutionModel.tenant_id == identity.tenant_id,
                    AIToolExecutionModel.idempotency_key == key,
                )
                .first()
            )
            if existing is not None:
                return (
                    ToolExecutionResult(
                        success=existing.status == "success",
                        tool=spec.name,
                        status="duplicate",
                        risk_level=risk,
                        message=existing.result_summary or "execução já em andamento",
                        duplicate=True,
                        execution_id=existing.id,
                    ),
                    None,
                )
            return (
                ToolExecutionResult(
                    success=False,
                    tool=spec.name,
                    status="denied",
                    risk_level=risk,
                    error="AI_IDEMPOTENCY_CONFLICT",
                    message="Conflito de chave de idempotência.",
                ),
                None,
            )
        except Exception:  # noqa: BLE001 — fail-closed
            db.rollback()
            logger.warning("ai.idempotency_claim_failed tool=%s", spec.name, exc_info=True)
            return (
                ToolExecutionResult(
                    success=False,
                    tool=spec.name,
                    status="denied",
                    risk_level=risk,
                    error="AI_IDEMPOTENCY_UNAVAILABLE",
                    message="Não foi possível reservar a chave de idempotência.",
                ),
                None,
            )
        finally:
            db.close()

    def _release_claim(
        self,
        claim_id: int,
        *,
        status: str,
        error_code: Optional[str] = None,
        latency_ms: Optional[int] = None,
        release_key: bool = True,
    ) -> None:
        from app.infrastructure.ai.models import AIToolExecutionModel

        db = self._session_factory()
        try:
            model = db.get(AIToolExecutionModel, claim_id)
            if model is not None:
                model.status = status
                model.error_code = error_code[:80] if error_code else None
                if latency_ms is not None:
                    model.latency_ms = latency_ms
                if release_key:
                    # Libera a chave única para uma retentativa legítima.
                    model.idempotency_key = None
                db.commit()
        except Exception:  # noqa: BLE001 — auditoria não derruba a resposta
            db.rollback()
            logger.warning("ai.idempotency_release_failed claim=%s", claim_id, exc_info=True)
        finally:
            db.close()

    def _record(
        self,
        identity: ToolIdentity,
        spec,
        arguments: Dict[str, Any],
        status: str,
        error_code: Optional[str],
        idempotency_key: Optional[str],
        latency_ms: int,
        data: Optional[Dict[str, Any]] = None,
        *,
        existing_id: Optional[int] = None,
    ) -> Optional[int]:
        from app.infrastructure.ai.models import AIToolExecutionModel

        db = self._session_factory()
        try:
            if existing_id is not None:
                claimed = db.get(AIToolExecutionModel, existing_id)
                if claimed is not None:
                    claimed.status = status
                    claimed.error_code = error_code
                    claimed.result_summary = _summarize_data(data) if data is not None else None
                    claimed.latency_ms = latency_ms
                    db.commit()
                    return int(claimed.id)
            model = AIToolExecutionModel(
                tenant_id=identity.tenant_id,
                user_id=identity.user_id,
                conversation_id=identity.conversation_id,
                tool_name=spec.name,
                category=spec.category.value,
                risk_level=int(spec.risk_level),
                status=status,
                arguments_hash=arguments_hash(arguments),
                result_summary=_summarize_data(data) if data is not None else None,
                error_code=error_code,
                latency_ms=latency_ms,
                idempotency_key=idempotency_key,
                created_at=datetime.utcnow(),
            )
            db.add(model)
            db.commit()
            db.refresh(model)
            return int(model.id)
        except Exception:
            db.rollback()
            logger.warning("ai.tool_record_failed tool=%s", spec.name, exc_info=True)
            return None
        finally:
            db.close()

    @staticmethod
    def _fail(tool: str, risk: int, code: str, message: str) -> ToolExecutionResult:
        return ToolExecutionResult(
            success=False,
            tool=tool,
            status="denied",
            risk_level=risk,
            error=code,
            message=message,
        )


def _summarize_data(data: Any) -> str:
    """Resumo auditável sem copiar o conteúdo (que pode conter PII)."""
    if not isinstance(data, dict):
        return json.dumps({"type": type(data).__name__})
    summary: Dict[str, Any] = {"keys": sorted(data.keys())[:30]}
    for key in ("count", "total", "status", "period_days"):
        if key in data and isinstance(data[key], (int, float, str, bool)):
            summary[key] = data[key]
    items = data.get("items")
    if isinstance(items, list):
        summary["items"] = len(items)
    return json.dumps(summary, ensure_ascii=False)[:4000]


def _default_session_factory() -> Session:
    from app.infrastructure.database.connection import SessionLocal

    return SessionLocal()
