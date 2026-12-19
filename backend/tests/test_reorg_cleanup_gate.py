"""Gate da reorg v4 destrutiva + sentinel de tenant (onda 1 backend).

A `_reorg_cleanup` apaga clientes/conversas/cupons/catálogo do SQLite se o
marcador `reorg_cleanup_v4` estiver ausente. Ela é one-shot de 15/09/2026 e
não pode continuar armada no boot: um banco restaurado/clonado sem o
marcador perderia dados no primeiro boot, sem confirmação. Contrato novo:

- sem `GASFLOW_REORG_CLEANUP_V4=1`, é no-op e nem conecta no banco;
- com a flag e marcador presente, não apaga nada (idempotente);
- com a flag e marcador ilegível, aborta sem apagar (fail-closed) — antes,
  erro de leitura do marcador seguia para os DELETEs.

E o `TenantMixin`: omitir/vazar `tenant_id` levanta ValueError (fail-closed,
PR #105); passar `default` explícito (contexto canônico da empresa) não gera
warning.
"""

import logging

from app.infrastructure.database import init_db as init_db_module
from app.infrastructure.repositories.tenant_mixin import TenantMixin


class _ExplodingEngine:
    """Engine que falha o teste se qualquer conexão for aberta."""

    def begin(self):  # pragma: no cover — só roda se o gate regredir
        raise AssertionError("reorg com flag desligada não pode conectar no banco")


class _FakeResult:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeConnection:
    def __init__(self, *, marker_row=None, marker_error=False):
        self.marker_row = marker_row
        self.marker_error = marker_error
        self.statements: list[str] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append(sql)
        if "system_settings" in sql and "SELECT" in sql:
            if self.marker_error:
                raise RuntimeError("marcador ilegível (simulado)")
            return _FakeResult(self.marker_row)
        return _FakeResult(None)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeEngine:
    def __init__(self, conn):
        self._conn = conn

    def begin(self):
        return self._conn


def test_reorg_desligada_por_padrao_nao_conecta(monkeypatch):
    monkeypatch.delenv("GASFLOW_REORG_CLEANUP_V4", raising=False)
    monkeypatch.setattr(init_db_module, "engine", _ExplodingEngine())

    assert init_db_module._reorg_cleanup() is None


def test_reorg_flag_com_valor_nao_afirmativo_continua_desligada(monkeypatch):
    monkeypatch.setenv("GASFLOW_REORG_CLEANUP_V4", "0")
    monkeypatch.setattr(init_db_module, "engine", _ExplodingEngine())

    assert init_db_module._reorg_cleanup() is None


def test_reorg_ligada_com_marcador_presente_nao_apaga(monkeypatch):
    conn = _FakeConnection(marker_row=('{"done": true}',))
    monkeypatch.setenv("GASFLOW_REORG_CLEANUP_V4", "1")
    monkeypatch.setattr(init_db_module, "engine", _FakeEngine(conn))

    assert init_db_module._reorg_cleanup() is None
    assert len(conn.statements) == 1
    assert not any("DELETE" in sql for sql in conn.statements)


def test_reorg_marcador_ilegivel_aborta_sem_apagar(monkeypatch):
    conn = _FakeConnection(marker_error=True)
    monkeypatch.setenv("GASFLOW_REORG_CLEANUP_V4", "1")
    monkeypatch.setattr(init_db_module, "engine", _FakeEngine(conn))

    assert init_db_module._reorg_cleanup() is None
    assert len(conn.statements) == 1
    assert not any("DELETE" in sql for sql in conn.statements)


def _tenant_logger():
    # Isolamento da suíte: outro teste pode ter desligado loggers do app
    # (ex.: fileConfig do Alembic com disable_existing_loggers) ou cortado
    # a propagação — o warning precisa ser observável aqui de qualquer forma.
    logger = logging.getLogger("gasflow.tenant")
    logger.disabled = False
    logger.propagate = True
    return logger


def test_tenant_mixin_omissao_recusa_fail_closed(caplog):
    """PR #105 endureceu: omissão/vazio levanta ValueError na construção."""
    _tenant_logger()
    with caplog.at_level(logging.ERROR, logger="gasflow.tenant"):
        try:
            TenantMixin(db=object())  # type: ignore[arg-type]
        except ValueError:
            pass
        else:  # pragma: no cover — regressão do fail-closed
            raise AssertionError("TenantMixin sem tenant_id deveria levantar ValueError")

    assert any(
        r.name == "gasflow.tenant" and "tenant.context_missing" in r.getMessage()
        for r in caplog.records
    )


def test_tenant_mixin_default_explicito_nao_gera_warning(caplog):
    _tenant_logger()
    with caplog.at_level(logging.WARNING, logger="gasflow.tenant"):
        repo = TenantMixin(db=object(), tenant_id="default")  # type: ignore[arg-type]

    assert repo.tenant_id == "default"
    # Só registros do logger do tenant contam: warning de outro módulo
    # durante a construção não é regressão deste contrato.
    assert [r for r in caplog.records if r.name == "gasflow.tenant"] == []
