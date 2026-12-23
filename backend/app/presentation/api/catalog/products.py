"""
Product API Routes — Endpoints REST para produtos.
"""

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.application.product.use_cases import (
    CreateProductUseCase,
    GetProductUseCase,
    ListProductsUseCase,
    UpdateProductUseCase,
    DisableProductUseCase,
)
from app.presentation.schemas.product import ProductCreate, ProductUpdate, ProductResponse
from app.presentation.dependencies import get_tenant_context, require_permission
from app.domain.security.models import TenantContext


router = APIRouter(prefix="/products", tags=["Products"])


def _get_repository(db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)):
    return SQLAlchemyProductRepository(db, ctx.tenant_id)


def _get_inventory_repository(
    db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)
):
    return SQLAlchemyInventoryRepository(db, ctx.tenant_id)


@router.post("/", response_model=ProductResponse)
def create_product(
    product: ProductCreate,
    repository: SQLAlchemyProductRepository = Depends(_get_repository),
    inventory: SQLAlchemyInventoryRepository = Depends(_get_inventory_repository),
    _ctx: TenantContext = Depends(require_permission("product.create")),
):
    use_case = CreateProductUseCase(repository)
    # Cadastro + entrada inicial de estoque são UMA transação: se a entrada
    # falhar, o produto não pode ficar cadastrado com saldo inconsistente.
    try:
        created = use_case.execute(product.model_dump(), commit=False)
        # `estoque` do cadastro é entrada inicial de verdade: desde a FASE 7 a
        # autoridade é a tabela `inventory`. Sem esta semeadura o produto nascia
        # com estoque no cadastro e o primeiro pedido recusava com
        # "Estoque insuficiente ... Disponível: 0".
        if created.estoque > 0:
            inventory.add_stock_atomic(
                created.codigo,
                created.estoque,
                reason="Estoque inicial (cadastro de produto)",
                created_by=_ctx.user_id,
            )
        else:
            repository.db.commit()
    except Exception:
        repository.db.rollback()
        raise
    return created


@router.get("/", response_model=list[ProductResponse])
def list_products(
    repository: SQLAlchemyProductRepository = Depends(_get_repository),
    _ctx: TenantContext = Depends(require_permission("product.read")),
):
    use_case = ListProductsUseCase(repository)
    return use_case.execute()


@router.get("/{codigo}", response_model=ProductResponse)
def get_product(
    codigo: str,
    repository: SQLAlchemyProductRepository = Depends(_get_repository),
    _ctx: TenantContext = Depends(require_permission("product.read")),
):
    use_case = GetProductUseCase(repository)
    product = use_case.execute(codigo)
    if not product:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    return product


@router.put("/{codigo}", response_model=ProductResponse)
def update_product(
    codigo: str,
    data: ProductUpdate,
    repository: SQLAlchemyProductRepository = Depends(_get_repository),
    _ctx: TenantContext = Depends(require_permission("product.write")),
):
    payload = data.model_dump(exclude_unset=True)
    if payload.get("estoque") is not None:
        raise HTTPException(
            status_code=422,
            detail="Estoque é gerenciado pelo inventário; use entrada/ajuste em /inventory",
        )
    use_case = UpdateProductUseCase(repository)
    product = use_case.execute(codigo, payload)
    if not product:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    return product


@router.patch("/{codigo}/disable", response_model=ProductResponse)
def disable_product(
    codigo: str,
    repository: SQLAlchemyProductRepository = Depends(_get_repository),
    _ctx: TenantContext = Depends(require_permission("product.write")),
):
    use_case = DisableProductUseCase(repository)
    product = use_case.execute(codigo)
    if not product:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    return product
