"""
Money — tipo monetário da borda da API (Onda 1, frente D/E).

Decisões (documentadas para não regredir):
- Internamente o valor é ``Decimal`` quantizado em centavos com
  ``ROUND_HALF_UP`` — o mesmo padrão já usado no domínio de cupons
  (``app.domain.coupon.models.money``). Nada de float binário decidindo
  arredondamento: ``10.005`` vira ``Decimal("10.01")``, não ``10.00``.
- Entrada aceita número JSON, string ou Decimal. Float é convertido via
  ``Decimal(str(v))`` (representação curta), nunca ``Decimal(v)`` binário.
- Serialização preserva o contrato atual dos clientes (painel/mobile
  tipam dinheiro como ``number``; cupons já devolvem ``float(...)``):
  JSON e ``model_dump()`` emitem número já quantizado em centavos.
  Trocar para string quebraria aritmética nos clientes sem ganho —
  a precisão é garantida na entrada/cálculo da borda, e o número
  emitido é o float mais próximo do valor em centavos (ex.: 10.10 -> 10.1,
  igual ao contrato anterior).
- ESCOPO: Decimal é só a BORDA (entrada/saída dos schemas). O cálculo a
  jusante continua float — ex.: ``PaymentMethod.calculate_amount`` recebe
  e devolve float, e ``model_dump()`` emite número para os use cases
  legados. Não afirmar "dinheiro Decimal ponta a ponta": fechar isso é
  frente própria (domínio + colunas), não este tipo.
- ``DecimalRate`` é para valor que pode ser percentual OU fixo
  (fee/discount de método de pagamento, valor de cupom): Decimal exato
  sem quantizar em centavos, para não truncar percentual como 2.999%.
  Quem quantiza é o resultado monetário, não a taxa.

Uso: ``preco: Money``, ``delivery_fee: NonNegativeMoney = Decimal("0.00")``,
``fee_value: DecimalRate = Decimal("0")``.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, PlainSerializer, WithJsonSchema

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def quantize_money(value: Decimal) -> Decimal:
    """Arredonda para centavos com ROUND_HALF_UP (padrão do domínio).

    Valor enorme (ex.: 1e30) estoura a precisão do contexto Decimal e o
    quantize levanta InvalidOperation — que NÃO é ValueError, então
    escaparia da validação do Pydantic e viraria 500. Converter para
    ValueError faz a borda responder 422, como qualquer entrada inválida.
    -0.00 normaliza para 0.00 (sinal de zero não é dinheiro).
    """
    try:
        result = value.quantize(CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("valor monetário fora da faixa suportada") from exc
    return ZERO if result == 0 else result


def _to_decimal(value: object) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError("valor monetário inválido")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, (int, float, str)):
        try:
            result = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError("valor monetário inválido") from exc
    else:
        raise ValueError("valor monetário inválido")
    if not result.is_finite():
        raise ValueError("valor monetário inválido")
    return result


def _to_money(value: object) -> Decimal:
    return quantize_money(_to_decimal(value))


def _non_negative(value: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("valor monetário não pode ser negativo")
    return value


def _serialize_money(value: Decimal) -> float:
    # Contrato numérico atual (painel/mobile: number). O valor já está
    # quantizado em centavos; float aqui é só a forma de transporte.
    # Mesma proteção do quantize: valor enorme vindo de coluna legada /
    # model_construct não pode estourar InvalidOperation na serialização.
    try:
        return float(quantize_money(value))
    except InvalidOperation as exc:
        raise ValueError("valor monetário fora da faixa suportada") from exc


def _serialize_rate(value: Decimal) -> float:
    return float(value)


_NumberSchema = WithJsonSchema({"type": "number"})

#: Dinheiro em reais, Decimal quantizado em centavos (HALF_UP).
Money = Annotated[
    Decimal,
    BeforeValidator(_to_money),
    PlainSerializer(_serialize_money, return_type=float, when_used="always"),
    _NumberSchema,
]

#: Dinheiro >= 0 (substitui ``float = Field(..., ge=0)``).
NonNegativeMoney = Annotated[
    Decimal,
    BeforeValidator(_to_money),
    AfterValidator(_non_negative),
    PlainSerializer(_serialize_money, return_type=float, when_used="always"),
    _NumberSchema,
]

#: Taxa/percentual ou valor fixo ambíguo: Decimal exato, sem quantizar.
DecimalRate = Annotated[
    Decimal,
    BeforeValidator(_to_decimal),
    PlainSerializer(_serialize_rate, return_type=float, when_used="always"),
    _NumberSchema,
]
