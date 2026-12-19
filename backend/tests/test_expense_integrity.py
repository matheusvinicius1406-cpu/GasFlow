"""Integridade financeira de despesas: edição e cancelamento compensam o caixa.

Cobre o defeito corrigido na FASE 9: `PATCH /finance/expenses/{id}` alterava o
valor e dava commit sem criar o CashMovement ADJUSTMENT nem o lançamento no
ledger, e `POST /finance/expenses/{id}/cancel` cancelava a despesa deixando a
saída de caixa intacta. Agora:

- alteração de valor gera ADJUSTMENT compensatório (saldo sobe quando o valor
  cai, desce quando sobe) + FinancialLedgerEntry EXPENSE_ADJUSTED;
- cancelamento devolve o valor ao caixa (ADJUSTMENT + EXPENSE_CANCELLED) e é
  idempotente;
- despesa cancelada não pode ser editada;
- mutações exigem `finance.write` (VIEWER recebe 403).
"""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.database.init_db import engine
from app.infrastructure.repositories.financial_models import (
    CashMovementModel,
    FinancialLedgerModel,
)


@pytest.fixture(scope="module")
def client():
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


def _balance(client, headers) -> Decimal:
    res = client.get("/finance/cash/balance", headers=headers)
    assert res.status_code == 200, res.text
    return Decimal(str(res.json()["balance"]))


def _create_expense(client, headers, amount: str, description: str | None = None) -> int:
    res = client.post(
        "/finance/expenses",
        json={
            "description": description or f"despesa integridade {uuid.uuid4().hex[:6]}",
            "amount": amount,
            "category": "FUEL",
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return res.json()["expense"]["id"]


class TestExpenseEditCompensatesCash:
    def test_reduzir_valor_devolve_diferenca_ao_caixa(self, client, admin_token):
        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "100.00")
        before = _balance(client, headers)

        res = client.patch(
            f"/finance/expenses/{expense_id}",
            json={"amount": "60.00"},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        # Contrato Onda 2: dinheiro em resposta JSON é número quantizado.
        assert res.json()["expense"]["amount"] == 60.0
        assert res.json()["amount_changed"] == {"from": "100.00", "to": "60.00", "delta": "40.00"}

        assert _balance(client, headers) == before + Decimal("40.00")

        from sqlalchemy.orm import Session

        db = Session(bind=engine)
        try:
            movement = (
                db.query(CashMovementModel)
                .filter(
                    CashMovementModel.reference_type == "EXPENSE",
                    CashMovementModel.reference_id == str(expense_id),
                    CashMovementModel.type == "ADJUSTMENT",
                )
                .one()
            )
            assert Decimal(str(movement.amount)) == Decimal("40.00")
            ledger = (
                db.query(FinancialLedgerModel)
                .filter(
                    FinancialLedgerModel.reference_type == "EXPENSE",
                    FinancialLedgerModel.reference_id == str(expense_id),
                    FinancialLedgerModel.event_type == "EXPENSE_ADJUSTED",
                )
                .one()
            )
            assert Decimal(str(ledger.amount)) == Decimal("40.00")
        finally:
            db.close()

    def test_aumentar_valor_desconta_diferenca(self, client, admin_token):
        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "30.00")
        before = _balance(client, headers)

        res = client.patch(
            f"/finance/expenses/{expense_id}",
            json={"amount": "45.50"},
            headers=headers,
        )
        assert res.status_code == 200, res.text

        assert _balance(client, headers) == before - Decimal("15.50")

    def test_edicao_sem_mudar_valor_nao_gera_movimento(self, client, admin_token):
        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "25.00")
        before = _balance(client, headers)

        res = client.patch(
            f"/finance/expenses/{expense_id}",
            json={"notes": "apenas observação"},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        assert res.json()["amount_changed"] is None
        assert _balance(client, headers) == before

    def test_despesa_cancelada_nao_pode_ser_editada(self, client, admin_token):
        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "10.00")
        assert client.post(f"/finance/expenses/{expense_id}/cancel", headers=headers).status_code == 200

        res = client.patch(
            f"/finance/expenses/{expense_id}",
            json={"amount": "99.00"},
            headers=headers,
        )
        assert res.status_code == 400, res.text


class TestExpenseCancelCompensatesCash:
    def test_cancelar_devolve_valor_ao_caixa(self, client, admin_token):
        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "70.00")
        before = _balance(client, headers)

        res = client.post(f"/finance/expenses/{expense_id}/cancel", headers=headers)
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "cancelled"
        assert _balance(client, headers) == before + Decimal("70.00")

        from sqlalchemy.orm import Session

        db = Session(bind=engine)
        try:
            movements = (
                db.query(CashMovementModel)
                .filter(
                    CashMovementModel.reference_type == "EXPENSE",
                    CashMovementModel.reference_id == str(expense_id),
                    CashMovementModel.type == "ADJUSTMENT",
                )
                .all()
            )
            assert len(movements) == 1
            ledger = (
                db.query(FinancialLedgerModel)
                .filter(
                    FinancialLedgerModel.reference_type == "EXPENSE",
                    FinancialLedgerModel.reference_id == str(expense_id),
                    FinancialLedgerModel.event_type == "EXPENSE_CANCELLED",
                )
                .one()
            )
            assert Decimal(str(ledger.amount)) == Decimal("70.00")
        finally:
            db.close()

    def test_cancelamento_repetido_e_idempotente(self, client, admin_token):
        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "55.00")
        assert client.post(f"/finance/expenses/{expense_id}/cancel", headers=headers).status_code == 200
        after_first = _balance(client, headers)

        res = client.post(f"/finance/expenses/{expense_id}/cancel", headers=headers)
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "already_cancelled"
        assert _balance(client, headers) == after_first


def _expense_snapshot(expense_id: int) -> tuple[str, str, int, int]:
    """(amount, status, qtd_movimentos, qtd_ledger) lidos do banco de teste."""
    from sqlalchemy.orm import Session

    from app.infrastructure.repositories.financial_models import ExpenseModel

    db = Session(bind=engine)
    try:
        expense = db.query(ExpenseModel).filter(ExpenseModel.id == expense_id).one()
        movements = (
            db.query(CashMovementModel)
            .filter(
                CashMovementModel.reference_type == "EXPENSE",
                CashMovementModel.reference_id == str(expense_id),
                CashMovementModel.type == "ADJUSTMENT",
            )
            .count()
        )
        ledger = (
            db.query(FinancialLedgerModel)
            .filter(
                FinancialLedgerModel.reference_type == "EXPENSE",
                FinancialLedgerModel.reference_id == str(expense_id),
            )
            .count()
        )
        return str(expense.amount), expense.status, movements, ledger
    finally:
        db.close()


class TestExpenseAtomicity:
    """Falha em qualquer etapa não pode deixar despesa/caixa/ledger pela metade."""

    def test_falha_no_movimento_de_caixa_desfaz_edicao(self, client, admin_token, monkeypatch):
        from app.infrastructure.repositories.financial_repositories import (
            SQLAlchemyCashMovementRepository,
        )

        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "100.00")
        before_balance = _balance(client, headers)
        before = _expense_snapshot(expense_id)

        def boom(self, movement, commit=True):
            raise RuntimeError("falha simulada no caixa")

        monkeypatch.setattr(SQLAlchemyCashMovementRepository, "create", boom)
        res = client.patch(
            f"/finance/expenses/{expense_id}", json={"amount": "60.00"}, headers=headers
        )
        monkeypatch.undo()

        assert res.status_code == 500, res.text
        assert _expense_snapshot(expense_id) == before
        assert _balance(client, headers) == before_balance

    def test_falha_no_ledger_desfaz_movimento_e_edicao(self, client, admin_token, monkeypatch):
        from app.infrastructure.repositories.financial_repositories import (
            SQLAlchemyFinancialLedgerRepository,
        )

        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "80.00")
        before_balance = _balance(client, headers)
        before = _expense_snapshot(expense_id)

        def boom(self, entry, commit=True):
            raise RuntimeError("falha simulada no ledger")

        monkeypatch.setattr(SQLAlchemyFinancialLedgerRepository, "create", boom)
        res = client.patch(
            f"/finance/expenses/{expense_id}", json={"amount": "50.00"}, headers=headers
        )
        monkeypatch.undo()

        assert res.status_code == 500, res.text
        assert _expense_snapshot(expense_id) == before
        assert _balance(client, headers) == before_balance

    def test_falha_na_auditoria_desfaz_edicao(self, client, admin_token, monkeypatch):
        import app.presentation.api.finance.finance as finance_api

        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "90.00")
        before_balance = _balance(client, headers)
        before = _expense_snapshot(expense_id)

        def boom(*args, **kwargs):
            raise RuntimeError("falha simulada na auditoria")

        monkeypatch.setattr(finance_api, "log_finance_audit", boom)
        res = client.patch(
            f"/finance/expenses/{expense_id}", json={"amount": "10.00"}, headers=headers
        )
        monkeypatch.undo()

        assert res.status_code == 500, res.text
        assert _expense_snapshot(expense_id) == before
        assert _balance(client, headers) == before_balance

    def test_falha_no_caixa_desfaz_cancelamento(self, client, admin_token, monkeypatch):
        from app.infrastructure.repositories.financial_repositories import (
            SQLAlchemyCashMovementRepository,
        )

        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "45.00")
        before = _expense_snapshot(expense_id)

        def boom(self, movement, commit=True):
            raise RuntimeError("falha simulada no caixa")

        monkeypatch.setattr(SQLAlchemyCashMovementRepository, "create", boom)
        res = client.post(f"/finance/expenses/{expense_id}/cancel", headers=headers)
        monkeypatch.undo()

        assert res.status_code == 500, res.text
        assert _expense_snapshot(expense_id) == before

    def test_edicao_repetida_com_mesmo_valor_nao_duplica_ajuste(self, client, admin_token):
        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "100.00")

        first = client.patch(
            f"/finance/expenses/{expense_id}", json={"amount": "60.00"}, headers=headers
        )
        assert first.status_code == 200, first.text
        after_first = _expense_snapshot(expense_id)

        second = client.patch(
            f"/finance/expenses/{expense_id}", json={"amount": "60.00"}, headers=headers
        )
        assert second.status_code == 200, second.text
        assert second.json()["amount_changed"] is None
        assert _expense_snapshot(expense_id) == after_first

    def test_cancelamento_concorrente_update_condicional_so_vence_uma_vez(self, client, admin_token):
        """Duas sessões independentes: o UPDATE condicional deixa só uma vencer.

        É a barreira que impede dois estornos: o caso de uso só cria o ADJUSTMENT
        quando `cancel()` retorna a despesa; a sessão perdedora recebe None e o
        caso de uso re-lê, encontra CANCELLED e devolve `already_cancelled`.
        """
        from sqlalchemy.orm import Session

        from app.infrastructure.repositories.financial_repositories import (
            SQLAlchemyExpenseRepository,
        )

        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "65.00")

        s1, s2 = Session(bind=engine), Session(bind=engine)
        try:
            winner = SQLAlchemyExpenseRepository(s1, "default").cancel(expense_id)
            loser = SQLAlchemyExpenseRepository(s2, "default").cancel(expense_id)
        finally:
            s1.close()
            s2.close()

        assert winner is not None and winner.status.value == "CANCELLED"
        assert loser is None  # não re-cancela nem permite segundo estorno
        amount, status, movements, _ = _expense_snapshot(expense_id)
        assert (amount, status, movements) == ("65.00", "CANCELLED", 0)

    def test_edicao_concorrente_nao_sobrescreve_valor_lido(self, client, admin_token):
        from sqlalchemy.orm import Session

        from app.infrastructure.repositories.financial_repositories import (
            SQLAlchemyExpenseRepository,
        )

        headers = _auth(admin_token)
        expense_id = _create_expense(client, headers, "100.00")

        s1, s2 = Session(bind=engine), Session(bind=engine)
        try:
            first = SQLAlchemyExpenseRepository(s1, "default").edit(
                expense_id, amount=Decimal("60.00"), expected_amount=Decimal("100.00")
            )
            stale = SQLAlchemyExpenseRepository(s2, "default").edit(
                expense_id, amount=Decimal("50.00"), expected_amount=Decimal("100.00")
            )
        finally:
            s1.close()
            s2.close()

        assert first is not None and str(first.amount) == "60.00"
        assert stale is None  # valor antigo divergiu: não inventa ajuste de 50
        assert _expense_snapshot(expense_id)[0] == "60.00"


class TestExpenseWritePermission:
    def test_viewer_nao_cria_despesa(self, client, admin_token):
        username = f"viewer_exp_{uuid.uuid4().hex[:6]}"
        res = client.post(
            "/admin/users",
            headers=_auth(admin_token),
            json={
                "username": username,
                "email": f"{username}@gasflow.local",
                "password": "InitialPass1!",
                "role": "VIEWER",
            },
        )
        assert res.status_code == 201, res.text

        login = client.post("/auth/login", json={"username": username, "password": "InitialPass1!"})
        assert login.status_code == 200, login.text
        viewer_headers = _auth(login.json()["token"])

        res = client.post(
            "/finance/expenses",
            json={"description": "tentativa viewer", "amount": "10.00", "category": "OTHER"},
            headers=viewer_headers,
        )
        assert res.status_code == 403, res.text

    def test_viewer_nao_edita_nem_cancela_despesa(self, client, admin_token):
        expense_id = _create_expense(client, _auth(admin_token), "15.00")
        username = f"viewer_exp2_{uuid.uuid4().hex[:6]}"
        res = client.post(
            "/admin/users",
            headers=_auth(admin_token),
            json={
                "username": username,
                "email": f"{username}@gasflow.local",
                "password": "InitialPass1!",
                "role": "VIEWER",
            },
        )
        assert res.status_code == 201, res.text
        login = client.post("/auth/login", json={"username": username, "password": "InitialPass1!"})
        viewer_headers = _auth(login.json()["token"])

        res = client.patch(
            f"/finance/expenses/{expense_id}", json={"amount": "1.00"}, headers=viewer_headers
        )
        assert res.status_code == 403, res.text
        res = client.post(f"/finance/expenses/{expense_id}/cancel", headers=viewer_headers)
        assert res.status_code == 403, res.text
