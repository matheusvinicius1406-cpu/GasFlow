"""Agente genérico para os agentes não-comerciais.

Não cria outro motor de IA: reusa o provedor LLM já injetado no orquestrador
e o AIToolExecutor existente (allowlist + permissão + auditoria). A execução
de ferramentas é opcional e best-effort: se o modelo não devolver JSON válido,
o agente responde de forma conversacional sem executar nada.
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.application.ai.orchestrator.sales_agent import SalesOutcome
from app.application.ai.orchestrator.tool_executor import AgentToolExecutor
from app.application.ai.tool_runtime import ToolIdentity
from app.domain.ai.provider import LLMMessage, LLMRole

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


@dataclass
class GenericAgent:
    tools: AgentToolExecutor
    agent_spec: Any
    llm: Any

    def handle(
        self,
        identity: ToolIdentity,
        session: Dict[str, Any],  # noqa: ARG002
        decision,
        *,
        conversation_id: Optional[str] = None,
        approval_id: Optional[str] = None,  # noqa: ARG002
        user_message: Optional[str] = None,
    ) -> SalesOutcome:
        tools_used: List[str] = []
        allowed = list(getattr(self.agent_spec, "allowed_tools", ()) or ())
        tool_desc = self._tool_descriptions(allowed)

        # 1. Primeira chamada: o modelo decide entre responder ou pedir uma ferramenta.
        system = (
            getattr(self.agent_spec, "system_prompt", "") + "\n\n"
            "Você pode usar as ferramentas abaixo quando precisar de dados reais do sistema. "
            "Responda SOMENTE em JSON válido, sem markdown, no formato:\n"
            '{"action":"reply","reply":"..."}\n'
            'ou\n'
            '{"action":"tool","tool":"NOME","args":{...}}\n'
            "Se a pergunta não exigir dados, use action=reply. "
            "Nunca invente dados. Nunca execute ações de escrita sem confirmação."
        )
        q = (user_message or "").strip()
        user = (
            f"Pergunta do usuário: {q}\n"
            f"Ferramentas disponíveis: {tool_desc}\n"
            "Responda em português do Brasil."
        )

        try:
            response = self.llm.generate(
                [LLMMessage(role=LLMRole.SYSTEM, content=system),
                 LLMMessage(role=LLMRole.USER, content=user)],
                temperature=0.2,
                max_tokens=400,
            )
        except Exception:
            response = None

        if response is None or getattr(response, "error", None) or not getattr(response, "content", ""):
            return SalesOutcome(
                status="answered",
                intent=getattr(decision, "intent", "general"),
                template="Não foi possível consultar os dados agora. Tente novamente.",
                tools_used=tools_used,
                use_llm=False,
            )

        parsed = self._parse_json(response.content)
        if not isinstance(parsed, dict):
            text = str(response.content).strip()
            return SalesOutcome(
                status="answered",
                intent=getattr(decision, "intent", "general"),
                template=text[:1200] if text else "Posso ajudar com informações do depósito.",
                tools_used=tools_used,
                use_llm=False,
            )

        action = parsed.get("action")
        if action == "tool":
            tool_name = parsed.get("tool")
            args = parsed.get("args") or {}
            if isinstance(tool_name, str) and tool_name in allowed:
                try:
                    result = self.tools.execute(
                        identity, self.agent_spec, tool_name, args, conversation_id=conversation_id
                    )
                    tools_used.append(tool_name)
                    if result.success:
                        # Segunda chamada: formata a resposta com os dados reais.
                        followup = self.llm.generate(
                            [LLMMessage(role=LLMRole.SYSTEM, content=getattr(self.agent_spec, "system_prompt", "")),
                             LLMMessage(role=LLMRole.USER, content=(
                                 f"Pergunta: {q}\n"
                                 f"Dados reais da ferramenta {tool_name}: {json.dumps(result.data or {}, ensure_ascii=False, default=str)}\n"
                                 "Responda em português do Brasil, de forma curta e objetiva, usando apenas esses dados."
                             ))],
                            temperature=0.2,
                            max_tokens=400,
                        )
                        reply = getattr(followup, "content", "") if followup and not getattr(followup, "error", None) else ""
                        if not reply.strip():
                            reply = "Dados consultados com sucesso."
                        return SalesOutcome(
                            status="answered",
                            intent=getattr(decision, "intent", "general"),
                            template=reply.strip()[:1200],
                            tool_used=tool_name,
                            tools_used=tools_used,
                            data=result.data,
                            use_llm=False,
                        )
                    return SalesOutcome(
                        status="error",
                        intent=getattr(decision, "intent", "general"),
                        template="Não foi possível consultar os dados agora. Tente novamente.",
                        error=getattr(result, "error", "AI_EXECUTION_FAILED"),
                        tools_used=tools_used,
                        use_llm=False,
                    )
                except Exception:
                    pass
            # Ferramenta não autorizada ou falhou: responde sem dados.
            reply = parsed.get("reply") or "Não tenho acesso a essa informação no momento."
            return SalesOutcome(
                status="answered",
                intent=getattr(decision, "intent", "general"),
                template=str(reply)[:1200],
                tools_used=tools_used,
                use_llm=False,
            )

        reply = parsed.get("reply") or parsed.get("message") or ""
        if not str(reply).strip():
            reply = "Posso ajudar com informações do depósito."
        return SalesOutcome(
            status="answered",
            intent=getattr(decision, "intent", "general"),
            template=str(reply)[:1200],
            tools_used=tools_used,
            use_llm=False,
        )

    @staticmethod
    def _tool_descriptions(names: List[str]) -> str:
        return ", ".join(names) if names else "(nenhuma)"

    @staticmethod
    def _parse_json(content: str) -> Optional[dict]:
        text = content.strip()
        match = _JSON_FENCE_RE.search(text)
        if match:
            text = match.group(1).strip()
        # Tenta extrair o primeiro objeto JSON da resposta.
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end < start:
            return None
        try:
            return json.loads(text[start : end + 1])
        except (ValueError, TypeError):
            return None
