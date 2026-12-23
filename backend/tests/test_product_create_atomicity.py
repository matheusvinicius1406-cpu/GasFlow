"""Cadastro de produto + entrada inicial de estoque como uma única transação.

Requisito da vitrine (P0): uma falha na entrada inicial não pode deixar o
produto cadastrado com estoque inconsistente.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.infrastructure.database.connection import SessionLocal
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post(
        "/auth/login",
        json={"username": "admin", "password": "test_password_123"},
    )
    assert res.status_code == 200, res.text
    return res.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _cleanup_product(codigo: str, nome: str | None = None) -> None:
    db = SessionLocal()
    try:
        db.execute(
            text("DELETE FROM stock_movements WHERE product_codigo = :c"), {"c": codigo}
        )
        db.execute(text("DELETE FROM inventory WHERE product_codigo = :c"), {"c": codigo})
        db.execute(text("DELETE FROM products WHERE codigo = :c"), {"c": codigo})
        if nome:
            db.execute(text("DELETE FROM products WHERE nome = :n"), {"n": nome})
        db.commit()
    finally:
        db.close()


def test_create_product_with_initial_stock_creates_inventory_entry(client, admin_token):
    nome = f"Atomic Stock {uuid.uuid4().hex[:8]}"
    res = client.post(
        "/products/",
        json={
            "nome": nome,
            "tipo": "GAS",
            "preco": 99.9,
            "estoque": 5,
            "unidade": "UN",
            "descricao": "Produto de teste",
            "imagem_url": "https://example.invalid/img.png",
        },
        headers=_auth(admin_token),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    codigo = body["codigo"]
    assert body["estoque"] == 5
    assert body["unidade"] == "UN"
    try:
        db = SessionLocal()
        try:
            quantity = db.execute(
                text(
                    "SELECT quantity FROM inventory "
                    "WHERE tenant_id = 'default' AND product_codigo = :c"
                ),
                {"c": codigo},
            ).scalar_one()
            assert quantity == 5
            movements = db.execute(
                text(
                    "SELECT count(*) FROM stock_movements "
                    "WHERE product_codigo = :c AND type = 'ENTRY'"
                ),
                {"c": codigo},
            ).scalar_one()
            assert movements == 1
        finally:
            db.close()
    finally:
        _cleanup_product(codigo, nome)


def test_create_product_rolls_back_when_initial_stock_fails(
    client, admin_token, monkeypatch: pytest.MonkeyPatch
):
    nome = f"Atomic Rollback {uuid.uuid4().hex[:8]}"

    def _fail(*_args, **_kwargs):
        raise RuntimeError("falha simulada na entrada inicial")

    monkeypatch.setattr(SQLAlchemyInventoryRepository, "add_stock_atomic", _fail)

    res = client.post(
        "/products/",
        json={
            "nome": nome,
            "tipo": "GAS",
            "preco": 99.9,
            "estoque": 5,
            "unidade": "UN",
        },
        headers=_auth(admin_token),
    )
    assert res.status_code >= 500

    db = SessionLocal()
    try:
        remaining = db.execute(
            text("SELECT count(*) FROM products WHERE nome = :n"), {"n": nome}
        ).scalar_one()
        assert remaining == 0
    finally:
        db.close()
    _cleanup_product("", nome)
