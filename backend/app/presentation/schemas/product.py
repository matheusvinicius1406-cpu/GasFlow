"""
Product Schemas — Schemas Pydantic para request/response da API de produtos.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel

from app.presentation.schemas.money import Money, NonNegativeMoney


class ProductCreate(BaseModel):
    nome: str
    tipo: str
    preco: NonNegativeMoney
    estoque: int = 0
    cartao_habilitado: bool = False
    preco_cartao_1x: Optional[NonNegativeMoney] = None
    preco_cartao_2x: Optional[NonNegativeMoney] = None
    descricao: Optional[str] = None
    unidade: Optional[str] = None
    imagem_url: Optional[str] = None


class ProductUpdate(BaseModel):
    nome: Optional[str] = None
    tipo: Optional[str] = None
    # Entrada que persiste: negativo/enorme é 422, não preço válido.
    preco: Optional[NonNegativeMoney] = None
    estoque: Optional[int] = None
    ativo: Optional[bool] = None
    cartao_habilitado: Optional[bool] = None
    preco_cartao_1x: Optional[NonNegativeMoney] = None
    preco_cartao_2x: Optional[NonNegativeMoney] = None
    descricao: Optional[str] = None
    unidade: Optional[str] = None
    imagem_url: Optional[str] = None


class ProductResponse(BaseModel):
    model_config = {"from_attributes": True}

    codigo: str
    nome: str
    tipo: str
    preco: Money
    estoque: int
    ativo: bool
    cartao_habilitado: bool = False
    preco_cartao_1x: Optional[Money] = None
    preco_cartao_2x: Optional[Money] = None
    descricao: Optional[str] = None
    unidade: Optional[str] = None
    imagem_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime
