"""
OrderItem Domain Entity — Entidade de negócio do Item do Pedido.

Regras de Negócio:
- Cada item pertence a um pedido
- O preço unitário é registrado no momento da criação (snapshot)
- O preço histórico NUNCA é alterado
- Subtotal = quantity × unit_price
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from app.domain.money import ZERO, non_negative_money, quantize_money


@dataclass
class OrderItem:
    """Entidade de domínio do Item do Pedido."""

    order_codigo: str
    product_codigo: str
    product_nome: str
    quantity: int
    unit_price: Decimal

    id: Optional[int] = None
    subtotal: Optional[Decimal] = None
    created_at: Optional[datetime] = None

    def __post_init__(self):
        """Validações de negócio após construção."""
        if not self.order_codigo:
            raise ValueError("Código do pedido é obrigatório")
        if not self.product_codigo:
            raise ValueError("Código do produto é obrigatório")
        if not self.product_nome:
            raise ValueError("Nome do produto é obrigatório")
        if self.quantity <= 0:
            raise ValueError("Quantidade deve ser maior que 0")
        # Decimal em centavos (float legado entra via str, nunca binário);
        # preço negativo/enorme/NaN falha limpo aqui, não no banco.
        self.unit_price = non_negative_money(self.unit_price)

        # Subtotal sempre derivado em Decimal — valor vindo de fora (coluna
        # legada) é requantizado, não confiado como float.
        if self.subtotal is None:
            self.subtotal = quantize_money(self.quantity * self.unit_price)
        else:
            self.subtotal = quantize_money(self.subtotal)

    @property
    def valor_total(self) -> Decimal:
        """Retorna o valor total do item (Decimal em centavos)."""
        return quantize_money(self.quantity * self.unit_price)
