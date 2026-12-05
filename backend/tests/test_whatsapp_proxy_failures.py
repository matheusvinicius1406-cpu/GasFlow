"""Falhas de transporte no proxy do WhatsApp (backend → gateway Node).

O proxy existe para o frontend nunca falar com o gateway. Quando o gateway está
indisponível (porta que aceita e não responde, conexão recusada), a resposta
correta é 503 — indisponibilidade —, não 500. Um 500 faz o painel tratar a
queda do gateway como defeito do próprio backend e ainda expõe detalhe de
socket/host ao usuário autenticado.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import HTTPException

from app.presentation.api.whatsapp import accounts


def _run(coro):
    return asyncio.run(coro)


def _patch_client(monkeypatch, error: Exception) -> None:
    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

        async def get(self, *args, **kwargs):
            raise error

        async def post(self, *args, **kwargs):
            raise error

    monkeypatch.setattr(accounts.httpx, "AsyncClient", lambda *a, **k: _Client())


def test_get_timeout_maps_to_503(monkeypatch) -> None:
    """ReadTimeout é gateway mudo: 503, para o painel dizer "indisponível"."""
    _patch_client(monkeypatch, httpx.ReadTimeout("timed out"))

    with pytest.raises(HTTPException) as exc_info:
        _run(accounts._proxy_get("/whatsapp/accounts"))

    assert exc_info.value.status_code == 503


def test_post_connect_error_maps_to_503(monkeypatch) -> None:
    _patch_client(monkeypatch, httpx.ConnectError("connection refused"))

    with pytest.raises(HTTPException) as exc_info:
        _run(accounts._proxy_post("/whatsapp/accounts/primary/start"))

    assert exc_info.value.status_code == 503


def test_unexpected_error_does_not_leak_internals(monkeypatch) -> None:
    """500 genérico sem `str(e)`: host/porta internos não chegam ao cliente."""
    _patch_client(monkeypatch, RuntimeError("socket 10.0.0.5:3001 morreu"))

    with pytest.raises(HTTPException) as exc_info:
        _run(accounts._proxy_get("/whatsapp/accounts"))

    assert exc_info.value.status_code == 500
    assert "10.0.0.5" not in str(exc_info.value.detail)
