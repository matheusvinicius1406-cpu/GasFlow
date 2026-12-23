"""
Order API Routes — FASE 7.1

Passes inventory_repo to use cases for atomic stock operations.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository
from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository
from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.infrastructure.repositories.delivery_repository import SQLAlchemyDeliveryDriverRepository
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.crm_extras_repository import SQLAlchemySegmentPriceRepository
from app.infrastructure.repositories.financial_repositories import (
    SQLAlchemyReceivableRepository,
    SQLAlchemyFinancialLedgerRepository,
)
from app.application.order.use_cases import (
    CreateOrderUseCase,
    GetOrderUseCase,
    ListOrdersUseCase,
    UpdateOrderStatusUseCase,
    AssignDriverUseCase,
)
from app.presentation.schemas.order import (
    OrderCreate,
    OrderResponse,
    OrderDetailResponse,
    OrderStatusUpdate,
    AssignDriverRequest,
)
from app.domain.money import money_to_json_number
from app.presentation.dependencies import get_tenant_context, require_permission
from app.domain.security.models import TenantContext
from app.domain.events.event_bus import (
    EventType,
    publish_order_event,
)


logger = logging.getLogger("gasflow.orders")


def _safe_auto_print(order_id: str, tenant_id: str, order_status: str, db=None) -> None:
    """F3: dispara o auto-print sem nunca falhar a requisição de status.

    F10.7: o cupom é montado a partir do PEDIDO REAL dentro do PrintQueueService
    (antes o hook passava items=[], total=0 e "Cliente" fixo — o cupom saía
    vazio mesmo quando a impressão funcionava). A sessão do endpoint é
    reaproveitada para o pedido estar visível na mesma transação.
    """
    try:
        from app.application.delivery.auto_print_trigger import AutoPrintTrigger

        AutoPrintTrigger().maybe_auto_print(
            order_id=order_id,
            tenant_id=tenant_id,
            order_status=order_status,
            db=db,
        )
    except Exception as exc:  # F3.5: loga antes de engolir (não é silencioso)
        logger.warning("auto-print falhou: %s", exc, extra={"order_id": order_id}, exc_info=True)


router = APIRouter(prefix="/orders", tags=["Orders"])


def _get_repositories(db: Session = Depends(get_db), ctx: TenantContext = Depends(get_tenant_context)):
    return {
        # A sessão também vai no dict: o auto-print precisa enxergar o pedido
        # recém-atualizado (mesma transação).
        "db": db,
        "order": SQLAlchemyOrderRepository(db, ctx.tenant_id),
        "order_item": SQLAlchemyOrderItemRepository(db, ctx.tenant_id),
        "client": SQLAlchemyClientRepository(db, ctx.tenant_id),
        "product": SQLAlchemyProductRepository(db, ctx.tenant_id),
        "delivery": SQLAlchemyDeliveryDriverRepository(db, ctx.tenant_id),
        "inventory": SQLAlchemyInventoryRepository(db, ctx.tenant_id),
    }


@router.post("/", response_model=OrderResponse)
def create_order(
    order: OrderCreate,
    repos: dict = Depends(_get_repositories),
    ctx: TenantContext = Depends(require_permission("order.create")),
):
    try:
        use_case = CreateOrderUseCase(
            order_repo=repos["order"],
            order_item_repo=repos["order_item"],
            client_repo=repos["client"],
            product_repo=repos["product"],
            inventory_repo=repos["inventory"],
            # P1 §9.4: preço por segmento resolvido no backend, a partir do
            # `tipo` do cliente — o corpo da requisição não escolhe preço.
            pricing_repo=SQLAlchemySegmentPriceRepository(db=repos["db"], tenant_id=ctx.tenant_id),
        )
        created = use_case.execute(order.model_dump())
        # Notify operators in realtime: new order appears on the dashboard.
        publish_order_event(
            EventType.ORDER_CREATED,
            created.codigo,
            ctx.tenant_id,
            data={
                "codigo": created.codigo,
                "status": created.status.value,
                "total": money_to_json_number(created.total),
                "client_codigo": created.client_codigo,
                "item_count": len(created.items) if created.items else 0,
            },
        )
        return created
    except HTTPException:
        # Erros de contrato/negócio com status próprio (ex.: 404) não podem ser
        # rebaixados a 422 pelo catch genérico abaixo.
        raise
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/", response_model=list[OrderResponse])
def list_orders(
    status: Optional[str] = Query(default=None),
    repos: dict = Depends(_get_repositories),
    _ctx: TenantContext = Depends(require_permission("order.read")),
):
    use_case = ListOrdersUseCase(repos["order"])
    return use_case.execute(status=status)


@router.get("/{codigo}", response_model=OrderDetailResponse)
def get_order(
    codigo: str,
    repos: dict = Depends(_get_repositories),
    _ctx: TenantContext = Depends(require_permission("order.read")),
):
    use_case = GetOrderUseCase(
        order_repo=repos["order"],
        order_item_repo=repos["order_item"],
    )
    order = use_case.execute(codigo)
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    return order


@router.patch("/{codigo}/status", response_model=OrderResponse)
def update_order_status(
    codigo: str,
    data: OrderStatusUpdate,
    repos: dict = Depends(_get_repositories),
    ctx: TenantContext = Depends(require_permission("order.update")),
):
    try:
        use_case = UpdateOrderStatusUseCase(
            repository=repos["order"],
            inventory_repo=repos["inventory"],
            order_item_repo=repos["order_item"],
            # FASE 8: confirmar o pedido materializa o recebível (sem ele o
            # pagamento devolve 400 e o aging de Clientes fica vazio).
            receivable_repo=SQLAlchemyReceivableRepository(repos["db"], ctx.tenant_id),
            ledger_repo=SQLAlchemyFinancialLedgerRepository(repos["db"], ctx.tenant_id),
        )
        order = use_case.execute(codigo, data.status, actor_id=ctx.user_id)
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado")
        publish_order_event(
            EventType.ORDER_UPDATED,
            order.codigo,
            ctx.tenant_id,
            data={
                "codigo": order.codigo,
                "status": order.status.value,
                "total": money_to_json_number(order.total),
                "client_codigo": order.client_codigo,
            },
        )
        # F3 — auto-print: se o pedido entrou em status elegível
        # (setting printer.auto_print.min_status), cria o job uma única vez.
        # O cupom usa os dados REAIS do pedido (F10.7).
        _safe_auto_print(
            order_id=order.codigo,
            tenant_id=ctx.tenant_id,
            order_status=order.status.value,
            db=repos.get("db"),
        )
        return order
    except HTTPException:
        # O 404 de pedido inexistente era capturado pelo catch genérico e virava
        # 422 com o texto "404: Pedido não encontrado" — o cliente via erro de
        # validação onde o correto é recurso ausente.
        raise
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.patch("/{codigo}/assign-driver", response_model=OrderResponse)
def assign_driver(
    codigo: str,
    data: AssignDriverRequest,
    repos: dict = Depends(_get_repositories),
    ctx: TenantContext = Depends(require_permission("order.update")),
):
    try:
        use_case = AssignDriverUseCase(
            order_repo=repos["order"],
            driver_repo=repos["delivery"],
        )
        order = use_case.execute(codigo, data.delivery_driver_codigo)
        if not order:
            raise HTTPException(status_code=404, detail="Pedido não encontrado")
        publish_order_event(
            EventType.ORDER_UPDATED,
            order.codigo,
            ctx.tenant_id,
            data={
                "codigo": order.codigo,
                "status": order.status.value,
                "delivery_driver_codigo": order.delivery_driver_codigo,
            },
        )
        return order
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
