"""
Product Repository Implementation — Implementação SQLAlchemy do repositório de produtos.
"""

from typing import Optional, List
from sqlalchemy.orm import Session
from app.domain.money import money
from app.domain.product.entity import Product
from app.domain.product.repository import ProductRepository
from app.domain.product.retired import is_retired_product_code
from app.infrastructure.repositories.product_model import ProductModel
from app.infrastructure.repositories.tenant_mixin import TenantMixin


class SQLAlchemyProductRepository(TenantMixin, ProductRepository):
    """Implementação do repositório de produtos usando SQLAlchemy."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db, tenant_id)

    def _to_entity(self, model: ProductModel) -> Product:
        return Product(
            id=model.id,
            codigo=model.codigo or "",
            nome=model.nome,
            tipo=model.tipo,
            # Colunas Float legadas entram pela política única (float via str).
            preco=money(model.preco),
            cartao_habilitado=bool(model.cartao_habilitado),
            preco_cartao_1x=money(model.preco_cartao_1x) if model.preco_cartao_1x is not None else None,
            preco_cartao_2x=money(model.preco_cartao_2x) if model.preco_cartao_2x is not None else None,
            descricao=model.descricao,
            unidade=model.unidade or "UN",
            imagem_url=model.imagem_url,
            estoque=model.estoque or 0,
            ativo=bool(model.ativo),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    def _to_model(self, entity: Product) -> ProductModel:
        if entity.id:
            model = self._filter_by_tenant(ProductModel).filter(ProductModel.id == entity.id).first()
            if model:
                model.codigo = entity.codigo
                model.nome = entity.nome
                model.tipo = entity.tipo
                model.preco = float(entity.preco)  # coluna Float legada; domínio é Decimal
                model.cartao_habilitado = entity.cartao_habilitado
                model.preco_cartao_1x = float(entity.preco_cartao_1x) if entity.preco_cartao_1x is not None else None
                model.preco_cartao_2x = float(entity.preco_cartao_2x) if entity.preco_cartao_2x is not None else None
                model.descricao = entity.descricao
                model.unidade = entity.unidade
                model.imagem_url = entity.imagem_url
                model.estoque = entity.estoque
                model.ativo = entity.ativo
                return model

        return ProductModel(
            tenant_id=self.tenant_id,
            codigo=entity.codigo,
            nome=entity.nome,
            tipo=entity.tipo,
            preco=float(entity.preco),
            cartao_habilitado=entity.cartao_habilitado,
            preco_cartao_1x=float(entity.preco_cartao_1x) if entity.preco_cartao_1x is not None else None,
            preco_cartao_2x=float(entity.preco_cartao_2x) if entity.preco_cartao_2x is not None else None,
            descricao=entity.descricao,
            unidade=entity.unidade,
            imagem_url=entity.imagem_url,
            estoque=entity.estoque,
            ativo=entity.ativo,
        )

    def criar(self, product: Product, *, commit: bool = True) -> Product:
        model = self._to_model(product)
        model.tenant_id = self.tenant_id
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return self._to_entity(model)

    def buscar_por_codigo(self, codigo: str) -> Optional[Product]:
        model = self._filter_by_tenant(ProductModel).filter(ProductModel.codigo == codigo).first()
        return self._to_entity(model) if model else None

    def buscar_por_id(self, id: int) -> Optional[Product]:
        model = self._filter_by_tenant(ProductModel).filter(ProductModel.id == id).first()
        return self._to_entity(model) if model else None

    def listar_todos(self) -> List[Product]:
        models = self._filter_by_tenant(ProductModel).filter(ProductModel.ativo == True).all()
        return [self._to_entity(m) for m in models]

    def atualizar(self, product: Product) -> Product:
        model = self._to_model(product)
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model)

    def desativar(self, codigo: str) -> Optional[Product]:
        model = self._filter_by_tenant(ProductModel).filter(ProductModel.codigo == codigo).first()
        if not model:
            return None
        model.ativo = False
        model.updated_at = __import__("datetime").datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return self._to_entity(model)

    def proximo_codigo(self) -> str:
        """Próximo código numérico sequencial do tenant.

        Códigos legados/importados não numéricos (ex.: `P332EE`) são ignorados
        em vez de quebrar o cadastro; a varredura usa o maior código numérico,
        como no repositório de pedidos.
        """
        rows = (
            self._filter_by_tenant(ProductModel)
            .with_entities(ProductModel.codigo)
            .all()
        )
        maior = 0
        for (codigo,) in rows:
            texto = str(codigo or "").strip()
            if texto.isdigit():
                maior = max(maior, int(texto))
        candidate = maior + 1
        while is_retired_product_code(f"{candidate:06d}"):
            candidate += 1
        return f"{candidate:06d}"
