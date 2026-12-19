"""
Política monetária única do GasFlow (Onda 2, frente B).

Antes desta onda o Decimal vivia só na borda (schemas) e o cálculo interno
seguia float: ``PaymentMethod.calculate_amount`` usava ``round()`` (banker's
rounding sobre binário: 2.675 -> 2.67), totais de pedido somavam float e o
dashboard agregava com ``float(...)``. Este módulo é a política que domínio,
use cases, repositórios e schemas compartilham:

- Tipo interno: ``Decimal`` quantizado em centavos (escala 2),
  ``ROUND_HALF_UP`` — o padrão que cupons/financeiro já usavam.
- Conversão de entrada: ``Decimal``/``int``/``str`` exatos; ``float`` legado
  (coluna Float, JSON antigo) entra via ``Decimal(str(v))`` (representação
  curta), nunca ``Decimal(v)`` binário. ``bool``/``None``/NaN/Infinity e
  valor fora da faixa levantam ``ValueError`` limpo (422 na borda, nunca
  ``InvalidOperation``/500).
- Faixa: ``|valor| <= 99_999_999.99`` — o teto das colunas
  ``Numeric(10, 2)`` que já guardam pedido/item/financeiro. Valor acima
  disso não caberia no banco; rejeitar na entrada é melhor que estourar
  no INSERT. Agregações (soma de muitos pedidos) NÃO passam por este teto:
  ``sum_money`` soma em Decimal sem quantizar o total contra o teto.
- Sinal: ``money()`` aceita negativo de propósito — estorno, devolução,
  ajuste de caixa e diferença de conferência são negativos legítimos.
  Quem proíbe negativo é o chamador (preço, desconto, amount de pagamento
  novo), via ``non_negative_money``/validação própria. Nunca rejeitar
  negativo "por simplificação" aqui.
- Taxa (percentual ou fixo ambíguo): ``rate()`` é Decimal exato, sem
  quantizar em centavos (2.999% não vira 3.00 antes de aplicar); quem
  quantiza é o resultado monetário. Teto generoso só para barrar
  NaN/Infinity/enorme.
- Serialização: JSON público continua NUMÉRICO (painel/mobile tipam
  ``number``). ``money_to_json_number`` é o único ponto onde Decimal vira
  float, e só como forma de transporte de um valor já em centavos —
  nunca no meio de um cálculo.
- Persistência legada: colunas Float restantes (products.preco,
  payment_methods.fee/discount, payments.amount, preço por segmento)
  recebem ``float(...)`` só no repositório, na escrita; a leitura volta
  por ``money()``/``rate()``. Trocar essas colunas para Numeric é passo
  seguinte documentado no PR (backup + comparação de totais + rollback),
  não migration silenciosa.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import Iterable, Union

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
#: Teto das colunas Numeric(10, 2) existentes (pedido/item/financeiro).
MAX_MONEY = Decimal("99999999.99")
#: Teto de taxa: percentual/fixo absurdo acima disso é erro de entrada.
MAX_RATE = Decimal("1000000")
#: Teto de leitura/agregação (resposta, total_spent): soma de muitos pedidos
#: pode passar do teto de uma coluna; só barra o absurdo (1e30) limpo.
MAX_AGGREGATE = Decimal("999999999999999.99")

MoneyLike = Union[Decimal, int, float, str]


def to_decimal(value: object) -> Decimal:
    """Converte entrada legada/externa em Decimal exato ou ValueError limpo."""
    if isinstance(value, bool) or value is None:
        raise ValueError("valor monetário inválido")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, float):
        # str(float) é a representação curta (2.675 -> "2.675"); Decimal(2.675)
        # carregaria o erro binário 2.67499999... e arredondaria para baixo.
        try:
            result = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError("valor monetário inválido") from exc
    elif isinstance(value, str):
        try:
            result = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError("valor monetário inválido") from exc
    else:
        raise ValueError("valor monetário inválido")
    if not result.is_finite():
        raise ValueError("valor monetário inválido")
    return result


def quantize_money(value: object) -> Decimal:
    """Centavos com ROUND_HALF_UP; enorme vira ValueError, não InvalidOperation.

    Não aplica o teto MAX_MONEY: serve também para resultado de cálculo e
    agregação. O teto de entrada/persistência é de ``money()``.
    -0.00 normaliza para 0.00 (sinal de zero não é dinheiro).
    """
    if not isinstance(value, Decimal):
        value = to_decimal(value)
    if not value.is_finite():
        raise ValueError("valor monetário inválido")
    try:
        # Precisão alta o bastante para quantizar qualquer valor que passou
        # pelo teto, sem depender do contexto global (28) de quem chama.
        with localcontext() as ctx:
            ctx.prec = 50
            result = value.quantize(CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("valor monetário fora da faixa suportada") from exc
    return ZERO if result == 0 else result


def quantize_percentage(value: object) -> Decimal:
    """Percentual com 1 casa HALF_UP em contexto isolado (nunca herda prec global)."""
    with localcontext() as ctx:
        ctx.prec = 50
        try:
            result = to_decimal(value).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        except InvalidOperation as exc:
            raise ValueError("percentual fora da faixa suportada") from exc
    return Decimal("0") if result == 0 else result


def money(value: MoneyLike) -> Decimal:
    """Valor monetário de entrada/persistência: centavos HALF_UP + teto.

    Aceita negativo (estorno/ajuste/diferença); proibir sinal é do chamador.
    """
    result = quantize_money(to_decimal(value))
    if abs(result) > MAX_MONEY:
        raise ValueError("valor monetário fora da faixa suportada")
    return result


def quantized_money(value: MoneyLike) -> Decimal:
    """Centavos HALF_UP para leitura/agregação, sem o teto de coluna."""
    result = quantize_money(to_decimal(value))
    if abs(result) > MAX_AGGREGATE:
        raise ValueError("valor monetário fora da faixa suportada")
    return result


def non_negative_money(value: MoneyLike) -> Decimal:
    """``money()`` + >= 0 (preço, taxa de entrega, desconto, pagamento novo)."""
    result = money(value)
    if result < 0:
        raise ValueError("valor monetário não pode ser negativo")
    return result


def rate(value: object) -> Decimal:
    """Taxa percentual/fixa exata, sem quantizar; finito e dentro do teto."""
    result = to_decimal(value)
    if abs(result) > MAX_RATE:
        raise ValueError("taxa fora da faixa suportada")
    return Decimal("0") if result == 0 else result


def sum_money(values: Iterable[object]) -> Decimal:
    """Soma monetária em Decimal (sem teto: agregação pode passar de um item).

    Cada parcela entra por ``to_decimal`` (float legado via str) e o total
    quantiza em centavos no fim — 10 x 0.10 == 1.00 exato.
    """
    # None é parcela ausente (coluna legada nula); ""/False NÃO são zero —
    # mascarar inválido como 0 esconderia corrupção no total.
    parcels = [Decimal("0") if v is None else to_decimal(v) for v in values]
    # localcontext: a soma não pode herdar prec baixa do contexto global de
    # quem chama (prec=5 transformava 123456.78+0.01 em 123460.00).
    with localcontext() as ctx:
        ctx.prec = 50
        total = sum(parcels, Decimal("0"))
    return quantize_money(total)


def change_due(paid: MoneyLike, total: MoneyLike) -> Decimal:
    """Troco = pago - total, em centavos. Negativo = falta pagar (não é erro)."""
    with localcontext() as ctx:
        ctx.prec = 50
        diff = to_decimal(paid) - to_decimal(total)
    return quantize_money(diff)


def money_to_json_number(value: object) -> float:
    """Único Decimal->float permitido: transporte JSON numérico já em centavos."""
    return float(quantize_money(to_decimal(value)))


def rate_to_json_number(value: object) -> float:
    """Taxa como número JSON (contrato atual), sem quantizar em centavos."""
    return float(rate(value))
