"""Contexto por requisição para cotas e auditoria da IA.

O engine/provider é um singleton por processo (evita reconstruir o registry de
ferramentas a cada request), mas a cota é POR USUÁRIO. Este ContextVar leva a
identidade autenticada até o provider sem colocá-la no prompt nem aceitá-la do
cliente.

Em endpoints síncronos do FastAPI, ``anyio.to_thread`` copia o contexto, então
o valor definido na rota chega ao provider.
"""

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class AIRequestContext:
    user_id: str = "system"
    tenant_id: str = "default"
    module: Optional[str] = None


_current: ContextVar[AIRequestContext] = ContextVar(
    "gasflow_ai_request_context",
    default=AIRequestContext(),
)


def bind_request_context(*, user_id: str, tenant_id: str, module: Optional[str] = None) -> AIRequestContext:
    ctx = AIRequestContext(user_id=user_id or "system", tenant_id=tenant_id or "default", module=module)
    _current.set(ctx)
    return ctx


def current_request_context() -> AIRequestContext:
    return _current.get()


def reset_request_context() -> None:
    _current.set(AIRequestContext())
