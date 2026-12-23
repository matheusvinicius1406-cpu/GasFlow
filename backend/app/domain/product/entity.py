"""
Product Domain Entity — Entidade de negócio do Produto.

Regras de Negócio:
- Todo produto possui código único
- Produto possui nome, tipo (GÁS/ÁGUA), preço e estoque
- Produto pode ser desativado (nunca apagado)
- Estoque não pode ficar negativo
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from app.domain.money import non_negative_money


@dataclass
class Product:
    """Entidade de domínio do Produto."""

    codigo: str
    nome: str
    tipo: str  # GAS / AGUA
    preco: Decimal
    estoque: int = 0

    # Pagamento no cartão (opcional): habilitado + valores 1x/2x.
    cartao_habilitado: bool = False
    preco_cartao_1x: Optional[Decimal] = None
    preco_cartao_2x: Optional[Decimal] = None

    # Vitrine/cadastro (aditivo, opcional).
    descricao: Optional[str] = None
    unidade: str = "UN"
    imagem_url: Optional[str] = None

    id: Optional[int] = None
    ativo: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    def __post_init__(self):
        """Validações de negócio após construção."""
        if not self.codigo or len(self.codigo) != 6:
            raise ValueError("Código do produto deve ter 6 dígitos")
        if not self.nome or not self.nome.strip():
            raise ValueError("Nome do produto é obrigatório")
        # Decimal em centavos; float da coluna legada entra via str.
        self.preco = non_negative_money(self.preco)
        if self.preco_cartao_1x is not None:
            self.preco_cartao_1x = non_negative_money(self.preco_cartao_1x)
        if self.preco_cartao_2x is not None:
            self.preco_cartao_2x = non_negative_money(self.preco_cartao_2x)
        if self.estoque < 0:
            raise ValueError("Estoque do produto não pode ser negativo")
        self.unidade = (self.unidade or "UN").strip()[:20] or "UN"
        if self.descricao is not None:
            self.descricao = self.descricao.strip() or None
        if self.imagem_url is not None:
            self.imagem_url = self.imagem_url.strip() or None

    def baixar_estoque(self, quantidade: int):
        """Baixa estoque do produto."""
        if quantidade <= 0:
            raise ValueError("Quantidade deve ser maior que 0")
        if self.estoque < quantidade:
            raise ValueError(f"Estoque insuficiente. Disponível: {self.estoque}, solicitado: {quantidade}")
        self.estoque -= quantidade
        self.updated_at = datetime.utcnow()

    def repor_estoque(self, quantidade: int):
        """Repor estoque do produto."""
        if quantidade <= 0:
            raise ValueError("Quantidade deve ser maior que 0")
        self.estoque += quantidade
        self.updated_at = datetime.utcnow()

    def atualizar_preco(self, novo_preco):
        """Atualiza o preço do produto (Decimal em centavos, >= 0)."""
        self.preco = non_negative_money(novo_preco)
        self.updated_at = datetime.utcnow()

    def desativar(self):
        """Desativa o produto (soft delete)."""
        self.ativo = False
        self.updated_at = datetime.utcnow()
