"""
Money — tipo monetário da borda da API.

A política (Decimal, centavos, ROUND_HALF_UP, teto Numeric(10,2), sinal,
taxa exata) vive em ``app.domain.money`` e é a mesma do cálculo interno —
esta camada só adapta para Pydantic:

- Entrada: número JSON/string/Decimal -> Decimal quantizado; inválido,
  NaN/Infinity ou enorme vira erro de validação (422), nunca 500.
- ``model_dump()`` (python) emite **Decimal**: use cases e domínio recebem
  o valor exato, sem perda Decimal->float intermediária (Onda 2).
- JSON (``model_dump_json``/resposta HTTP) continua **numérico**, já
  quantizado em centavos — painel/mobile tipam dinheiro como ``number`` e
  o contrato público não muda.
- ``Money`` aceita negativo (estorno/ajuste/diferença de caixa são
  legítimos); ``NonNegativeMoney`` é para preço/taxa/desconto/pagamento.
- ``DecimalRate`` é percentual OU fixo ambíguo: Decimal exato sem
  quantizar; quem quantiza é o resultado monetário.
"""

from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, PlainSerializer, WithJsonSchema

from app.domain.money import (
    CENT,
    MAX_MONEY,
    MAX_RATE,
    ZERO,
    money,
    quantized_money,
    money_to_json_number,
    non_negative_money,
    quantize_money,
    rate,
    rate_to_json_number,
)

__all__ = [
    "CENT",
    "MAX_MONEY",
    "MAX_RATE",
    "ZERO",
    "DecimalRate",
    "Money",
    "NonNegativeMoney",
    "quantize_money",
]


def _non_negative(value: Decimal) -> Decimal:
    # Reaproveita a política do domínio (mensagem/teto idênticos).
    return non_negative_money(value)


_NumberSchema = WithJsonSchema({"type": "number"})

#: Dinheiro em reais, Decimal em centavos (HALF_UP), sinal livre. Sem o
#: teto de coluna: também serve a resposta/agregação (total_spent). Entrada
#: que persiste usa NonNegativeMoney ou a validação do domínio.
Money = Annotated[
    Decimal,
    BeforeValidator(quantized_money),
    PlainSerializer(money_to_json_number, return_type=float, when_used="json"),
    _NumberSchema,
]

#: Dinheiro >= 0 (preço, taxa de entrega, desconto, amount de pagamento).
NonNegativeMoney = Annotated[
    Decimal,
    BeforeValidator(money),
    AfterValidator(_non_negative),
    PlainSerializer(money_to_json_number, return_type=float, when_used="json"),
    _NumberSchema,
]

#: Taxa/percentual ou valor fixo ambíguo: Decimal exato, sem quantizar.
DecimalRate = Annotated[
    Decimal,
    BeforeValidator(rate),
    PlainSerializer(rate_to_json_number, return_type=float, when_used="json"),
    _NumberSchema,
]
