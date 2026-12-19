"""Idempotência escopada por tenant (P1 §12).

O defeito original: `idempotency_keys` tinha unicidade GLOBAL em `key` e o
repositório consultava `exists(key)` sem tenant. Consequência: uma operação
repetida pela empresa B com uma chave já usada pela empresa A era respondida
como replay — o entregador recebia "sucesso" e a entrega não acontecia.

Estes testes fixam as três garantias:

1. a mesma chave em tenants diferentes NÃO se anula;
2. a mesma chave no mesmo tenant É replay;
3. o replay devolve o resultado original quando ele foi gravado.
"""

import pytest

from app.infrastructure.repositories.delivery_persistence_model import IdempotencyKeyRecord
from app.infrastructure.repositories.delivery_persistence_repository import (
    SQLAlchemyIdempotencyRepository,
)


@pytest.fixture()
def db():
    from app.infrastructure.database.connection import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def repo(db):
    return SQLAlchemyIdempotencyRepository(db)


class TestTenantScopedKeys:
    def test_mesma_chave_em_tenants_diferentes_nao_colide(self, db, repo):
        chave = "op-aceite-001"
        repo.record(chave, tenant_id="empresa_a")

        assert repo.exists(chave, tenant_id="empresa_a") is True
        assert repo.exists(chave, tenant_id="empresa_b") is False, (
            "VAZAMENTO: chave da empresa A bloqueou a operação da empresa B"
        )

        # E a empresa B consegue registrar a mesma chave sem estourar a
        # constraint (era ela que era global).
        repo.record(chave, tenant_id="empresa_b")
        assert repo.exists(chave, tenant_id="empresa_b") is True

    def test_repeticao_no_mesmo_tenant_e_replay(self, repo):
        chave = "op-aceite-002"
        repo.record(chave, tenant_id="empresa_a")
        repo.record(chave, tenant_id="empresa_a")  # não duplica, não falha

        from app.infrastructure.database.connection import SessionLocal

        db2 = SessionLocal()
        try:
            total = db2.query(IdempotencyKeyRecord).filter(IdempotencyKeyRecord.key == chave).count()
        finally:
            db2.close()
        assert total == 1

    def test_resultado_original_e_devolvido(self, repo):
        chave = "op-aceite-003"
        original = {"success": True, "delivery_id": "D-42", "status": "ACCEPTED"}
        repo.record(chave, tenant_id="empresa_a", result_json=original)

        assert repo.get_result(chave, tenant_id="empresa_a") == original
        # Resultado de outra empresa não é servido.
        assert repo.get_result(chave, tenant_id="empresa_b") is None

    def test_chave_sem_resultado_devolve_none(self, repo):
        repo.record("op-aceite-004", tenant_id="empresa_a")
        assert repo.get_result("op-aceite-004", tenant_id="empresa_a") is None

    def test_default_explicito_continua_funcionando(self, repo):
        """O contexto da empresa (`default`) explícito opera normalmente."""
        repo.record("op-aceite-005", "default")
        assert repo.exists("op-aceite-005", "default") is True
        assert repo.exists("op-aceite-005", tenant_id="empresa_x") is False


class TestIdempotencyHelpers:
    def test_check_devolve_replay_com_resultado(self, repo, monkeypatch):
        from app.presentation.api.logistics import driver_api

        repo.record("op-sync-1", tenant_id="empresa_a", result_json={"delivery_id": "D-7"})

        monkeypatch.setattr(driver_api, "_get_db", lambda: _ExistingSession())
        replay = driver_api._check_idempotency("op-sync-1", "empresa_a")
        assert replay is not None
        assert replay["idempotent_replay"] is True
        assert replay["delivery_id"] == "D-7"

    def test_check_em_outro_tenant_nao_e_replay(self, repo, monkeypatch):
        from app.presentation.api.logistics import driver_api

        repo.record("op-sync-2", tenant_id="empresa_a")
        monkeypatch.setattr(driver_api, "_get_db", lambda: _ExistingSession())
        assert driver_api._check_idempotency("op-sync-2", "empresa_b") is None

    def test_sem_chave_nao_consulta(self):
        from app.presentation.api.logistics import driver_api

        assert driver_api._check_idempotency(None, "empresa_a") is None


class _ExistingSession:
    """Sessão que NÃO fecha a conexão compartilhada (usada só no teste do helper).

    `_check_idempotency` chama `db.close()` no finally; fechar uma sessão nova
    por chamada é o comportamento real, então aqui basta expor `close()`.
    """

    def __init__(self):
        from app.infrastructure.database.connection import SessionLocal

        self._session = SessionLocal()

    def __getattr__(self, item):
        return getattr(self._session, item)

    def close(self):
        self._session.close()
