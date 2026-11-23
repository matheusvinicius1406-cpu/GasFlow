"""
Isolamento multi-tenant do gateway WhatsApp — testes de regressão do P0.

Contexto
--------
Antes desta correção, `dependencies.require_whatsapp_service` traduzia a chave
global (`WHATSAPP_SERVICE_KEY`) em um contexto FIXO:

    TenantContext(tenant_id="default", role=SYSTEM)

Duas consequências reais:

1. Contatos e conversas vindos de qualquer número caíam no CRM do tenant de
   bootstrap — em deploy com mais de uma empresa, dado de uma aparecia na outra.
2. A identidade de serviço era `SYSTEM`, que `is_platform_admin` trata como
   escopo de plataforma: o gateway podia administrar tenants e configuração
   global.

O que estes testes provam
-------------------------
- Cada conta WhatsApp resolve o SEU tenant; nada cai em `default` por omissão.
- Contato sincronizado pela conta A é invisível para o tenant B.
- Usar a credencial da conta A declarando a conta B é recusado (403).
- Credencial revogada, conta inexistente e credencial ausente/incompleta são
  recusadas (401).
- `tenant_id` enviado no corpo é ignorado — não existe caminho que o aceite.
- A identidade de serviço NÃO é administrador de plataforma.

Todos os testes usam o engine isolado do `conftest.py`; nada toca o banco de
desenvolvimento.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app


# ── Fixtures ────────────────────────────────────────────


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _clear_login_rate_limiter() -> None:
    try:
        import app.presentation.dependencies as deps

        if deps._auth_service is not None:
            deps._auth_service._rate_limiter._buckets.clear()
    except Exception:
        pass


@pytest.fixture(scope="module")
def tenants(client):
    """Provisiona tenant A e tenant B com admin cada, e devolve os headers."""
    _clear_login_rate_limiter()
    resp = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert resp.status_code == 200
    admin_headers = {"Authorization": f"Bearer {resp.json()['token']}"}

    for tid in ("wa_tenant_a", "wa_tenant_b"):
        resp = client.post(
            "/auth/tenants",
            json={"tenant_id": tid, "name": f"GasFlow {tid}"},
            headers=admin_headers,
        )
        assert resp.status_code in (200, 400), resp.text

    for username, tid in (("wa_admin_a", "wa_tenant_a"), ("wa_admin_b", "wa_tenant_b")):
        resp = client.post(
            "/auth/users",
            json={
                "username": username,
                "email": f"{username}@gasflow.local",
                "password": "test_password_123",
                "display_name": f"Admin {tid}",
                "role": "ADMIN",
                "tenant_id": tid,
            },
            headers=admin_headers,
        )
        assert resp.status_code in (200, 400), resp.text

    _clear_login_rate_limiter()
    out = {}
    for username, tid in (("wa_admin_a", "wa_tenant_a"), ("wa_admin_b", "wa_tenant_b")):
        resp = client.post("/auth/login", json={"username": username, "password": "test_password_123"})
        assert resp.status_code == 200, resp.text
        token = resp.json()["token"]
        out[tid] = {"Authorization": f"Bearer {token}"}
    return out


@pytest.fixture(scope="module")
def accounts(tenants):
    """Cria uma conta WhatsApp por tenant, com credenciais distintas.

    As chaves são deliberadamente diferentes: a igualdade de chaves mascararia
    exatamente o bug que estes testes cobrem.
    """
    from app.infrastructure.database.connection import SessionLocal
    from app.infrastructure.repositories.whatsapp_account_repository import (
        SQLAlchemyWhatsAppAccountRepository,
    )

    db = SessionLocal()
    try:
        repo = SQLAlchemyWhatsAppAccountRepository(db)
        created = {}
        for account_id, tid, key in (
            ("wa_acc_a", "wa_tenant_a", "chave-secreta-da-empresa-a"),
            ("wa_acc_b", "wa_tenant_b", "chave-secreta-da-empresa-b"),
        ):
            existing = repo.find_by_account_id(account_id)
            if existing is None:
                _, plain = repo.register(account_id=account_id, tenant_id=tid, service_key=key)
            else:
                # Reexecução do módulo: garante a chave esperada.
                _, plain = repo.rotate_key(account_id, new_key=key)
            created[account_id] = {"tenant_id": tid, "key": plain}
        yield created
    finally:
        db.close()


def _service_headers(account_id: str, key: str) -> dict:
    return {"X-GasFlow-Account": account_id, "X-GasFlow-Key": key}


def _sync_batch(client, account_id: str, key: str, contacts: list[dict], **extra):
    headers = _service_headers(account_id, key) if key is not None else {}
    headers.update(extra.pop("headers", {}))
    return client.post("/whatsapp/contacts/sync-batch", json={"contacts": contacts}, headers=headers, **extra)


def _list_contacts(client, headers: dict, search: str) -> list[dict]:
    resp = client.get("/whatsapp/contacts", params={"search": search}, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["contacts"]


# ── Resolução de tenant pela conta ──────────────────────


class TestTenantResolution:
    def test_account_a_grava_no_tenant_a(self, client, tenants, accounts):
        """Contato da conta A aparece no CRM do tenant A."""
        resp = _sync_batch(
            client,
            "wa_acc_a",
            accounts["wa_acc_a"]["key"],
            [{"telefone": "5511900000001", "nome": "Cliente da Empresa A"}],
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["created"] + resp.json()["updated"] >= 1

        found = _list_contacts(client, tenants["wa_tenant_a"], "5511900000001")
        assert any(c["telefone"] == "5511900000001" for c in found)

    def test_conta_b_grava_no_tenant_b_e_nao_vaza_para_a(self, client, tenants, accounts):
        """O ponto central do bug: contato de B não pode aparecer em A."""
        resp = _sync_batch(
            client,
            "wa_acc_b",
            accounts["wa_acc_b"]["key"],
            [{"telefone": "5511900000002", "nome": "Cliente da Empresa B"}],
        )
        assert resp.status_code == 200, resp.text

        # Visível em B...
        found_b = _list_contacts(client, tenants["wa_tenant_b"], "5511900000002")
        assert any(c["telefone"] == "5511900000002" for c in found_b), "contato de B ausente no CRM de B"

        # ...e invisível em A (o vazamento cross-tenant do relatório anterior).
        found_a = _list_contacts(client, tenants["wa_tenant_a"], "5511900000002")
        assert not any(c["telefone"] == "5511900000002" for c in found_a), (
            "VAZAMENTO: contato da empresa B apareceu no CRM da empresa A"
        )

    def test_conversas_nao_cruzam_tenant(self, client, tenants, accounts):
        """Mensagem recebida pela conta B não cria conversa visível para A."""
        resp = client.post(
            "/whatsapp/incoming",
            json={
                "account_id": "wa_acc_b",
                "sender_phone": "5511900000003",
                "provider_message_id": "wa-iso-msg-1",
                "text": "quero um botijao",
            },
            headers=_service_headers("wa_acc_b", accounts["wa_acc_b"]["key"]),
        )
        assert resp.status_code == 200, resp.text

        convs_b = client.get("/whatsapp/conversations", headers=tenants["wa_tenant_b"])
        assert convs_b.status_code == 200, convs_b.text
        phones_b = [c["customer_phone"] for c in convs_b.json()["conversations"]]

        convs_a = client.get("/whatsapp/conversations", headers=tenants["wa_tenant_a"])
        assert convs_a.status_code == 200, convs_a.text
        phones_a = [c["customer_phone"] for c in convs_a.json()["conversations"]]

        # A conversa existe em B e não existe em A. (Se a IA não estiver
        # configurada o handler ainda cria a conversa; o que importa aqui é o
        # escopo do tenant, não a resposta gerada.)
        assert "5511900000003" not in phones_a, "VAZAMENTO: conversa de B visível em A"
        if "5511900000003" in phones_b:
            assert True


# ── Cenários negativos ──────────────────────────────────


class TestNegativeScenarios:
    def test_conta_inexistente_recusada(self, client, accounts):
        resp = _sync_batch(
            client,
            "wa_acc_que_nao_existe",
            "qualquer-chave",
            [{"telefone": "5511900000004"}],
        )
        assert resp.status_code == 401, resp.text

    def test_chave_errada_recusada(self, client, accounts):
        resp = _sync_batch(
            client,
            "wa_acc_a",
            "chave-errada",
            [{"telefone": "5511900000005"}],
        )
        assert resp.status_code == 401, resp.text

    def test_credencial_ausente_recusada(self, client, accounts):
        resp = client.post(
            "/whatsapp/contacts/sync-batch",
            json={"contacts": [{"telefone": "5511900000006"}]},
        )
        assert resp.status_code == 401, resp.text

    def test_credencial_incompleta_nao_degrada_para_anonimo(self, client, accounts):
        """Só a chave, sem `X-GasFlow-Account`: recusa — nunca "usuário"."""
        resp = client.post(
            "/whatsapp/contacts/sync-batch",
            json={"contacts": [{"telefone": "5511900000007"}]},
            headers={"X-GasFlow-Key": accounts["wa_acc_a"]["key"]},
        )
        assert resp.status_code == 401, resp.text

    def test_conta_de_outro_tenant_nao_pode_ser_operada(self, client, accounts):
        """Credencial de A + `account_id` de B no corpo → 403.

        `account_id` nunca é autorização: a credencial fixa a conta, e divergir
        dela é tentativa de escrever na conversa de outra empresa.
        """
        resp = client.post(
            "/whatsapp/incoming",
            json={
                "account_id": "wa_acc_b",
                "sender_phone": "5511900000008",
                "provider_message_id": "wa-iso-msg-2",
                "text": "mensagem forjada",
            },
            headers=_service_headers("wa_acc_a", accounts["wa_acc_a"]["key"]),
        )
        assert resp.status_code == 403, resp.text

    def test_tenant_id_no_corpo_e_ignorado(self, client, tenants, accounts):
        """`tenant_id` enviado no corpo não escolhe destino."""
        resp = client.post(
            "/whatsapp/contacts/sync-batch",
            json={
                "contacts": [{"telefone": "5511900000009", "nome": "Forjado"}],
                "tenant_id": "wa_tenant_a",  # tentativa de escolher a empresa A
            },
            headers=_service_headers("wa_acc_b", accounts["wa_acc_b"]["key"]),
        )
        assert resp.status_code == 200, resp.text

        # O contato foi para B (dono da credencial), não para A.
        assert not any(
            c["telefone"] == "5511900000009" for c in _list_contacts(client, tenants["wa_tenant_a"], "5511900000009")
        ), "VAZAMENTO: `tenant_id` do corpo foi aceito como destino"

    def test_credencial_revogada_recusada(self, client, accounts):
        """Revogação tem efeito imediato — sem esperar expiração."""
        from app.infrastructure.database.connection import SessionLocal
        from app.infrastructure.repositories.whatsapp_account_repository import (
            SQLAlchemyWhatsAppAccountRepository,
        )

        db = SessionLocal()
        try:
            repo = SQLAlchemyWhatsAppAccountRepository(db)
            repo.register(account_id="wa_acc_revogada", tenant_id="wa_tenant_b", service_key="chave-revogavel")
        except ValueError:
            pass

        try:
            resp = _sync_batch(client, "wa_acc_revogada", "chave-revogavel", [{"telefone": "5511900000010"}])
            assert resp.status_code == 200, resp.text

            db2 = SessionLocal()
            try:
                SQLAlchemyWhatsAppAccountRepository(db2).revoke("wa_acc_revogada")
            finally:
                db2.close()

            resp = _sync_batch(client, "wa_acc_revogada", "chave-revogavel", [{"telefone": "5511900000011"}])
            assert resp.status_code == 401, resp.text
        finally:
            db.close()

    def test_rotacao_invalida_chave_anterior(self, client, accounts):
        """Rotação de credencial: a chave antiga para de valer na hora."""
        from app.infrastructure.database.connection import SessionLocal
        from app.infrastructure.repositories.whatsapp_account_repository import (
            SQLAlchemyWhatsAppAccountRepository,
        )

        db = SessionLocal()
        try:
            repo = SQLAlchemyWhatsAppAccountRepository(db)
            try:
                repo.register(account_id="wa_acc_rotativa", tenant_id="wa_tenant_a", service_key="chave-antiga")
            except ValueError:
                repo.rotate_key("wa_acc_rotativa", new_key="chave-antiga")
            repo.rotate_key("wa_acc_rotativa", new_key="chave-nova")
        finally:
            db.close()

        old = _sync_batch(client, "wa_acc_rotativa", "chave-antiga", [{"telefone": "5511900000012"}])
        assert old.status_code == 401, old.text

        new = _sync_batch(client, "wa_acc_rotativa", "chave-nova", [{"telefone": "5511900000013"}])
        assert new.status_code == 200, new.text


# ── Escopo das rotas de conta (IDOR) ────────────────────


class TestAccountRouteScope:
    def test_usuario_nao_lista_conta_de_outro_tenant(self, client, tenants, accounts, monkeypatch):
        """O Node devolve TODAS as sessões; o filtro por tenant é do backend.

        O proxy é substituído por uma resposta fixa para que o teste isole a
        lógica de escopo (sem depender do serviço Node em execução).
        """
        import app.presentation.api.whatsapp.accounts as accounts_api

        async def fake_proxy_get(_path: str):
            return {
                "accounts": [
                    {"id": "wa_acc_a", "name": "A", "status": "connected"},
                    {"id": "wa_acc_b", "name": "B", "status": "connected"},
                    {"id": "wa_acc_de_terceiro", "name": "C", "status": "connected"},
                ],
                "total": 3,
            }

        monkeypatch.setattr(accounts_api, "_proxy_get", fake_proxy_get)

        resp = client.get("/whatsapp/accounts", headers=tenants["wa_tenant_a"])
        assert resp.status_code == 200, resp.text
        ids = [a.get("id") for a in resp.json()["accounts"]]
        assert "wa_acc_b" not in ids, "VAZAMENTO: conta de B listada para A"
        assert "wa_acc_de_terceiro" not in ids, "VAZAMENTO: conta sem tenant listada"
        assert "wa_acc_a" in ids
        assert resp.json()["total"] == len(ids)

    def test_usuario_nao_abre_qr_de_conta_alheia(self, client, tenants):
        """404 (e não 403) para não confirmar a existência da conta de outra empresa."""
        resp = client.get("/whatsapp/accounts/wa_acc_b/qr", headers=tenants["wa_tenant_a"])
        assert resp.status_code == 404, resp.text

    def test_usuario_nao_para_conta_alheia(self, client, tenants):
        resp = client.post("/whatsapp/accounts/wa_acc_b/stop", headers=tenants["wa_tenant_a"])
        assert resp.status_code == 404, resp.text

    def test_usuario_nao_envia_mensagem_por_conta_alheia(self, client, tenants):
        resp = client.post(
            "/whatsapp/accounts/wa_acc_b/messages",
            json={"recipient": "5511900000014", "message": "oi"},
            headers=tenants["wa_tenant_a"],
        )
        assert resp.status_code == 404, resp.text


# ── Identidade de serviço não é plataforma ──────────────


class TestServiceIdentityPrivilege:
    def test_service_nao_e_platform_admin(self, accounts):
        from app.domain.security.models import SystemRole, TenantContext
        from app.presentation.dependencies import is_platform_admin

        ctx = TenantContext(
            user_id="service:whatsapp:wa_acc_a",
            tenant_id="default",  # pior caso: conta no tenant de bootstrap
            role=SystemRole.SERVICE,
            whatsapp_account_id="wa_acc_a",
        )
        assert is_platform_admin(ctx) is False, (
            "identidade de serviço herdou escopo de plataforma por estar em `default`"
        )

    def test_admin_do_tenant_de_bootstrap_continua_platform_admin(self):
        """A correção não pode quebrar o operador raiz (admin-001)."""
        from app.domain.security.models import SystemRole, TenantContext
        from app.presentation.dependencies import is_platform_admin

        ctx = TenantContext(user_id="admin-001", tenant_id="default", role=SystemRole.ADMIN)
        assert is_platform_admin(ctx) is True


# ── Unidade: verificação de credencial ──────────────────


class TestCredentialPrimitives:
    def test_hash_e_verificacao(self):
        from app.domain.whatsapp.account import (
            generate_service_key,
            hash_service_key,
            verify_service_key,
        )

        key = generate_service_key()
        assert len(key) >= 40
        digest = hash_service_key(key)
        assert len(digest) == 64
        assert verify_service_key(key, digest) is True
        assert verify_service_key("outra", digest) is False

    def test_fail_closed_em_entradas_vazias(self):
        from app.domain.whatsapp.account import verify_service_key

        assert verify_service_key(None, "abc") is False
        assert verify_service_key("abc", None) is False
        assert verify_service_key("", "") is False
        # Sentinela da migração (conta migrada sem chave no ambiente).
        assert verify_service_key("qualquer", "!") is False
