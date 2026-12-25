"""Adaptador da Google Gemini API (generateContent).

Usa a API REST oficial com a chave no header ``x-goog-api-key`` — nunca na URL,
para que a credencial não apareça em log de proxy.

A API tem endpoints gratuitos e endpoints faturáveis; o adaptador não decide
isso. Quem decide é o Cost Guard, a partir da classificação explícita do plano.
Se a conta estiver em um projeto com faturamento ativo, ela deve ser marcada
como ``paid`` e o provedor fica bloqueado.
"""

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.domain.ai.provider import LLMMessage, LLMProvider, LLMResponse, LLMRole, LLMUsage
from app.infrastructure.ai.http_transport import (
    ProviderTransportError,
    classify_http_status,
    post_json,
)

logger = logging.getLogger("gasflow.ai.provider.gemini")

Transport = Callable[..., Tuple[int, Dict[str, Any]]]


class GeminiProvider(LLMProvider):
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "https://generativelanguage.googleapis.com",
        timeout: float = 30.0,
        max_output_tokens: int = 800,
        transport: Optional[Transport] = None,
    ) -> None:
        self.api_key = api_key
        self._model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_output_tokens = max_output_tokens
        self._transport: Transport = transport or post_json

    @property
    def model_name(self) -> str:
        return self._model

    def health_check(self) -> bool:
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
        instruction = "Responda SOMENTE com JSON válido que siga este schema: " + json.dumps(schema, ensure_ascii=False)
        augmented = list(messages)
        augmented.insert(0, LLMMessage(role=LLMRole.SYSTEM, content=instruction))
        return self._call(augmented, min(temperature, 0.2), max_tokens, structured=True)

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

        payload = self._build_payload(messages, temperature, max_tokens, structured)
        url = f"{self.base_url}/v1beta/models/{self._model}:generateContent"
        try:
            status, data = self._transport(
                url,
                headers={
                    "x-goog-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                payload=payload,
                timeout=self.timeout,
            )
        except ProviderTransportError as exc:
            return LLMResponse(content="", error=exc.code)

        error = classify_http_status(status)
        if error:
            logger.warning("ai.gemini.http_error code=%s status=%s", error, status)
            return LLMResponse(content="", error=error, http_status=status)

        result = self._parse_response(data)
        result.http_status = status
        return result

    def _build_payload(
        self,
        messages: List[LLMMessage],
        temperature: float,
        max_tokens: int,
        structured: bool,
    ) -> Dict[str, Any]:
        system_parts: List[str] = []
        contents: List[Dict[str, Any]] = []
        for message in messages:
            if message.role is LLMRole.SYSTEM:
                system_parts.append(message.content)
                continue
            role = "model" if message.role is LLMRole.ASSISTANT else "user"
            contents.append({"role": role, "parts": [{"text": message.content}]})

        generation_config: Dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": min(max_tokens, self.max_output_tokens),
        }
        if structured:
            generation_config["responseMimeType"] = "application/json"
        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        return payload

    def _parse_response(self, data: Dict[str, Any]) -> LLMResponse:
        feedback = data.get("promptFeedback") or {}
        if feedback.get("blockReason"):
            return LLMResponse(content="", error="AI_CONTENT_BLOCKED")

        candidates = data.get("candidates") or []
        if not candidates:
            return LLMResponse(content="", error="AI_EMPTY_RESPONSE")
        candidate = candidates[0]
        if str(candidate.get("finishReason") or "").upper() in ("SAFETY", "BLOCKED"):
            return LLMResponse(content="", error="AI_CONTENT_BLOCKED")

        parts = ((candidate.get("content") or {}).get("parts")) or []
        content = "".join(str(part.get("text") or "") for part in parts if isinstance(part, dict))
        if not content.strip():
            return LLMResponse(content="", error="AI_EMPTY_RESPONSE")

        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            content=content,
            usage=LLMUsage(
                input_tokens=int(usage.get("promptTokenCount") or 0),
                output_tokens=int(usage.get("candidatesTokenCount") or 0),
                model=self._model,
            ),
            finish_reason=str(candidate.get("finishReason") or "stop").lower(),
        )
