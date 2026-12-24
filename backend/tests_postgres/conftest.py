"""Conftest dos testes PostgreSQL descartáveis.

Só configura o ambiente quando GASFLOW_PG_TEST_URL aponta para um PostgreSQL
de teste (container descartável). Nunca usa o banco de produção.
"""

import os

_PG_URL = os.environ.get("GASFLOW_PG_TEST_URL", "").strip()
if _PG_URL:
    os.environ["DATABASE_URL"] = _PG_URL
    os.environ["ENVIRONMENT"] = "test"
    os.environ["ADMIN_PASSWORD"] = "test_password_123"
    os.environ["REALTIME_BACKEND"] = "memory"
    os.environ["RATE_LIMIT_MODE"] = "memory"
    os.environ["APPROVAL_QUEUE_MODE"] = "memory"
    os.environ["GASFLOW_INIT_DB_ALEMBIC"] = "0"
