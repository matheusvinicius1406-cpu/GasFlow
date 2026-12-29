"""ContextBuilder do orquestrador — monta o contexto autorizado do turno.

O contexto é o recorte de fatos que o backend já obteve por ferramentas
autorizadas (cliente, produtos, regras de entrega, orçamento) mais o estado da
sessão. Nada é lido do banco aqui.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class OrchestratorContext:
    conversation_id: str
    agent: str
    session: Dict[str, Any] = field(default_factory=dict)
    facts: Dict[str, Any] = field(default_factory=dict)
    missing_fields: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "agent": self.agent,
            "session": self.session,
            "facts": self.facts,
            "missing_fields": list(self.missing_fields),
        }


class OrchestratorContextBuilder:
    def build(
        self,
        *,
        conversation_id: str,
        agent: str,
        session: Dict[str, Any],
        facts: Dict[str, Any],
        missing_fields: List[str] | None = None,
    ) -> OrchestratorContext:
        return OrchestratorContext(
            conversation_id=conversation_id,
            agent=agent,
            session=session,
            facts=facts,
            missing_fields=missing_fields or [],
        )
