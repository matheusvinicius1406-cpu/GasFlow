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

        if idempotency_key:
            previous = self._find_by_idempotency(idempotency_key)
            if previous is not None:
                return ToolExecutionResult(
                    success=previous.status == "success",
                    tool=name,
                    status="duplicate",
                    risk_level=int(spec.risk_level),
                    message=previous.result_summary or "execução já realizada",
                    duplicate=True,
                    execution_id=previous.id,
                )

        approval_response = self._approval_gate(
            identity, spec, arguments, conversation_id, approval_id, idempotency_key
        )
        if approval_response is not None:
            return approval_response

        return self._invoke(identity, spec, arguments, approval_id, idempotency_key)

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
            self.actions.validate_for_execution(approval_id, identity=identity, spec=spec, arguments=arguments)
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
    ) -> ToolExecutionResult:
        handler = self.registry.handlers().get(spec.handler_key)
        if handler is None:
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
            )

        latency = int((time.monotonic() - started) * 1000)
        summary = _summarize_data(data)
        execution_id = self._record(identity, spec, arguments, "success", None, idempotency_key, latency, data)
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
    ) -> ToolExecutionResult:
        latency = int((time.monotonic() - started) * 1000)
        status = "timeout" if error_code == "AI_TOOL_TIMEOUT" else "error"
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

    def _find_by_idempotency(self, key: str):
        from app.infrastructure.ai.models import AIToolExecutionModel

        db = self._session_factory()
        try:
            return db.query(AIToolExecutionModel).filter(AIToolExecutionModel.idempotency_key == key).first()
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
    ) -> Optional[int]:
        from app.infrastructure.ai.models import AIToolExecutionModel

        db = self._session_factory()
        try:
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
