"""Reemissão do `relay_driver_token` no refresh (regressão).

O backend emite a credencial assinada do relay (HMAC v1, TTL 24h) no
login/QR do entregador. Sem reemissão no `POST /auth/refresh`, um
aparelho que só renova a sessão perderia a credencial após 24h e
voltaria ao token legado até o próximo login. Estas regressões provam
o comportamento do head atual:

- refresh válido de entregador reemite token verificável, da MESMA
  identidade (`driver_id` do usuário da sessão — nunca de entrada do
  cliente, que só apresenta o refresh opaco);
- sessão revogada (logout), expirada, reuso de refresh rotacionado ou
  membership ambígua NÃO recebem token (refresh devolve ``None``/401);
- papel que deixou de ser DRIVER (ou `driver_id` removido) renova a
  sessão sem credencial de relay — a identidade é revalidada a cada
  refresh, não herdada do login;
- OPERATOR com `driver_id` preenchido nunca recebe a credencial;
- sem segredo configurado (ou curto), o refresh segue sem o campo
  (fail-closed na emissão; mobile continua no legado na transição);
- `RefreshResponse`/`LoginResponse` carregam o campo (sem ele o
  pydantic descartaria o que o serviço emite).

Semântica de rotação do protocolo v1 existente (documentada, não
mudada aqui): o token do relay é STATELESS — sem `jti`, sem tabela de
revogação no relay. Reemitir no refresh NÃO invalida o token anterior:
ele continua verificável até o próprio `exp` (24h), inclusive após
logout/revogação da sessão. Revogar de verdade exige expirar, trocar o
segredo de assinatura ou um protocolo v2 com revogação — o que o
refresh garante é que sessão morta não ganha token NOVO.

Banco SQLite em memória isolado por teste; nenhum banco real. O
segredo é um valor de teste descartável, nunca o de produção.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.pool import StaticPool

from app.application.security.auth_service import AuthService
from app.application.security.relay_driver_token import DEFAULT_TTL_SECONDS
from app.domain.security.models import COMPANY_TENANT_ID
from app.infrastructure.database.base import Base
from app.infrastructure.repositories import auth_model  # noqa: F401  (registra tabelas)
from app.infrastructure.repositories.auth_model import (
    AuthMembershipModel,
    AuthRoleModel,
    AuthSessionModel,
    AuthUserModel,
)
from app.infrastructure.repositories.auth_repository import (
    SQLAlchemyMembershipRepository,
)
from app.presentation.api.core.auth import LoginResponse, RefreshResponse

PW = "SenhaForte1!"
TEST_SECRET = "segredo-de-teste-descartavel-com-mais-de-32-chars"


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = DBSession(bind=engine)
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def auth(db, monkeypatch) -> AuthService:
    monkeypatch.setenv("GASFLOW_RELAY_DRIVER_SIGNING_SECRET", TEST_SECRET)
    return AuthService(db=db)


def _create_user(db, auth, username, role, driver_id=None):
    created = auth.create_user(
        username,
        f"{username}@gasflow.local",
        PW,
        role_name=role,
        tenant_id=COMPANY_TENANT_ID,
    )
    assert created["success"] is True, created
    if driver_id is not None:
        row = db.query(AuthUserModel).filter(AuthUserModel.id == created["user_id"]).one()
        row.driver_id = driver_id
        db.commit()
    return created["user_id"]


def _verify(token, secret=TEST_SECRET):
    """Verificação v1 independente (espelho do relay), só stdlib."""
    assert token, "relay_driver_token ausente"
    version, payload_b64, sig_b64 = token.split(".")
    assert version == "v1"
    expected = hmac.new(
        secret.encode(), f"{version}.{payload_b64}".encode(), hashlib.sha256
    ).digest()
    presented = base64.urlsafe_b64decode(sig_b64 + "=" * (-len(sig_b64) % 4))
    assert hmac.compare_digest(expected, presented), "assinatura inválida"
    payload = json.loads(
        base64.urlsafe_b64decode(payload_b64 + "=" * (-len(payload_b64) % 4))
    )
    assert payload["scope"] == "driver.location"
    assert payload["exp"] > int(time.time()), "token já expirado"
    return payload


def _login_driver(db, auth, username="entregador", driver_id="DRV-001"):
    _create_user(db, auth, username, "DRIVER", driver_id=driver_id)
    result = auth.login(username, PW, platform="mobile")
    assert result["success"] is True, result
    return result


# ── Reemissão válida ─────────────────────────────────────────────────


def test_refresh_reemite_relay_token_da_mesma_identidade(db, auth):
    login = _login_driver(db, auth)
    login_payload = _verify(login["relay_driver_token"])
    assert login_payload["driver_id"] == "DRV-001"

    refreshed = auth.refresh_session(login["refresh_token"])
    assert refreshed is not None
    payload = _verify(refreshed["relay_driver_token"])
    assert payload["driver_id"] == "DRV-001"
    # Validade adequada: TTL cheio a partir da reemissão, nunca menor
    # que o do login nem além do TTL do protocolo.
    now = int(time.time())
    assert payload["exp"] >= login_payload["exp"]
    assert now + DEFAULT_TTL_SECONDS - 5 <= payload["exp"] <= now + DEFAULT_TTL_SECONDS + 5
    # O response_model precisa carregar o campo até o cliente.
    assert RefreshResponse(**refreshed).relay_driver_token == refreshed["relay_driver_token"]
    assert LoginResponse(**login).relay_driver_token == login["relay_driver_token"]

    # Cadeia de rotação: o refresh seguinte também reemite.
    again = auth.refresh_session(refreshed["refresh_token"])
    assert again is not None
    assert _verify(again["relay_driver_token"])["driver_id"] == "DRV-001"


def test_refresh_identidade_vem_da_sessao_nao_do_cliente(db, auth):
    # Dois entregadores: cada refresh só pode emitir para o dono da
    # sessão apresentada — não há parâmetro de identidade para trocar.
    login_a = _login_driver(db, auth, "entregador-a", "DRV-001")
    login_b = _login_driver(db, auth, "entregador-b", "DRV-002")

    refreshed_a = auth.refresh_session(login_a["refresh_token"])
    refreshed_b = auth.refresh_session(login_b["refresh_token"])
    assert _verify(refreshed_a["relay_driver_token"])["driver_id"] == "DRV-001"
    assert _verify(refreshed_b["relay_driver_token"])["driver_id"] == "DRV-002"


def test_token_anterior_continua_valido_ate_expirar_stateless(db, auth):
    # Semântica v1 documentada no topo: reemitir não invalida o
    # anterior (stateless, sem revogação no relay). Se um dia houver
    # revogação/v2, este teste é o que deve mudar — conscientemente.
    login = _login_driver(db, auth)
    refreshed = auth.refresh_session(login["refresh_token"])
    assert refreshed is not None
    assert _verify(login["relay_driver_token"])["driver_id"] == "DRV-001"
    assert _verify(refreshed["relay_driver_token"])["driver_id"] == "DRV-001"


# ── Sessão morta não ganha token novo ────────────────────────────────


def test_refresh_apos_logout_nao_emite_token(db, auth):
    login = _login_driver(db, auth)
    assert auth.logout(login["token"]) is True
    assert auth.refresh_session(login["refresh_token"]) is None


def test_reuso_de_refresh_rotacionado_revoga_e_nao_emite(db, auth):
    login = _login_driver(db, auth)
    refreshed = auth.refresh_session(login["refresh_token"])
    assert refreshed is not None
    # Reapresentar o refresh já rotacionado = sinal de vazamento:
    # a família inteira morre, nenhum token novo sai.
    assert auth.refresh_session(login["refresh_token"]) is None
    assert auth.refresh_session(refreshed["refresh_token"]) is None


def test_refresh_de_sessao_expirada_nao_emite_token(db, auth):
    login = _login_driver(db, auth)
    row = db.query(AuthSessionModel).one()
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    assert auth.refresh_session(login["refresh_token"]) is None


def test_refresh_com_membership_ambigua_nao_emite_token(db, auth):
    user_id = _create_user(db, auth, "entregador", "DRIVER", driver_id="DRV-001")
    login = auth.login("entregador", PW, platform="mobile")
    assert login["success"] is True
    assert auth.create_tenant("outra-empresa", "Outra", "admin-001")["success"] is True
    role_row = db.query(AuthRoleModel).filter(AuthRoleModel.name == "DRIVER").one()
    SQLAlchemyMembershipRepository(db).create(user_id, "outra-empresa", role_row.id)
    assert auth.refresh_session(login["refresh_token"]) is None


# ── Identidade revalidada a cada refresh ─────────────────────────────


def test_refresh_sem_papel_driver_nao_emite_credencial(db, auth):
    user_id = _create_user(db, auth, "entregador", "DRIVER", driver_id="DRV-001")
    login = auth.login("entregador", PW, platform="mobile")
    assert "relay_driver_token" in login
    # Papel rebaixado depois do login: a sessão renova, a credencial não.
    operator = db.query(AuthRoleModel).filter(AuthRoleModel.name == "OPERATOR").one()
    membership = (
        db.query(AuthMembershipModel)
        .filter(AuthMembershipModel.user_id == user_id)
        .one()
    )
    membership.role_id = operator.id
    db.commit()
    refreshed = auth.refresh_session(login["refresh_token"])
    assert refreshed is not None
    assert "relay_driver_token" not in refreshed
    assert RefreshResponse(**refreshed).relay_driver_token is None


def test_operator_com_driver_id_nunca_recebe_credencial(db, auth):
    _create_user(db, auth, "operador", "OPERATOR", driver_id="DRV-009")
    login = auth.login("operador", PW)
    assert login["success"] is True
    assert "relay_driver_token" not in login
    refreshed = auth.refresh_session(login["refresh_token"])
    assert refreshed is not None
    assert "relay_driver_token" not in refreshed


def test_refresh_sem_segredo_configurado_segue_sem_campo(db, auth, monkeypatch):
    login = _login_driver(db, auth)
    monkeypatch.delenv("GASFLOW_RELAY_DRIVER_SIGNING_SECRET", raising=False)
    refreshed = auth.refresh_session(login["refresh_token"])
    assert refreshed is not None
    assert "relay_driver_token" not in refreshed

    # Segredo curto também é fail-closed na emissão (nunca assina fraco).
    monkeypatch.setenv("GASFLOW_RELAY_DRIVER_SIGNING_SECRET", "curto")
    again = auth.refresh_session(refreshed["refresh_token"])
    assert again is not None
    assert "relay_driver_token" not in again
