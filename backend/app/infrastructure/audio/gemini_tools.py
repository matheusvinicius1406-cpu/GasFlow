"""Declarações de ferramentas do agente ``voice`` para o Gemini Live.

As ferramentas expostas ao modelo são exatamente as da allowlist do
``VOICE_AGENT`` (mesma fonte de verdade do orquestrador). A execução continua
no backend via ``AgentToolExecutor`` (PolicyGate + permissões + aprovação
humana + auditoria); o modelo nunca altera estoque/preço/pedido diretamente.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.application.ai.orchestrator.agents import VOICE_AGENT, VOICE_SYSTEM_PROMPT

_TYPE_MAP = {
    "string": "STRING",
    "integer": "INTEGER",
    "number": "NUMBER",
    "boolean": "BOOLEAN",
    "array": "ARRAY",
    "object": "OBJECT",
}

# Campos aceitos pelo schema OpenAPI usado em FunctionDeclaration.parameters.
_ALLOWED_KEYS = {
    "type",
    "description",
    "properties",
    "required",
    "items",
    "enum",
    "minimum",
    "maximum",
    "nullable",
}


def json_schema_to_gemini(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Converte JSON Schema do registry para o schema OpenAPI do Gemini."""
    out: Dict[str, Any] = {}
    for key, value in schema.items():
        if key not in _ALLOWED_KEYS:
            continue
        if key == "type" and isinstance(value, str):
            out["type"] = _TYPE_MAP.get(value.lower(), "STRING")
        elif key == "properties" and isinstance(value, dict):
            out["properties"] = {
                str(name): json_schema_to_gemini(prop) if isinstance(prop, dict) else {"type": "STRING"}
                for name, prop in value.items()
            }
        elif key == "items" and isinstance(value, dict):
            out["items"] = json_schema_to_gemini(value)
        elif key == "required" and isinstance(value, (list, tuple)):
            out["required"] = [str(v) for v in value]
        else:
            out[key] = value
    return out


def build_voice_tool_declarations(registry: Optional[Any] = None) -> List[Dict[str, Any]]:
    """Monta ``functionDeclarations`` a partir do ``AIToolRegistry``."""
    if registry is None:
        from app.application.ai.tool_registry import AIToolRegistry

        registry = AIToolRegistry()
    declarations: List[Dict[str, Any]] = []
    for name in VOICE_AGENT.allowed_tools:
        if not registry.has(name):
            continue
        spec = registry.get(name)
        schema = json_schema_to_gemini(spec.input_schema)
        declarations.append(
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": schema,
                "behavior": "BLOCKING",
            }
        )
    return declarations


def build_voice_system_instruction() -> str:
    return (
        f"{VOICE_SYSTEM_PROMPT} "
        "Use as ferramentas fornecidas para consultar produtos, regras de entrega, "
        "clientes, pedidos e cotações; nunca invente dados que não vieram da ferramenta. "
        "Nunca diga que um pedido foi criado, alterado ou que um pagamento foi registrado "
        "sem que a ferramenta tenha retornado sucesso. Se a ferramenta indicar aprovação "
        "pendente, informe que a solicitação foi encaminhada para aprovação humana."
    )
