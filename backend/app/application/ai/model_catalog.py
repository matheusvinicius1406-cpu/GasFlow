"""Validação de preço/allowlist dos modelos gratuitos (orçamento US$ 0).

O sufixo ``:free`` NÃO é prova de gratuidade. Antes de habilitar um modelo, o
catálogo consulta os metadados oficiais da OpenRouter e exige preço de entrada
E de saída iguais a zero. Sem metadados válidos, o modelo fica bloqueado
(fail-closed) — nenhuma chamada é feita "na dúvida".

O cache tem TTL para não consultar os metadados a cada requisição, mas uma
falha de consulta não apaga a última validação bem-sucedida.
"""

import logging
import threading
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from app.domain.ai.model_policy import MODEL_SPECS, ModelSpec, get_model_spec, is_allowed_model

logger = logging.getLogger("gasflow.ai.catalog")


class ModelPriceError(Exception):
    """Modelo recusado por preço ausente, inconsistente ou diferente de zero."""

    def __init__(self, code: str, model_id: str, detail: str = ""):
        self.code = code
        self.model_id = model_id
        self.detail = detail
        super().__init__(f"{code}:{model_id}{(':' + detail) if detail else ''}")


@dataclass(frozen=True)
class ValidatedModel:
    id: str
    prompt_price: str
    completion_price: str
    supports_images: bool
    validated_at: float
    spec: ModelSpec = field(compare=False)
    request_price: str = "0"
    # Metadados oficiais `reasoning.mandatory=false` permitem desligar o
    # raciocínio via `reasoning.enabled=false`. Sem essa prova explícita fica
    # False (fail-closed) e o provider continua só com teto de tokens.
    reasoning_optional: bool = False


@dataclass
class _CacheEntry:
    at: float = 0.0
    models: Dict[str, ValidatedModel] = field(default_factory=dict)
    error: Optional[str] = None


_cache: Dict[str, _CacheEntry] = {}
_cache_lock = threading.Lock()


def reset_model_catalog_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _to_decimal(value: object) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _parse_zero_price(model_id: str, pricing: object) -> Optional[Tuple[Decimal, Decimal, str]]:
    """Valida preços de entrada/saída e taxas extras; None bloqueia o modelo."""
    if not isinstance(pricing, dict):
        return None
    prompt = _to_decimal(pricing.get("prompt"))
    completion = _to_decimal(pricing.get("completion"))
    if prompt is None or completion is None:
        logger.warning("ai.catalog.price_missing model=%s", model_id)
        return None
    if prompt != 0 or completion != 0:
        logger.warning(
            "ai.catalog.paid_model_blocked model=%s prompt=%s completion=%s",
            model_id,
            prompt,
            completion,
        )
        return None
    # Taxas por requisição (ex.: `pricing.request` das músicas Lyria) ou
    # qualquer outro campo de preço não-zero tornam o modelo incompatível com
    # o orçamento US$ 0. Campo extra ausente/vazio = sem taxa; valor presente
    # precisa ser zero e parseável (fail-closed).
    request_fee = "0"
    for field_name, raw_value in pricing.items():
        if field_name in ("prompt", "completion"):
            continue
        if raw_value is None or (isinstance(raw_value, str) and not raw_value.strip()):
            continue
        fee = _to_decimal(raw_value)
        if fee is None or not fee.is_finite() or fee != 0:
            logger.warning(
                "ai.catalog.nonzero_or_invalid_fee_blocked model=%s field=%s value=%s",
                model_id,
                field_name,
                raw_value,
            )
            return None
        if field_name == "request":
            request_fee = str(fee)
    return prompt, completion, request_fee


def _build_validated_model(
    raw: Dict[str, object],
    model_id: str,
    prompt: Decimal,
    completion: Decimal,
    request_fee: str,
    validated_at: float,
) -> ValidatedModel:
    architecture = raw.get("architecture") or {}
    modalities = architecture.get("input_modalities") if isinstance(architecture, dict) else None
    supports_images = (
        bool(isinstance(modalities, list) and "image" in modalities)
        or get_model_spec(model_id).supports_images
    )
    reasoning_info = raw.get("reasoning")
    reasoning_optional = (
        isinstance(reasoning_info, dict) and reasoning_info.get("mandatory") is False
    )
    return ValidatedModel(
        id=model_id,
        prompt_price=str(prompt),
        completion_price=str(completion),
        supports_images=supports_images,
        validated_at=validated_at,
        spec=get_model_spec(model_id),
        request_price=request_fee,
        reasoning_optional=reasoning_optional,
    )


class ModelCatalog:
    """Catálogo validado dos modelos permitidos para uma base OpenRouter."""

    DEFAULT_TTL_SECONDS = 6 * 60 * 60  # 6h

    def __init__(
        self,
        fetch_models: Callable[[], List[Dict[str, object]]],
        *,
        base_url: str = "default",
        model_ids: Optional[Sequence[str]] = None,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fetch_models = fetch_models
        self.base_url = base_url
        self.model_ids = tuple(model_ids or MODEL_SPECS.keys())
        self.ttl_seconds = ttl_seconds
        self._clock = clock

    # ── cache ────────────────────────────────────────────
    def _entry(self) -> _CacheEntry:
        with _cache_lock:
            return _cache.setdefault(self.base_url, _CacheEntry())

    def _is_stale(self, entry: _CacheEntry) -> bool:
        return (self._clock() - entry.at) > self.ttl_seconds

    def _validated_from_raw(self, raw: Dict[str, object]) -> Optional[ValidatedModel]:
        model_id = str(raw.get("id") or "")
        if model_id not in self.model_ids or not is_allowed_model(model_id):
            return None
        pricing = raw.get("pricing") or {}
        parsed = _parse_zero_price(model_id, pricing)
        if parsed is None:
            return None
        prompt, completion, request_fee = parsed
        return _build_validated_model(
            raw, model_id, prompt, completion, request_fee, self._clock()
        )

    def refresh(self) -> bool:
        """Consulta metadados e revalida a allowlist. Devolve sucesso."""
        try:
            raw_models = self._fetch_models()
            validated: Dict[str, ValidatedModel] = {}
            for raw in raw_models:
                model = self._validated_from_raw(raw)
                if model is not None:
                    validated[model.id] = model

            entry = self._entry()
            with _cache_lock:
                if validated:
                    entry.models = validated
                    entry.error = None
                else:
                    entry.error = "nenhum modelo da allowlist validado com preço zero"
                entry.at = self._clock()
            if not validated:
                logger.error("ai.catalog.no_free_models_validated")
            return bool(validated)
        except Exception as exc:  # noqa: BLE001 — qualquer falha vira bloqueio
            entry = self._entry()
            with _cache_lock:
                entry.error = f"{type(exc).__name__}:{getattr(exc, 'code', '')}"
                entry.at = self._clock()
            logger.warning("ai.catalog.refresh_failed error=%s", type(exc).__name__)
            return False

    def ensure_loaded(self) -> bool:
        entry = self._entry()
        if entry.models and not self._is_stale(entry):
            return True
        if self._is_stale(entry) or not entry.models:
            return self.refresh()
        return bool(entry.models)

    # ── consulta ─────────────────────────────────────────
    def validated(self, model_id: str) -> ValidatedModel:
        if not is_allowed_model(model_id):
            raise ModelPriceError("AI_MODEL_NOT_ALLOWED", model_id)
        if not self.ensure_loaded():
            raise ModelPriceError("AI_MODEL_PRICE_UNVERIFIED", model_id, "metadados indisponíveis")
        entry = self._entry()
        with _cache_lock:
            model = entry.models.get(model_id)
            error = entry.error
        if model is None:
            raise ModelPriceError(
                "AI_MODEL_PRICE_UNVERIFIED",
                model_id,
                error or "modelo não apareceu nos metadados com preço zero",
            )
        return model

    def is_validated_free(self, model_id: str) -> bool:
        try:
            self.validated(model_id)
            return True
        except ModelPriceError:
            return False

    def snapshot(self) -> Dict[str, object]:
        entry = self._entry()
        with _cache_lock:
            models = {
                model_id: {
                    "prompt": m.prompt_price,
                    "completion": m.completion_price,
                    "request": m.request_price,
                    "supports_images": m.supports_images,
                    "reasoning_optional": m.reasoning_optional,
                }
                for model_id, m in entry.models.items()
            }
            return {
                "base_url": self.base_url,
                "validated_models": models,
                "last_refresh_at": entry.at or None,
                "error": entry.error,
                "ttl_seconds": self.ttl_seconds,
            }

    def specs_for_allowed(self) -> List[Tuple[str, ModelSpec]]:
        return [(model_id, get_model_spec(model_id)) for model_id in self.model_ids]
