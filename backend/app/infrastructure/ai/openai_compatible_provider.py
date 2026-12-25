"""Adaptador para APIs compatíveis com o formato OpenAI Chat Completions.

Usado por GroqCloud e SambaNova Cloud (e disponível para qualquer provedor
futuro que fale o mesmo protocolo). Cohere v2 tem parser próprio nesta mesma
classe, porque o corpo de resposta muda.

O adaptador é transporte puro: não valida preço, não reserva cota e não decide
se pode chamar. Essas três coisas são responsabilidade do Cost Guard e do
MultiProviderOrchestrator, que envolvem TODOS os provedores igualmente.
"""

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.domain.ai.provider import (
    LLMMessage,
    LLMProvider,
    LLMResponse,
    LLMRole,
    LLMUsage,
)
from app.infrastructure.ai.http_transport import (
    ProviderTransportError,
    classify_http_status,
    post_json,
)

logger = logging.getLogger("gasflow.ai.provider.openai_compatible")

Transport = Callable[..., Tuple[int, Dict[str, Any]]]


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        *,
        provider_name: str,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        max_output_tokens: int = 800,
        chat_path: str = "/chat/completions",
        parser: str = "openai",
        extra_headers: Optional[Dict[str, str]] = None,
        transport: Optional[Transport] = None,
    ) -> None:
        self.provider_name = provider_name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._model = model
        self.timeout = timeout
        self.max_output_tokens = max_output_tokens
        self.chat_path = chat_path if chat_path.startswith("/") else f"/{chat_path}"
        self.parser = parser
        self.extra_headers = dict(extra_headers or {})
        self._transport: Transport = transport or post_json
        self._last_error: Optional[str] = None

    @property
    def model_name(self) -> str:
        return self._model

    def health_check(self) -> bool:
        # Sem chamada de inferência: só confirma configuração local. A
        # disponibilidade real é descoberta na primeira chamada e alimenta o
        # circuit breaker por provedor.
        return bool(self.api_key and self._model and self.base_url)

    def generate(
        self,
        messages: List[LLMMessage],
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ) -> LLMResponse:
        return self._call(messages, temperature, max_tokens, structured=False)

    def generate_structured(
        self,
        messages: List[LLMMessage],
        schema: Dict[str, Any],
        temperature: float = 0.1,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        instruction = "Responda SOMENTE com um objeto JSON válido que siga este schema: " + json.dumps(
            schema, ensure_ascii=False
        )
        augmented = list(messages)
        augmented.insert(0, LLMMessage(role=LLMRole.SYSTEM, content=instruction))
        return self._call(augmented, min(temperature, 0.2), max_tokens, structured=True)

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        headers.update(self.extra_headers)
        return headers

    def _call(
        self,
        messages: List[LLMMessage],
        temperature: float,
        max_tokens: int,
        *,
        structured: bool,
    ) -> LLMResponse:
        if not self.health_check():
            return LLMResponse(content="", error="AI_NOT_CONFIGURED")
        if not messages:
            return LLMResponse(content="", error="AI_EMPTY_REQUEST")

        payload: Dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": message.role.value, "content": message.content} for message in messages],
            "temperature": temperature,
            "max_tokens": min(max_tokens, self.max_output_tokens),
        }
        if self.parser == "cohere":
            payload.pop("max_tokens", None)
            payload["max_tokens"] = min(max_tokens, self.max_output_tokens)
        if structured:
            payload["response_format"] = {"type": "json_object"}

        try:
            status, data = self._transport(
                f"{self.base_url}{self.chat_path}",
                headers=self._headers(),
                payload=payload,
                timeout=self.timeout,
            )
        except ProviderTransportError as exc:
            self._last_error = exc.code
            return LLMResponse(content="", error=exc.code)

        error = classify_http_status(status)
        if error:
            self._last_error = error
            logger.warning("ai.%s.http_error code=%s status=%s", self.provider_name, error, status)
            return LLMResponse(content="", error=error, http_status=status)

        try:
            if self.parser == "cohere":
                content, input_tokens, output_tokens, finish = self._parse_cohere(data)
            else:
                content, input_tokens, output_tokens, finish = self._parse_openai(data)
        except (KeyError, TypeError, ValueError, IndexError):
            self._last_error = "AI_INVALID_RESPONSE"
            return LLMResponse(content="", error="AI_INVALID_RESPONSE", http_status=status)

        if not content.strip():
            self._last_error = "AI_EMPTY_RESPONSE"
            return LLMResponse(content="", error="AI_EMPTY_RESPONSE", http_status=status)

        return LLMResponse(
            content=content,
            usage=LLMUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=self._model,
            ),
            finish_reason=finish,
            http_status=status,
        )

    @staticmethod
    def _parse_openai(data: Dict[str, Any]) -> Tuple[str, int, int, str]:
        choices = data.get("choices") or []
        if not choices:
            raise ValueError("sem choices")
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        usage = data.get("usage") or {}
        return (
            str(content),
            int(usage.get("prompt_tokens") or 0),
            int(usage.get("completion_tokens") or 0),
            str(choices[0].get("finish_reason") or "stop"),
        )

    @staticmethod
    def _parse_cohere(data: Dict[str, Any]) -> Tuple[str, int, int, str]:
        message = data.get("message") or {}
        parts = message.get("content") or []
        text = "".join(
            str(part.get("text") or "")
            for part in parts
            if isinstance(part, dict) and part.get("type", "text") == "text"
        )
        usage = (data.get("usage") or {}).get("tokens") or {}
        return (
            text,
            int(usage.get("input_tokens") or 0),
            int(usage.get("output_tokens") or 0),
            str(data.get("finish_reason") or "stop"),
        )
