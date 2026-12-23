"""Catálogo público de produtos (Sprint 2.1 — single-company, tenant `default`).

`GET /public/catalog/products` é aditivo e sem autenticação. Devolve apenas
produtos **ativos** do tenant `default` com campos de vitrine:

- `codigo`, `nome`, `tipo`, `preco`, `disponivel`, preços de cartão (quando
  habilitados) e campos opcionais de vitrine (`descricao`, `unidade`,
  `imagem_url`);
- nada de dados internos: sem id, timestamps, tenant, estoque exato ou
  campos de auditoria.

Disponibilidade usa a mesma autoridade do pedido (`inventory.available_quantity`
= `quantity - reserved_quantity`; sem linha de inventário o pedido também
recusa, então o catálogo não pode prometer o que o checkout negaria). Produtos
com termo bloqueado para novas vendas (`commerce.blocked_product_terms`) também
ficam fora da vitrine.

`GET /public/catalog/config` expõe as regras comerciais configuradas pelo
responsável (mensagem de bloqueio, taxa, mínimo, horário, bairros e formas de
pagamento ativas) para o site montar o checkout sem valores hardcoded. Rate
limit dedicado por IP em cima do limite global de leitura.
"""

from __future__ import annotations

import hashlib
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.application.commerce.config import (
    load_blocked_product_terms,
    load_commercial_config,
    product_matches_blocked_terms,
)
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
    descricao: Optional[str] = None
    unidade: Optional[str] = None
    imagem_url: Optional[str] = None


class PublicPaymentMethodOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    name: str


class PublicOpeningHours(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: str
    end: str


class PublicCommerceConfigResponse(BaseModel):
    """Configuração comercial pública (sem dados internos/credenciais)."""

    model_config = ConfigDict(extra="forbid")

    ordering_enabled: bool
    message: Optional[str] = None
    delivery_fee: Optional[float] = None
    minimum_order: Optional[float] = None
    opening_hours: PublicOpeningHours
    working_days: List[int]
    weekly_schedule: Dict[str, Optional[PublicOpeningHours]] = {}
    delivery_neighborhoods: List[str]
    payment_methods: List[PublicPaymentMethodOption]
    cancellation_policy: str


def _enforce_catalog_rate_limit(request: Request, scope: str) -> None:
    ip = client_ip(request)
    allowed, _ = get_whatsapp_limit_store().allow(
        f"public_catalog:{scope}:ip:{ip}",
        CATALOG_IP_LIMIT,
        CATALOG_WINDOW_S,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Muitas consultas ao catálogo. Tente novamente em instantes.",
        )


@router.get("/config", response_model=PublicCommerceConfigResponse)
def get_public_commercial_config(
    request: Request,
    db: Session = Depends(get_db),
) -> PublicCommerceConfigResponse:
    """Regras comerciais que o site precisa para montar o checkout."""
    _enforce_catalog_rate_limit(request, "config")
    config = load_commercial_config(db, PUBLIC_TENANT_ID).to_public_dict()
    return PublicCommerceConfigResponse(**config)


class PublicCatalogVersionResponse(BaseModel):
    """Versão opaca do catálogo para polling/reconexão do site.

    Muda a cada commit que altera produtos ativos, disponibilidade ou preços.
    O cliente compara o valor e recarrega a vitrine; idempotente e seguro
    (nenhum dado interno, sem contagem de estoque).
    """

    model_config = ConfigDict(extra="forbid")

    version: str


def _catalog_version(db: Session) -> str:
    product_repo = SQLAlchemyProductRepository(db, PUBLIC_TENANT_ID)
    inventory_repo = SQLAlchemyInventoryRepository(db, PUBLIC_TENANT_ID)
    blocked_terms = load_blocked_product_terms(db, PUBLIC_TENANT_ID)
    parts: List[str] = []
    for product in sorted(product_repo.listar_todos(), key=lambda p: p.codigo):
        if product_matches_blocked_terms(product, blocked_terms):
            continue
        inventory = inventory_repo.get_by_product(product.codigo)
        available = int(inventory.available_quantity) if inventory is not None else 0
        updated = getattr(inventory, "updated_at", None) or getattr(product, "updated_at", None)
        parts.append(
            "|".join(
                [
                    str(product.codigo),
                    str(product.nome),
                    str(product.preco),
                    str(bool(product.cartao_habilitado)),
                    str(getattr(product, "preco_cartao_1x", None)),
                    str(getattr(product, "preco_cartao_2x", None)),
                    "1" if available > 0 else "0",
                    updated.isoformat() if updated is not None and hasattr(updated, "isoformat") else str(updated),
                ]
            )
        )
    raw = "\n".join(parts) + "\n" + str(round(float(load_commercial_config(db, PUBLIC_TENANT_ID).delivery_fee or 0), 2))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


@router.get("/version", response_model=PublicCatalogVersionResponse)
def get_public_catalog_version(
    request: Request,
    db: Session = Depends(get_db),
) -> PublicCatalogVersionResponse:
    """Versão do catálogo público para atualização automática por polling."""
    _enforce_catalog_rate_limit(request, "version")
    return PublicCatalogVersionResponse(version=_catalog_version(db))


@router.get("/products", response_model=List[PublicProductResponse])
def list_public_products(
    request: Request,
    db: Session = Depends(get_db),
) -> List[PublicProductResponse]:
    """Lista os produtos ativos disponíveis na vitrine pública."""
    _enforce_catalog_rate_limit(request, "products")

    product_repo = SQLAlchemyProductRepository(db, PUBLIC_TENANT_ID)
    inventory_repo = SQLAlchemyInventoryRepository(db, PUBLIC_TENANT_ID)
    blocked_terms = load_blocked_product_terms(db, PUBLIC_TENANT_ID)

    result: List[PublicProductResponse] = []
    for product in product_repo.listar_todos():
        if product_matches_blocked_terms(product, blocked_terms):
            continue
        inventory = inventory_repo.get_by_product(product.codigo)
        available = int(inventory.available_quantity) if inventory is not None else 0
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
                descricao=product.descricao,
                unidade=product.unidade,
                imagem_url=product.imagem_url,
            )
        )
    return result
