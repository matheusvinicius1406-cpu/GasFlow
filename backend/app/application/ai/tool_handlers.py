"""Handlers reais das ferramentas do GasFlow AI (Fase 2).

Cada handler funciona com o ``ToolRuntime``: abre a própria sessão, escopa pelo
tenant autenticado e devolve um dicionário serializável. Nenhum handler aceita
SQL, caminho de arquivo, comando de sistema ou nome de função arbitrário.

Regra de ouro: ferramentas de preparação devolvem RASCUNHOS. Elas nunca gravam
nem enviam nada — a confirmação humana é o único caminho para uma operação.
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from app.application.ai.tool_runtime import ToolExecutionError, ToolRuntime


# ── helpers ────────────────────────────────────────────────


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _enum(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _optional_float(value: Optional[object]) -> Optional[float]:
    """Converte para `float` preservando `None` (mypy não estreita `getattr`)."""
    return None if value is None else float(str(value))


def _client_payload(client) -> Dict[str, Any]:
    return {
        "codigo": client.codigo,
        "nome": client.nome,
        "telefone": client.telefone,
        "email": getattr(client, "email", None),
        "tipo": getattr(client, "tipo", None),
        "bairro": getattr(client, "bairro", None),
        "ativo": getattr(client, "ativo", True),
    }


def _order_payload(order) -> Dict[str, Any]:
    return {
        "codigo": order.codigo,
        "client_codigo": order.client_codigo,
        "status": _enum(order.status),
        "total": float(order.total or 0),
        "payment_status": _enum(getattr(order, "payment_status", None)),
        "created_at": _iso(getattr(order, "created_at", None)),
    }


def _ensure(value: Any, field: str) -> Any:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ToolExecutionError("MISSING_ARGUMENT", f"'{field}' é obrigatório")
    return value


# ── Clientes ───────────────────────────────────────────────


def search_customers(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository

    with rt.session() as db:
        repo = SQLAlchemyClientRepository(db, rt.tenant_id)
        clients, total = repo.buscar(
            query=(args.get("query") or "").strip(),
            ativo=True,
            page=1,
            page_size=int(args.get("limit", 10)),
        )
        return {"total": total, "items": [_client_payload(c) for c in clients]}


def get_customer_profile(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.application.client.use_cases import Customer360UseCase
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.financial_repositories import SQLAlchemyReceivableRepository
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    codigo = _ensure(args.get("customer_codigo"), "customer_codigo")
    with rt.session() as db:
        repo = SQLAlchemyClientRepository(db, rt.tenant_id)
        client = repo.buscar_por_codigo(codigo)
        if not client:
            raise ToolExecutionError("CUSTOMER_NOT_FOUND", "Cliente não encontrado")
        uc = Customer360UseCase(
            repo,
            SQLAlchemyOrderRepository(db, rt.tenant_id),
            receivable_repository=SQLAlchemyReceivableRepository(db, rt.tenant_id),
        )
        profile = uc.execute(codigo) or {}
        customer_payload = _client_payload(client)
        customer_payload.update(
            {
                "rua": getattr(client, "rua", None),
                "numero": getattr(client, "numero", None),
                "complemento": getattr(client, "complemento", None),
                "referencia": getattr(client, "referencia", None),
            }
        )
        profile["customer"] = customer_payload
        return profile


def get_customer_history(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    codigo = _ensure(args.get("customer_codigo"), "customer_codigo")
    limit = int(args.get("limit", 20))
    with rt.session() as db:
        client = SQLAlchemyClientRepository(db, rt.tenant_id).buscar_por_codigo(codigo)
        if not client:
            raise ToolExecutionError("CUSTOMER_NOT_FOUND", "Cliente não encontrado")
        orders = SQLAlchemyOrderRepository(db, rt.tenant_id).get_customer_orders(codigo)
        interactions = _customer_interactions(db, rt.tenant_id, codigo, client.telefone)
        return {
            "customer_codigo": codigo,
            "orders": [_order_payload(o) for o in orders[:limit]],
            "interactions": interactions,
            "total_orders": len(orders),
        }


def get_customer_orders(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    codigo = _ensure(args.get("customer_codigo"), "customer_codigo")
    with rt.session() as db:
        orders = SQLAlchemyOrderRepository(db, rt.tenant_id).get_customer_orders(codigo)
        return {
            "customer_codigo": codigo,
            "count": len(orders),
            "items": [_order_payload(o) for o in orders[: int(args.get("limit", 20))]],
        }


def _customer_interactions(db, tenant_id: str, codigo: str, telefone: str) -> List[Dict[str, Any]]:
    """Metadados de conversa — sem copiar o conteúdo das mensagens para a IA."""
    from sqlalchemy import func

    from app.infrastructure.repositories.whatsapp_model import (
        WhatsAppConversationModel,
        WhatsAppMessageModel,
    )

    q = db.query(WhatsAppConversationModel).filter(WhatsAppConversationModel.tenant_id == tenant_id)
    q = q.filter(
        (WhatsAppConversationModel.client_codigo == codigo) | (WhatsAppConversationModel.phone_number == telefone)
    )
    conversations = q.order_by(WhatsAppConversationModel.updated_at.desc()).limit(10).all()
    result = []
    for conv in conversations:
        count = (
            db.query(func.count(WhatsAppMessageModel.id))
            .filter(WhatsAppMessageModel.conversation_id == conv.id)
            .scalar()
            or 0
        )
        result.append(
            {
                "conversation_id": conv.id,
                "status": conv.status,
                "channel": conv.account_id,
                "messages": int(count),
                "last_message_at": _iso(conv.last_message_at),
            }
        )
    return result


def get_customer_interactions(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository

    codigo = _ensure(args.get("customer_codigo"), "customer_codigo")
    with rt.session() as db:
        client = SQLAlchemyClientRepository(db, rt.tenant_id).buscar_por_codigo(codigo)
        if not client:
            raise ToolExecutionError("CUSTOMER_NOT_FOUND", "Cliente não encontrado")
        interactions = _customer_interactions(db, rt.tenant_id, codigo, client.telefone)
        return {"customer_codigo": codigo, "count": len(interactions), "items": interactions}


# ── Pedidos ────────────────────────────────────────────────


def search_orders(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.domain.order.entity import OrderStatus
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    status = None
    if args.get("status"):
        try:
            status = OrderStatus(str(args["status"]).upper())
        except ValueError as exc:
            raise ToolExecutionError("INVALID_STATUS", f"status inválido: {args['status']}") from exc

    with rt.session() as db:
        orders = SQLAlchemyOrderRepository(db, rt.tenant_id).listar_todos(status=status)
        client = args.get("client_codigo")
        if client:
            orders = [o for o in orders if o.client_codigo == client]
        limit = int(args.get("limit", 20))
        return {"count": len(orders), "items": [_order_payload(o) for o in orders[:limit]]}


def get_order_status(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    codigo = _ensure(args.get("order_codigo"), "order_codigo")
    with rt.session() as db:
        order = SQLAlchemyOrderRepository(db, rt.tenant_id).buscar_por_codigo(codigo)
        if not order:
            raise ToolExecutionError("ORDER_NOT_FOUND", "Pedido não encontrado")
        return _order_payload(order)


def get_order_details(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    codigo = _ensure(args.get("order_codigo"), "order_codigo")
    with rt.session() as db:
        order = SQLAlchemyOrderRepository(db, rt.tenant_id).buscar_por_codigo(codigo)
        if not order:
            raise ToolExecutionError("ORDER_NOT_FOUND", "Pedido não encontrado")
        items = SQLAlchemyOrderItemRepository(db, rt.tenant_id).listar_por_pedido(codigo)
        payload = _order_payload(order)
        payload["items"] = [
            {
                "product": i.product_nome,
                "quantity": i.quantity,
                "unit_price": float(i.unit_price),
            }
            for i in items
        ]
        return payload


# ── Entregas e motoristas ──────────────────────────────────


def get_delivery_status(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )

    delivery_id = _ensure(args.get("delivery_id"), "delivery_id")
    with rt.session() as db:
        repo = SQLAlchemyDeliveryPersistenceRepository(db, rt.tenant_id)
        record = repo.get_delivery(delivery_id)
        if not record:
            raise ToolExecutionError("DELIVERY_NOT_FOUND", "Entrega não encontrada")
        return {
            "delivery_id": record.delivery_id,
            "order_id": record.order_id,
            "status": record.status,
            "driver_id": record.driver_id,
            "customer_codigo": record.customer_codigo,
            "city": record.address_city,
            "neighborhood": record.address_neighborhood,
            "created_at": _iso(record.created_at),
            "updated_at": _iso(getattr(record, "updated_at", None)),
        }


def get_delivery_history(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )

    with rt.session() as db:
        repo = SQLAlchemyDeliveryPersistenceRepository(db, rt.tenant_id)
        records = repo.list_deliveries(
            status=args.get("status"),
            driver_id=args.get("driver_id"),
            limit=int(args.get("limit", 20)),
        )
        return {
            "count": len(records),
            "items": [
                {
                    "delivery_id": r.delivery_id,
                    "order_id": r.order_id,
                    "status": r.status,
                    "driver_id": r.driver_id,
                    "created_at": _iso(r.created_at),
                }
                for r in records
            ],
        }


def get_driver_status(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )
    from app.infrastructure.repositories.delivery_repository import SQLAlchemyDeliveryDriverRepository

    with rt.session() as db:
        drivers = SQLAlchemyDeliveryDriverRepository(db, rt.tenant_id).listar_todos()
        wanted = args.get("driver_id")
        if wanted:
            drivers = [d for d in drivers if d.codigo == wanted]
        delivery_repo = SQLAlchemyDeliveryPersistenceRepository(db, rt.tenant_id)
        payload = []
        for driver in drivers:
            records = delivery_repo.list_by_driver(driver.codigo)
            by_status: Dict[str, int] = {}
            for record in records:
                by_status[record.status] = by_status.get(record.status, 0) + 1
            payload.append(
                {
                    "codigo": driver.codigo,
                    "nome": driver.nome,
                    "ativo": getattr(driver, "ativo", True),
                    "entregas_por_status": by_status,
                }
            )
        return {"count": len(payload), "items": payload}


def get_route_summary(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.route_repository import SQLAlchemyRouteRepository

    with rt.session() as db:
        routes = SQLAlchemyRouteRepository(db).list_by_tenant(
            rt.tenant_id,
            status=args.get("status"),
            driver_id=args.get("driver_id"),
        )
        if args.get("route_id"):
            routes = [r for r in routes if r.id == args["route_id"]]
        return {
            "count": len(routes),
            "items": [
                {
                    "route_id": r.id,
                    "status": r.status,
                    "driver_id": r.driver_id,
                    "created_at": _iso(r.created_at),
                    "stops": len(r.stops) if hasattr(r, "stops") else None,
                }
                for r in routes[: int(args.get("limit", 20))]
            ],
        }


# ── Comercial e catálogo ───────────────────────────────────


def get_sales_summary(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    days = int(args.get("days", 30))
    cutoff = datetime.utcnow() - timedelta(days=days)
    with rt.session() as db:
        orders = SQLAlchemyOrderRepository(db, rt.tenant_id).listar_todos()
        in_period = []
        for order in orders:
            created = getattr(order, "created_at", None)
            if created is not None and created >= cutoff:
                in_period.append(order)
        paid = sum(float(o.total or 0) for o in in_period if _enum(o.payment_status) == "PAID")
        return {
            "period_days": days,
            "orders": len(in_period),
            "sales_value": round(sum(float(o.total or 0) for o in in_period), 2),
            "paid_value": round(paid, 2),
            "average_ticket": round(
                (sum(float(o.total or 0) for o in in_period) / len(in_period)) if in_period else 0,
                2,
            ),
        }


def get_product_information(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

    with rt.session() as db:
        repo = SQLAlchemyProductRepository(db, rt.tenant_id)
        codigo = args.get("product_codigo")
        if codigo:
            product = repo.buscar_por_codigo(codigo)
            if not product:
                raise ToolExecutionError("PRODUCT_NOT_FOUND", "Produto não encontrado")
            products = [product]
        else:
            query = (args.get("query") or "").lower()
            products = repo.listar_todos()
            if query:
                products = [p for p in products if query in p.nome.lower() or query in p.codigo.lower()]
        return {
            "count": len(products),
            "items": [
                {
                    "codigo": p.codigo,
                    "nome": p.nome,
                    "tipo": getattr(p, "tipo", None),
                    "ativo": getattr(p, "ativo", True),
                }
                for p in products[: int(args.get("limit", 20))]
            ],
        }


def get_product_prices(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

    with rt.session() as db:
        repo = SQLAlchemyProductRepository(db, rt.tenant_id)
        codigo = args.get("product_codigo")
        products = [repo.buscar_por_codigo(codigo)] if codigo else repo.listar_todos()
        products = [p for p in products if p]
        if codigo and not products:
            raise ToolExecutionError("PRODUCT_NOT_FOUND", "Produto não encontrado")
        return {
            "count": len(products),
            "items": [
                {
                    "codigo": p.codigo,
                    "nome": p.nome,
                    "preco": float(p.preco),
                    "preco_cartao_1x": _optional_float(p.preco_cartao_1x),
                    "preco_cartao_2x": _optional_float(p.preco_cartao_2x),
                }
                for p in products
            ],
        }


# ── Financeiro e estoque ───────────────────────────────────


def get_financial_summary(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.financial_repositories import (
        SQLAlchemyCashMovementRepository,
        SQLAlchemyExpenseRepository,
        SQLAlchemyPaymentRepository,
        SQLAlchemyReceivableRepository,
    )

    days = int(args.get("days", 30))
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    with rt.session() as db:
        payments = SQLAlchemyPaymentRepository(db, rt.tenant_id)
        expenses = SQLAlchemyExpenseRepository(db, rt.tenant_id)
        receivables = SQLAlchemyReceivableRepository(db, rt.tenant_id)
        cash = SQLAlchemyCashMovementRepository(db, rt.tenant_id)
        open_items = receivables.list_open_all()
        return {
            "period_days": days,
            "received_by_method": {k: float(v) for k, v in payments.totals_by_method(start, end).items()},
            "expenses": float(expenses.total_by_period(start, end)),
            "cash_balance": float(cash.current_balance()),
            "receivables_open": len(open_items),
            "receivables_outstanding": round(sum(float(r.original_amount - r.paid_amount) for r in open_items), 2),
        }


def get_cash_summary(rt: ToolRuntime, _args: Dict[str, Any]) -> Dict[str, Any]:
    from app.domain.financial.cash_movement import CashMovementType
    from app.infrastructure.repositories.financial_repositories import (
        SQLAlchemyCashMovementRepository,
        SQLAlchemyCashSessionRepository,
    )

    end = datetime.utcnow()
    start = end.replace(hour=0, minute=0, second=0, microsecond=0)
    with rt.session() as db:
        movements = SQLAlchemyCashMovementRepository(db, rt.tenant_id)
        session_repo = SQLAlchemyCashSessionRepository(db, rt.tenant_id)
        open_session = session_repo.get_open()
        return {
            "balance": float(movements.current_balance()),
            "receipts_today": float(movements.total_by_type_and_period(CashMovementType.RECEIPT, start, end)),
            "open_session": bool(open_session),
            "opened_at": _iso(open_session.opened_at) if open_session else None,
        }


def get_receivables_summary(rt: ToolRuntime, _args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.financial_repositories import SQLAlchemyReceivableRepository

    with rt.session() as db:
        repo = SQLAlchemyReceivableRepository(db, rt.tenant_id)
        open_items = repo.list_open_all()
        overdue, _ = repo.list_overdue(page=1, page_size=1)
        return {
            "open_count": len(open_items),
            "outstanding": round(sum(float(r.original_amount - r.paid_amount) for r in open_items), 2),
            "overdue_count": len(overdue),
        }


def get_stock_summary(rt: ToolRuntime, _args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository

    with rt.session() as db:
        items = SQLAlchemyInventoryRepository(db, rt.tenant_id).list_all()
        low = [i for i in items if _enum(i.stock_status) == "LOW_STOCK"]
        out = [i for i in items if _enum(i.stock_status) == "OUT_OF_STOCK"]
        return {
            "total_products": len(items),
            "low_stock": len(low),
            "out_of_stock": len(out),
            "low_stock_items": [
                {
                    "product_codigo": i.product_codigo,
                    "quantity": i.quantity,
                    "minimum": i.minimum_quantity,
                }
                for i in low[:20]
            ],
        }


def get_stock_movements(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository

    product = _ensure(args.get("product_codigo"), "product_codigo")
    with rt.session() as db:
        movements, total = SQLAlchemyInventoryRepository(db, rt.tenant_id).get_movements(
            product, page=1, page_size=int(args.get("limit", 20))
        )
        return {
            "product_codigo": product,
            "total": total,
            "items": [
                {
                    "type": getattr(m, "movement_type", None) or getattr(m, "type", None),
                    "quantity": getattr(m, "quantity", None),
                    "reason": getattr(m, "reason", None),
                    "created_at": _iso(getattr(m, "created_at", None)),
                }
                for m in movements
            ],
        }


def get_business_metrics(rt: ToolRuntime, _args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )
    from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    with rt.session() as db:
        clients = SQLAlchemyClientRepository(db, rt.tenant_id).listar_todos()
        orders = SQLAlchemyOrderRepository(db, rt.tenant_id).listar_todos()
        deliveries = SQLAlchemyDeliveryPersistenceRepository(db, rt.tenant_id).count_by_status()
        inventory = SQLAlchemyInventoryRepository(db, rt.tenant_id).list_all()
        low = sum(1 for i in inventory if _enum(i.stock_status) in ("LOW_STOCK", "OUT_OF_STOCK"))
        return {
            "active_customers": len(clients),
            "orders": len(orders),
            "orders_value": round(sum(float(o.total or 0) for o in orders), 2),
            "deliveries_by_status": deliveries,
            "low_stock_products": low,
        }


# ── Preparação (nível 1) — sempre rascunho ─────────────────


_TONE_PREFIX = {
    "direto": "Olá!",
    "cordial": "Olá, tudo bem?",
    "comercial": "Olá! Temos uma condição especial para você.",
    "formal": "Prezado(a) cliente,",
    "reclamacao": "Olá! Pedimos desculpas pelo transtorno.",
    "empresarial": "Olá! Segue o retorno da sua solicitação.",
}


def draft_customer_message(_rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    tone = str(args.get("tone") or "cordial")
    purpose = _ensure(args.get("purpose"), "purpose")
    prefix = _TONE_PREFIX.get(tone, _TONE_PREFIX["cordial"])
    body = f"{prefix} {{cliente}}, {purpose}"
    return {
        "status": "draft",
        "tone": tone,
        "message": body,
        "placeholders": ["cliente"],
        "requires_human_send": True,
    }


def draft_whatsapp_reply(_rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    tone = str(args.get("tone") or "cordial")
    summary = _ensure(args.get("intent_summary"), "intent_summary")
    prefix = _TONE_PREFIX.get(tone, _TONE_PREFIX["cordial"])
    return {
        "status": "draft",
        "tone": tone,
        "message": f"{prefix} {{cliente}}, {summary}",
        "placeholders": ["cliente"],
        "requires_human_send": True,
        "warning": "Não enviar automaticamente; revisar e confirmar.",
    }


def prepare_customer_followup(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    days = int(args.get("days_without_order", 15))
    with rt.session() as db:
        clients = SQLAlchemyClientRepository(db, rt.tenant_id).listar_todos()
        orders = SQLAlchemyOrderRepository(db, rt.tenant_id)
        cutoff = datetime.utcnow() - timedelta(days=days)
        candidates = []
        for client in clients:
            recent = [o for o in orders.get_customer_orders(client.codigo) if o.created_at and o.created_at >= cutoff]
            if not recent:
                candidates.append(client.codigo)
        return {
            "status": "proposal",
            "criteria": {"days_without_order": days},
            "count": len(candidates),
            "customer_codigos": candidates[:50],
            "requires_human_send": True,
        }


def prepare_order(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
    from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

    codigo = _ensure(args.get("customer_codigo"), "customer_codigo")
    raw_items = args.get("items") or []
    if not raw_items:
        raise ToolExecutionError("MISSING_ARGUMENT", "items é obrigatório")
    with rt.session() as db:
        client = SQLAlchemyClientRepository(db, rt.tenant_id).buscar_por_codigo(codigo)
        if not client:
            raise ToolExecutionError("CUSTOMER_NOT_FOUND", "Cliente não encontrado")
        products = SQLAlchemyProductRepository(db, rt.tenant_id)
        inventory = SQLAlchemyInventoryRepository(db, rt.tenant_id)
        lines = []
        total = 0.0
        for item in raw_items:
            product_codigo = _ensure(item.get("product_codigo"), "items.product_codigo")
            quantity = int(item.get("quantity") or 0)
            if quantity <= 0:
                raise ToolExecutionError("INVALID_ARGUMENT", "quantity deve ser > 0")
            product = products.buscar_por_codigo(product_codigo)
            if not product:
                raise ToolExecutionError("PRODUCT_NOT_FOUND", f"Produto {product_codigo} não encontrado")
            stock = inventory.get_by_product(product_codigo)
            available = stock.quantity if stock else 0
            line_total = float(product.preco) * quantity
            total += line_total
            lines.append(
                {
                    "product_codigo": product.codigo,
                    "product_name": product.nome,
                    "quantity": quantity,
                    "unit_price": float(product.preco),
                    "line_total": round(line_total, 2),
                    "stock_available": available,
                    "stock_ok": available >= quantity,
                }
            )
        return {
            "status": "draft",
            "customer_codigo": codigo,
            "items": lines,
            "total": round(total, 2),
            "requires_confirmation": True,
            "warning": "Nenhum pedido foi gravado. Confirme antes de registrar.",
        }


def prepare_delivery_schedule(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )

    with rt.session() as db:
        records = SQLAlchemyDeliveryPersistenceRepository(db, rt.tenant_id).list_deliveries(
            status=args.get("status") or "PENDING",
            limit=int(args.get("limit", 50)),
        )
        by_day: Dict[str, int] = {}
        for record in records:
            key = record.created_at.date().isoformat() if record.created_at else "unknown"
            by_day[key] = by_day.get(key, 0) + 1
        return {
            "status": "proposal",
            "count": len(records),
            "by_day": by_day,
            "delivery_ids": [r.delivery_id for r in records[:50]],
            "requires_confirmation": True,
        }


def prepare_route_plan(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.delivery_persistence_repository import (
        SQLAlchemyDeliveryPersistenceRepository,
    )
    from app.infrastructure.repositories.delivery_repository import SQLAlchemyDeliveryDriverRepository

    with rt.session() as db:
        deliveries = SQLAlchemyDeliveryPersistenceRepository(db, rt.tenant_id).list_deliveries(
            status="PENDING", limit=int(args.get("limit", 50))
        )
        drivers = SQLAlchemyDeliveryDriverRepository(db, rt.tenant_id).listar_todos()
        regions: Dict[str, int] = {}
        for record in deliveries:
            key = record.address_neighborhood or record.address_city or "sem_regiao"
            regions[key] = regions.get(key, 0) + 1
        return {
            "status": "proposal",
            "pending_deliveries": len(deliveries),
            "by_region": regions,
            "available_drivers": [d.codigo for d in drivers if getattr(d, "ativo", True)],
            "note": "A sequência ótima é calculada pelo otimizador de rotas, não pelo modelo.",
            "requires_confirmation": True,
        }


def prepare_report(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    sales = get_sales_summary(rt, {"days": args.get("days", 30)})
    stock = get_stock_summary(rt, {})
    financial = get_financial_summary(rt, {"days": args.get("days", 30)})
    return {
        "status": "proposal",
        "period_days": int(args.get("days", 30)),
        "sections": {"sales": sales, "stock": stock, "financial": financial},
        "limitations": ["Valores calculados no backend; nenhuma projeção é certeza."],
    }


def prepare_campaign(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

    days = int(args.get("days_without_order", 30))
    with rt.session() as db:
        clients = SQLAlchemyClientRepository(db, rt.tenant_id).listar_todos()
        orders = SQLAlchemyOrderRepository(db, rt.tenant_id)
        cutoff = datetime.utcnow() - timedelta(days=days)
        audience = []
        for client in clients:
            last = [o for o in orders.get_customer_orders(client.codigo) if o.created_at]
            if not last or (last[0].created_at and last[0].created_at < cutoff):
                audience.append(client.codigo)
        return {
            "status": "proposal",
            "criteria": {"days_without_order": days},
            "audience_count": len(audience),
            "audience_codigos": audience[:100],
            "requires_consent": True,
            "requires_approval": True,
            "warning": "Campanha não é enviada pela IA. Exige consentimento e aprovação.",
        }


def get_delivery_rules(rt: ToolRuntime, _args: Dict[str, Any]) -> Dict[str, Any]:
    """Regras de entrega configuradas (somente leitura, sem inventar valores)."""
    from app.application.commerce.config import load_commercial_config
    from app.application.commerce.rules import ABOVE_4KM_FEE, FREE_DELIVERY_MAX_KM, WATER_MAX_KM

    with rt.session() as db:
        config = load_commercial_config(db, rt.tenant_id)
        reason = config.block_reason()
        return {
            "ordering_enabled": reason is None,
            "block_reason": reason,
            "delivery_fee": config.delivery_fee,
            "minimum_order": config.minimum_order,
            "opening_hours": {"start": config.opening_hours_start, "end": config.opening_hours_end},
            "working_days": config.working_days,
            "delivery_neighborhoods": config.delivery_neighborhoods,
            "payment_methods": [m.code for m in config.payment_methods],
            "distance_rules": {
                "free_delivery_max_km": float(FREE_DELIVERY_MAX_KM),
                "above_4km_fee": float(ABOVE_4KM_FEE),
                "water_max_km": float(WATER_MAX_KM),
            },
            "missing_config": list(config.missing_config),
        }


def _commercial_quote(  # noqa: C901
    rt: ToolRuntime,
    client_codigo: str,
    raw_items: List[Dict[str, Any]],
    *,
    payment_method: Optional[str] = None,
    payment_timing: Optional[str] = None,
    installments: Optional[int] = None,
) -> Dict[str, Any]:
    """Calcula orçamento no backend (Decimal). Nunca grava nada."""
    from decimal import Decimal

    from app.application.commerce.config import load_commercial_config, product_matches_blocked_terms
    from app.domain.money import ZERO, quantize_money
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
    from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

    codigo = _ensure(client_codigo, "customer_codigo")
    if not raw_items:
        raise ToolExecutionError("MISSING_ARGUMENT", "items é obrigatório")

    with rt.session() as db:
        from app.application.commerce.rules import (
            PaymentRuleError,
            RouteUnavailableError,
            StreetRouteClient,
            apply_water_distance_rule,
            delivery_fee_for_distance,
            is_water_product,
            payment_method_canonical,
            resolve_depot_coordinates,
            split_installments,
            unit_price_for_payment,
            validate_payment_choice,
        )
        from app.application.commerce.config import now_in_timezone

        config = load_commercial_config(db, rt.tenant_id)
        block = config.block_reason()
        if block:
            raise ToolExecutionError("ORDERING_UNAVAILABLE", block)
        if not config.is_open_at(now_in_timezone(config.timezone)):
            raise ToolExecutionError(
                "ORDERING_UNAVAILABLE",
                "A loja está fechada neste horário. Tente novamente no horário de funcionamento.",
            )

        client = SQLAlchemyClientRepository(db, rt.tenant_id).buscar_por_codigo(codigo)
        if not client:
            raise ToolExecutionError("CUSTOMER_NOT_FOUND", "Cliente não encontrado")
        missing_address = [
            field
            for field in ("rua", "numero", "bairro")
            if not str(getattr(client, field, "") or "").strip()
        ]
        if missing_address:
            raise ToolExecutionError(
                "ADDRESS_INCOMPLETE",
                "Endereço incompleto. Informe rua, número e bairro.",
            )
        if not config.serves_neighborhood(client.bairro):
            raise ToolExecutionError(
                "NEIGHBORHOOD_NOT_SERVED",
                f"Não há entrega configurada para o bairro {client.bairro}.",
            )

        products = SQLAlchemyProductRepository(db, rt.tenant_id)
        inventory = SQLAlchemyInventoryRepository(db, rt.tenant_id)

        # 1. Resolve produtos e quantidades (sem confiar em preço do chamador).
        resolved: List[Any] = []
        for item in raw_items:
            product_codigo = _ensure(item.get("product_codigo"), "items.product_codigo")
            quantity = int(item.get("quantity") or 0)
            if quantity <= 0:
                raise ToolExecutionError("INVALID_ARGUMENT", "quantity deve ser > 0")
            product = products.buscar_por_codigo(product_codigo)
            if not product or not bool(getattr(product, "ativo", True)):
                raise ToolExecutionError("PRODUCT_UNAVAILABLE", "Produto indisponível.")
            if product_matches_blocked_terms(product, config.blocked_product_terms):
                raise ToolExecutionError("PRODUCT_BLOCKED", f"{product.nome} não está disponível para venda.")
            resolved.append((product, quantity))

        # 2. Regras reais de pagamento/parcelamento (mesma fonte do checkout).
        enabled_codes = [m.code for m in config.payment_methods]
        payment_choice: Optional[Dict[str, Any]] = None
        canonical_method: Optional[str] = None
        if payment_method not in (None, ""):
            try:
                payment_choice = validate_payment_choice(
                    payment_timing,
                    payment_method,
                    installments=installments,
                    is_water_only=all(is_water_product(p) for p, _ in resolved),
                    enabled_codes=enabled_codes,
                )
            except PaymentRuleError as exc:
                raise ToolExecutionError("PAYMENT_RULE_VIOLATION", str(exc)) from exc
            canonical_method = payment_method_canonical(payment_method, enabled_codes)
            if canonical_method is None:
                raise ToolExecutionError("PAYMENT_RULE_VIOLATION", "Forma de pagamento indisponível.")

        # 3. Regras reais de distância/entrega (mesma fonte do pedido público).
        warnings: List[str] = []
        depot = resolve_depot_coordinates()
        if depot is None:
            try:
                from app.application.settings.settings_service import SettingsService

                svc = SettingsService(db, rt.tenant_id)
                depot_lat = svc.get_value("commerce.depot_latitude")
                depot_lng = svc.get_value("commerce.depot_longitude")
                if depot_lat is not None and depot_lng is not None:
                    depot = (float(depot_lat), float(depot_lng))
            except Exception:  # noqa: BLE001 — sem coordenadas cai na taxa configurada
                depot = None

        if depot is not None:
            client_lat = getattr(client, "lat", None)
            client_lng = getattr(client, "lng", None)
            if client_lat is None or client_lng is None:
                raise ToolExecutionError(
                    "LOCATION_REQUIRED",
                    "Informe a localização (latitude/longitude) do endereço de entrega.",
                )
            try:
                distance_km = StreetRouteClient().route_distance_km(
                    depot, (float(client_lat), float(client_lng))
                )
            except RouteUnavailableError as exc:
                raise ToolExecutionError("ROUTE_UNAVAILABLE", str(exc)) from exc
            except (TypeError, ValueError) as exc:
                raise ToolExecutionError("INVALID_LOCATION", "Localização de entrega inválida.") from exc
            kept, water_warnings = apply_water_distance_rule(distance_km, resolved)
            warnings.extend(water_warnings)
            if not kept:
                raise ToolExecutionError(
                    "WATER_DISTANCE_BLOCKED",
                    "Água não está disponível para entregas acima de 2,8 km. "
                    "Remova o item ou escolha outro endereço.",
                )
            resolved = kept
            delivery_fee = delivery_fee_for_distance(distance_km)
        else:
            delivery_fee = Decimal(str(config.delivery_fee or 0))

        lines = []
        subtotal = ZERO
        for product, quantity in resolved:
            product_codigo = product.codigo
            stock = inventory.get_by_product(product_codigo)
            available = 0
            if stock is not None:
                raw_avail = getattr(stock, "available_quantity", None)
                if raw_avail is not None:
                    available = int(raw_avail)
                else:
                    available = max(
                        0,
                        int(getattr(stock, "quantity", 0) or 0) - int(getattr(stock, "reserved_quantity", 0) or 0),
                    )
            if available < quantity:
                raise ToolExecutionError(
                    "OUT_OF_STOCK",
                    f"Estoque insuficiente para {product.nome}. Disponível: {available}.",
                )
            if payment_choice is not None and canonical_method is not None:
                try:
                    unit_price = quantize_money(
                        unit_price_for_payment(
                            product,
                            method=canonical_method,
                            installments=int(payment_choice["installments"]),
                            is_water=is_water_product(product),
                        )
                    )
                except PaymentRuleError as exc:
                    raise ToolExecutionError("PAYMENT_RULE_VIOLATION", str(exc)) from exc
            else:
                unit_price = quantize_money(Decimal(str(product.preco)))
            if unit_price <= 0:
                raise ToolExecutionError("PRICE_NOT_CONFIGURED", f"Preço de {product.nome} não configurado.")
            line_total = quantize_money(unit_price * quantity)
            subtotal += line_total
            lines.append(
                {
                    "product_codigo": product.codigo,
                    "product_name": product.nome,
                    "quantity": quantity,
                    "unit_price": float(unit_price),
                    "line_total": float(line_total),
                    "stock_available": available,
                }
            )

        minimum = Decimal(str(config.minimum_order or 0))
        if subtotal < minimum:
            raise ToolExecutionError(
                "BELOW_MINIMUM_ORDER",
                f"Pedido mínimo é R$ {minimum:.2f}. Subtotal atual: R$ {subtotal:.2f}.",
            )
        delivery_fee = quantize_money(Decimal(str(delivery_fee)))
        total = quantize_money(subtotal + delivery_fee)
        chosen_installments = int(payment_choice["installments"]) if payment_choice else 1
        installment_amount = None
        if chosen_installments > 1:
            installment_amount = float(split_installments(total, chosen_installments)[0])
        return {
            "status": "draft",
            "customer_codigo": client.codigo,
            "customer_name": client.nome,
            "address": {
                "rua": client.rua,
                "numero": client.numero,
                "complemento": getattr(client, "complemento", None),
                "bairro": client.bairro,
            },
            "items": lines,
            "subtotal": float(subtotal),
            "delivery_fee": float(delivery_fee),
            "total": float(total),
            "payment_methods": enabled_codes,
            "payment_method": canonical_method,
            "payment_timing": payment_choice["timing"] if payment_choice else None,
            "installments": chosen_installments,
            "installments_amount": installment_amount,
            "warnings": warnings,
            "requires_confirmation": True,
            "warning": "Nenhum pedido foi gravado. Confirme antes de registrar.",
        }


def prepare_sales_quote(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    """Orçamento comercial completo (produtos, estoque, entrega e pagamento)."""
    client_codigo = _ensure(args.get("customer_codigo"), "customer_codigo")
    return _commercial_quote(
        rt,
        str(client_codigo),
        args.get("items") or [],
        payment_method=args.get("payment_method"),
        payment_timing=args.get("payment_timing"),
        installments=args.get("installments"),
    )


def create_sales_order(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    """Cria o pedido após aprovação humana (risco 2)."""
    from app.application.order.use_cases import CreateOrderUseCase
    from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
    from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
    from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository
    from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository
    from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

    client_codigo = _ensure(args.get("client_codigo"), "client_codigo")
    raw_items = args.get("items") or []
    quote = _commercial_quote(
        rt,
        str(client_codigo),
        raw_items,
        payment_method=args.get("payment_method"),
        payment_timing=args.get("payment_timing"),
        installments=args.get("installments"),
    )
    with rt.session() as db:
        uc = CreateOrderUseCase(
            order_repo=SQLAlchemyOrderRepository(db, rt.tenant_id),
            order_item_repo=SQLAlchemyOrderItemRepository(db, rt.tenant_id),
            client_repo=SQLAlchemyClientRepository(db, rt.tenant_id),
            product_repo=SQLAlchemyProductRepository(db, rt.tenant_id),
            inventory_repo=SQLAlchemyInventoryRepository(db, rt.tenant_id),
            # Preço unitário vem do orçamento calculado no backend (já
            # validado por promoção/pagamento/parcelamento), nunca do cliente.
            accept_item_price=True,
        )
        order = uc.execute(
            {
                "client_codigo": client_codigo,
                "items": [
                    {
                        "product_codigo": item["product_codigo"],
                        "quantity": int(item["quantity"]),
                        "unit_price": item["unit_price"],
                    }
                    for item in quote["items"]
                ],
                "delivery_fee": quote["delivery_fee"],
                "payment_method": quote.get("payment_method"),
                "payment_timing": quote.get("payment_timing"),
                "installments": quote.get("installments") or 1,
                "source": "MANUAL",
                "notes": "Pedido criado via Agente Comercial (IA) após aprovação humana.",
            }
        )
        return {
            "status": "created",
            "order_codigo": order.codigo,
            "subtotal": float(order.subtotal),
            "delivery_fee": float(order.delivery_fee),
            "total": float(order.total),
            "payment_method": order.payment_method,
            "payment_timing": order.payment_timing,
            "installments": order.installments,
            "installments_amount": quote.get("installments_amount"),
        }


def prepare_inventory_replenishment(rt: ToolRuntime, _args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository

    with rt.session() as db:
        items = SQLAlchemyInventoryRepository(db, rt.tenant_id).list_all()
        suggestions = []
        for item in items:
            status = _enum(item.stock_status)
            if status in ("LOW_STOCK", "OUT_OF_STOCK"):
                target = max(item.minimum_quantity * 2, item.minimum_quantity + 1)
                suggestions.append(
                    {
                        "product_codigo": item.product_codigo,
                        "quantity": item.quantity,
                        "minimum": item.minimum_quantity,
                        "suggested_purchase": max(0, target - item.quantity),
                        "status": status,
                    }
                )
        return {
            "status": "proposal",
            "count": len(suggestions),
            "items": suggestions,
            "requires_confirmation": True,
        }


def _pix_report_state(db, tenant_id: str, report) -> Dict[str, Any]:
    """Estado somente-leitura de uma declaração PIX vs plano/alocações."""
    from app.infrastructure.repositories.payment_model import (
        PaymentAllocationRecord,
        PaymentPlanRecord,
        PaymentReportRecord,
    )

    plan = (
        db.query(PaymentPlanRecord)
        .filter(
            PaymentPlanRecord.tenant_id == tenant_id,
            PaymentPlanRecord.order_codigo == report.order_codigo,
        )
        .first()
    )
    allocations = (
        db.query(PaymentAllocationRecord)
        .filter(
            PaymentAllocationRecord.tenant_id == tenant_id,
            PaymentAllocationRecord.order_codigo == report.order_codigo,
        )
        .all()
        if plan
        else []
    )
    cents = lambda v: round((int(v or 0)) / 100.0, 2)  # noqa: E731
    pix_alloc = next((a for a in allocations if a.method == "PIX"), None)
    confirmed = round(
        sum(int((a.amount_cents or 0)) for a in allocations if a.status == "CONFIRMED") / 100.0,
        2,
    )
    total_due = cents(plan.total_due_cents) if plan else 0.0
    remaining = round(max(total_due - confirmed, 0.0), 2)
    declared_ref = (report.declared_reference or "").strip()
    duplicate_reference = False
    if declared_ref:
        duplicate_reference = (
            db.query(PaymentReportRecord.id)
            .filter(
                PaymentReportRecord.tenant_id == tenant_id,
                PaymentReportRecord.id != report.id,
                PaymentReportRecord.review_status == "CONFIRMED",
                PaymentReportRecord.verified_reference == declared_ref,
            )
            .first()
            is not None
        )
    expected_pix = cents(pix_alloc.amount_cents) if pix_alloc else None
    declared_amount = round(float(report.declared_amount or 0), 2)
    amount_matches = expected_pix is not None and abs(declared_amount - expected_pix) < 0.005
    return {
        "report_id": report.id,
        "order_codigo": report.order_codigo,
        "review_status": report.review_status,
        "declared_sender_name": report.declared_sender_name,
        "declared_origin_bank": report.declared_origin_bank,
        "declared_amount": declared_amount,
        "declared_reference": declared_ref,
        "expected_pix_amount": expected_pix,
        "total_due": total_due,
        "plan_status": plan.status if plan else None,
        "remaining_card": round(
            sum(
                cents(a.amount_cents)
                for a in allocations
                if a.method == "CARD" and a.status != "CONFIRMED"
            ),
            2,
        ),
        "remaining_cash": round(
            sum(
                cents(a.amount_cents)
                for a in allocations
                if a.method == "CASH" and a.status != "CONFIRMED"
            ),
            2,
        ),
        "confirmed_total": confirmed,
        "pending_balance": remaining,
        "duplicate_reference": duplicate_reference,
        "amount_matches_expected": amount_matches,
        "recommendation": "REVIEW_HUMAN",
        "requires_human_confirmation": True,
        "agent_can_write": False,
    }


def get_pix_review_queue(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    """Fila de conferência PIX — somente leitura, sem dados bancários de terceiros."""
    from app.infrastructure.repositories.payment_model import PaymentReportRecord

    status = str(args.get("status") or "PENDING").upper()
    limit = min(max(int(args.get("limit", 20)), 1), 50)
    with rt.session() as db:
        q = db.query(PaymentReportRecord).filter(
            PaymentReportRecord.tenant_id == rt.tenant_id
        )
        if status != "ALL":
            q = q.filter(PaymentReportRecord.review_status == status)
        reports = q.order_by(PaymentReportRecord.submitted_at.desc()).limit(limit).all()
        items = [_pix_report_state(db, rt.tenant_id, r) for r in reports]
    return {
        "count": len(items),
        "items": items,
        "read_only": True,
        "agent_can_write": False,
    }


def get_pix_report_analysis(rt: ToolRuntime, args: Dict[str, Any]) -> Dict[str, Any]:
    from app.infrastructure.repositories.payment_model import PaymentReportRecord

    report_id = str(args.get("report_id") or "").strip()
    with rt.session() as db:
        report = (
            db.query(PaymentReportRecord)
            .filter(
                PaymentReportRecord.id == report_id,
                PaymentReportRecord.tenant_id == rt.tenant_id,
            )
            .first()
        )
        if report is None:
            return {"found": False, "report_id": report_id, "read_only": True}
        state = _pix_report_state(db, rt.tenant_id, report)
    flags = []
    if state["duplicate_reference"]:
        flags.append("REFERENCIA_DUPLICADA")
    if state["expected_pix_amount"] is None:
        flags.append("SEM_ALOCACAO_PIX")
    elif not state["amount_matches_expected"]:
        flags.append("VALOR_DIVERGENTE")
    state["flags"] = flags
    state["found"] = True
    state["read_only"] = True
    state["summary"] = (
        "Revisão humana obrigatória: a IA apenas compara dados e nunca confirma, "
        "rejeita, altera valores ou movimenta dinheiro."
    )
    return state


HANDLERS = {
    "search_customers": search_customers,
    "get_customer_profile": get_customer_profile,
    "get_customer_history": get_customer_history,
    "get_customer_orders": get_customer_orders,
    "get_customer_interactions": get_customer_interactions,
    "search_orders": search_orders,
    "get_order_status": get_order_status,
    "get_order_details": get_order_details,
    "get_delivery_status": get_delivery_status,
    "get_delivery_history": get_delivery_history,
    "get_driver_status": get_driver_status,
    "get_route_summary": get_route_summary,
    "get_sales_summary": get_sales_summary,
    "get_product_information": get_product_information,
    "get_product_prices": get_product_prices,
    "get_financial_summary": get_financial_summary,
    "get_cash_summary": get_cash_summary,
    "get_receivables_summary": get_receivables_summary,
    "get_stock_summary": get_stock_summary,
    "get_stock_movements": get_stock_movements,
    "get_business_metrics": get_business_metrics,
    "draft_customer_message": draft_customer_message,
    "draft_whatsapp_reply": draft_whatsapp_reply,
    "prepare_customer_followup": prepare_customer_followup,
    "prepare_order": prepare_order,
    "prepare_delivery_schedule": prepare_delivery_schedule,
    "prepare_route_plan": prepare_route_plan,
    "prepare_report": prepare_report,
    "prepare_campaign": prepare_campaign,
    "prepare_inventory_replenishment": prepare_inventory_replenishment,
    "get_delivery_rules": get_delivery_rules,
    "prepare_sales_quote": prepare_sales_quote,
    "create_sales_order": create_sales_order,
    "get_pix_review_queue": get_pix_review_queue,
    "get_pix_report_analysis": get_pix_report_analysis,
}
