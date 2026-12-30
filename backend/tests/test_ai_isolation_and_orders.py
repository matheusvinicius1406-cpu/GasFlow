"""Isolamento de sessões, estado de pedidos, preços e idempotência (IA).

Herméticos: SQLite em memória + provedor LLM roteirizado. Nenhum pedido real,
nenhum banco de produção, nenhum provedor externo.
"""

from __future__ import annotations

from typing import Any, List, Optional

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.infrastructure.database.init_db  # noqa: F401 — registra os modelos
from app.application.ai.action_service import AIActionApprovalService, ActionError
from app.application.ai.orchestrator import AIOrchestrator
from app.application.ai.tool_executor import AIToolExecutor
from app.application.ai.tool_registry import AIToolRegistry
from app.application.ai.tool_runtime import ToolExecutionError, ToolIdentity
from app.domain.ai.provider import LLMProvider, LLMMessage, LLMResponse
from app.domain.ai.tool_policy import ToolCategory, ToolSpec
from app.infrastructure.database.base import Base
from app.infrastructure.repositories.client_model import ClientModel
from app.infrastructure.repositories.inventory_model import InventoryModel
from app.infrastructure.repositories.payment_model import PaymentMethodRecord
from app.infrastructure.repositories.product_model import ProductModel
from app.infrastructure.repositories.settings_model import SystemSettingModel


@pytest.fixture()
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield factory
    engine.dispose()


class ScriptedProvider(LLMProvider):
    def __init__(self, content: str = "Ok, posso ajudar com o seu pedido.") -> None:
        self.content = content
        self.calls: List[dict] = []

    @property
    def model_name(self) -> str:
        return "free-test-model"

    def health_check(self) -> bool:
        return True

    def generate(self, messages: List[LLMMessage], temperature: float = 0.3, max_tokens: int = 2048) -> LLMResponse:
        self.calls.append({"messages": messages})
        return LLMResponse(content=self.content)

    def generate_structured(
        self, messages: List[LLMMessage], schema: dict, temperature: float = 0.1, max_tokens: int = 1024
    ) -> LLMResponse:
        return self.generate(messages, temperature=temperature, max_tokens=max_tokens)


def _identity(
    *,
    user_id: str = "u1",
    tenant_id: str = "t1",
    role: str = "OPERATOR",
    permissions=(
        "ai.use",
        "customer.read",
        "order.read",
        "order.create",
        "product.read",
        "inventory.read",
    ),
) -> ToolIdentity:
    return ToolIdentity(
        user_id=user_id,
        tenant_id=tenant_id,
        role=role,
        permissions=frozenset(permissions),
    )


ADMIN = _identity(user_id="admin1", role="ADMIN", permissions=("admin.*",))


def _set_setting(db, key: str, value: Any) -> None:
    row = db.get(SystemSettingModel, key)
    if row is None:
        db.add(SystemSettingModel(id=key, category="commerce", value=value, is_editable=True))
    else:
        row.value = value


def seed_environment(session_factory) -> None:
    db = session_factory()
    try:
        _set_setting(db, "commerce.orders_enabled", True)
        _set_setting(db, "commerce.delivery_fee", 10.0)
        _set_setting(db, "commerce.minimum_order", 0.0)
        _set_setting(db, "commerce.opening_hours", {"start": "00:00", "end": "23:59"})
        _set_setting(db, "commerce.working_days", [0, 1, 2, 3, 4, 5, 6])
        _set_setting(db, "commerce.delivery_neighborhoods", ["CENTRO"])
        db.add(PaymentMethodRecord(id="pm-pix", tenant_id="t1", code="PIX", name="PIX", enabled=True))
        db.add(
            ClientModel(
                tenant_id="t1",
                codigo="000001",
                nome="Cliente Sintetico",
                telefone="5511999999999",
                rua="Rua A",
                numero="10",
                bairro="Centro",
                ativo=True,
                tipo="CONSUMER",
            )
        )
        db.add(ProductModel(tenant_id="t1", codigo="000101", nome="Gás P13", tipo="GAS", preco=120.0, ativo=True))
        db.add(ProductModel(tenant_id="t1", codigo="000102", nome="Água 20L", tipo="AGUA", preco=10.0, ativo=True))
        db.add(InventoryModel(tenant_id="t1", product_codigo="000101", quantity=50, minimum_quantity=1))
        db.add(InventoryModel(tenant_id="t1", product_codigo="000102", quantity=50, minimum_quantity=1))
        db.commit()
    finally:
        db.close()


def make_orchestrator(session_factory, provider: Optional[LLMProvider] = None) -> AIOrchestrator:
    registry = AIToolRegistry()
    actions = AIActionApprovalService(session_factory, registry=registry)
    executor = AIToolExecutor(registry=registry, session_factory=session_factory, actions=actions)
    return AIOrchestrator(
        provider or ScriptedProvider(),
        registry=registry,
        executor=executor,
        session_factory=session_factory,
    )


def _items_by_code(result) -> dict:
    return {
        item["product_codigo"]: int(item["quantity"])
        for item in (result.data or {}).get("items") or []
    }


def _create_order(orch, operator, conversation_id: str, message: str) -> None:
    orch.handle(operator, message, customer_codigo="000001", conversation_id=conversation_id)
    pending = orch.handle(operator, "confirmo", conversation_id=conversation_id)
    assert pending.status == "awaiting_approval"
    orch.approval_manager.approve(pending.approval_id, approver=ADMIN)
    created = orch.handle(
        operator, "confirmo", conversation_id=conversation_id, approval_id=pending.approval_id
    )
    assert created.status == "created"


# ── 1. isolamento de sessões ────────────────────────────────


def test_sessions_are_isolated_between_tenants_with_same_conversation_id(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    t1 = _identity(tenant_id="t1", user_id="u1")
    t2 = _identity(tenant_id="t2", user_id="u1")
    conv = "conv-shared"

    first = orch.handle(t1, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    assert first.status == "awaiting_confirmation"
    assert _items_by_code(first) == {"000101": 2}

    # Mesmo conversation_id em outro tenant não vê cliente, itens nem orçamento.
    menu = orch.handle(t2, "oi", conversation_id=conv)
    assert menu.status == "menu"
    session_t2 = orch.get_session(conv, tenant_id="t2", user_id="u1")
    assert session_t2["items"] == {}
    assert session_t2["quote"] is None
    assert session_t2["customer_codigo"] is None

    second = orch.handle(t2, "Quero 1 água", conversation_id=conv)
    assert second.status == "awaiting_customer_info"

    # A sessão do tenant t1 continua intacta e separada.
    session_t1 = orch.get_session(conv, tenant_id="t1", user_id="u1")
    assert session_t1["items"] == {"p13": 2}
    assert session_t1["customer_codigo"] == "000001"


def test_sessions_are_isolated_between_users_of_same_tenant(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    conv = "conv-users"
    u1 = _identity(user_id="u1")
    u2 = _identity(user_id="u2")

    orch.handle(u1, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    other = orch.handle(u2, "Quero 1 água", conversation_id=conv)
    assert other.status == "awaiting_customer_info"
    session_u2 = orch.get_session(conv, tenant_id="t1", user_id="u2")
    assert session_u2["items"] == {"water": 1}
    assert session_u2["customer_codigo"] is None
    assert session_u2["quote"] is None
    assert orch.get_session(conv, tenant_id="t1", user_id="u1")["items"] == {"p13": 2}


# ── 2. pedidos independentes e continuidade explícita ───────


def test_two_independent_orders_do_not_share_products(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-two-orders"

    _create_order(orch, operator, conv, "Quero 2 P13")

    # Sessão limpa após o pedido concluído.
    session = orch.get_session(conv)
    assert session["items"] == {}
    assert session["quote"] is None
    assert session["pending_confirmation"] is False

    second = orch.handle(operator, "Quero 1 água", customer_codigo="000001", conversation_id=conv)
    assert second.status == "awaiting_confirmation"
    assert _items_by_code(second) == {"000102": 1}
    assert "000101" not in _items_by_code(second)

    pending = orch.handle(operator, "confirmo", conversation_id=conv)
    orch.approval_manager.approve(pending.approval_id, approver=ADMIN)
    created = orch.handle(operator, "confirmo", conversation_id=conv, approval_id=pending.approval_id)
    assert created.status == "created"
    assert created.data["total"] == 20.0

    from app.infrastructure.repositories.order_item_model import OrderItemModel
    from app.infrastructure.repositories.order_model import OrderModel

    db = session_factory()
    try:
        orders = db.query(OrderModel).order_by(OrderModel.id).all()
        assert len(orders) == 2
        first_items = db.query(OrderItemModel).filter(OrderItemModel.order_codigo == orders[0].codigo).all()
        second_items = db.query(OrderItemModel).filter(OrderItemModel.order_codigo == orders[1].codigo).all()
        assert {(i.product_codigo, i.quantity) for i in first_items} == {("000101", 2)}
        assert {(i.product_codigo, i.quantity) for i in second_items} == {("000102", 1)}
    finally:
        db.close()


def test_repeating_same_order_after_completion_creates_new_order(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-repeat"

    _create_order(orch, operator, conv, "Quero 2 P13")
    _create_order(orch, operator, conv, "Quero 2 P13")

    from app.infrastructure.repositories.order_model import OrderModel

    db = session_factory()
    try:
        assert db.query(OrderModel).count() == 2
    finally:
        db.close()


def test_explicit_add_item_updates_same_pending_order_without_duplication(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-add"

    first = orch.handle(operator, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    assert _items_by_code(first) == {"000101": 2}

    added = orch.handle(operator, "Quero adicionar uma água", conversation_id=conv)
    assert added.status == "awaiting_confirmation"
    assert _items_by_code(added) == {"000101": 2, "000102": 1}
    assert added.data["total"] == 260.0


def test_explicit_quantity_change_replaces_quantity_without_duplicating(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-qty-change"

    orch.handle(operator, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    changed = orch.handle(operator, "quero 3 p13", conversation_id=conv)
    assert _items_by_code(changed) == {"000101": 3}
    assert changed.data["total"] == 370.0


def test_explicit_removal_updates_same_order_and_can_empty_it(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-remove"

    orch.handle(operator, "Quero 2 P13 e 1 água", customer_codigo="000001", conversation_id=conv)
    removed = orch.handle(operator, "remove a água", conversation_id=conv)
    assert removed.status == "awaiting_confirmation"
    assert _items_by_code(removed) == {"000101": 2}

    empty = orch.handle(operator, "remova o p13", conversation_id=conv)
    assert empty.status == "awaiting_product"


def test_cancel_then_new_order_has_no_old_items(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-cancel-new"

    orch.handle(operator, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    orch.handle(operator, "cancelar", conversation_id=conv)
    fresh = orch.handle(operator, "Quero 1 água", customer_codigo="000001", conversation_id=conv)
    assert fresh.status == "awaiting_confirmation"
    assert _items_by_code(fresh) == {"000102": 1}


def test_repeated_same_quote_message_does_not_create_duplicate_approvals(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-repeat-quote"

    orch.handle(operator, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    first = orch.handle(operator, "confirmo", conversation_id=conv)
    assert first.approval_id
    orch.handle(operator, "Quero 2 P13", conversation_id=conv)
    again = orch.handle(operator, "confirmo", conversation_id=conv)
    assert again.approval_id == first.approval_id

    from app.infrastructure.ai.models import AIActionModel

    db = session_factory()
    try:
        assert db.query(AIActionModel).count() == 1
    finally:
        db.close()


# ── 3. preço oficial e validação do backend ─────────────────


def test_caller_supplied_price_fields_are_rejected(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    result = orch.executor.execute(
        _identity(),
        "create_sales_order",
        {
            "client_codigo": "000001",
            "items": [{"product_codigo": "000101", "quantity": 1, "unit_price": 1.0, "preco": 1.0}],
            "total": 1.0,
        },
        conversation_id="conv-price",
    )
    assert result.success is False
    assert result.error == "AI_INVALID_ARGUMENTS"

    from app.infrastructure.repositories.order_model import OrderModel

    db = session_factory()
    try:
        assert db.query(OrderModel).count() == 0
    finally:
        db.close()


# ── 4. aprovação humana, replay e conversa ──────────────────


def test_unauthorized_approver_is_denied(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-approver"
    orch.handle(operator, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    pending = orch.handle(operator, "confirmo", conversation_id=conv)

    weak = _identity(user_id="weak", role="OPERATOR", permissions=("ai.use",))
    with pytest.raises(ActionError) as exc:
        orch.approval_manager.approve(pending.approval_id, approver=weak)
    assert exc.value.code == "ACTION_APPROVER_NOT_ALLOWED"


def test_approval_is_bound_to_conversation_and_cannot_be_replayed(session_factory):
    seed_environment(session_factory)
    orch = make_orchestrator(session_factory)
    operator = _identity()
    conv = "conv-bound"
    orch.handle(operator, "Quero 2 P13", customer_codigo="000001", conversation_id=conv)
    pending = orch.handle(operator, "confirmo", conversation_id=conv)
    orch.approval_manager.approve(pending.approval_id, approver=ADMIN)

    args = {
        "client_codigo": "000001",
        "items": [{"product_codigo": "000101", "quantity": 2}],
    }
    # Aprovação de outra sessão não executa.
    other_session = orch.executor.execute(
        operator,
        "create_sales_order",
        args,
        conversation_id="conv-other",
        approval_id=pending.approval_id,
    )
    assert other_session.success is False
    assert other_session.error == "ACTION_CONVERSATION_MISMATCH"

    # Execução legítima na sessão correta ocorre uma única vez.
    created = orch.handle(operator, "confirmo", conversation_id=conv, approval_id=pending.approval_id)
    assert created.status == "created"

    # Replay da mesma aprovação é bloqueado.
    replay = orch.executor.execute(
        operator,
        "create_sales_order",
        args,
        conversation_id=conv,
        approval_id=pending.approval_id,
    )
    assert replay.success is False
    assert replay.error in {"ACTION_NOT_APPROVED", "ACTION_ARGUMENTS_CHANGED"}

    from app.infrastructure.repositories.order_model import OrderModel

    db = session_factory()
    try:
        assert db.query(OrderModel).count() == 1
    finally:
        db.close()


# ── 5. idempotência (falha e retentativa, concorrência) ─────


def _executor_with_spec(session_factory, spec, handler):
    registry = AIToolRegistry(specs={spec.name: spec}, handlers={spec.name: handler})
    return AIToolExecutor(
        registry=registry,
        session_factory=session_factory,
        actions=AIActionApprovalService(session_factory),
    )


def _spec(name: str, **overrides) -> ToolSpec:
    defaults = dict(
        name=name,
        description=name,
        category=ToolCategory.QUERY,
        permission="ai.use",
        allowed_roles=("ADMIN", "MANAGER", "OPERATOR", "SYSTEM"),
        input_schema={
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["value"],
            "additionalProperties": False,
        },
        requires_confirmation=False,
        timeout_seconds=5.0,
        max_calls_per_hour=120,
    )
    defaults.update(overrides)
    return ToolSpec(**defaults)


def test_failed_execution_releases_idempotency_key_for_retry(session_factory):
    calls = {"n": 0}

    def handler(_rt, args):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ToolExecutionError("TEMP_FAIL", "falha temporaria")
        return {"value": args["value"]}

    executor = _executor_with_spec(session_factory, _spec("write_thing"), handler)
    first = executor.execute(_identity(), "write_thing", {"value": "x"}, idempotency_key="idem-retry")
    assert first.success is False
    assert first.error == "TEMP_FAIL"

    second = executor.execute(_identity(), "write_thing", {"value": "x"}, idempotency_key="idem-retry")
    assert second.success is True
    assert calls["n"] == 2

    third = executor.execute(_identity(), "write_thing", {"value": "x"}, idempotency_key="idem-retry")
    assert third.duplicate is True
    assert calls["n"] == 2


def test_idempotency_key_is_tenant_scoped(session_factory):
    executor = _executor_with_spec(
        session_factory,
        _spec("write_thing"),
        lambda _rt, args: {"value": args["value"]},
    )
    first = executor.execute(_identity(tenant_id="t1"), "write_thing", {"value": "x"}, idempotency_key="idem-shared")
    assert first.success is True

    other = executor.execute(
        _identity(tenant_id="t2"), "write_thing", {"value": "x"}, idempotency_key="idem-shared"
    )
    assert other.success is False
    assert other.error == "AI_IDEMPOTENCY_CONFLICT"
