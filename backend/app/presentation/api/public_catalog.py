"""Catálogo público de produtos (Sprint 2.1 — single-company, tenant `default`).

`GET /public/catalog/products` é aditivo e sem autenticação. Devolve apenas
produtos **ativos** do tenant `default` com campos de vitrine:

- `codigo`, `nome`, `tipo`, `preco`, `disponivel` e preços de cartão (quando
  habilitados);
- nada de dados internos: sem id, timestamps, tenant, estoque exato ou
  campos de auditoria.

Disponibilidade usa a mesma autoridade do pedido (`inventory.quantity`; sem
linha de inventário o pedido também recusa, então o catálogo não pode
prometer o que o checkout negaria). Rate limit dedicado por IP em cima do
limite global de leitura.
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.client_ip import client_ip
from app.core.whatsapp_limits import get_whatsapp_limit_store
from app.domain.money import money_to_json_number
from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

router = APIRouter(prefix="/public/catalog", tags=["Public Catalog"])

PUBLIC_TENANT_ID = "default"
CATALOG_IP_LIMIT = 60  # consultas por IP
CATALOG_WINDOW_S = 60  # janela de 1 minuto


class PublicProductResponse(BaseModel):
    """Produto exposto na vitrine pública (sem dados internos)."""

    model_config = ConfigDict(extra="forbid")

    codigo: str
    nome: str
    tipo: str
    preco: float
    disponivel: bool
    cartao_habilitado: bool = False
    preco_cartao_1x: Optional[float] = None
    preco_cartao_2x: Optional[float] = None


@router.get("/products", response_model=List[PublicProductResponse])
def list_public_products(
    request: Request,
    db: Session = Depends(get_db),
) -> List[PublicProductResponse]:
    """Lista os produtos ativos disponíveis na vitrine pública."""
    ip = client_ip(request)
    allowed, _ = get_whatsapp_limit_store().allow(
        f"public_catalog:ip:{ip}",
        CATALOG_IP_LIMIT,
        CATALOG_WINDOW_S,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Muitas consultas ao catálogo. Tente novamente em instantes.",
        )

    product_repo = SQLAlchemyProductRepository(db, PUBLIC_TENANT_ID)
    inventory_repo = SQLAlchemyInventoryRepository(db, PUBLIC_TENANT_ID)

    result: List[PublicProductResponse] = []
    for product in product_repo.listar_todos():
        inventory = inventory_repo.get_by_product(product.codigo)
        available = int(inventory.quantity) if inventory is not None else 0
        result.append(
            PublicProductResponse(
                codigo=product.codigo,
                nome=product.nome,
                tipo=product.tipo,
                preco=money_to_json_number(product.preco),
                disponivel=available > 0,
                cartao_habilitado=bool(product.cartao_habilitado),
                preco_cartao_1x=(
                    money_to_json_number(product.preco_cartao_1x)
                    if product.cartao_habilitado and product.preco_cartao_1x is not None
                    else None
                ),
                preco_cartao_2x=(
                    money_to_json_number(product.preco_cartao_2x)
                    if product.cartao_habilitado and product.preco_cartao_2x is not None
                    else None
                ),
            )
        )
    return result
