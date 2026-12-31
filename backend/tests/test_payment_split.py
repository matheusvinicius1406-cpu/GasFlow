"""Testes de pagamento dividido (plano de pagamento + alocações + baixa).

Cobre:
- Cotação oficial a partir do catálogo (PIX, dinheiro, cartão 1x/2x,
  PIX+dinheiro, PIX+cartão 1x/2x), um e vários produtos, frete e desconto.
- Adicional de cartão aplicado uma única vez.
- Invariantes: soma das alocações == total devido; PIX > total rejeitado.
- Integração: PIX parcial confirmado -> plano PARTIALLY_PAID + saldo; cartão
  confirmado -> plano PAID; ledger único por componente; recebível quitado.
- Rejeição de referência bancária duplicada.
- RBAC: DRIVER bloqueado em planos/baixa.
"""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.pool import StaticPool

from app.domain.payment.plan_pricing import (
    PaymentPlanError,
    build_quote,
    quote_to_json,
)


# ── Helpers ──────────────────────────────────────────────


def _product(preco, cartao=False, c1x=None, c2x=None, nome="Botijão", tipo="GAS", codigo="000001"):
    return SimpleNamespace(
        codigo=codigo,
        nome=nome,
        tipo=tipo,
        preco=Decimal(str(preco)),
        cartao_habilitado=cartao,
        preco_cartao_1x=Decimal(str(c1x)) if c1x is not None else None,
        preco_cartao_2x=Decimal(str(c2x)) if c2x is not None else None,
    )


def _item(codigo, qty, unit_price):
    return SimpleNamespace(
        product_codigo=codigo,
        quantity=qty,
        unit_price=Decimal(str(unit_price)),
        subtotal=Decimal(str(unit_price)) * qty,
    )


def _order(items, delivery_fee=0, discount=0, total=0):
    return SimpleNamespace(
        items=items,
        delivery_fee=Decimal(str(delivery_fee)),
        discount=Decimal(str(discount)),
        total=Decimal(str(total)),
        client_codigo="000001",
        status=SimpleNamespace(value="CONFIRMED"),
    )


def _lookup(products):
    by_code = {p.codigo: p for p in products}
    return lambda code: by_code.get(code)


# ── Cotação (regras de preço) ────────────────────────────


class TestQuotePricing:
    def test_pix_integral(self):
        p = _product(120)
        order = _order([_item("000001", 1, 120)])
        q = build_quote(order, _lookup([p]), plan="PIX")
        assert q["total_due"] == Decimal("120.00")
        assert [a.method.value for a in q["allocations"]] == ["PIX"]
        assert q["allocations"][0].amount_cents == Decimal("120.00")

    def test_dinheiro_integral(self):
        p = _product(120)
        order = _order([_item("000001", 1, 120)])
        q = build_quote(order, _lookup([p]), plan="DINHEIRO")
        assert q["total_due"] == Decimal("120.00")
        assert [a.method.value for a in q["allocations"]] == ["CASH"]

    def test_cartao_1x_integral(self):
        p = _product(120, cartao=True, c1x=125, c2x=130)
        order = _order([_item("000001", 1, 125)])
        q = build_quote(order, _lookup([p]), plan="CREDITO_1X")
        assert q["total_due"] == Decimal("125.00")
        assert q["allocations"][0].method.value == "CARD"
        assert q["allocations"][0].installments == 1

    def test_cartao_2x_integral(self):
        p = _product(120, cartao=True, c1x=125, c2x=130)
        order = _order([_item("000001", 1, 130)])
        q = build_quote(order, _lookup([p]), plan="CREDITO_2X")
        assert q["total_due"] == Decimal("130.00")
        alloc = q["allocations"][0]
        assert alloc.method.value == "CARD"
        assert alloc.installments == 2
        assert alloc.installment_amount == Decimal("65.00")

    def test_pix_dinheiro(self):
        p = _product(120)
        order = _order([_item("000001", 1, 120)])
        q = build_quote(order, _lookup([p]), plan="PIX_DINHEIRO", pix_amount=50)
        assert q["total_due"] == Decimal("120.00")
        by = {a.method.value: a.amount_cents for a in q["allocations"]}
        assert by == {"PIX": Decimal("50.00"), "CASH": Decimal("70.00")}

    def test_pix_cartao_2x_adicional_aplicado_uma_vez(self):
        # Exemplo obrigatório: total plano 2x = 130; PIX 50; cartão 80 = 2x40.
        p = _product(120, cartao=True, c1x=125, c2x=130)
        order = _order([_item("000001", 1, 130)])
        q = build_quote(order, _lookup([p]), plan="PIX_CREDITO_2X", pix_amount=50)
        assert q["total_due"] == Decimal("130.00")
        assert q["base_total"] == Decimal("120.00")
        by = {a.method.value: a for a in q["allocations"]}
        assert by["PIX"].amount_cents == Decimal("50.00")
        assert by["CARD"].amount_cents == Decimal("80.00")
        assert by["CARD"].installments == 2
        assert by["CARD"].installment_amount == Decimal("40.00")
        assert sum(a.amount_cents for a in q["allocations"]) == Decimal("130.00")

    def test_pix_cartao_1x(self):
        p = _product(120, cartao=True, c1x=125, c2x=130)
        order = _order([_item("000001", 1, 125)])
        q = build_quote(order, _lookup([p]), plan="PIX_CREDITO_1X", pix_amount=50)
        by = {a.method.value: a for a in q["allocations"]}
        assert q["total_due"] == Decimal("125.00")
        assert by["PIX"].amount_cents == Decimal("50.00")
        assert by["CARD"].amount_cents == Decimal("75.00")

    def test_agua_nao_parcela_em_2x(self):
        p1 = _product(120, cartao=True, c1x=125, c2x=130, codigo="000001")
        p2 = _product(12, cartao=True, c1x=12, nome="Água", tipo="AGUA", codigo="000002")
        order = _order([_item("000001", 1, 130), _item("000002", 1, 10)])
        with pytest.raises(PaymentPlanError):
            build_quote(order, _lookup([p1, p2]), plan="CREDITO_2X")

    def test_soma_produtos_1x(self):
        p1 = _product(120, cartao=True, c1x=125, codigo="000001")
        p2 = _product(12, cartao=True, c1x=12, nome="Água", tipo="AGUA", codigo="000002")
        order = _order(
            [_item("000001", 2, 125), _item("000002", 1, 12)],
            delivery_fee=5,
            discount=15,
        )
        q = build_quote(order, _lookup([p1, p2]), plan="CREDITO_1X")
        # 125*2 + 12 + 5 - 15 = 252
        assert q["total_due"] == Decimal("252.00")

    def test_pix_maior_que_total_rejeitado(self):
        p = _product(120)
        order = _order([_item("000001", 1, 120)])
        with pytest.raises(PaymentPlanError):
            build_quote(order, _lookup([p]), plan="PIX_DINHEIRO", pix_amount=130)

    def test_pix_igual_total_rejeitado_em_dividido(self):
        p = _product(120)
        order = _order([_item("000001", 1, 120)])
        with pytest.raises(PaymentPlanError):
            build_quote(order, _lookup([p]), plan="PIX_DINHEIRO", pix_amount=120)

    def test_pix_sem_valor_rejeitado(self):
        p = _product(120)
        order = _order([_item("000001", 1, 120)])
        with pytest.raises(PaymentPlanError):
            build_quote(order, _lookup([p]), plan="PIX_CREDITO_2X", pix_amount=None)

    def test_plano_desconhecido_rejeitado(self):
        p = _product(120)
        order = _order([_item("000001", 1, 120)])
        with pytest.raises(PaymentPlanError):
            build_quote(order, _lookup([p]), plan="BOLETO")

    def test_produto_sem_preco_cartao_rejeitado(self):
        p = _product(120, cartao=False)
        order = _order([_item("000001", 1, 120)])
        with pytest.raises(PaymentPlanError):
            build_quote(order, _lookup([p]), plan="CREDITO_2X")

    def test_quote_to_json_serializa_parcelas(self):
        p = _product(120, cartao=True, c1x=125, c2x=130)
        order = _order([_item("000001", 1, 130)])
        q = quote_to_json(build_quote(order, _lookup([p]), plan="PIX_CREDITO_2X", pix_amount=50))
        assert q["total_due"] == 130.0
        by = {a["method"]: a for a in q["allocations"]}
        assert by["PIX"]["amount"] == 50.0
        assert by["CARD"]["amount"] == 80.0
        assert by["CARD"]["installments"] == 2
        assert by["CARD"]["installment_amount"] == 40.0


# ── Integração com banco (plano + PIX manual + baixa) ────


@pytest.fixture
def db():
    # Garante que todos os modelos estão registrados em Base.metadata.
    from app.infrastructure.repositories import (  # noqa: F401
        client_model,
        financial_models,
        order_item_model,
        order_model,
        payment_model,
        product_model,
    )
    from app.infrastructure.database.base import Base

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = DBSession(bind=engine)
    yield session
    session.close()
    engine.dispose()


def _seed_order(db, *, codigo="130001", total="130.00", client_codigo="000001"):
    from app.infrastructure.repositories.client_model import ClientModel
    from app.infrastructure.repositories.order_item_model import OrderItemModel
    from app.infrastructure.repositories.order_model import OrderModel
    from app.infrastructure.repositories.product_model import ProductModel

    product_codigo = codigo
    client_codigo = codigo
    db.add(
        ProductModel(
            tenant_id="default",
            codigo=product_codigo,
            nome="Botijão",
            tipo="GAS",
            preco=120.0,
            cartao_habilitado=True,
            preco_cartao_1x=125.0,
            preco_cartao_2x=130.0,
            estoque=100,
            ativo=True,
        )
    )
    db.add(
        ClientModel(
            tenant_id="default",
            codigo=client_codigo,
            nome="Cliente Teste",
            telefone=codigo,
            rua="Rua Teste",
            numero="1",
            bairro="Centro",
        )
    )
    db.add(
        OrderModel(
            tenant_id="default",
            codigo=codigo,
            client_codigo=client_codigo,
            address_snapshot="Rua Teste, 1",
            status="CONFIRMED",
            subtotal=Decimal(total),
            delivery_fee=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal(total),
            payment_method="CREDITO",
            payment_status="PENDING",
            payment_timing="ON_DELIVERY",
            installments=2,
            source="MANUAL",
        )
    )
    db.add(
        OrderItemModel(
            tenant_id="default",
            order_codigo=codigo,
            product_codigo=product_codigo,
            product_nome="Botijão",
            quantity=1,
            unit_price=Decimal(total),
            subtotal=Decimal(total),
        )
    )
    db.commit()


def _ledger_count(db, reference_type="PAYMENT"):
    from app.infrastructure.repositories.financial_models import FinancialLedgerModel

    return (
        db.query(FinancialLedgerModel)
        .filter(FinancialLedgerModel.reference_type == reference_type)
        .count()
    )


class TestPlanIntegration:
    def test_pix_parcial_e_cartao_quitacao(self, db):
        from app.domain.payment.service import PaymentService
        from app.domain.payment.models import AllocationStatus, PaymentPlanStatus

        _seed_order(db)
        service = PaymentService(db=db)

        plan = service.create_payment_plan(
            "130001", "default", plan="PIX_CREDITO_2X", pix_amount=50
        )
        assert plan["total_due"] == 130.0
        assert plan["fully_paid"] is False
        allocations = {a["method"]: a for a in plan["allocations"]}
        assert allocations["PIX"]["amount_cents"] == 50.0
        assert allocations["CARD"]["amount_cents"] == 80.0
        assert allocations["CARD"]["installments"] == 2
        assert allocations["CARD"]["installment_amount"] == 40.0

        # Cliente declara PIX da alocação (50), não do total do pedido.
        pix_payment_id = allocations["PIX"]["payment_id"]
        report = service.create_payment_report(
            tenant_id="default",
            payment_id=pix_payment_id,
            order_id="130001",
            order_codigo="130001",
            declared_sender_name="Fulano",
            declared_amount=50,
            declared_reference="E2E-1",
        )
        assert report.review_status == "PENDING"

        # Admin confirma 50 no banco.
        confirmed = service.confirm_payment_report(
            report_id=report.id,
            tenant_id="default",
            admin_id="admin-1",
            verified_destination_account_id="acc-1",
            verified_amount=50,
            verified_sender_name="Fulano",
            verified_reference="E2E-1",
        )
        assert confirmed is not None

        state = service.get_plan_for_order("130001", "default")
        by = {a["method"]: a for a in state["allocations"]}
        assert by["PIX"]["status"] == AllocationStatus.CONFIRMED.value
        assert by["CARD"]["status"] == AllocationStatus.PENDING_EXTERNAL_COLLECTION.value
        assert state["received_total"] == 50.0
        assert state["remaining_balance"] == 80.0
        assert state["plan"]["status"] == PaymentPlanStatus.PARTIALLY_PAID.value
        assert state["fully_paid"] is False

        # Um lançamento no ledger para o PIX.
        assert _ledger_count(db) == 1

        # Cartão recebido na maquininha e registrado pelo fluxo autorizado.
        settled = service.settle_allocation(
            by["CARD"]["id"], "default", actor_id="admin-1", settlement_reference="MAQ-1"
        )
        assert settled["received_total"] == 130.0
        assert settled["remaining_balance"] == 0.0
        assert settled["plan"]["status"] == PaymentPlanStatus.PAID.value
        assert settled["fully_paid"] is True

        # Um lançamento por componente — sem duplicidade.
        assert _ledger_count(db) == 2

        from app.infrastructure.repositories.financial_models import ReceivableModel

        rec = (
            db.query(ReceivableModel)
            .filter(ReceivableModel.order_codigo == "130001")
            .first()
        )
        assert rec is not None
        assert Decimal(str(rec.paid_amount)) == Decimal("130.00")
        assert rec.status == "PAID"

        from app.infrastructure.repositories.order_model import OrderModel

        order = db.query(OrderModel).filter(OrderModel.codigo == "130001").first()
        assert order.payment_status == "PAID"

    def test_pix_dinheiro_quitacao(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="120001", total="120.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "120001", "default", plan="PIX_DINHEIRO", pix_amount=50
        )
        by = {a["method"]: a for a in plan["allocations"]}
        assert by["PIX"]["amount_cents"] == 50.0
        assert by["CASH"]["amount_cents"] == 70.0

        report = service.create_payment_report(
            tenant_id="default",
            payment_id=by["PIX"]["payment_id"],
            order_id="120001",
            order_codigo="120001",
            declared_sender_name="Fulano",
            declared_amount=50,
            declared_reference="E2E-2",
        )
        service.confirm_payment_report(
            report_id=report.id,
            tenant_id="default",
            admin_id="admin-1",
            verified_destination_account_id="acc-1",
            verified_amount=50,
            verified_sender_name="Fulano",
            verified_reference="E2E-2",
        )
        state = service.settle_allocation(by["CASH"]["id"], "default", actor_id="admin-1")
        assert state["received_total"] == 120.0
        assert state["remaining_balance"] == 0.0
        assert state["fully_paid"] is True
        assert _ledger_count(db) == 2

    def test_referencia_duplicada_rejeitada(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="130002", total="130.00")
        _seed_order(db, codigo="130003", total="130.00")
        service = PaymentService(db=db)
        plan1 = service.create_payment_plan("130002", "default", plan="PIX")
        plan2 = service.create_payment_plan("130003", "default", plan="PIX")
        p1 = plan1["allocations"][0]["payment_id"]
        p2 = plan2["allocations"][0]["payment_id"]

        r1 = service.create_payment_report(
            tenant_id="default", payment_id=p1, order_id="130002",
            order_codigo="130002", declared_sender_name="A", declared_amount=120,
            declared_reference="DUP-1",
        )
        service.confirm_payment_report(
            report_id=r1.id, tenant_id="default", admin_id="admin-1",
            verified_destination_account_id="acc-1", verified_amount=120,
            verified_sender_name="A", verified_reference="DUP-1",
        )

        r2 = service.create_payment_report(
            tenant_id="default", payment_id=p2, order_id="130003",
            order_codigo="130003", declared_sender_name="B", declared_amount=120,
            declared_reference="DUP-1",
        )
        with pytest.raises(ValueError, match="já utilizada"):
            service.confirm_payment_report(
                report_id=r2.id, tenant_id="default", admin_id="admin-1",
                verified_destination_account_id="acc-1", verified_amount=120,
                verified_sender_name="B", verified_reference="DUP-1",
            )

    def test_baixa_idempotente_nao_duplica_ledger(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="130005", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "130005", "default", plan="PIX_CREDITO_2X", pix_amount=50
        )
        by = {a["method"]: a for a in plan["allocations"]}

        # PIX não pode ser baixado pelo settle comum.
        with pytest.raises(ValueError, match="conferência manual"):
            service.settle_allocation(by["PIX"]["id"], "default", actor_id="admin-1")

        s1 = service.settle_allocation(by["CARD"]["id"], "default", actor_id="admin-1")
        assert _ledger_count(db) == 1
        # Segunda chamada é idempotente: não cria novo lançamento.
        s2 = service.settle_allocation(by["CARD"]["id"], "default", actor_id="admin-1")
        assert _ledger_count(db) == 1
        assert s2["received_total"] == s1["received_total"]

    def test_pix_valor_divergente_rejeitado(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="130004", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "130004", "default", plan="PIX_CREDITO_2X", pix_amount=50
        )
        pix_payment_id = {a["method"]: a for a in plan["allocations"]}["PIX"]["payment_id"]
        report = service.create_payment_report(
            tenant_id="default", payment_id=pix_payment_id, order_id="130004",
            order_codigo="130004", declared_sender_name="A", declared_amount=50,
            declared_reference="E2E-X",
        )
        # Admin tenta confirmar o total do pedido (130) em vez da alocação PIX (50).
        with pytest.raises(ValueError, match="diverge"):
            service.confirm_payment_report(
                report_id=report.id, tenant_id="default", admin_id="admin-1",
                verified_destination_account_id="acc-1", verified_amount=130,
                verified_sender_name="A", verified_reference="E2E-X",
            )

    def test_confirmacao_repetida_nao_duplica_baixa(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="130006", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan("130006", "default", plan="PIX")
        pix = plan["allocations"][0]
        assert pix["amount_cents"] == 120.0
        report = service.create_payment_report(
            tenant_id="default", payment_id=pix["payment_id"], order_id="130006",
            order_codigo="130006", declared_sender_name="A", declared_amount=120,
            declared_reference="E2E-DUP",
        )
        first = service.confirm_payment_report(
            report_id=report.id, tenant_id="default", admin_id="admin-1",
            verified_destination_account_id="acc-1", verified_amount=120,
            verified_sender_name="A", verified_reference="E2E-DUP",
        )
        assert first.review_status == "CONFIRMED"
        assert _ledger_count(db) == 1
        # Segunda confirmação do mesmo relatório não repete a baixa.
        again = service.confirm_payment_report(
            report_id=report.id, tenant_id="default", admin_id="admin-2",
            verified_destination_account_id="acc-1", verified_amount=120,
            verified_sender_name="A", verified_reference="E2E-DUP",
        )
        assert again is None
        assert _ledger_count(db) == 1

    def test_relatorio_com_pedido_errado_rejeitado(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="130007", total="130.00")
        _seed_order(db, codigo="130008", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan("130007", "default", plan="PIX")
        pix = plan["allocations"][0]
        with pytest.raises(ValueError, match="pertence ao pedido"):
            service.create_payment_report(
                tenant_id="default", payment_id=pix["payment_id"], order_id="130008",
                order_codigo="130008", declared_sender_name="A", declared_amount=130,
            )
        # Nenhuma declaração ou alocação de outro pedido foi alterada.
        assert service.get_payment(pix["payment_id"], "default").status.value == "PENDING"
        assert service.get_plan_for_order("130008", "default") is None

    def test_alocacao_de_outro_tenant_nao_e_baixada(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="130009", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan("130009", "default", plan="PIX_CREDITO_2X", pix_amount=50)
        by = {a["method"]: a for a in plan["allocations"]}
        result = service.settle_allocation(by["CARD"]["id"], "outro-tenant", actor_id="admin-x")
        assert result is None
        assert _ledger_count(db) == 0
        state = service.get_plan_for_order("130009", "default")
        by_after = {a["method"]: a for a in state["allocations"]}
        assert by_after["CARD"]["status"] == "PENDING_EXTERNAL_COLLECTION"

    def test_confirmacao_de_relatorio_em_outro_tenant_nao_baixa(self, db):
        from app.domain.payment.service import PaymentService

        _seed_order(db, codigo="130010", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan("130010", "default", plan="PIX")
        pix = plan["allocations"][0]
        assert pix["amount_cents"] == 120.0
        report = service.create_payment_report(
            tenant_id="default", payment_id=pix["payment_id"], order_id="130010",
            order_codigo="130010", declared_sender_name="A", declared_amount=120,
        )
        result = service.confirm_payment_report(
            report_id=report.id, tenant_id="outro-tenant", admin_id="admin-x",
            verified_destination_account_id="acc-1", verified_amount=120,
            verified_sender_name="A",
        )
        assert result is None
        assert _ledger_count(db) == 0
        assert service.get_payment(pix["payment_id"], "default").status.value == "AWAITING_MANUAL_REVIEW"


# ── RBAC ─────────────────────────────────────────────────


class TestTotalReconciliationAndAtomicity:
    def _seed_receivable(self, db, order_codigo, original, paid="0.00", status="OPEN"):
        from app.infrastructure.repositories.financial_models import ReceivableModel

        db.add(
            ReceivableModel(
                tenant_id="default",
                customer_codigo=order_codigo,
                order_codigo=order_codigo,
                original_amount=Decimal(str(original)),
                paid_amount=Decimal(str(paid)),
                status=status,
            )
        )
        db.commit()

    def test_plano_cartao_reconcilia_pedido_e_recebivel(self, db):
        from app.domain.payment.service import PaymentService
        from app.infrastructure.repositories.financial_models import ReceivableModel
        from app.infrastructure.repositories.order_item_model import OrderItemModel
        from app.infrastructure.repositories.order_model import OrderModel

        _seed_order(db, codigo="120010", total="120.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "120010", "default", plan="PIX_CREDITO_2X", pix_amount=50
        )
        assert plan["total_due"] == 130.0
        by = {a["method"]: a for a in plan["allocations"]}
        assert by["PIX"]["amount_cents"] == 50.0
        assert by["CARD"]["amount_cents"] == 80.0
        assert by["CARD"]["installment_amount"] == 40.0

        order = db.query(OrderModel).filter(OrderModel.codigo == "120010").first()
        assert Decimal(str(order.total)) == Decimal("130.00")
        assert Decimal(str(order.subtotal)) == Decimal("130.00")
        assert order.installments == 2
        item = db.query(OrderItemModel).filter(OrderItemModel.order_codigo == "120010").first()
        assert Decimal(str(item.unit_price)) == Decimal("130.00")

        rec = db.query(ReceivableModel).filter(ReceivableModel.order_codigo == "120010").first()
        assert rec is not None
        assert Decimal(str(rec.original_amount)) == Decimal("130.00")
        assert Decimal(str(rec.paid_amount)) == Decimal("0.00")

        import json
        from app.infrastructure.repositories.payment_model import PaymentPlanRecord

        plan_rec = db.query(PaymentPlanRecord).first()
        snap = json.loads(plan_rec.pricing_snapshot)
        assert snap["reconciliation"]["previous_order_total"] == "120.00"
        assert snap["reconciliation"]["new_total_due"] == "130.00"
        assert snap["items"][0]["unit_price"] == "130.00"
        assert snap["total_due"] == "130.00"

    def test_recebivel_existente_e_ajustado_com_ledger(self, db):
        from app.domain.payment.service import PaymentService
        from app.infrastructure.repositories.financial_models import (
            FinancialLedgerModel,
            ReceivableModel,
        )

        _seed_order(db, codigo="120011", total="120.00")
        self._seed_receivable(db, "120011", "120.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "120011", "default", plan="CREDITO_2X"
        )
        assert plan["total_due"] == 130.0
        rec = db.query(ReceivableModel).filter(ReceivableModel.order_codigo == "120011").first()
        assert Decimal(str(rec.original_amount)) == Decimal("130.00")
        adj = (
            db.query(FinancialLedgerModel)
            .filter(FinancialLedgerModel.event_type == "RECEIVABLE_ADJUSTED")
            .all()
        )
        assert len(adj) == 1
        assert Decimal(str(adj[0].amount)) == Decimal("10.00")

    def test_reconciliacao_bloqueada_apos_recebimento(self, db):
        from app.domain.payment.service import PaymentService
        from app.infrastructure.repositories.order_model import OrderModel
        from app.infrastructure.repositories.payment_model import PaymentPlanRecord

        _seed_order(db, codigo="120012", total="120.00")
        self._seed_receivable(db, "120012", "120.00", paid="10.00", status="PARTIAL")
        service = PaymentService(db=db)
        with pytest.raises(ValueError, match="recebimento confirmado"):
            service.create_payment_plan("120012", "default", plan="CREDITO_2X")
        db.expire_all()
        order = db.query(OrderModel).filter(OrderModel.codigo == "120012").first()
        assert Decimal(str(order.total)) == Decimal("120.00")
        assert db.query(PaymentPlanRecord).count() == 0

    def test_baixa_bloqueada_se_totais_divergirem(self, db):
        from app.domain.payment.service import PaymentService
        from app.infrastructure.repositories.financial_models import ReceivableModel
        from app.infrastructure.repositories.order_model import OrderModel
        from app.infrastructure.repositories.payment_model import PaymentAllocationRecord

        _seed_order(db, codigo="130020", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "130020", "default", plan="PIX_CREDITO_2X", pix_amount=50
        )
        card = {a["method"]: a for a in plan["allocations"]}["CARD"]
        order = db.query(OrderModel).filter(OrderModel.codigo == "130020").first()
        order.total = Decimal("100.00")
        db.commit()

        with pytest.raises(ValueError, match="Totais divergentes"):
            service.settle_allocation(card["id"], "default", actor_id="admin-1")
        db.expire_all()
        assert _ledger_count(db) == 0
        alloc = db.query(PaymentAllocationRecord).filter(PaymentAllocationRecord.id == card["id"]).first()
        assert alloc.status == "PENDING_EXTERNAL_COLLECTION"
        rec = db.query(ReceivableModel).filter(ReceivableModel.order_codigo == "130020").first()
        assert Decimal(str(rec.paid_amount)) == Decimal("0.00")

    def test_falha_no_meio_da_baixa_faz_rollback_completo(self, db, monkeypatch):
        from app.domain.payment.service import PaymentService
        from app.infrastructure.repositories.financial_models import (
            FinancialLedgerModel,
            PaymentModel,
            ReceivableModel,
        )
        from app.infrastructure.repositories.order_model import OrderModel
        from app.infrastructure.repositories.payment_model import PaymentAllocationRecord

        _seed_order(db, codigo="130021", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "130021", "default", plan="PIX_CREDITO_2X", pix_amount=50
        )
        card = {a["method"]: a for a in plan["allocations"]}["CARD"]

        def boom(*a, **k):
            raise RuntimeError("falha injetada após baixa")

        monkeypatch.setattr(service, "_refresh_plan_status", boom)
        with pytest.raises(RuntimeError, match="falha injetada"):
            service.settle_allocation(card["id"], "default", actor_id="admin-1")
        db.expire_all()
        assert db.query(FinancialLedgerModel).filter(FinancialLedgerModel.event_type == "PAYMENT_CREATED").count() == 0
        assert db.query(PaymentModel).count() == 0
        rec = db.query(ReceivableModel).filter(ReceivableModel.order_codigo == "130021").first()
        assert Decimal(str(rec.paid_amount)) == Decimal("0.00")
        assert rec.status == "OPEN"
        alloc = db.query(PaymentAllocationRecord).filter(PaymentAllocationRecord.id == card["id"]).first()
        assert alloc.status == "PENDING_EXTERNAL_COLLECTION"
        order = db.query(OrderModel).filter(OrderModel.codigo == "130021").first()
        assert order.payment_status == "PENDING"

    def test_falha_na_confirmacao_pix_faz_rollback_completo(self, db, monkeypatch):
        from app.domain.payment.service import PaymentService
        from app.infrastructure.repositories.financial_models import (
            FinancialLedgerModel,
            PaymentModel,
        )
        from app.infrastructure.repositories.payment_model import (
            PaymentAllocationRecord,
            PaymentReportRecord,
            PaymentServiceRecord,
        )

        _seed_order(db, codigo="130022", total="130.00")
        service = PaymentService(db=db)
        plan = service.create_payment_plan(
            "130022", "default", plan="PIX_CREDITO_2X", pix_amount=50
        )
        pix = {a["method"]: a for a in plan["allocations"]}["PIX"]
        report = service.create_payment_report(
            tenant_id="default", payment_id=pix["payment_id"], order_id="130022",
            order_codigo="130022", declared_sender_name="A", declared_amount=50,
            declared_reference="AT-1",
        )

        def boom(*a, **k):
            raise RuntimeError("falha injetada")

        monkeypatch.setattr(service, "_confirm_pix_allocation_for_report", boom)
        with pytest.raises(RuntimeError, match="falha injetada"):
            service.confirm_payment_report(
                report_id=report.id, tenant_id="default", admin_id="admin-1",
                verified_destination_account_id="acc-1", verified_amount=50,
                verified_sender_name="A", verified_reference="AT-1",
            )
        db.expire_all()
        rep = db.query(PaymentReportRecord).filter(PaymentReportRecord.id == report.id).first()
        assert rep.review_status == "PENDING"
        pay = db.query(PaymentServiceRecord).filter(PaymentServiceRecord.id == pix["payment_id"]).first()
        assert pay.status == "AWAITING_MANUAL_REVIEW"
        alloc = db.query(PaymentAllocationRecord).filter(PaymentAllocationRecord.id == pix["id"]).first()
        assert alloc.status == "AWAITING_MANUAL_REVIEW"
        assert db.query(FinancialLedgerModel).filter(FinancialLedgerModel.event_type == "PAYMENT_CREATED").count() == 0
        assert db.query(PaymentModel).count() == 0

    def test_service_usa_sessao_injetada(self):
        from app.domain.payment.service import PaymentService, get_payment_service

        sentinel = object()
        svc = get_payment_service(sentinel)
        assert isinstance(svc, PaymentService)
        assert svc._db is sentinel


class TestRbac:
    def test_driver_sem_permissao_financeira(self):
        from app.domain.security.models import ROLE_PERMISSIONS, SystemRole

        driver_perms = ROLE_PERMISSIONS[SystemRole.DRIVER]
        assert "finance.write" not in driver_perms
        assert "finance.receive" not in driver_perms
        assert "finance.read" not in driver_perms

    def test_driver_bloqueado_em_planos(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.domain.security.models import SystemRole, TenantContext
        from app.presentation.dependencies import get_tenant_context

        driver_ctx = TenantContext(
            user_id="drv-1", tenant_id="default", role=SystemRole.DRIVER
        )
        app.dependency_overrides[get_tenant_context] = lambda: driver_ctx
        try:
            with TestClient(app) as client:
                r = client.post(
                    "/payments/plans/quote",
                    json={"order_codigo": "130001", "plan": "PIX"},
                )
                assert r.status_code == 403
                r2 = client.post(
                    "/payments/allocations/x/settle", json={"settlement_reference": ""}
                )
                assert r2.status_code == 403
        finally:
            app.dependency_overrides.pop(get_tenant_context, None)
