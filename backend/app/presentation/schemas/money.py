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
    "PositiveMoney",
    "quantize_money",
]


def _non_negative(value: Decimal) -> Decimal:
    # Reaproveita a política do domínio (mensagem/teto idênticos).
    return non_negative_money(value)


def _positive(value: Decimal) -> Decimal:
    # > 0 DEPOIS de quantizar: "0.004" vira 0.00 e é rejeitado na borda
    # (422), não como pagamento/despesa de zero criado ou 400 tardio.
    result = non_negative_money(value)
    if result <= 0:
        raise ValueError("valor monetário deve ser maior que zero")
    return result


def _non_negative_rate(value: Decimal) -> Decimal:
    # fee/discount/valor de cupom são magnitudes; o sinal vem do tipo.
    # Negativo aqui persistia método/cupom envenenado que quebrava a
    # listagem depois (domínio rejeita na leitura).
    result = rate(value)
    if result < 0:
        raise ValueError("taxa não pode ser negativa")
    return result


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

#: Dinheiro > 0 em centavos (pagamento/despesa novos, PIX).
PositiveMoney = Annotated[
    Decimal,
    BeforeValidator(money),
    AfterValidator(_positive),
    PlainSerializer(money_to_json_number, return_type=float, when_used="json"),
    _NumberSchema,
]

#: Taxa/percentual ou valor fixo ambíguo: Decimal exato, sem quantizar.
#: Magnitude >= 0 (fee/discount/cupom); sinal vem do tipo, não do valor.
DecimalRate = Annotated[
    Decimal,
    BeforeValidator(rate),
    AfterValidator(_non_negative_rate),
    PlainSerializer(rate_to_json_number, return_type=float, when_used="json"),
    _NumberSchema,
]
