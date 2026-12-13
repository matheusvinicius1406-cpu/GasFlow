"""Readiness: o código HTTP tem de refletir o estado real das dependências.

Antes: `/ready` devolvia sempre 200 com `status: "degraded"` embutido, então um
processo sem PostgreSQL parecia pronto para qualquer balanceador/guardião.
Agora: 200 quando pronto, 503 quando uma dependência crítica falha.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.presentation.api.core import health as health_module


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(health_module.router)
    return TestClient(app)


class _OkEngine:
    def connect(self):
        class _Conn:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, *_args, **_kwargs):
                return None

        return _Conn()


class _BrokenEngine:
    def connect(self):
        raise RuntimeError("database is down")


def test_ready_200_quando_dependencia_critica_ok(monkeypatch):
    monkeypatch.setattr(health_module, "engine", _OkEngine())
    # WhatsApp é informativo: indisponível não derruba o ready.
    monkeypatch.setattr(health_module.httpx, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    response = _client().get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"] == "ok"


def test_ready_503_quando_banco_falha(monkeypatch):
    monkeypatch.setattr(health_module, "engine", _BrokenEngine())
    response = _client().get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"].startswith("error")


def test_health_continua_200_sem_dependencias():
    # Liveness não depende de banco/Redis: o processo está vivo → 200.
    response = _client().get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
