"""Adaptador Cloudflare Workers AI.

Dois modos, sem criar infraestrutura nova:

* ``worker_url`` definido → reutiliza o Worker já configurado pelo usuário como
  proxy (POST com ``messages``). É o modo preferido quando o Worker existe.
* sem Worker → chama direto a API REST do Workers AI, na conta informada.

Nunca ativa plano pago nem cria Worker/namespace. O plano e a franquia são
classificados no Cost Guard; a chave/account id ficam só no servidor.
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

logger = logging.getLogger("gasflow.ai.provider.cloudflare")

Transport = Callable[..., Tuple[int, Dict[str, Any]]]


class CloudflareAIProvider(LLMProvider):
    def __init__(
        self,
        *,
        api_token: str,
        account_id: str,
        model: str,
        worker_url: str = "",
        base_url: str = "https://api.cloudflare.com/client/v4",
        timeout: float = 30.0,
        max_output_tokens: int = 800,
        transport: Optional[Transport] = None,
    ) -> None:
        self.api_token = api_token
        self.account_id = account_id
        self._model = model
        self.worker_url = worker_url.rstrip("/")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_output_tokens = max_output_tokens
        self._transport: Transport = transport or post_json

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def uses_existing_worker(self) -> bool:
        return bool(self.worker_url)

    def health_check(self) -> bool:
        if not (self.api_token and self._model):
            return False
        return bool(self.worker_url or self.account_id)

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

        payload: Dict[str, Any] = {
            "messages": [{"role": message.role.value, "content": message.content} for message in messages],
            "temperature": temperature,
            "max_tokens": min(max_tokens, self.max_output_tokens),
        }
        if structured:
            payload["response_format"] = {"type": "json_object"}

        if self.worker_url:
            url = self.worker_url
        else:
            url = f"{self.base_url}/accounts/{self.account_id}/ai/run/{self._model}"

        try:
            status, data = self._transport(
                url,
                headers={
                    "Authorization": f"Bearer {self.api_token}",
                    "Content-Type": "application/json",
                },
                payload=payload,
                timeout=self.timeout,
            )
        except ProviderTransportError as exc:
            return LLMResponse(content="", error=exc.code)

        error = classify_http_status(status)
        if error:
            logger.warning("ai.cloudflare.http_error code=%s status=%s", error, status)
            return LLMResponse(content="", error=error, http_status=status)

        if data.get("success") is False:
            return LLMResponse(content="", error="AI_PROVIDER_REFUSED", http_status=status)

        content, input_tokens, output_tokens = self._parse_result(data)
        if not content.strip():
            return LLMResponse(content="", error="AI_EMPTY_RESPONSE", http_status=status)

        return LLMResponse(
            content=content,
            usage=LLMUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=self._model,
            ),
            http_status=status,
        )

    @staticmethod
    def _parse_result(data: Dict[str, Any]) -> Tuple[str, int, int]:
        result = data.get("result", data)
        usage: Dict[str, Any] = {}
        if isinstance(result, dict):
            usage = result.get("usage") or {}
            # Formato OpenAI-like (Worker proxy ou resposta com choices).
            choices = result.get("choices")
            if isinstance(choices, list) and choices:
                message = choices[0].get("message") or {}
                return (
                    str(message.get("content") or ""),
                    int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
                    int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
                )
            response = result.get("response")
            if isinstance(response, str):
                return response, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
            if isinstance(response, dict):
                return (
                    json.dumps(response, ensure_ascii=False),
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0),
                )
        if isinstance(result, str):
            return result, 0, 0
        return "", 0, 0
