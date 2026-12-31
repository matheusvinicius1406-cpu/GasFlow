"""
Pytest conftest — configures test-specific environment variables,
isolates the database engine from the developer's gasflow.db and
cleans sensitive data between test modules.

Each test file creates its own in-memory engine for isolation.
Tests that rely on the app's global engine (TestClient, driver_api,
integration flows) are redirected to a throwaway file-based SQLite
in a temp dir, so the developer's backend/gasflow.db is never touched.
"""

import os
import shutil
import sqlite3
import tempfile

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

# Every temporary file the suite creates (the isolated engine below, `tmp_path`
# fixtures, and helpers that use `tempfile.*`) goes to tmpfs when available.
# This host keeps its ext4 VHDX on a 5400 rpm HDD where one fdatasync costs
# ~1.3 s and journal commits can stall for minutes: the suite then appears
# hung inside `fdatasync -> jbd2_log_wait_commit`. Test artifacts are
# throwaway, so RAM-backed storage is the right place for them.
_SHM_DIR = "/dev/shm"
if os.path.isdir(_SHM_DIR) and os.access(_SHM_DIR, os.W_OK):
    os.environ["TMPDIR"] = _SHM_DIR
    tempfile.tempdir = _SHM_DIR

# ── Hermetic test environment ────────────────────────────────────────────
# Whoever runs the suite may have sourced the operational env file first:
# `deploy/home-server/.env.lab` is sourced by
# `evidence-delivery-20261125-gasflow-hs/scripts/51-tests.sh` and by any shell
# that reuses the LAB secrets. Inheriting it changed test results in two ways:
#
#   * the app reads these at import (`Settings`), so ENVIRONMENT=production and
#     the `redis` backends made it dial the real Redis (minutes of connection
#     timeouts) and seeded the admin with the real password while fixtures log
#     in with `test_password_123` -> every authenticated request 401;
#   * the compose helpers in the suite run `docker compose config`, where the
#     shell environment outranks `--env-file`, so FRONTEND_PORT from the LAB
#     file changed the published port the profile tests assert on.
#
# Tests must not depend on ambient production state: drop the operational keys
# and pin the values the suite needs. Production behaviour is untouched.
_OPERATIONAL_ENV_KEYS = (
    "AGENT_SERVICE_KEY",
    "ALERTS_WEBHOOK_SECRET",
    "BACKEND_WORKERS",
    "CLIENT_IP_TRUSTED_PROXIES",
    "CORS_ORIGINS",
    "DATABASE_URL",
    "FRONTEND_PORT",
    "GASFLOW_EDGE_CIDR",
    "GASFLOW_HTTPS_PORT",
    "GASFLOW_LAN_IP",
    "GASFLOW_SERVICE_KEY",
    "GRAFANA_ADMIN_PASSWORD",
    "INTEGRATION_AGENT_LEASE_SECONDS",
    "INTEGRATION_ALLOW_PRIVATE_NETWORK",
    "INTEGRATION_AUTH_CONFIG_KEY",
    "INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS",
    "LOG_LEVEL",
    "MARCOS_GAS_API_KEY",
    "METRICS_KEY",
    "METRICS_PUBLIC",
    "POSTGRES_DB",
    "POSTGRES_MONITOR_PASSWORD",
    "POSTGRES_MONITOR_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_USER",
    "SESSION_TTL_MINUTES",
    "WHATSAPP_SERVICE_URL",
    "WA_BROADCAST_ENABLED",
    "WA_CRITICAL_WEBHOOK_URL",
    "WA_DAILY_CAP",
    "WA_ENGINE",
    "WA_HEARTBEAT_INTERVAL_MIN",
    "WA_HOURLY_CAP",
    "WA_LOG_LEVEL",
    "WA_MINUTE_CAP",
    "WA_QUIET_HOURS_ENABLED",
    "WA_QUIET_HOURS_END",
    "WA_QUIET_HOURS_START",
    "WA_RECIPIENT_COOLDOWN_MIN",
    "WA_SEND_MAX_INTERVAL_MS",
    "WA_SEND_MEAN_MS",
    "WA_SEND_MIN_INTERVAL_MS",
    "WA_SEND_MODE",
    "WA_SEND_STDEV_MS",
)
for _key in _OPERATIONAL_ENV_KEYS:
    os.environ.pop(_key, None)

# Credenciais de IA nunca vêm do `.env` da máquina para a suíte: `config.py`
# chama `load_dotenv(override=False)`, então uma chave AUSENTE seria preenchida
# pela raiz do repositório e um teste rotulado hermético faria chamada real a
# provedor (e poderia gastar cota). Presença com valor vazio bloqueia o
# carregamento e mantém o caminho "sem credencial" fail-closed.
_AI_CREDENTIAL_ENV_KEYS = (
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "ZAI_API_KEY",
    "COHERE_API_KEY",
    "SAMBANOVA_API_KEY",
    "HF_TOKEN",
    "OPENAI_API_KEY",
)
for _key in _AI_CREDENTIAL_ENV_KEYS:
    os.environ[_key] = ""

# Pinned after the purge: forced (not `setdefault`) so no ambient value wins.
_TEST_ADMIN_PASSWORD = "test_password_123"
os.environ["ADMIN_PASSWORD"] = _TEST_ADMIN_PASSWORD
os.environ["ENVIRONMENT"] = "test"
# Test-connection usa um servidor HTTP local (127.0.0.1) como fixture: o
# bloqueio anti-SSRF de rede privada continua ligado por padrão e é liberado
# apenas neste ambiente de teste hermético.
os.environ["INTEGRATION_ALLOW_PRIVATE_NETWORK"] = "1"
# In-process backends only: no Redis, no approval-queue worker during tests.
os.environ["REALTIME_BACKEND"] = "memory"
os.environ["RATE_LIMIT_MODE"] = "memory"
os.environ["APPROVAL_QUEUE_MODE"] = "memory"
# Testes criam o schema do zero por create_all no engine isolado (efêmero).
# Desliga o bootstrap por Alembic do init_db para não migrar a cada sessão
# contra o banco temporário (ver init_db._alembic_boot_enabled).
os.environ["GASFLOW_INIT_DB_ALEMBIC"] = "0"
# Alembic monta o próprio engine a partir de DATABASE_URL, fora do engine
# isolado acima: sem isso o upgrade head de um banco descartável paga um fsync
# por DDL (~1-2 s cada) e parece travar em `create_index`. Ver migrations/env.py.
os.environ["GASFLOW_SQLITE_SYNCHRONOUS"] = "OFF"


def _build_isolated_engine():
    """Create a dedicated file-based SQLite engine for the whole test session.

    The global engine in app.infrastructure.database.connection points at the
    developer's backend/gasflow.db. This test engine points at a temp dir so
    create_all/drop_all and every TestClient-based test never touch dev data.
    """
    from sqlalchemy import create_engine, event  # noqa: F401 — event usado abaixo

    # The throwaway DB goes on tmpfs when available. Reason: this host's disk
    # (VHDX on a 5400 rpm HDD) answers a single fdatasync in ~1.3 s, and SQLite
    # fsyncs on every commit. On disk the suite spends minutes in
    # `fdatasync -> jbd2_log_wait_commit` and looks hung; on /dev/shm the fsync
    # is free. Durability is irrelevant here: the file is deleted at session
    # teardown and never holds real data.
    shm = "/dev/shm"
    base_dir = shm if os.path.isdir(shm) and os.access(shm, os.W_OK) else None
    test_dir = tempfile.mkdtemp(prefix="gasflow-tests-", dir=base_dir)
    engine = create_engine(
        f"sqlite:///{os.path.join(test_dir, 'test.db')}",
        pool_pre_ping=True,
        connect_args={"check_same_thread": False},
    )

    return engine, test_dir


# Pragmas para TODO engine SQLite criado pela suíte (o handler é da classe
# `Engine`, não de um engine: os testes criam os próprios engines em ~80
# pontos e um listen por engine deixava a maioria sem os pragmas).
#
# `synchronous=OFF` é o ponto: medido neste host (Windows, 81 tabelas),
# `Base.metadata.create_all` levava 149,5 s com `synchronous=FULL` — um fsync por
# DDL — e 2,2 s com `OFF`. Era essa a lentidão atribuída a `create_index`/
# `batch_alter_table`. O banco de teste é descartável (criado e apagado na mesma
# sessão, nunca dados reais): a durabilidade não protege nada e o isolamento
# transacional continua idêntico ao de produção.
@event.listens_for(Engine, "connect")
def _sqlite_test_pragmas(dbapi_connection, _connection_record):
    # PostgreSQL e qualquer outro driver passam intactos.
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute("PRAGMA synchronous = OFF")
    cursor.execute("PRAGMA busy_timeout = 5000")
    cursor.close()


ISOLATED_ENGINE, ISOLATED_DB_DIR = _build_isolated_engine()
ISOLATED_DB_PATH = os.path.join(ISOLATED_DB_DIR, "test.db")
# Any code path that builds an engine from `Settings.database_url` instead of
# using the global engine must land on the same throwaway SQLite file.
os.environ["DATABASE_URL"] = f"sqlite:///{ISOLATED_DB_PATH}"

# Rebind the production module attributes to the isolated engine.
# This MUST happen at conftest import time — BEFORE test collection imports
# app.main (which captures `engine` at module level in main.py:218) and
# tests/test_integration_dataflow.py (`from connection import engine,
# SessionLocal`). A fixture-based monkeypatch would run too late for those
# module-level captures, so we rebind the module attributes directly here.
import app.infrastructure.database.connection as _conn_module  # noqa: E402
import app.infrastructure.database.init_db as _init_db_module  # noqa: E402

_conn_module.engine = ISOLATED_ENGINE
_init_db_module.engine = ISOLATED_ENGINE
# SessionLocal is a shared sessionmaker object: configure(bind=...) mutates it
# in place, so even references captured before this line follow the new bind.
_conn_module.SessionLocal.configure(bind=ISOLATED_ENGINE)


@pytest.fixture(scope="session", autouse=True)
def setup_and_cleanup_db():
    """Create tables at session start, drop at end.

    Tables are created on the ISOLATED test engine (never on the dev
    gasflow.db). Tests that use TestClient(app) or driver_api.py depend on
    these. Also ensures the rate limiter is clear at session start.
    """
    from app.infrastructure.database.base import Base
    from app.infrastructure.database.init_db import engine

    # Safety rail: the suite must NEVER point at the Home Server PostgreSQL.
    # If someone rebinds the engine to a non-isolated database, fail loudly
    # instead of touching live customer data.
    bound_url = str(engine.url)
    # SQLAlchemy percent-encodes Windows paths in the URL (``C%3A%5C...``),
    # so compare the decoded database path instead of the rendered URL.
    # The safety rail is unchanged: a non-SQLite engine or a different file
    # still aborts the suite.
    bound_db = engine.url.database or ""
    same_isolated_db = os.path.normcase(os.path.abspath(bound_db)) == os.path.normcase(
        os.path.abspath(ISOLATED_DB_PATH)
    )
    if not bound_url.startswith("sqlite:") or not same_isolated_db:
        raise RuntimeError(
            f"Refusing to run tests: database engine is not the isolated SQLite test DB (got {bound_url!r})"
        )

    Base.metadata.create_all(bind=engine)
    # Ensure rate limiter is clear at session start
    try:
        import app.presentation.dependencies as deps

        if deps._auth_service is not None:
            deps._auth_service._rate_limiter._buckets.clear()
    except Exception:
        pass
    yield
    Base.metadata.drop_all(bind=engine)
    # Session-wide teardown: release the isolated DB so the temp dir can go.
    ISOLATED_ENGINE.dispose()
    shutil.rmtree(ISOLATED_DB_DIR, ignore_errors=True)


@pytest.fixture(autouse=True, scope="module")
def clear_rate_limiter_module():
    """Clear rate limiter at module start.

    Conftest autouse fixtures run before test-file fixtures,
    so this executes before module-scoped login fixtures (admin_token)
    that would otherwise hit 429 from accumulated buckets.
    """
    _clear_rate_limiter()
    yield
    _clear_rate_limiter()


@pytest.fixture(autouse=True, scope="module")
def clean_db_module():
    """Clean sensitive tables between test modules to prevent UNIQUE violations."""
    yield
    # Truncate tables that accumulate data across test modules
    # (runs against the isolated test engine — never against gasflow.db)
    from sqlalchemy import text
    from app.infrastructure.database.init_db import engine

    tables_to_clean = [
        "whatsapp_conversations",
        "whatsapp_messages",
        "auth_sessions",
        "auth_audit_log",
    ]
    with engine.connect() as conn:
        for table in tables_to_clean:
            try:
                conn.execute(text(f"DELETE FROM {table}"))
            except Exception:
                pass
        conn.commit()


def _clear_rate_limiter():
    """Clear all rate limiter buckets.

    Clears BOTH:
    1. AuthService._rate_limiter (login-level rate limiting)
    2. core.rate_limit._limiter (middleware-level rate limiting)
    """
    try:
        import app.presentation.dependencies as deps

        if deps._auth_service is not None:
            deps._auth_service._rate_limiter._buckets.clear()
    except Exception:
        pass
    try:
        from app.core.rate_limit import _limiter

        _limiter._buckets.clear()
    except Exception:
        pass


def _logging_snapshot():
    """Estado global de logging que um teste não pode vazar para o próximo."""
    import logging

    loggers = {
        name: (logger.level, logger.propagate, logger.disabled)
        for name, logger in logging.root.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }
    root = logging.getLogger()
    return loggers, (root.level, logging.root.manager.disable)


def _logging_restore(snapshot) -> None:
    import logging

    loggers, (root_level, manager_disable) = snapshot
    logging.getLogger().level = root_level
    # `logging.disable` é global (manager.disable): restaurar é a única forma
    # de desfazer um `disable()` feito por código de aplicação ou de teste.
    logging.root.manager.disable = manager_disable
    for name in logging.root.manager.loggerDict:
        logger = logging.root.manager.loggerDict.get(name)
        if not isinstance(logger, logging.Logger):
            continue
        level, propagate, disabled = loggers.get(name, (logger.level, True, False))
        logger.level = level
        logger.propagate = propagate
        logger.disabled = disabled


@pytest.fixture(autouse=True)
def _isolate_logging():
    """Faz cada teste começar e terminar com o mesmo estado de logging.

    Motivo concreto: `desktop_entry.run_migrations()` executa o Alembic no
    processo e o `fileConfig` desativava os loggers do app. A correção vive em
    `migrations/env.py`; esta fixture é a rede de segurança que impediria
    qualquer vazamento futuro de nível/propagate/disabled entre testes — o que
    quebrava a captura de `caplog` do seed só na suíte completa.
    """
    before = _logging_snapshot()
    try:
        yield
    finally:
        _logging_restore(before)


def pytest_runtest_setup(item):
    """Clear rate limiter BEFORE every test.

    This hook runs before each test's setup phase.
    """
    _clear_rate_limiter()


def pytest_runtest_teardown(item, nextitem):
    """Clear rate limiter after each test and before next test's fixtures.

    The nextitem parameter lets us clear BEFORE the next test's
    module-scoped fixtures execute, fixing the 429 issue with
    admin_token fixtures.
    """
    _clear_rate_limiter()
