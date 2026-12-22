"""Starlette TestClient deve usar httpx2 (sem StarletteDeprecationWarning).

Starlette 1.10 prefere httpx2 no TestClient; sem ele cai no httpx legado e
emite aviso de depreciação. Este teste fixa a dependência de teste instalada
e garante que um TestClient real continua funcionando.
"""

import warnings

from fastapi import FastAPI
from starlette.testclient import TestClient
from starlette.testclient import httpx as testclient_httpx


def test_testclient_uses_httpx2():
    assert testclient_httpx.__name__ == "httpx2"


def test_testclient_request_has_no_deprecation_warning():
    app = FastAPI()

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"pong": "ok"}

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with TestClient(app) as client:
            response = client.get("/ping")

    assert response.status_code == 200
    assert response.json() == {"pong": "ok"}
    assert not [
        w for w in caught if "httpx" in str(w.message) and "deprecated" in str(w.message)
    ]
