"""
sync-batch Auth Matrix — endpoint de máquina-para-máquina.

Contrato ATUAL (desde `084e0e7`, isolamento multiempresa do gateway):

- `POST /whatsapp/contacts/sync-batch` aceita SOMENTE `X-GasFlow-Account` +
  `X-GasFlow-Key` válidos juntos, resolvidos em `whatsapp_accounts`;
- o tenant vem DA LINHA da conta — nunca do corpo nem de uma chave global;
- rejeita JWT de usuário (sem fallback Bearer): um token vazado não pode
  sobrescrever o CRM em massa;
- rejeita credencial incompleta, desconhecida, errada, de outra conta e conta
  revogada (fail-closed);
- a chave global legada (`settings.whatsapp_service_key`) NÃO autentica mais —
  restaurá-la abriria o vetor que o `084e0e7` fechou.

O teste antigo ainda mandava só `X-GasFlow-Key` com a chave global (contrato
pré-conta) e por isso recebia 401. As fixtures agora REGISTRAM a credencial que
o cliente apresenta — sem mock permissivo: a autenticação exercita o caminho
real `require_whatsapp_service` → `resolve_credential`.

Isolamento de tenant entre contas é coberto em
`tests/test_whatsapp_tenant_isolation.py` (contato de B invisível para A);
aqui ficam a matriz de autenticação e os casos de `last_interaction_at`.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app

# Contas de teste — chaves fixas do módulo (não são segredos reais).
ACC_A = "sync_acc_a"
KEY_A = "chave-sync-conta-a"
ACC_B = "sync_acc_b"
KEY_B = "chave-sync-conta-b"
ACC_REVOKED = "sync_acc_revoked"
KEY_REVOKED = "chave-sync-conta-revogada"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert res.status_code == 200
    return res.json()["token"]


@pytest.fixture(scope="module")
def accounts():
    """Registra as contas (e suas credenciais) que os testes vão apresentar.

    Tenant distinto por conta: uma credencial da conta B nunca resolve a
    conta A, mesmo que o chamador declare a conta A no header.
    """
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.whatsapp_account_repository import (
        SQLAlchemyWhatsAppAccountRepository,
    )

    db = SessionLocal()
    try:
        repo = SQLAlchemyWhatsAppAccountRepository(db)
        for account_id, tenant_id, key in (
            (ACC_A, "sync_tenant_a", KEY_A),
            (ACC_B, "sync_tenant_b", KEY_B),
            (ACC_REVOKED, "sync_tenant_a", KEY_REVOKED),
        ):
            if repo.find_by_account_id(account_id) is None:
                repo.register(account_id=account_id, tenant_id=tenant_id, service_key=key)
            else:
                repo.rotate_key(account_id, new_key=key)
        # Revogação com efeito imediato (fixture faz a revogação em si).
        repo.revoke(ACC_REVOKED)
        yield True
    finally:
        db.close()


def _post(client, headers, contacts=None):
    return client.post(
        "/whatsapp/contacts/sync-batch",
        json={"contacts": contacts or [{"telefone": "11999999999", "nome": "Teste"}]},
        headers=headers,
    )


def _svc(account_id, key):
    return {"X-GasFlow-Account": account_id, "X-GasFlow-Key": key}


class TestSyncBatchAuthMatrix:
    def test_valid_account_credential_accepted(self, client, accounts):
        """Credencial válida da conta + tenant correto → 200."""
        res = _post(client, _svc(ACC_A, KEY_A))
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total"] == 1
        assert body["errors"] == 0
        assert body["results"][0]["action"] in ("created", "updated", "unchanged")

    def test_wrong_key_rejected(self, client, accounts):
        res = _post(client, _svc(ACC_A, "wrong-key"))
        assert res.status_code == 401

    def test_missing_account_header_rejected(self, client, accounts):
        """Tenant ausente/conta ausente: recusa explícita, nunca degrada."""
        res = _post(client, {"X-GasFlow-Key": KEY_A})
        assert res.status_code == 401

    def test_missing_key_header_rejected(self, client, accounts):
        res = _post(client, {"X-GasFlow-Account": ACC_A})
        assert res.status_code == 401

    def test_anonymous_rejected(self, client, accounts):
        res = _post(client, {})
        assert res.status_code == 401

    def test_valid_jwt_rejected(self, client, admin_token, accounts):
        """JWT de usuário NÃO substitui a credencial de serviço (sem fallback)."""
        res = _post(client, {"Authorization": f"Bearer {admin_token}"})
        assert res.status_code == 401

    def test_unknown_account_fails_closed(self, client, accounts):
        """Conta inexistente → 401 (fail-closed, sem criar identidade)."""
        res = _post(client, _svc("sync_acc_inexistente", KEY_A))
        assert res.status_code == 401

    def test_credential_of_another_tenant_rejected(self, client, accounts):
        """Credencial da conta B apresentada para a conta A → 401.

        É o caso de "credencial de outro tenant": o servidor resolve a conta
        PELA credencial, então declarar `X-GasFlow-Account: A` com a chave de B
        não autentica nada (e o tenant nunca vem do corpo).
        """
        res = _post(client, _svc(ACC_A, KEY_B))
        assert res.status_code == 401

    def test_revoked_account_rejected(self, client, accounts):
        """Conta revogada → 401 com efeito imediato."""
        res = _post(client, _svc(ACC_REVOKED, KEY_REVOKED))
        assert res.status_code == 401

    def test_service_credential_cannot_authenticate_sync_batch(
        self, client, accounts
    ):
        """Credencial de serviço de OUTRO escopo (impressão) não passa aqui.

        O sync-batch é do gateway (conta WhatsApp); `service_credentials` com
        escopo `printer.agent` não tem `X-GasFlow-Account` → 401 (identidade
        errada, sem fallback).
        """
        from tests.service_credentials_helper import ensure_service_credential

        printer_key = "sync-batch-printer-probe-key"
        ensure_service_credential("sync-batch-printer", printer_key, ["printer.agent"])
        res = _post(client, {"X-GasFlow-Key": printer_key})
        assert res.status_code == 401

    def test_legacy_global_key_does_not_authenticate(self, client, monkeypatch, accounts):
        """A chave global legada (`WHATSAPP_SERVICE_KEY`) NÃO autentica mais.

        Regressão do contrato pré-`084e0e7`: qualquer teste/instalação que
        ainda dependa da chave global recebe 401 em vez de gravar no tenant
        `default`.
        """
        from app.core.config import settings

        monkeypatch.setattr(settings, "whatsapp_service_key", "secret-key-123")
        res = _post(client, {"X-GasFlow-Key": "secret-key-123"})
        assert res.status_code == 401


class TestSyncBatchLastInteraction:
    """last_interaction_at deve virar datetime real (SQLite rejeita string ISO).

    Regressão: string ISO passava direto ao ORM e derrubava o INSERT com
    TypeError — o contato era descartado do lote em silêncio (errors:1).
    """

    def test_iso_timestamp_is_parsed_and_syncs(self, client, accounts):
        res = _post(
            client,
            _svc(ACC_A, KEY_A),
            [
                {
                    "telefone": "11990000001",
                    "nome": "Com Timestamp",
                    "last_interaction_at": "2026-09-05T10:00:00",
                }
            ],
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["errors"] == 0
        assert body["results"][0]["action"] in ("created", "updated", "unchanged")

    def test_tz_aware_timestamp_is_accepted(self, client, accounts):
        res = _post(
            client,
            _svc(ACC_A, KEY_A),
            [
                {
                    "telefone": "11990000002",
                    "nome": "Com TZ",
                    "last_interaction_at": "2026-09-05T10:00:00Z",
                }
            ],
        )
        assert res.status_code == 200, res.text
        assert res.json()["errors"] == 0

    def test_malformed_timestamp_dropped_but_contact_syncs(self, client, accounts):
        """Valor inválido é descartado (sem 422, sem erro no item)."""
        res = _post(
            client,
            _svc(ACC_A, KEY_A),
            [
                {
                    "telefone": "11990000003",
                    "nome": "Timestamp Ruim",
                    "last_interaction_at": "not-a-date",
                }
            ],
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["errors"] == 0
        assert body["results"][0]["action"] in ("created", "updated", "unchanged")
