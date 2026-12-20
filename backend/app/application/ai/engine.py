"""
AI Engine — FASE 9

Core orchestrator: LLM → Intent → Validation → Tool → Use Case → Domain.
Never allows LLM → Database directly.
"""

import json
import hashlib
import time
from typing import Dict, Any, Optional, List
from datetime import datetime

from app.domain.ai.provider import LLMProvider, LLMMessage, LLMRole
from app.domain.ai.intent import Intent, IntentType, Confidence
from app.domain.ai.tools import ToolRegistry, ToolResult, ToolPermission
from app.application.ai.prompts import (
    SYSTEM_PROMPT,
    INTENT_CLASSIFICATION_PROMPT,
    RESPONSE_FORMATTING_PROMPT,
)
from app.application.ai.context import ContextBuilder


# Intent → Tool mapping
INTENT_TOOL_MAP = {
    IntentType.CUSTOMER_LOOKUP: "get_customer",
    IntentType.CUSTOMER_SEARCH: "search_customers",
    IntentType.CUSTOMER_SUMMARY: "get_customer_360",
    IntentType.ORDER_LOOKUP: "get_order",
    IntentType.ORDER_STATUS: "get_order",
    IntentType.ORDER_CREATE: "create_order",
    IntentType.PRODUCT_LOOKUP: "search_products",
    IntentType.INVENTORY_LOOKUP: "get_inventory",
    IntentType.INVENTORY_LOW_STOCK: "get_low_stock",
    IntentType.INVENTORY_SUMMARY: "get_inventory_summary",
    IntentType.PAYMENT_LOOKUP: "get_payments",
    IntentType.RECEIVABLE_LOOKUP: "get_receivables",
    IntentType.FINANCIAL_SUMMARY: "get_financial_summary",
    IntentType.SALES_SUMMARY: "get_sales_summary",
    IntentType.GENERAL_QUESTION: None,
}

WRITE_INTENTS = {IntentType.ORDER_CREATE}

# Ranking de permissões: caller precisa ter rank >= rank da tool.
PERMISSION_RANK = {p.value: i for i, p in enumerate(ToolPermission)}


def _permission_sufficient(tool_permission: ToolPermission, caller_level: str) -> bool:
    """Compara a permissão exigida pela tool com o nível efetivo do chamador.

    O nível do chamador NUNCA vem do cliente — é derivado do papel
    autenticado no endpoint (ver ai.py). Tools cujo `permission` excede o
    nível do chamador são bloqueadas em runtime (o campo deixou de ser
    decorativo).
    """
    caller_rank = PERMISSION_RANK.get((caller_level or "READ_ONLY").upper(), 0)
    tool_rank = PERMISSION_RANK.get(tool_permission.value, len(PERMISSION_RANK))
    return tool_rank <= caller_rank


class LLMUnavailableError(Exception):
    """LLM caiu entre o health check e a chamada (ou respondeu vazio)."""


class AIEngine:
    """Core AI engine orchestrating LLM, tools, and domain."""

    MAX_TOOL_CALLS = 5
    MAX_RETRIES = 2

    def __init__(
        self,
        llm_provider: LLMProvider,
        tool_registry: ToolRegistry,
        conversation_repo=None,
        message_repo=None,
    ):
        self.llm = llm_provider
        self.tools = tool_registry
        self.context_builder = ContextBuilder()
        self.conversation_repo = conversation_repo
        self.message_repo = message_repo
        self._audit_log: List[Dict[str, Any]] = []

    def chat(
        self,
        message: str,
        conversation_id: Optional[str] = None,
        permission_level: str = "OPERATOR",
        request_id: Optional[str] = None,
        system_context: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Process a user message through the AI pipeline."""
        start_time = time.time()
        # Uso não-criptográfico (id de correlação p/ audit log) — sem
        # requisito de resistência a colisão adversária.
        request_id = request_id or hashlib.md5(f"{message}{time.time()}".encode()).hexdigest()[:12]  # noqa: S324

        # 1. Check LLM availability
        if not self.llm.health_check():
            return {
                "message": (
                    "Desculpe, o serviço de IA está temporariamente indisponível.\n\n"
                    "Nenhum provedor gratuito está elegível neste momento. "
                    "O restante do sistema continua funcionando."
                ),
                "intent": None,
                "requires_confirmation": False,
                "error": "AI_PROVIDER_UNAVAILABLE",
            }

        # 2. Build conversation context
        conv_messages = self._load_conversation(conversation_id)

        # 3. Classify intent — degrada com mensagem clara se o LLM cair
        # entre o health check e a chamada.
        try:
            intent = self._classify_intent(
                message, conv_messages, system_context=system_context, max_tokens=max_tokens
            )
        except LLMUnavailableError as exc:
            return {
                "message": (
                    "Não consegui consultar o modelo de IA agora.\n\nO restante do sistema continua funcionando."
                ),
                "intent": None,
                "requires_confirmation": False,
                "error": str(exc),
            }

        # 4. Check permission for write intents (defesa extra antes da checagem
        # por tool em _execute_tool — mesma comparação de ranking).
        if intent.type in WRITE_INTENTS:
            caller_rank = PERMISSION_RANK.get((permission_level or "READ_ONLY").upper(), 0)
            if caller_rank < PERMISSION_RANK[ToolPermission.OPERATOR.value]:
                return {
                    "message": "Você não tem permissão para esta operação.",
                    "intent": intent.type.value,
                    "requires_confirmation": False,
                    "error": "AI_TOOL_NOT_ALLOWED",
                }

        # 5. Execute tool if needed. Escrita NUNCA é executada aqui: o modelo
        # apenas propõe; a execução exige aprovação humana registrada
        # (AIToolExecutor/AIActionApprovalService). Antes, um intent de escrita
        # cria pedido/estoque sem confirmação, apesar de
        # `requires_confirmation=True`.
        tool_result = None
        if intent.tool_name and not intent.requires_confirmation:
            tool_result = self._execute_tool(intent, permission_level=permission_level)

        # 6. Build response
        response = self._build_response(
            message,
            intent,
            tool_result,
            conv_messages,
            system_context=system_context,
            max_tokens=max_tokens,
        )

        # 7. Audit log
        latency_ms = (time.time() - start_time) * 1000
        self._log_audit(request_id, conversation_id, intent, tool_result, latency_ms)

        # 8. Save conversation
        self._save_messages(conversation_id, message, response["message"])

        return response

    def _classify_intent(
        self,
        message: str,
        _conversation_history: Optional[List[Dict]] = None,
        system_context: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> Intent:
        """Classify user message into an intent using LLM."""
        from app.domain.ai.intent import IntentType

        intent_list = "\n".join(f"- {i.value}" for i in IntentType)
        prompt = INTENT_CLASSIFICATION_PROMPT.format(intents=intent_list, message=message)
        if system_context:
            prompt = f"{system_context}\n\n{prompt}"

        messages = [
            LLMMessage(role=LLMRole.SYSTEM, content="You are an intent classifier. Respond only with valid JSON."),
            LLMMessage(role=LLMRole.USER, content=prompt),
        ]
        # O teto da requisição vale para cada chamada externa (política de
        # homologação). O classificador precisa caber nesse teto: o prompt
        # compacto acima evita o JSON truncado que um modelo de raciocínio
        # devolvia quando o campo "reasoning" longo consumia os tokens.
        classification_budget = 256 if max_tokens is None else min(256, max_tokens)
        response = self.llm.generate(messages, temperature=0.1, max_tokens=classification_budget)

        # LLM caiu entre o health check e a chamada (ou timeout): sinaliza
        # via exceção — o método é tipado como Intent, devolver dict aqui
        # quebrava `intent.type` no chamador (AttributeError latente).
        if response.error or not response.content.strip():
            raise LLMUnavailableError(response.error or "AI_EMPTY_RESPONSE")

        try:
            parsed = json.loads(response.content)
            intent_type = IntentType(parsed.get("intent", "GENERAL_QUESTION"))
            confidence_val = parsed.get("confidence", 0.5)
            if confidence_val >= 0.8:
                confidence = Confidence.HIGH
            elif confidence_val >= 0.5:
                confidence = Confidence.MEDIUM
            else:
                confidence = Confidence.LOW
            entities = parsed.get("entities", {})
            tool_name = INTENT_TOOL_MAP.get(intent_type)

            return Intent(
                type=intent_type,
                confidence=confidence,
                entities=entities,
                tool_name=tool_name,
                requires_confirmation=(intent_type in WRITE_INTENTS),
                reasoning=parsed.get("reasoning", ""),
            )
        except (json.JSONDecodeError, ValueError, KeyError):
            return Intent(
                type=IntentType.GENERAL_QUESTION,
                confidence=Confidence.LOW,
                reasoning="Failed to classify intent",
            )

    def _execute_tool(self, intent: Intent, permission_level: str = "OPERATOR") -> Optional[ToolResult]:
        """Execute a tool based on intent, enforcing the tool's permission level."""
        if not intent.tool_name:
            return None

        tool = self.tools.get(intent.tool_name)
        if not tool:
            return ToolResult(success=False, error="Tool not found")

        # Permission check (runtime): a permissão declarada da tool é
        # comparada com o nível efetivo do chamador — nunca aceito do cliente.
        if not _permission_sufficient(tool.permission, permission_level):
            return ToolResult(success=False, error="AI_TOOL_NOT_ALLOWED")

        # Validate input
        errors = self.tools.validate_input(intent.tool_name, intent.tool_arguments)
        if errors:
            return ToolResult(success=False, error=f"Validation: {', '.join(errors)}")

        # Execute handler
        if tool.handler:
            try:
                return tool.handler(intent.tool_arguments)
            except Exception as e:
                return ToolResult(success=False, error=str(e))

        return ToolResult(success=False, error="Tool has no handler")

    def _build_response(
        self,
        user_message: str,
        intent: Intent,
        tool_result: Optional[ToolResult],
        conversation_history: Optional[List[Dict]] = None,
        system_context: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Build final response for the user."""
        # Escrita exige confirmação ANTES de qualquer resposta direta: um
        # intent de alta confiança com create_order não pode ser respondido
        # como se fosse consulta e nunca pode executar aqui.
        if intent.requires_confirmation:
            return {
                "message": (
                    f"Entendi que você quer {intent.type.value}. "
                    "Preciso de confirmação para prosseguir. Deseja continuar?"
                ),
                "intent": intent.type.value,
                "requires_confirmation": True,
                "entities": intent.entities,
            }

        # If no tool needed and HIGH confidence, generate direct response
        if not tool_result and intent.confidence == Confidence.HIGH:
            context = self.context_builder.build(
                intent.type, intent.entities, conversation_history=conversation_history
            )
            messages = [
                LLMMessage(role=LLMRole.SYSTEM, content=SYSTEM_PROMPT),
                LLMMessage(
                    role=LLMRole.USER,
                    content=(f"{system_context}\n\n" if system_context else "")
                    + f"Contexto:\n{context}\n\nPergunta: {user_message}",
                ),
            ]
            response = self.llm.generate(
                messages,
                temperature=0.3,
                **({"max_tokens": max_tokens} if max_tokens is not None else {}),
            )
            if response.error or not response.content.strip():
                return {
                    "message": "Não consegui gerar a resposta agora (serviço de IA indisponível). Tente novamente.",
                    "intent": intent.type.value,
                    "requires_confirmation": False,
                    "error": response.error or "AI_EMPTY_RESPONSE",
                }
            return {
                "message": response.content,
                "intent": intent.type.value,
                "requires_confirmation": False,
            }

        # If LOW confidence — resposta curta de ATENDIMENTO (não de consultas
        # internas). No WhatsApp, quem fala é CLIENTE: o texto precisa convidar
        # a fazer pedido, não oferecer "financeiro/estoque". Combate também o
        # loop bot↔bot: a resposta não parece convite a conversar.
        if intent.confidence == Confidence.LOW:
            return {
                "message": (
                    "Sou o assistente do depósito. Para pedir, mande algo como "
                    "'quero 1 gás' — depois confirmo endereço e troco com você."
                ),
                "intent": intent.type.value,
                "requires_confirmation": False,
            }

        # If MEDIUM confidence and ambiguous entities
        if intent.ambiguous_entities:
            return {
                "message": f"Encontrei mais de uma opção para: {', '.join(intent.ambiguous_entities)}. Pode especificar?",
                "intent": intent.type.value,
                "requires_confirmation": False,
            }

        # Tool execution result
        if tool_result:
            if tool_result.success:
                # Format response using LLM
                messages = [
                    LLMMessage(role=LLMRole.SYSTEM, content=SYSTEM_PROMPT),
                    LLMMessage(
                        role=LLMRole.USER,
                        content=(f"{system_context}\n\n" if system_context else "")
                        + RESPONSE_FORMATTING_PROMPT.format(
                            user_message=user_message,
                            tool_name=intent.tool_name,
                            tool_result=json.dumps(tool_result.data, default=str, ensure_ascii=False)[:2000],
                        ),
                    ),
                ]
                response = self.llm.generate(
                    messages,
                    temperature=0.3,
                    **({"max_tokens": max_tokens} if max_tokens is not None else {}),
                )
                if response.error or not response.content.strip():
                    return {
                        "message": "A operação foi executada, mas não consegui formatar a resposta (IA indisponível).",
                        "intent": intent.type.value,
                        "requires_confirmation": False,
                        "tool_used": intent.tool_name,
                        "data": tool_result.data,
                        "error": response.error or "AI_EMPTY_RESPONSE",
                    }
                return {
                    "message": response.content,
                    "intent": intent.type.value,
                    "requires_confirmation": False,
                    "tool_used": intent.tool_name,
                    "data": tool_result.data,
                }
            else:
                return {
                    "message": f"Não foi possível completar a operação: {tool_result.error}",
                    "intent": intent.type.value,
                    "requires_confirmation": False,
                    "error": "AI_EXECUTION_FAILED",
                }

        # Fallback
        return {
            "message": "Posso ajudar com consultas sobre clientes, pedidos, estoque e financeiro. O que precisa?",
            "intent": intent.type.value,
            "requires_confirmation": False,
        }

    def _load_conversation(self, conversation_id: Optional[str]) -> Optional[List[Dict]]:
        """Load conversation history."""
        if not conversation_id or not self.message_repo:
            return None
        messages = self.message_repo.list_by_conversation(conversation_id, limit=10)
        return [{"role": m.role.value, "content": m.content} for m in messages]

    def _save_messages(self, conversation_id: Optional[str], user_msg: str, assistant_msg: str):
        """Save conversation messages."""
        if not conversation_id or not self.message_repo:
            return
        from app.domain.ai.conversation import Message, MessageRole

        self.message_repo.create(
            Message(
                conversation_id=conversation_id,
                role=MessageRole.USER,
                content=user_msg,
            )
        )
        self.message_repo.create(
            Message(
                conversation_id=conversation_id,
                role=MessageRole.ASSISTANT,
                content=assistant_msg,
            )
        )

    def _log_audit(
        self,
        request_id: str,
        conversation_id: Optional[str],
        intent: Intent,
        tool_result: Optional[ToolResult],
        latency_ms: float,
    ):
        """Log AI interaction for audit."""
        entry = {
            "request_id": request_id,
            "conversation_id": conversation_id,
            "intent": intent.type.value if intent else None,
            "tool": intent.tool_name if intent else None,
            "confidence": intent.confidence.value if intent else None,
            "success": tool_result.success if tool_result else None,
            "latency_ms": round(latency_ms, 2),
            "model": self.llm.model_name,
            "timestamp": datetime.utcnow().isoformat(),
        }
        self._audit_log.append(entry)

    def get_audit_log(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get recent audit log entries."""
        return self._audit_log[-limit:]
