"""Refresh do operador preserva a plataforma da sessão.

Regressão: `AuthService.refresh_session` reemitia o access token com
`platform=desktop` fixo. O app do entregador entra com `platform=mobile`; após
a primeira renovação o token virava "desktop", quebrando a distinção B5 entre
console e app no access token.

A plataforma agora é persistida na sessão (`auth_sessions.platform`) e o
refresh reemite exatamente a mesma. Sessões antigas sem o campo continuam no
default `desktop`.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.application.security import operator_token
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, platform: str | None) -> dict:
    body = {"username": "admin", "password": "test_password_123"}
    if platform is not None:
        body["platform"] = platform
    res = client.post("/auth/login", json=body)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["access_token"] and data["refresh_token"]
    return data


def _refresh(client: TestClient, refresh_token: str) -> dict:
    res = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert res.status_code == 200, res.text
    return res.json()


def test_refresh_preserva_platform_mobile(client):
    first = _login(client, "mobile")
    assert operator_token.verify_access_token(first["access_token"])["platform"] == "mobile"

    second = _refresh(client, first["refresh_token"])
    payload = operator_token.verify_access_token(second["access_token"])
    assert payload["platform"] == "mobile", "refresh não pode rebaixar a sessão mobile para desktop"
    assert second["refresh_token"] != first["refresh_token"], "refresh precisa rotacionar"


def test_refresh_de_sessao_desktop_continua_desktop(client):
    first = _login(client, None)  # default do backend = desktop
    second = _refresh(client, first["refresh_token"])
    assert operator_token.verify_access_token(second["access_token"])["platform"] == "desktop"


def test_refresh_reusado_revoga_a_sessao(client):
    first = _login(client, "mobile")
    second = _refresh(client, first["refresh_token"])

    reuse = client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reuse.status_code == 401, "reuso de refresh rotacionado deve falhar"

    # A família inteira morreu: o refresh novo também não vale mais.
    dead = client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert dead.status_code == 401


def test_refresh_com_token_invalido_responde_401(client):
    assert client.post("/auth/refresh", json={"refresh_token": "x" * 40}).status_code == 401
