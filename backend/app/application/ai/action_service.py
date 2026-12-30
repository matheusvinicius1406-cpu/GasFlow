"""AIActionApprovalService — propostas de ação com aprovação humana.

Níveis de risco:
  0 consulta      → executa direto (o executor cuida)
  1 preparação    → devolve rascunho; não grava nada
  2 alteração     → exige aprovação humana explícita antes de executar
  3 sensível      → mesma trilha da 2 com revalidação reforçada (e, quando o
                    domínio exigir, dupla aprovação em fase futura)

O modelo nunca aprova a própria ação: aprovar é um endpoint autenticado de um
humano com permissão, e o aprovador fica registrado.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from app.application.ai.tool_runtime import ToolIdentity
from app.domain.ai.tool_policy import ToolSpec

DEFAULT_EXPIRATION_HOURS = 24


class ActionError(Exception):
    def __init__(self, code: str, message: str = "", status_code: int = 400):
        self.code = code
        self.message = message or code
        self.status_code = status_code
        super().__init__(f"{code}:{self.message}")


@dataclass
class ActionView:
    id: str
    tool_name: str
    risk_level: int
    status: str
    user_id: str
    created_at: Optional[str]
    expires_at: Optional[str]
    approved_by: Optional[str]
    result_summary: Optional[str]

    @classmethod
    def from_model(cls, model) -> "ActionView":
        return cls(
            id=model.id,
            tool_name=model.tool_name,
            risk_level=model.risk_level,
            status=model.status,
            user_id=model.user_id or "",
            created_at=model.created_at.isoformat() if model.created_at else None,
            expires_at=model.expires_at.isoformat() if model.expires_at else None,
            approved_by=model.approved_by,
            result_summary=model.result_summary,
        )


def arguments_hash(arguments: Dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _sanitize_for_storage(arguments: Dict[str, Any], sanitizer: Optional[Callable[[str], str]] = None) -> str:
    """Serializa argumentos para auditoria, com PII redigida quando possível."""
    payload = json.dumps(arguments, ensure_ascii=False, default=str)
    if sanitizer is not None:
        try:
            payload = sanitizer(payload)
        except Exception:  # pragma: no cover — sanitização nunca derruba a proposta
            payload = "{}"
    return payload[:8000]


class AIActionApprovalService:
    def __init__(self, session_factory: Callable[[], Session], registry=None) -> None:
        self._session_factory = session_factory
        # Opcional: quando presente, a aprovação revalida permissão e papel do
        # aprovador para a ferramenta específica.
        self._registry = registry

    # ── proposta ─────────────────────────────────────────
    def propose(
        self,
        *,
        identity: ToolIdentity,
        spec: ToolSpec,
        arguments: Dict[str, Any],
        conversation_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        sanitizer: Optional[Callable[[str], str]] = None,
        expiration_hours: int = DEFAULT_EXPIRATION_HOURS,
    ) -> ActionView:
        from app.infrastructure.ai.models import AIActionModel

        action_id = str(uuid.uuid4())
        now = datetime.utcnow()
        db = self._session_factory()
        try:
            if idempotency_key:
                existing = (
                    db.query(AIActionModel)
                    .filter(
                        AIActionModel.tenant_id == identity.tenant_id,
                        AIActionModel.idempotency_key == idempotency_key,
                        AIActionModel.status.in_(
                            ("PENDING_APPROVAL", "APPROVED", "EXECUTING", "EXECUTED")
                        ),
                    )
                    .order_by(AIActionModel.created_at.asc())
                    .first()
                )
                if existing is not None:
                    # Repetição não cria uma segunda proposta para o mesmo
                    # orçamento/chave de idempotência.
                    return ActionView.from_model(existing)
            model = AIActionModel(
                id=action_id,
                tenant_id=identity.tenant_id,
                user_id=identity.user_id,
                conversation_id=conversation_id,
                tool_name=spec.name,
                risk_level=int(spec.risk_level),
                status="PENDING_APPROVAL",
                arguments_json=_sanitize_for_storage(arguments, sanitizer),
                arguments_hash=arguments_hash(arguments),
                idempotency_key=idempotency_key,
                created_at=now,
                expires_at=now + timedelta(hours=expiration_hours),
            )
            db.add(model)
            db.commit()
            db.refresh(model)
            return ActionView.from_model(model)
        finally:
            db.close()

    # ── leitura ──────────────────────────────────────────
    def get(self, action_id: str, tenant_id: str) -> ActionView:
        from app.infrastructure.ai.models import AIActionModel

        db = self._session_factory()
        try:
            model = (
                db.query(AIActionModel)
                .filter(AIActionModel.id == action_id, AIActionModel.tenant_id == tenant_id)
                .first()
            )
            if model is None:
                raise ActionError("ACTION_NOT_FOUND", "Ação não encontrada", 404)
            self._expire_if_needed(db, model)
            return ActionView.from_model(model)
        finally:
            db.close()

    def list(
        self,
        *,
        tenant_id: str,
        user_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 50,
    ) -> List[ActionView]:
        from app.infrastructure.ai.models import AIActionModel

        db = self._session_factory()
        try:
            q = db.query(AIActionModel).filter(AIActionModel.tenant_id == tenant_id)
            if user_id:
                q = q.filter(AIActionModel.user_id == user_id)
            if status:
                q = q.filter(AIActionModel.status == status)
            models = q.order_by(AIActionModel.created_at.desc()).limit(min(limit, 100)).all()
            for model in models:
                self._expire_if_needed(db, model)
            return [ActionView.from_model(m) for m in models]
        finally:
            db.close()

    # ── decisão humana ───────────────────────────────────
    def approve(self, action_id: str, *, approver: ToolIdentity) -> ActionView:
        from app.infrastructure.ai.models import AIActionModel

        db = self._session_factory()
        try:
            model = db.get(AIActionModel, action_id)
            if model is None or model.tenant_id != approver.tenant_id:
                raise ActionError("ACTION_NOT_FOUND", "Ação não encontrada", 404)
            self._expire_if_needed(db, model)
            if model.status == "EXPIRED":
                raise ActionError("ACTION_EXPIRED", "Ação expirada; gere uma nova proposta", 409)
            if model.status != "PENDING_APPROVAL":
                raise ActionError("ACTION_NOT_PENDING", f"Ação está em {model.status}", 409)
            self._check_approver(model.tool_name, approver)

            model.status = "APPROVED"
            model.approved_by = approver.user_id
            model.approved_at = datetime.utcnow()
            db.commit()
            db.refresh(model)
            return ActionView.from_model(model)
        finally:
            db.close()

    def reject(self, action_id: str, *, rejecter: ToolIdentity, reason: str = "") -> ActionView:
        from app.infrastructure.ai.models import AIActionModel

        db = self._session_factory()
        try:
            model = db.get(AIActionModel, action_id)
            if model is None or model.tenant_id != rejecter.tenant_id:
                raise ActionError("ACTION_NOT_FOUND", "Ação não encontrada", 404)
            if model.status != "PENDING_APPROVAL":
                raise ActionError("ACTION_NOT_PENDING", f"Ação está em {model.status}", 409)
            model.status = "REJECTED"
            model.rejected_by = rejecter.user_id
            model.rejected_at = datetime.utcnow()
            model.error_code = (reason or "REJECTED_BY_HUMAN")[:80]
            db.commit()
            db.refresh(model)
            return ActionView.from_model(model)
        finally:
            db.close()

    # ── revalidação / desfecho ───────────────────────────
    def validate_for_execution(
        self,
        action_id: str,
        *,
        identity: ToolIdentity,
        spec: ToolSpec,
        arguments: Dict[str, Any],
        conversation_id: Optional[str] = None,
    ) -> None:
        from app.infrastructure.ai.models import AIActionModel

        db = self._session_factory()
        try:
            model = db.get(AIActionModel, action_id)
            if model is None or model.tenant_id != identity.tenant_id:
                raise ActionError("ACTION_NOT_FOUND", "Ação não encontrada", 404)
            self._expire_if_needed(db, model)
            if model.status == "EXPIRED":
                raise ActionError("ACTION_EXPIRED", "Ação expirada", 409)
            if model.status != "APPROVED":
                raise ActionError("ACTION_NOT_APPROVED", f"Ação está em {model.status}", 409)
            if model.tool_name != spec.name:
                raise ActionError("ACTION_TOOL_MISMATCH", "A ação aprovada é de outra ferramenta", 409)
            if model.arguments_hash != arguments_hash(arguments):
                raise ActionError("ACTION_ARGUMENTS_CHANGED", "Os argumentos mudaram após a aprovação", 409)
            if model.user_id and model.user_id != identity.user_id:
                raise ActionError("ACTION_OWNER_MISMATCH", "A ação pertence a outro usuário", 403)
            if model.conversation_id and model.conversation_id != conversation_id:
                raise ActionError(
                    "ACTION_CONVERSATION_MISMATCH",
                    "A ação aprovada pertence a outra conversa/sessão",
                    409,
                )
            # Consumo atômico: só uma execução pode passar de APPROVED para
            # EXECUTING. Repetição/replay ou execução concorrente perde a corrida.
            claimed = (
                db.query(AIActionModel)
                .filter(
                    AIActionModel.id == action_id,
                    AIActionModel.tenant_id == identity.tenant_id,
                    AIActionModel.status == "APPROVED",
                )
                .update({"status": "EXECUTING"}, synchronize_session=False)
            )
            if claimed != 1:
                db.rollback()
                raise ActionError("ACTION_NOT_APPROVED", "Ação já está em execução ou concluída", 409)
            db.commit()
        finally:
            db.close()

    def mark_executed(self, action_id: str, *, summary: str = "") -> None:
        from app.infrastructure.ai.models import AIActionModel

        db = self._session_factory()
        try:
            model = db.get(AIActionModel, action_id)
            if model is not None:
                model.status = "EXECUTED"
                model.executed_at = datetime.utcnow()
                model.result_summary = summary[:8000] or None
                db.commit()
        finally:
            db.close()

    def mark_failed(self, action_id: str, *, error_code: str) -> None:
        from app.infrastructure.ai.models import AIActionModel

        db = self._session_factory()
        try:
            model = db.get(AIActionModel, action_id)
            if model is not None:
                model.status = "FAILED"
                model.error_code = error_code[:80]
                db.commit()
        finally:
            db.close()

    # ── interno ──────────────────────────────────────────
    def _check_approver(self, tool_name: str, approver: ToolIdentity) -> None:
        if self._registry is None:
            return
        from app.domain.ai.tool_policy import has_permission

        try:
            spec = self._registry.get(tool_name)
        except Exception as exc:  # ferramenta removida do registro
            raise ActionError("ACTION_TOOL_UNKNOWN", "Ferramenta da ação não existe mais", 409) from exc
        if approver.role.upper() not in {r.upper() for r in spec.allowed_roles}:
            raise ActionError("ACTION_APPROVER_NOT_ALLOWED", "Papel sem autorização para aprovar", 403)
        if not has_permission(set(approver.permissions), approver.role, spec.permission):
            raise ActionError("ACTION_APPROVER_NOT_ALLOWED", "Permissão insuficiente para aprovar", 403)

    @staticmethod
    def _expire_if_needed(db: Session, model) -> None:
        if (
            model.status in ("PENDING_APPROVAL", "APPROVED")
            and model.expires_at is not None
            and model.expires_at < datetime.utcnow()
        ):
            model.status = "EXPIRED"
            db.commit()
