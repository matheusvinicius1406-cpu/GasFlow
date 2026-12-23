"""
Product Use Cases — Casos de uso do Produto.
"""

from datetime import datetime
from typing import Optional, List
from app.domain.money import non_negative_money
from app.domain.product.entity import Product
from app.domain.product.repository import ProductRepository


class CreateProductUseCase:
    """Caso de uso: Criar um novo produto."""

    def __init__(self, repository: ProductRepository):
        self.repository = repository

    def execute(self, data: dict, *, commit: bool = True) -> Product:
        codigo = self.repository.proximo_codigo()

        product = Product(
            codigo=codigo,
            nome=data["nome"],
            tipo=data["tipo"],
            preco=data["preco"],
            estoque=data.get("estoque", 0),
            cartao_habilitado=data.get("cartao_habilitado", False),
            preco_cartao_1x=data.get("preco_cartao_1x"),
            preco_cartao_2x=data.get("preco_cartao_2x"),
            descricao=data.get("descricao"),
            unidade=data.get("unidade") or "UN",
            imagem_url=data.get("imagem_url"),
            ativo=True,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        if not commit:
            return self.repository.criar(product, commit=False)
        return self.repository.criar(product)


class GetProductUseCase:
    """Caso de uso: Buscar produto por código."""

    def __init__(self, repository: ProductRepository):
        self.repository = repository

    def execute(self, codigo: str) -> Optional[Product]:
        return self.repository.buscar_por_codigo(codigo)


class ListProductsUseCase:
    """Caso de uso: Listar todos os produtos."""

    def __init__(self, repository: ProductRepository):
        self.repository = repository

    def execute(self) -> List[Product]:
        return self.repository.listar_todos()


class UpdateProductUseCase:
    """Caso de uso: Atualizar produto."""

    def __init__(self, repository: ProductRepository):
        self.repository = repository

    def execute(self, codigo: str, data: dict) -> Optional[Product]:  # noqa: C901
        product = self.repository.buscar_por_codigo(codigo)
        if not product:
            return None

        if data.get("nome") is not None:
            product.nome = data["nome"]
        if data.get("tipo") is not None:
            product.tipo = data["tipo"]
        if data.get("preco") is not None:
            product.atualizar_preco(data["preco"])
        if data.get("estoque") is not None:
            product.estoque = data["estoque"]
        if data.get("ativo") is not None:
            product.ativo = data["ativo"]
        if data.get("cartao_habilitado") is not None:
            product.cartao_habilitado = data["cartao_habilitado"]
        if "preco_cartao_1x" in data:
            v = data["preco_cartao_1x"]
            product.preco_cartao_1x = non_negative_money(v) if v is not None else None
        if "preco_cartao_2x" in data:
            v = data["preco_cartao_2x"]
            product.preco_cartao_2x = non_negative_money(v) if v is not None else None
        if "descricao" in data:
            v = data["descricao"]
            product.descricao = str(v).strip() or None if v is not None else None
        if data.get("unidade") is not None:
            product.unidade = str(data["unidade"]).strip()[:20] or "UN"
        if "imagem_url" in data:
            v = data["imagem_url"]
            product.imagem_url = str(v).strip() or None if v is not None else None

        product.updated_at = datetime.utcnow()
        return self.repository.atualizar(product)


class DisableProductUseCase:
    """Caso de uso: Desativar produto."""

    def __init__(self, repository: ProductRepository):
        self.repository = repository

    def execute(self, codigo: str) -> Optional[Product]:
        return self.repository.desativar(codigo)
