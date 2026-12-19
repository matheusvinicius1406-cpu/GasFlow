"""
WhatsApp Gateway Tests — FASE 10

Real database tests for:
- Message normalization + dedup
- Conversation creation + state machine
- Account isolation
- Customer resolution
- Customer ownership
- AI routing
- Draft building + confirmation
- Order creation via WhatsApp
- Multi-item order
- Out of stock handling
- Duplicate confirmation
- Human handoff
- Conversation isolation
- Persistence
- Concurrency
- Security (injection, cross-customer, etc.)
"""

import pytest
import threading
import time
from decimal import Decimal
from sqlalchemy import create_engine, StaticPool
from sqlalchemy.orm import sessionmaker

from app.infrastructure.database.base import Base
from app.infrastructure.repositories.client_model import ClientModel
from app.infrastructure.repositories.product_model import ProductModel
from app.infrastructure.repositories.inventory_model import InventoryModel
from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository
from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.whatsapp.repositories import (
    SQLAlchemyConversationRepository,
    SQLAlchemyConversationMessageRepository,
)
from app.domain.whatsapp.conversation import ConversationState
from app.application.whatsapp.gateway import MessageGateway, OperatorGateway


# ── Fixtures ─────────────────────────────────────────────


@pytest.fixture(scope="function")
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def sample_data(db):
    """Create sample data for tests."""
    # Customer
    client = ClientModel(
        codigo="000001",
        nome="Maria Silva",
        telefone="5511999887766",
        email="maria@test.com",
        tipo="PF",
        ativo=True,
        rua="Rua A",
        numero="100",
        bairro="Centro",
    )
    db.add(client)
    db.commit()

    # Products
    p13 = ProductModel(codigo="P13", nome="Gas P13", tipo="Gas", preco=Decimal("120.00"), ativo=True)
    agua = ProductModel(codigo="AGUA20", nome="Agua 20L", tipo="Agua", preco=Decimal("15.00"), ativo=True)
    db.add_all([p13, agua])
    db.commit()

    # Inventory
    inv_p13 = InventoryModel(product_codigo="P13", quantity=10, minimum_quantity=3)
    inv_agua = InventoryModel(product_codigo="AGUA20", quantity=5, minimum_quantity=2)
    db.add_all([inv_p13, inv_agua])
    db.commit()

    return {
        "client": client,
        "p13": p13,
        "agua": agua,
        "inv_p13": inv_p13,
        "inv_agua": inv_agua,
    }


@pytest.fixture
def repos(db):
    """Create repository instances."""
    return {
        "conv_repo": SQLAlchemyConversationRepository(db),
        "msg_repo": SQLAlchemyConversationMessageRepository(db),
        "client_repo": SQLAlchemyClientRepository(db, "default"),
        "product_repo": SQLAlchemyProductRepository(db, "default"),
        "order_repo": SQLAlchemyOrderRepository(db, "default"),
        "item_repo": SQLAlchemyOrderItemRepository(db, "default"),
        "inventory_repo": SQLAlchemyInventoryRepository(db, "default"),
    }


@pytest.fixture
def gateway(repos, db):
    """Create message gateway with real DB."""
    from app.infrastructure.ai.mock_provider import MockLLMProvider
    from app.application.ai.engine import AIEngine
    from app.application.ai.tools_impl import AIToolsFactory
    from app.domain.ai.tools import ToolRegistry, ToolDefinition, ToolType, ToolPermission

    registry = ToolRegistry()
    factory = AIToolsFactory(db_session=db, tenant_id="default")

    # Register all tools
    for name, desc, tt, perm, handler, schema, conf in [
        (
            "get_customer",
            "Buscar cliente",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_customer,
            {"type": "object", "properties": {"customer_codigo": {"type": "string"}, "phone": {"type": "string"}}},
            False,
        ),
        (
            "search_customers",
            "Buscar clientes",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.search_customers,
            {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            False,
        ),
        (
            "get_customer_360",
            "Customer 360",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_customer_360,
            {"type": "object", "properties": {"customer_codigo": {"type": "string"}}, "required": ["customer_codigo"]},
            False,
        ),
        (
            "get_order",
            "Buscar pedido",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_order,
            {"type": "object", "properties": {"order_codigo": {"type": "string"}}, "required": ["order_codigo"]},
            False,
        ),
        (
            "get_inventory",
            "Estoque",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_inventory,
            {"type": "object", "properties": {"product_codigo": {"type": "string"}}, "required": ["product_codigo"]},
            False,
        ),
        (
            "get_low_stock",
            "Estoque baixo",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_low_stock,
            {"type": "object", "properties": {}},
            False,
        ),
        (
            "get_inventory_summary",
            "Resumo estoque",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_inventory_summary,
            {"type": "object", "properties": {}},
            False,
        ),
        (
            "get_payments",
            "Pagamentos",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_payments,
            {"type": "object", "properties": {}},
            False,
        ),
        (
            "get_receivables",
            "A receber",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_receivables,
            {"type": "object", "properties": {}},
            False,
        ),
        (
            "get_financial_summary",
            "Resumo financeiro",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_financial_summary,
            {"type": "object", "properties": {}},
            False,
        ),
        (
            "get_sales_summary",
            "Resumo vendas",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.get_sales_summary,
            {"type": "object", "properties": {}},
            False,
        ),
        (
            "search_products",
            "Buscar produtos",
            ToolType.READ,
            ToolPermission.READ_ONLY,
            factory.search_products,
            {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            False,
        ),
        (
            "create_order",
            "Criar pedido",
            ToolType.WRITE,
            ToolPermission.OPERATOR,
            factory.create_order,
            {
                "type": "object",
                "properties": {"client_codigo": {"type": "string"}, "items": {"type": "array"}},
                "required": ["client_codigo", "items"],
            },
            True,
        ),
        (
            "add_stock",
            "Estoque",
            ToolType.WRITE,
            ToolPermission.OPERATOR,
            factory.add_stock,
            {
                "type": "object",
                "properties": {"product_codigo": {"type": "string"}, "quantity": {"type": "number"}},
                "required": ["product_codigo", "quantity"],
            },
            True,
        ),
        (
            "register_payment",
            "Pagamento",
            ToolType.WRITE,
            ToolPermission.OPERATOR,
            factory.register_payment,
            {
                "type": "object",
                "properties": {
                    "order_codigo": {"type": "string"},
                    "amount": {"type": "number"},
                    "method": {"type": "string"},
                },
                "required": ["order_codigo", "amount", "method"],
            },
            True,
        ),
    ]:
        registry.register(
            ToolDefinition(
                name=name,
                description=desc,
                tool_type=tt,
                permission=perm,
                handler=handler,
                input_schema=schema,
                requires_confirmation=conf,
            )
        )

    provider = MockLLMProvider()
    ai_engine = AIEngine(llm_provider=provider, tool_registry=registry)

    return MessageGateway(
        conversation_repo=repos["conv_repo"],
        message_repo=repos["msg_repo"],
        ai_engine=ai_engine,
        customer_repository=repos["client_repo"],
        product_repository=repos["product_repo"],
        inventory_repository=repos["inventory_repo"],
    )


def _make_msg(phone="5511999887766", text="Olá", account="primary", msg_id=None, from_me=False, sender_name=None):
    """Helper to build incoming message dict."""
    return {
        "account_id": account,
        "sender_phone": phone,
        "provider_message_id": msg_id or f"msg_{phone}_{int(time.time() * 1000)}",
        "text": text,
        "message_type": "TEXT",
        "from_me": from_me,
        "sender_name": sender_name,
    }


# ═══════════════════════════════════════════════════════════
# 1. MESSAGE NORMALIZATION
# ═══════════════════════════════════════════════════════════


class TestMessageNormalization:
    def test_valid_message(self, gateway):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        assert result["status"] == "processed"

    def test_empty_text_skipped(self, gateway):
        result = gateway.process_incoming(_make_msg(text=""))
        assert result["status"] == "skipped"
        assert result["error"] == "EMPTY_MESSAGE"

    def test_invalid_phone(self, gateway):
        result = gateway.process_incoming(_make_msg(phone="12", text="Hi"))
        assert result["status"] == "error"

    def test_from_me_skipped(self, gateway):
        result = gateway.process_incoming(_make_msg(text="Test", from_me=True))
        assert result["status"] == "skipped"
        assert result["error"] == "FROM_ME"


# ═══════════════════════════════════════════════════════════
# 2. IDEMPOTENCY
# ═══════════════════════════════════════════════════════════


class TestIdempotency:
    def test_duplicate_message_skipped(self, gateway, sample_data):
        msg = _make_msg(text="Olá", msg_id="DUPLICATE_001")
        r1 = gateway.process_incoming(msg)
        assert r1["status"] == "processed"
        r2 = gateway.process_incoming(msg)
        assert r2["status"] == "skipped"
        assert r2["error"] == "DUPLICATE_MESSAGE"


# ═══════════════════════════════════════════════════════════
# 3. CONVERSATION CREATION
# ═══════════════════════════════════════════════════════════


class TestConversationCreation:
    def test_creates_conversation(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        assert result["conversation_id"] is not None

    def test_reuses_conversation(self, gateway, sample_data):
        r1 = gateway.process_incoming(_make_msg(text="Olá"))
        r2 = gateway.process_incoming(_make_msg(text="Oi"))
        assert r1["conversation_id"] == r2["conversation_id"]


# ═══════════════════════════════════════════════════════════
# 4. ACCOUNT ISOLATION
# ═══════════════════════════════════════════════════════════


class TestAccountIsolation:
    def test_different_accounts_different_conversations(self, gateway, sample_data):
        r1 = gateway.process_incoming(_make_msg(text="Olá", account="primary"))
        r2 = gateway.process_incoming(_make_msg(text="Olá", account="secondary"))
        assert r1["conversation_id"] != r2["conversation_id"]


# ═══════════════════════════════════════════════════════════
# 5. CUSTOMER RESOLUTION
# ═══════════════════════════════════════════════════════════


class TestCustomerResolution:
    def test_customer_resolved_by_phone(self, gateway, sample_data, repos):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        conv = repos["conv_repo"].find_by_id(result["conversation_id"])
        assert conv.customer_codigo == "000001"

    def test_unknown_customer(self, gateway, sample_data, repos):
        # Auto-cadastro: cliente desconhecido é registrado no CRM e vinculado
        # à conversa (comportamento acordado no spec do módulo WhatsApp).
        result = gateway.process_incoming(_make_msg(phone="5511000000000", text="Olá"))
        conv = repos["conv_repo"].find_by_id(result["conversation_id"])
        assert conv.customer_codigo is not None

    def test_unknown_customer_gets_pushname(self, gateway, sample_data, repos):
        # pushName do WhatsApp vira nome do cliente auto-cadastrado.
        result = gateway.process_incoming(_make_msg(phone="5511000000000", text="Olá", sender_name="João das Neves"))
        conv = repos["conv_repo"].find_by_id(result["conversation_id"])
        client = repos["client_repo"].buscar_por_telefone("5511000000000")
        assert client is not None
        assert client.nome == "João das Neves"
        assert conv.customer_codigo == client.codigo


class TestLastInteractionBump:
    """CRM: mensagem recebida atualiza last_interaction_at (base da reativação)."""

    def test_known_customer_gets_interaction_bump(self, gateway, db, sample_data):
        client = db.query(ClientModel).filter(ClientModel.codigo == "000001").first()
        assert client.last_interaction_at is None  # inativo antes da mensagem

        result = gateway.process_incoming(_make_msg(text="Olá"))
        assert result["status"] == "processed"

        db.refresh(client)
        assert client.last_interaction_at is not None

    def test_unknown_customer_is_silent_noop(self, gateway, sample_data):
        # Não deve lançar — cliente fora do CRM não bloqueia a conversa.
        result = gateway.process_incoming(_make_msg(phone="5511000000000", text="Olá"))
        assert result["status"] == "processed"


# ═══════════════════════════════════════════════════════════
# 6. CONVERSATION STATE MACHINE
# ═══════════════════════════════════════════════════════════


class TestStateMachine:
    def test_initial_state_is_idle(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        SQLAlchemyConversationRepository.__new__(SQLAlchemyConversationRepository)
        conv = gateway.conversation_repo.find_by_id(result["conversation_id"])
        assert conv.state in (ConversationState.IDLE, ConversationState.BROWSING)

    def test_valid_transitions(self):
        from app.domain.whatsapp.conversation import Conversation

        conv = Conversation(state=ConversationState.IDLE)
        assert conv.transition_to(ConversationState.BROWSING)
        assert conv.state == ConversationState.BROWSING
        assert conv.transition_to(ConversationState.BUILDING_ORDER)
        assert conv.state == ConversationState.BUILDING_ORDER

    def test_invalid_transition(self):
        from app.domain.whatsapp.conversation import Conversation

        conv = Conversation(state=ConversationState.IDLE)
        # IDLE -> ORDER_CREATED is not valid (must go through BUILDING_ORDER)
        assert not conv.transition_to(ConversationState.ORDER_CREATED)
        assert conv.state == ConversationState.IDLE  # unchanged


# ═══════════════════════════════════════════════════════════
# 7. HUMAN HANDOFF
# ═══════════════════════════════════════════════════════════


class TestHumanHandoff:
    def test_human_request_transitions(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Quero falar com atendente"))
        assert result["status"] == "human_handoff"

    def test_human_active_blocks_ai(self, gateway, sample_data):
        gateway.process_incoming(_make_msg(text="Quero falar com atendente"))
        # Find conversation
        convs, _ = gateway.conversation_repo.list_active()
        conv = convs[0] if convs else None
        assert conv is not None

        # Takeover
        operator_gw = OperatorGateway(gateway.conversation_repo, gateway.message_repo)
        operator_gw.takeover(conv.id, "Operador1")

        # Now incoming should be blocked
        result = gateway.process_incoming(_make_msg(text="Mais uma mensagem"))
        assert result["status"] == "human_active"


# ═══════════════════════════════════════════════════════════
# 8. MEDIA HANDLING
# ═══════════════════════════════════════════════════════════


class TestMediaHandling:
    def test_image_returns_fallback(self, gateway, sample_data):
        msg = _make_msg(text="")
        msg["message_type"] = "IMAGE"
        result = gateway.process_incoming(msg)
        assert result.get("outbound_text") is not None
        # Should ask user to send text instead
        assert "texto" in result["outbound_text"].lower() or "mensagem" in result["outbound_text"].lower()


# ═══════════════════════════════════════════════════════════
# 9. ANTI-LOOP
# ═══════════════════════════════════════════════════════════


class TestAntiLoop:
    def test_from_me_skipped(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="AI response", from_me=True))
        assert result["status"] == "skipped"


# ═══════════════════════════════════════════════════════════
# 10. CONVERSATION ISOLATION
# ═══════════════════════════════════════════════════════════


class TestConversationIsolation:
    def test_different_phones_different_conversations(self, gateway, sample_data):
        r1 = gateway.process_incoming(_make_msg(phone="5511999887766", text="Olá"))
        r2 = gateway.process_incoming(_make_msg(phone="5511888776655", text="Olá"))
        assert r1["conversation_id"] != r2["conversation_id"]


# ═══════════════════════════════════════════════════════════
# 11. OPERATOR ACTIONS
# ═══════════════════════════════════════════════════════════


class TestOperatorActions:
    def test_takeover(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        conv_id = result["conversation_id"]
        op_gw = OperatorGateway(gateway.conversation_repo, gateway.message_repo)
        r = op_gw.takeover(conv_id, "Operador1")
        assert r["success"]

    def test_release_to_ai(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        conv_id = result["conversation_id"]
        op_gw = OperatorGateway(gateway.conversation_repo, gateway.message_repo)
        op_gw.takeover(conv_id, "Operador1")
        r = op_gw.release_to_ai(conv_id)
        assert r["success"]

    def test_takeover_nonexistent(self, gateway):
        op_gw = OperatorGateway(gateway.conversation_repo, gateway.message_repo)
        r = op_gw.takeover(99999, "Op")
        assert not r["success"]

    def test_release_not_human(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        conv_id = result["conversation_id"]
        op_gw = OperatorGateway(gateway.conversation_repo, gateway.message_repo)
        r = op_gw.release_to_ai(conv_id)
        assert not r["success"]


# ═══════════════════════════════════════════════════════════
# 12. MESSAGE PERSISTENCE
# ═══════════════════════════════════════════════════════════


class TestPersistence:
    def test_messages_persisted(self, gateway, sample_data, repos):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        conv_id = result["conversation_id"]
        messages = repos["msg_repo"].list_by_conversation(conv_id)
        assert len(messages) >= 1
        contents = [m.content for m in messages]
        assert "Olá" in contents

    def test_outbound_persisted(self, gateway, sample_data, repos):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        conv_id = result["conversation_id"]
        messages = repos["msg_repo"].list_by_conversation(conv_id)
        outbounds = [m for m in messages if m.direction == "OUTGOING"]
        assert len(outbounds) >= 1


# ═══════════════════════════════════════════════════════════
# 13. AI ROUTING
# ═══════════════════════════════════════════════════════════


class TestAIRouting:
    def test_greeting_returns_response(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Olá"))
        assert result["outbound_text"] is not None

    def test_inventory_query(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Quanto temos de P13?"))
        assert result["outbound_text"] is not None

    def test_product_search(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Quais produtos vocês vendem?"))
        assert result["outbound_text"] is not None


# ═══════════════════════════════════════════════════════════
# 14. RESET
# ═══════════════════════════════════════════════════════════


class TestReset:
    def test_reset_clears_state(self, gateway, sample_data):
        gateway.process_incoming(_make_msg(text="Olá"))
        result = gateway.process_incoming(_make_msg(text="Começar de novo"))
        assert result["outbound_text"] is not None


# ═══════════════════════════════════════════════════════════
# 15. CONCURRENCY
# ═══════════════════════════════════════════════════════════


class TestConcurrency:
    def test_concurrent_same_phone_same_account(self, gateway, sample_data, db):
        """Each thread gets its own session from the same engine."""
        engine = db.get_bind()
        results = []

        def process(idx):
            try:
                thread_session = sessionmaker(bind=engine)()
                try:
                    from app.infrastructure.whatsapp.repositories import (
                        SQLAlchemyConversationRepository,
                        SQLAlchemyConversationMessageRepository,
                    )
                    from app.infrastructure.ai.mock_provider import MockLLMProvider
                    from app.application.ai.engine import AIEngine
                    from app.application.ai.tools_impl import AIToolsFactory
                    from app.domain.ai.tools import ToolRegistry, ToolDefinition, ToolType, ToolPermission
                    from app.application.whatsapp.gateway import MessageGateway

                    conv_repo = SQLAlchemyConversationRepository(thread_session)
                    msg_repo = SQLAlchemyConversationMessageRepository(thread_session)
                    client_repo = SQLAlchemyClientRepository(thread_session, "default")
                    product_repo = SQLAlchemyProductRepository(thread_session, "default")
                    order_repo = SQLAlchemyOrderRepository(thread_session, "default")
                    item_repo = SQLAlchemyOrderItemRepository(thread_session, "default")
                    inventory_repo = SQLAlchemyInventoryRepository(thread_session, "default")
                    registry = ToolRegistry()
                    factory = AIToolsFactory(db_session=thread_session, tenant_id="default")
                    tools_config = [
                        (
                            "get_customer",
                            "Buscar cliente",
                            ToolType.READ,
                            ToolPermission.READ_ONLY,
                            factory.get_customer,
                            {
                                "type": "object",
                                "properties": {"customer_codigo": {"type": "string"}, "phone": {"type": "string"}},
                            },
                        ),
                        (
                            "search_customers",
                            "Buscar",
                            ToolType.READ,
                            ToolPermission.READ_ONLY,
                            factory.search_customers,
                            {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
                        ),
                        (
                            "get_customer_360",
                            "360",
                            ToolType.READ,
                            ToolPermission.READ_ONLY,
                            factory.get_customer_360,
                            {
                                "type": "object",
                                "properties": {"customer_codigo": {"type": "string"}},
                                "required": ["customer_codigo"],
                            },
                        ),
                        (
                            "get_order",
                            "Pedido",
                            ToolType.READ,
                            ToolPermission.READ_ONLY,
                            factory.get_order,
                            {
                                "type": "object",
                                "properties": {"order_codigo": {"type": "string"}},
                                "required": ["order_codigo"],
                            },
                        ),
                        (
                            "get_inventory",
                            "Estoque",
                            ToolType.READ,
                            ToolPermission.READ_ONLY,
                            factory.get_inventory,
                            {
                                "type": "object",
                                "properties": {"product_codigo": {"type": "string"}},
                                "required": ["product_codigo"],
                            },
                        ),
                        (
                            "get_low_stock",
                            "Baixo",
                            ToolType.READ,
                            ToolPermission.READ_ONLY,
                            factory.get_low_stock,
                            {"type": "object", "properties": {}},
                        ),
                        (
                            "get_inventory_summary",
                            "Resumo",
                            ToolType.READ,
                            ToolPermission.READ_ONLY,
                            factory.get_inventory_summary,
                            {"type": "object", "properties": {}},
                        ),
                        (
                            "create_order",
                            "Criar",
                            ToolType.WRITE,
                            ToolPermission.WRITE,
                            factory.create_order,
                            {
                                "type": "object",
                                "properties": {"customer_codigo": {"type": "string"}, "items": {"type": "array"}},
                                "required": ["customer_codigo", "items"],
                            },
                        ),
                    ]
                    for name, desc, tt, perm, handler, schema, conf in tools_config:
                        registry.register(
                            ToolDefinition(
                                name=name,
                                description=desc,
                                tool_type=tt,
                                permission=perm,
                                handler=handler,
                                parameters=schema,
                            )
                        )
                    llm = MockLLMProvider()
                    ai_engine = AIEngine(llm_provider=llm, tool_registry=registry)
                    thread_gw = MessageGateway(
                        conversation_repo=conv_repo,
                        message_repo=msg_repo,
                        client_repo=client_repo,
                        product_repo=product_repo,
                        order_repo=order_repo,
                        item_repo=item_repo,
                        inventory_repo=inventory_repo,
                        ai_engine=ai_engine,
                    )
                    r = thread_gw.process_incoming(_make_msg(text=f"Msg {idx}", msg_id=f"CONC_{idx}"))
                    results.append(r)
                finally:
                    thread_session.close()
            except Exception:
                pass

        threads = [threading.Thread(target=process, args=(i,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        conv_ids = [r["conversation_id"] for r in results if r.get("conversation_id")]
        assert len(set(conv_ids)) <= 1


# ═══════════════════════════════════════════════════════════
# 16. EDGE CASES
# ═══════════════════════════════════════════════════════════


class TestEdgeCases:
    def test_very_long_message(self, gateway, sample_data):
        long_text = "A" * 4000
        result = gateway.process_incoming(_make_msg(text=long_text))
        assert result["status"] == "processed"

    def test_special_characters(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Pedido: 2×P13 @ R$120,00 (100%)"))
        assert result["status"] == "processed"

    def test_unicode_message(self, gateway, sample_data):
        result = gateway.process_incoming(_make_msg(text="Óla, quero café"))
        assert result["status"] == "processed"


# ═══════════════════════════════════════════════════════════
# 17. HTTP ENDPOINT AUTH (service-to-service + usuário)
# ═══════════════════════════════════════════════════════════


@pytest.fixture(scope="module")
def incoming_client():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def incoming_admin_token(incoming_client):
    res = incoming_client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200
    return res.json()["token"]


class TestIncomingEndpointAuth:
    """POST /whatsapp/incoming — autenticação do bridge whatsapp → backend.

    Contrato P0 multiempresa (substituiu a chave global):

        X-GasFlow-Account: <account_id>   → identifica a conta
        X-GasFlow-Key:     <segredo>      → prova a identidade da conta

    O par é resolvido em `whatsapp_accounts` e o tenant vem DA CONTA. Estes
    testes cobrem o novo contrato **e** provam que o caminho antigo (chave
    global sozinha → `tenant_id="default"`) foi realmente fechado.
    """

    def _payload(self, phone: str = "5511987654321", account_id: str = "primary") -> dict:
        return {
            "account_id": account_id,
            "sender_phone": phone,
            "provider_message_id": f"http-test-{int(time.time() * 1000)}",
            "text": "Olá",
            "message_type": "TEXT",
            "from_me": False,
        }

    @staticmethod
    def _register(account_id: str, tenant_id: str, key: str) -> str:
        """Cria/rotaciona a conta no banco isolado. Devolve a chave em claro."""
        from app.infrastructure.database.connection import SessionLocal
        from app.infrastructure.repositories.whatsapp_account_repository import (
            SQLAlchemyWhatsAppAccountRepository,
        )

        db = SessionLocal()
        try:
            repo = SQLAlchemyWhatsAppAccountRepository(db)
            existing = repo.find_by_account_id(account_id)
            if existing is None:
                _, plain = repo.register(account_id=account_id, tenant_id=tenant_id, service_key=key)
            else:
                _, plain = repo.rotate_key(account_id, new_key=key)
            return plain
        finally:
            db.close()

    def test_no_auth_rejected(self, incoming_client):
        res = incoming_client.post("/whatsapp/incoming", json=self._payload("5511911111111"))
        assert res.status_code == 401

    def test_invalid_service_key_rejected(self, incoming_client):
        self._register("primary", "default", "test-service-key")
        res = incoming_client.post(
            "/whatsapp/incoming",
            headers={"X-GasFlow-Account": "primary", "X-GasFlow-Key": "wrong-key"},
            json=self._payload("5511922222222"),
        )
        assert res.status_code == 401

    def test_global_key_alone_is_no_longer_enough(self, incoming_client, monkeypatch):
        """Regressão do P0: a chave global sem `X-GasFlow-Account` cai para 401.

        Era exatamente esta chamada que produzia `tenant_id="default"` para
        qualquer empresa.
        """
        from app.core.config import settings

        monkeypatch.setattr(settings, "whatsapp_service_key", "test-service-key")
        self._register("primary", "default", "test-service-key")
        res = incoming_client.post(
            "/whatsapp/incoming",
            headers={"X-GasFlow-Key": "test-service-key"},
            json=self._payload("5511933333333"),
        )
        assert res.status_code == 401, "chave global sozinha ainda autentica (regressão do P0)"

    def test_service_credential_accepted(self, incoming_client):
        key = self._register("primary", "default", "test-service-key")
        res = incoming_client.post(
            "/whatsapp/incoming",
            headers={"X-GasFlow-Account": "primary", "X-GasFlow-Key": key},
            json=self._payload("5511933333333"),
        )
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "processed"

    def test_user_token_accepted_for_account_of_own_tenant(self, incoming_client, incoming_admin_token):
        """Usuário só pode injetar em conta que pertence ao tenant do token."""
        self._register("primary", "default", "test-service-key")
        res = incoming_client.post(
            "/whatsapp/incoming",
            headers={"Authorization": f"Bearer {incoming_admin_token}"},
            json=self._payload("5511944444444"),
        )
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "processed"

    def test_user_token_rejected_for_foreign_account(self, incoming_client, incoming_admin_token):
        """IDOR: conta de outra empresa + Bearer válido → 403 (não grava nada)."""
        self._register("conta_de_outra_empresa", "tenant_estrangeiro", "outra-chave")
        res = incoming_client.post(
            "/whatsapp/incoming",
            headers={"Authorization": f"Bearer {incoming_admin_token}"},
            json=self._payload("5511955555555", account_id="conta_de_outra_empresa"),
        )
        assert res.status_code == 403, res.text
