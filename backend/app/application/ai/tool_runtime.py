"""Runtime de execução das ferramentas de IA.

Cada handler recebe um ``ToolRuntime`` com a identidade já autenticada e uma
fábrica de sessão própria. Isso permite:

* escopo de tenant em toda consulta (o handler nunca escolhe o tenant);
* executar o handler em uma thread separada para aplicar timeout sem
  compartilhar a sessão SQLAlchemy do request;
* testes com SQLite em memória sem tocar no banco de desenvolvimento.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator, Optional

from sqlalchemy.orm import Session


class ToolExecutionError(Exception):
    """Erro de domínio de uma ferramenta (mensagem segura para o usuário)."""

    def __init__(self, code: str, message: str = ""):
        self.code = code
        self.message = message or code
        super().__init__(f"{code}:{self.message}")


@dataclass(frozen=True)
class ToolIdentity:
    """Identidade derivada do token no servidor — nunca do modelo/cliente."""

    user_id: str
    tenant_id: str
    role: str
    permissions: frozenset[str]
    module: Optional[str] = None
    conversation_id: Optional[str] = None


class ToolRuntime:
    def __init__(self, identity: ToolIdentity, session_factory: Callable[[], Session]) -> None:
        self.identity = identity
        self._session_factory = session_factory

    @property
    def tenant_id(self) -> str:
        return self.identity.tenant_id

    @contextmanager
    def session(self) -> Iterator[Session]:
        db = self._session_factory()
        try:
            yield db
        finally:
            db.close()
