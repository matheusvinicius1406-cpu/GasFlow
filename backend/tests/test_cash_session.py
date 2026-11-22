"""FASE 9 — Sessão de caixa (gaveta): domínio, repositório, use cases e API.

Cobre o fluxo completo de caixa:
- Domínio `CashSession`: abertura >= 0, fechamento com conferência cega,
  diferença = contado - esperado, recusa de fechar duas vezes.
- Repositório `SQLAlchemyCashSessionRepository`: create/get_open/update/list,
  isolamento por tenant, `get_open` só devolve a sessão OPEN.
- Use cases: `OpenCashSessionUseCase` (recusa segunda sessão aberta; fundo
  reconcilia o livro via ADJUSTMENT), `CloseCashSessionUseCase` (diferença
  vira ADJUSTMENT que fixa o saldo no valor contado; nada zera silenciosamente).
- API `/finance/cash/sessions*`: exige auth, abre/fecha/lista/sessão atual,
  audita em auth_audit_log, recusa abrir duas e fechar sem caixa aberto (409).
"""

import uuid
from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.domain.financial.cash_movement import CashMovementType
from app.domain.financial.cash_session import CashSession, CashSessionError, CashSessionStatus
from app.infrastructure.database.init_db import engine
from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.financial_models import (
    CashMovementModel,
    CashSessionModel,
    FinancialLedgerModel,
)
from app.infrastructure.repositories.financial_repositories import (
    SQLAlchemyCashMovementRepository,
    SQLAlchemyCashSessionRepository,
    SQLAlchemyFinancialLedgerRepository,
)


@pytest.fixture(scope="module")
def client():
    # Import tardio: `app.main` monta a aplicação inteira (lento no HDD frio).
    # Só os testes de API pagam esse custo; domínio/repositório não.
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200
    return res.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ── Domínio ──────────────────────────────────────────


class TestDomain:
    def test_abertura_valida(self):
        s = CashSession(opening_balance=Decimal("150.00"), opened_by="op")
        assert s.status == CashSessionStatus.OPEN
        assert s.is_open
        assert s.opening_balance == Decimal("150.00")
        assert s.difference is None

    def test_abertura_negativa_rejeitada(self):
        with pytest.raises(CashSessionError):
            CashSession(opening_balance=Decimal("-1.00"))

    def test_close_com_diferenca_positiva(self):
        s = CashSession(opening_balance=Decimal("100.00"))
        s.close(counted_balance=Decimal("130.00"), expected_balance=Decimal("100.00"), closed_by="op")
        assert s.status == CashSessionStatus.CLOSED
        assert not s.is_open
        assert s.counted_balance == Decimal("130.00")
        assert s.expected_balance == Decimal("100.00")
        assert s.difference == Decimal("30.00")

    def test_close_com_diferenca_negativa(self):
        s = CashSession(opening_balance=Decimal("100.00"))
        s.close(counted_balance=Decimal("70.00"), expected_balance=Decimal("100.00"))
        assert s.difference == Decimal("-30.00")

    def test_close_valor_contado_negativo_rejeitado(self):
        s = CashSession(opening_balance=Decimal("100.00"))
        with pytest.raises(CashSessionError):
            s.close(counted_balance=Decimal("-5.00"), expected_balance=Decimal("100.00"))

    def test_close_duas_vezes_rejeitado(self):
        s = CashSession(opening_balance=Decimal("100.00"))
        s.close(counted_balance=Decimal("100.00"), expected_balance=Decimal("100.00"))
        with pytest.raises(CashSessionError):
            s.close(counted_balance=Decimal("100.00"), expected_balance=Decimal("100.00"))


# ── Repositório + Use cases (integração com engine isolada) ──


class TestRepositoryAndUseCases:
    def _repos(self, tenant="default"):
        from sqlalchemy.orm import Session

        db = Session(bind=engine)
        return (
            db,
            SQLAlchemyCashSessionRepository(db, tenant),
            SQLAlchemyCashMovementRepository(db, tenant),
            SQLAlchemyFinancialLedgerRepository(db, tenant),
        )

    def test_repo_crud_e_get_open(self):
        from app.application.financial.use_cases import CloseCashSessionUseCase, OpenCashSessionUseCase

        db, session_repo, cash_repo, ledger_repo = self._repos()
        try:
            # tenant isolado para não colidir com outros testes
            tenant = f"cs-{uuid.uuid4().hex[:8]}"
            sr = SQLAlchemyCashSessionRepository(db, tenant)
            cr = SQLAlchemyCashMovementRepository(db, tenant)
            lr = SQLAlchemyFinancialLedgerRepository(db, tenant)

            open_uc = OpenCashSessionUseCase(session_repo=sr, cash_repo=cr, ledger_repo=lr)
            res = open_uc.execute(opening_balance=Decimal("200.00"), opened_by="op")
            opened = res["session"]
            assert opened.id is not None
            assert opened.status == CashSessionStatus.OPEN
            assert res["opening_balance"] == Decimal("200.00")

            # get_open devolve a sessão aberta
            got = sr.get_open()
            assert got is not None and got.id == opened.id

            # list_all conta a sessão
            items, total = sr.list_all()
            assert total >= 1
            assert opened.id in [i.id for i in items]

            close_uc = CloseCashSessionUseCase(session_repo=sr, cash_repo=cr, ledger_repo=lr)
            res = close_uc.execute(counted_balance=Decimal("180.00"), closed_by="op")
            closed = res["session"]
            assert closed.status == CashSessionStatus.CLOSED
            assert res["difference"] == Decimal("-20.00")
            # get_open agora é None
            assert sr.get_open() is None
        finally:
            db.close()

    def test_open_recusa_segunda_sessao_aberta(self):
        from app.application.financial.use_cases import OpenCashSessionUseCase

        db, _, _, _ = self._repos()
        try:
            tenant = f"cs-{uuid.uuid4().hex[:8]}"
            sr = SQLAlchemyCashSessionRepository(db, tenant)
            cr = SQLAlchemyCashMovementRepository(db, tenant)
            lr = SQLAlchemyFinancialLedgerRepository(db, tenant)
            uc = OpenCashSessionUseCase(session_repo=sr, cash_repo=cr, ledger_repo=lr)
            uc.execute(opening_balance=Decimal("50.00"))
            with pytest.raises(CashSessionError):
                uc.execute(opening_balance=Decimal("60.00"))
        finally:
            db.close()

    def test_close_sem_caixa_aberto(self):
        from app.application.financial.use_cases import CloseCashSessionUseCase

        db, _, _, _ = self._repos()
        try:
            tenant = f"cs-{uuid.uuid4().hex[:8]}"
            sr = SQLAlchemyCashSessionRepository(db, tenant)
            cr = SQLAlchemyCashMovementRepository(db, tenant)
            lr = SQLAlchemyFinancialLedgerRepository(db, tenant)
            uc = CloseCashSessionUseCase(session_repo=sr, cash_repo=cr, ledger_repo=lr)
            with pytest.raises(CashSessionError):
                uc.execute(counted_balance=Decimal("0.00"))
        finally:
            db.close()

    def test_diferenca_vira_adjustment_que_fixa_o_saldo(self):
        """A diferença no fechamento vira ADJUSTMENT e o livro passa a refletir
        o valor contado (não zera)."""
        from app.application.financial.use_cases import CloseCashSessionUseCase, OpenCashSessionUseCase

        db, _, _, _ = self._repos()
        try:
            tenant = f"cs-{uuid.uuid4().hex[:8]}"
            sr = SQLAlchemyCashSessionRepository(db, tenant)
            cr = SQLAlchemyCashMovementRepository(db, tenant)
            lr = SQLAlchemyFinancialLedgerRepository(db, tenant)

            OpenCashSessionUseCase(session_repo=sr, cash_repo=cr, ledger_repo=lr).execute(
                opening_balance=Decimal("100.00")
            )
            res = CloseCashSessionUseCase(session_repo=sr, cash_repo=cr, ledger_repo=lr).execute(
                counted_balance=Decimal("90.00")
            )
            assert res["difference"] == Decimal("-10.00")
            # Livro caixa agora reflete o valor contado (90), não zero.
            assert cr.current_balance() == Decimal("90.00")
        finally:
            db.close()

    def test_recorte_por_tenant(self):
        from app.application.financial.use_cases import OpenCashSessionUseCase

        db, _, _, _ = self._repos()
        try:
            t1 = f"cs-{uuid.uuid4().hex[:8]}"
            t2 = f"cs-{uuid.uuid4().hex[:8]}"
            sr1 = SQLAlchemyCashSessionRepository(db, t1)
            cr1 = SQLAlchemyCashMovementRepository(db, t1)
            lr1 = SQLAlchemyFinancialLedgerRepository(db, t1)
            OpenCashSessionUseCase(session_repo=sr1, cash_repo=cr1, ledger_repo=lr1).execute(
                opening_balance=Decimal("10.00")
            )
            sr2 = SQLAlchemyCashSessionRepository(db, t2)
            # outro tenant não vê a sessão do primeiro
            assert sr2.get_open() is None
        finally:
            db.close()


# ── API ──────────────────────────────────────────────


class TestApi:
    def test_endpoints_exigem_auth(self, client):
        cases = (
            ("GET", "/finance/cash/sessions", None),
            ("GET", "/finance/cash/session/current", None),
            ("POST", "/finance/cash/sessions/open", {"opening_balance": "100.00"}),
            ("POST", "/finance/cash/sessions/close", {"counted_balance": "100.00"}),
        )
        for method, path, body in cases:
            res = client.request(method, path, json=body)
            assert res.status_code in (401, 403), f"{method} {path} → {res.status_code}"

    def test_open_close_fluxo_completo(self, client, admin_token):
        headers = _auth(admin_token)

        # garante que não há caixa aberto de outro teste
        client.post("/finance/cash/sessions/close", json={"counted_balance": "0.00"}, headers=headers)

        res = client.post(
            "/finance/cash/sessions/open",
            json={"opening_balance": "150.00", "opening_notes": "fundo do dia"},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["status"] == "opened"
        session_id = body["session"]["id"]
        assert Decimal(body["session"]["opening_balance"]) == Decimal("150.00")

        # sessão atual = a que acabamos de abrir
        res = client.get("/finance/cash/session/current", headers=headers)
        assert res.status_code == 200, res.text
        cur = res.json()
        assert cur["is_open"] is True
        assert cur["session"]["id"] == session_id

        # abrir uma segunda recusa (409)
        res = client.post(
            "/finance/cash/sessions/open", json={"opening_balance": "200.00"}, headers=headers
        )
        assert res.status_code == 409, res.text

        # fechar com diferença (contado 140 vs esperado 150 → -10)
        res = client.post(
            "/finance/cash/sessions/close",
            json={"counted_balance": "140.00", "notes": "fechamento do dia"},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        closed = res.json()
        assert closed["status"] == "closed"
        assert Decimal(closed["difference"]) == Decimal("-10.00")
        assert Decimal(closed["counted_balance"]) == Decimal("140.00")
        assert Decimal(closed["expected_balance"]) == Decimal("150.00")
        assert Decimal(closed["book_balance"]) == Decimal("150.00")

        # listar inclui a sessão fechada
        res = client.get("/finance/cash/sessions", headers=headers)
        assert res.status_code == 200, res.text
        listed = res.json()
        assert session_id in [i["id"] for i in listed["items"]]

    def test_close_sem_caixa_aberto_409(self, client, admin_token):
        headers = _auth(admin_token)
        # fecha qualquer sessão que exista
        client.post("/finance/cash/sessions/close", json={"counted_balance": "0.00"}, headers=headers)
        res = client.post(
            "/finance/cash/sessions/close", json={"counted_balance": "100.00"}, headers=headers
        )
        assert res.status_code == 409, res.text

    def test_valor_negativo_rejeitado_422(self, client, admin_token):
        headers = _auth(admin_token)
        res = client.post(
            "/finance/cash/sessions/open", json={"opening_balance": "-1.00"}, headers=headers
        )
        assert res.status_code == 422, res.text

    def test_auditoria_registra_abertura_e_fechamento(self, client, admin_token):
        from sqlalchemy.orm import Session

        headers = _auth(admin_token)
        client.post("/finance/cash/sessions/close", json={"counted_balance": "0.00"}, headers=headers)
        res = client.post(
            "/finance/cash/sessions/open", json={"opening_balance": "300.00"}, headers=headers
        )
        assert res.status_code == 200, res.text
        session_id = res.json()["session"]["id"]

        res = client.post(
            "/finance/cash/sessions/close", json={"counted_balance": "300.00"}, headers=headers
        )
        assert res.status_code == 200, res.text

        db = Session(bind=engine)
        try:
            rows = (
                db.query(AuthAuditModel)
                .filter(
                    AuthAuditModel.resource == "cash_session",
                    AuthAuditModel.resource_id == str(session_id),
                )
                .all()
            )
            actions = {r.action for r in rows}
            assert "cash_session.opened" in actions
            assert "cash_session.closed" in actions
        finally:
            db.close()


@pytest.fixture(scope="module", autouse=True)
def _cleanup_cash_sessions():
    """Remove as sessões de caixa criadas pelos testes ao final do módulo."""
    yield
    from sqlalchemy.orm import Session

    db = Session(bind=engine)
    try:
        db.query(CashSessionModel).delete(synchronize_session=False)
        # remove movimentos/ledger de sessão para não poluir outros módulos
        db.query(CashMovementModel).filter(
            CashMovementModel.reference_type == "CASH_SESSION"
        ).delete(synchronize_session=False)
        db.query(FinancialLedgerModel).filter(
            FinancialLedgerModel.reference_type == "CASH_SESSION"
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()