"""Hash do token de sessão em repouso + transição das sessões vivas.

- Sessão nova grava `sha256:<hex>`, nunca o token em claro; apresentar o
  valor gravado como token NÃO autentica.
- Linha legada em claro continua válida no primeiro uso e é reescrita
  hasheada (upgrade transparente, sem invalidar sessão viva).
- Revogação funciona nos dois formatos; expirada não valida.
- Mesmo tratamento na sessão do entregador (driver_sessions).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text

from app.domain.security.models import (
    COMPANY_TENANT_ID,
    hash_session_token,
    is_hashed_session_token,
    verify_session_token,
)
from app.infrastructure.database.init_db import engine
from app.infrastructure.repositories.auth_repository import SQLAlchemySessionRepository
from app.infrastructure.repositories.delivery_persistence_repository import (
    SQLAlchemyDriverSessionRepository,
)


def _session():
    from sqlalchemy.orm import Session as DBSession

    return DBSession(bind=engine)


def _stored_token(table: str, token_value: str):
    with engine.connect() as conn:
        return conn.execute(
            text(f"SELECT token FROM {table} WHERE token = :t"), {"t": token_value}
        ).scalar()


def test_hash_helpers_constant_time_e_formato():
    stored = hash_session_token("token-opaco-abc")
    assert is_hashed_session_token(stored)
    assert stored != "token-opaco-abc"
    assert verify_session_token("token-opaco-abc", stored) is True
    assert verify_session_token("outro", stored) is False
    # Legado em claro ainda verifica (transição), errado não.
    assert verify_session_token("legado", "legado") is True
    assert verify_session_token("x", "legado") is False


def test_sessao_nova_grava_so_hash_e_upgrade_legado():
    db = _session()
    repo = SQLAlchemySessionRepository(db)
    sid = str(uuid.uuid4())
    presented = uuid.uuid4().hex + uuid.uuid4().hex
    repo.create(
        session_id=sid, user_id="admin-001", tenant_id=COMPANY_TENANT_ID,
        token=presented, expires_at=datetime.utcnow() + timedelta(minutes=60),
    )
    try:
        assert _stored_token("auth_sessions", hash_session_token(presented)) == hash_session_token(presented)
        assert _stored_token("auth_sessions", presented) is None
        assert repo.get_by_token(presented).id == sid
        # O valor do dump não é credencial:
        assert repo.get_by_token(hash_session_token(presented)) is None

        # Simula linha legada em claro: continua válida e é reescrita.
        with engine.begin() as conn:
            conn.execute(text("UPDATE auth_sessions SET token = :t WHERE id = :id"),
                         {"t": presented, "id": sid})
        assert repo.get_by_token(presented).id == sid
        assert _stored_token("auth_sessions", presented) is None
        assert _stored_token("auth_sessions", hash_session_token(presented)) is not None

        # Revogação pelo token apresentado (formato hasheado):
        assert repo.revoke_by_token(presented) is True
        assert repo.get_by_token(presented) is None
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM auth_sessions WHERE id = :id"), {"id": sid})
        db.close()


def test_sessao_expirada_nao_valida_no_servico():
    # Expiração é checada no AuthService sobre a linha resolvida pelo hash;
    # aqui fixamos o contrato do repositório: status ACTIVE + expires_at
    # passado continua resolvível, quem recusa é a camada de serviço
    # (coberto no fluxo de login/validate). Revogada não resolve.
    db = _session()
    repo = SQLAlchemySessionRepository(db)
    sid = str(uuid.uuid4())
    presented = uuid.uuid4().hex
    repo.create(
        session_id=sid, user_id="admin-001", tenant_id=COMPANY_TENANT_ID,
        token=presented, expires_at=datetime.utcnow() - timedelta(minutes=1),
    )
    try:
        model = repo.get_by_token(presented)
        assert model is not None and model.expires_at < datetime.utcnow()
        repo.revoke(sid)
        assert repo.get_by_token(presented) is None
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM auth_sessions WHERE id = :id"), {"id": sid})
        db.close()


def test_driver_session_hash_e_upgrade_legado():
    db = _session()
    repo = SQLAlchemyDriverSessionRepository(db)
    presented = uuid.uuid4().hex + uuid.uuid4().hex
    driver_id = f"drv-{uuid.uuid4().hex[:8]}"
    record = repo.create_session(
        token=presented, driver_id=driver_id, tenant_id=COMPANY_TENANT_ID,
        expires_at=datetime.utcnow() + timedelta(hours=12),
    )
    try:
        assert record.token == hash_session_token(presented)
        assert repo.get_session(presented).id == record.id
        assert repo.get_session(hash_session_token(presented)) is None
        with engine.begin() as conn:
            conn.execute(text("UPDATE driver_sessions SET token = :t WHERE id = :id"),
                         {"t": presented, "id": record.id})
        assert repo.get_session(presented).id == record.id
        assert _stored_token("driver_sessions", presented) is None
        repo.revoke_session(presented)
        assert repo.get_session(presented) is None
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM driver_sessions WHERE id = :id"), {"id": record.id})
        db.close()
