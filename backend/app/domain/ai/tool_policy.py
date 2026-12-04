"""Política de ferramentas do GasFlow AI (Fase 2).

O modelo nunca executa nada: ele SOLICITA uma ferramenta pelo nome. O backend
decide se a ferramenta existe, se o usuário pode usá-la, se exige confirmação e
como registrar a execução.

Este módulo é domínio puro (sem I/O): descreve categorias, níveis de risco e o
contrato de uma ferramenta registrada.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple


class ToolCategory(str, Enum):
    QUERY = "query"  # Nível 0 — leitura autorizada
    PREPARATION = "preparation"  # Nível 1 — propostas/rascunhos
    CONTROLLED_CHANGE = "controlled"  # Nível 2 — alteração reversível
    SENSITIVE = "sensitive"  # Nível 3 — operação sensível


class RiskLevel(int, Enum):
    READ = 0
    PREPARE = 1
    CONTROLLED = 2
    SENSITIVE = 3


@dataclass(frozen=True)
class ToolSpec:
    """Metadados que o executor usa para autorizar e registrar a execução."""

    name: str
    description: str
    category: ToolCategory
    permission: str
    allowed_roles: Tuple[str, ...]
    input_schema: Dict[str, Any]
    requires_confirmation: bool = False
    timeout_seconds: float = 10.0
    max_calls_per_hour: int = 120
    handler_key: str = ""
    # Rótulos apresentados ao usuário na proposta de ação.
    label: str = ""

    @property
    def risk_level(self) -> RiskLevel:
        return {
            ToolCategory.QUERY: RiskLevel.READ,
            ToolCategory.PREPARATION: RiskLevel.PREPARE,
            ToolCategory.CONTROLLED_CHANGE: RiskLevel.CONTROLLED,
            ToolCategory.SENSITIVE: RiskLevel.SENSITIVE,
        }[self.category]

    @property
    def is_write(self) -> bool:
        return self.category in (ToolCategory.CONTROLLED_CHANGE, ToolCategory.SENSITIVE)

    def __post_init__(self) -> None:
        if not self.handler_key:
            object.__setattr__(self, "handler_key", self.name)
        if not self.label:
            object.__setattr__(self, "label", self.description)

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category.value,
            "risk_level": int(self.risk_level),
            "permission": self.permission,
            "allowed_roles": list(self.allowed_roles),
            "requires_confirmation": self.requires_confirmation,
            "input_schema": self.input_schema,
        }


def has_permission(permissions: set[str], role: str, needed: str) -> bool:
    """Mesma semântica de `require_permission` (wildcard + bypass de ADMIN).

    Repetida aqui para o executor não depender da camada de apresentação.
    """
    if (role or "").upper() == "ADMIN":
        return True
    if not needed:
        return True
    for granted in permissions or set():
        if granted == needed or granted == "*":
            return True
        if granted.endswith(".*") and needed.startswith(granted[:-1]):
            return True
    return False


@dataclass
class ToolRequest:
    """Solicitação estruturada recebida do modelo/API."""

    name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    conversation_id: Optional[str] = None
    approval_id: Optional[str] = None
    idempotency_key: Optional[str] = None
