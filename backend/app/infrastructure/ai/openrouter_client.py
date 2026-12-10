"""Cliente HTTP da OpenRouter — apenas transporte, sem regra de negócio.

Chamadas síncronas (a interface ``LLMProvider`` do domínio é síncrona), com
timeout curto e mapeamento de erros em códigos estáveis. A chave nunca é
logada.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger("gasflow.ai.openrouter")


class OpenRouterError(Exception):
    """Erro de transporte/protocolo da OpenRouter."""

    def __init__(self, code: str, message: str = "", status_code: Optional[int] = None):
        self.code = code
        self.status_code = status_code
        super().__init__(message or code)


@dataclass
class OpenRouterChatResult:
    content: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    finish_reason: str = "stop"
    cost: Optional[float] = None


def _optional_fields(
    response_format: Optional[Dict[str, Any]],
    reasoning_max_tokens: Optional[int],
) -> Dict[str, Any]:
    """Campos opcionais do payload, só quando aplicáveis.

    `reasoning.max_tokens` existe porque modelo de raciocínio (Nemotron
    Lightning) sem teto consome TODO o `max_tokens` em `reasoning` e devolve
    `finish_reason=length` com `content` vazio. Medido em 2026-12-10: com o
    teto, o modelo para de raciocinar e entrega a resposta.
    """
    fields: Dict[str, Any] = {}
    if response_format:
        fields["response_format"] = response_format
    if reasoning_max_tokens:
        fields["reasoning"] = {"max_tokens": int(reasoning_max_tokens)}
    return fields


class OpenRouterClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout: float = 60.0,
        referer: str = "https://gasflow.local",
        app_title: str = "GasFlow AI",
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.referer = referer
        self.app_title = app_title

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": self.referer,
            "X-Title": self.app_title,
            "Content-Type": "application/json",
        }

    def chat(
        self,
        *,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 800,
        response_format: Optional[Dict[str, Any]] = None,
        reasoning_max_tokens: Optional[int] = None,
    ) -> OpenRouterChatResult:
        if not self.api_key:
            raise OpenRouterError("AI_NOT_CONFIGURED", "OPENROUTER_API_KEY ausente")

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "usage": {"include": True},
        }
        payload.update(_optional_fields(response_format, reasoning_max_tokens))

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise OpenRouterError("AI_TIMEOUT", "timeout ao chamar a OpenRouter") from exc
        except (httpx.HTTPError, OSError) as exc:
            raise OpenRouterError("AI_PROVIDER_UNAVAILABLE", type(exc).__name__) from exc

        if response.status_code == 429:
            raise OpenRouterError("AI_RATE_LIMITED", "limite do provedor atingido", 429)
        if response.status_code == 401:
            raise OpenRouterError("AI_AUTH_FAILED", "credencial da OpenRouter recusada", 401)
        if response.status_code == 402:
            raise OpenRouterError("AI_PAYMENT_REQUIRED", "provedor exigiu crédito pago", 402)
        if response.status_code >= 400:
            raise OpenRouterError(
                f"AI_HTTP_ERROR:{response.status_code}",
                "erro do provedor",
                response.status_code,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise OpenRouterError("AI_INVALID_RESPONSE", "resposta não é JSON") from exc

        return self._parse_chat(data)

    def _parse_chat(self, data: Dict[str, Any]) -> OpenRouterChatResult:
        choices = data.get("choices") or []
        if not choices:
            raise OpenRouterError("AI_EMPTY_RESPONSE", "resposta sem choices")
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        usage = data.get("usage") or {}
        cost = usage.get("cost")
        return OpenRouterChatResult(
            content=content,
            model=str(data.get("model") or ""),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            finish_reason=str(choices[0].get("finish_reason") or "stop"),
            cost=float(cost) if cost is not None else None,
        )

    def list_models(self) -> List[Dict[str, Any]]:
        """Metadados públicos (preço, modalidades). Não envia prompt nenhum."""
        try:
            with httpx.Client(timeout=min(self.timeout, 20.0)) as client:
                response = client.get(f"{self.base_url}/models", headers=self._headers())
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise OpenRouterError(
                f"AI_MODELS_HTTP_ERROR:{exc.response.status_code}",
                "falha ao consultar metadados de modelos",
                exc.response.status_code,
            ) from exc
        except (httpx.HTTPError, OSError) as exc:
            raise OpenRouterError("AI_MODELS_UNAVAILABLE", type(exc).__name__) from exc
        except ValueError as exc:
            raise OpenRouterError("AI_MODELS_INVALID_RESPONSE", "metadados inválidos") from exc

        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise OpenRouterError("AI_MODELS_INVALID_RESPONSE", "campo data ausente")
        return data
