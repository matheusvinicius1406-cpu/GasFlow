"""CRM completo (P1 §9) — endereços alternativos, tags, VIP e preço por segmento.

Cobre as quatro lacunas apontadas na auditoria e as garantias que as cercam:

- isolamento por tenant em todas as operações (inclusive cross-tenant por id);
- endereço principal único, com promoção automática ao desativar o principal;
- tags manuais com unicidade case-insensitive por empresa;
- VIP com histórico append-only;
- preço por segmento SEM herança (preço de restaurante não vale para residência)
  e congelado no item do pedido.

Observação: o `codigo` do cliente é gerado pelo servidor (`proximo_codigo()`),
não vem no corpo da requisição — os testes usam o valor devolvido na criação.
"""

import itertools

import pytest
from fastapi.testclient import TestClient

from app.main import app


_seq = itertools.count(1)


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
    _clear_login_rate_limiter()
    resp = client.post("/auth/login", json={"username": "admin", "password": "test_password_123"})
    assert resp.status_code == 200
    admin_headers = {"Authorization": f"Bearer {resp.json()['token']}"}

    for tid in ("crm_tenant_a", "crm_tenant_b"):
        client.post(
            "/auth/tenants",
            json={"tenant_id": tid, "name": f"CRM {tid}"},
            headers=admin_headers,
        )

    for username, tid in (("crm_admin_a", "crm_tenant_a"), ("crm_admin_b", "crm_tenant_b")):
        client.post(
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

    _clear_login_rate_limiter()
    out = {}
    for username, tid in (("crm_admin_a", "crm_tenant_a"), ("crm_admin_b", "crm_tenant_b")):
        resp = client.post("/auth/login", json={"username": username, "password": "test_password_123"})
        assert resp.status_code == 200, resp.text
        out[tid] = {"Authorization": f"Bearer {resp.json()['token']}"}
    return out


def _create_client(client, headers, tipo: str = "CONSUMER") -> str:
    """Cria um cliente e devolve o `codigo` gerado pelo servidor."""
    n = next(_seq)
    resp = client.post(
        "/clients/",
        json={
            "nome": f"Cliente CRM {n}",
            # Telefone único: o cadastro rejeita duplicidade por tenant.
            "telefone": f"55119{n:08d}",
            "rua": "Rua Principal",
            "numero": "100",
            "bairro": "Centro",
            "tipo": tipo,
        },
        headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["codigo"]


# ── Endereços alternativos (§9.1) ───────────────────────


class TestAlternativeAddresses:
    def test_criar_varios_enderecos_com_um_principal(self, client, tenants):
        h = tenants["crm_tenant_a"]
        codigo = _create_client(client, h)

        first = client.post(
            f"/crm/clients/{codigo}/addresses",
            json={"label": "Casa", "rua": "Rua A", "numero": "10", "bairro": "Centro"},
            headers=h,
        )
        assert first.status_code == 201, first.text
        # Primeiro endereço vira principal automaticamente.
        assert first.json()["is_primary"] is True

        second = client.post(
            f"/crm/clients/{codigo}/addresses",
            json={"label": "Portão 2", "rua": "Rua A", "numero": "10", "bairro": "Centro"},
            headers=h,
        )
        assert second.status_code == 201
        assert second.json()["is_primary"] is False

        listed = client.get(f"/crm/clients/{codigo}/addresses", headers=h)
        assert listed.status_code == 200
        # O backfill da migração já criou o principal a partir de `clients`;
        # no banco de teste (create_all, sem migração) só existem os 2 criados.
        assert listed.json()["total"] == 2
        assert sum(1 for a in listed.json()["addresses"] if a["is_primary"]) == 1

    def test_trocar_principal_rebaixa_o_anterior(self, client, tenants):
        h = tenants["crm_tenant_a"]
        codigo = _create_client(client, h)
        client.post(
            f"/crm/clients/{codigo}/addresses",
            json={"rua": "Rua 1", "numero": "1", "bairro": "B1"},
            headers=h,
        )
        b = client.post(
            f"/crm/clients/{codigo}/addresses",
            json={"rua": "Rua 2", "numero": "2", "bairro": "B2"},
            headers=h,
        ).json()

        resp = client.post(f"/crm/clients/{codigo}/addresses/{b['id']}/primary", headers=h)
        assert resp.status_code == 200
        assert resp.json()["is_primary"] is True

        listed = client.get(f"/crm/clients/{codigo}/addresses", headers=h).json()["addresses"]
        primary = [a for a in listed if a["is_primary"]]
        assert len(primary) == 1
        assert primary[0]["id"] == b["id"]

    def test_desativar_principal_promove_o_proximo(self, client, tenants):
        h = tenants["crm_tenant_a"]
        codigo = _create_client(client, h)
        first = client.post(
            f"/crm/clients/{codigo}/addresses",
            json={"rua": "Rua X", "numero": "1", "bairro": "B"},
            headers=h,
        ).json()
        client.post(
            f"/crm/clients/{codigo}/addresses",
            json={"rua": "Rua Y", "numero": "2", "bairro": "B"},
            headers=h,
        )

        resp = client.delete(f"/crm/clients/{codigo}/addresses/{first['id']}", headers=h)
        assert resp.status_code == 200

        listed = client.get(f"/crm/clients/{codigo}/addresses", headers=h).json()["addresses"]
        assert len(listed) == 1
        assert listed[0]["is_primary"] is True, "sem principal, o próximo ativo deveria ser promovido"

    def test_endereco_de_outro_tenant_nao_e_acessivel(self, client, tenants):
        ha = tenants["crm_tenant_a"]
        hb = tenants["crm_tenant_b"]
        codigo_a = _create_client(client, ha)
        codigo_b = _create_client(client, hb)
        addr = client.post(
            f"/crm/clients/{codigo_a}/addresses",
            json={"rua": "Sigilosa", "numero": "9", "bairro": "X"},
            headers=ha,
        ).json()

        # Tenant B não enxerga o cliente A...
        assert client.get(f"/crm/clients/{codigo_a}/addresses", headers=hb).status_code == 404
        # ...nem edita/apaga o endereço dele por id.
        assert (
            client.patch(
                f"/crm/clients/{codigo_b}/addresses/{addr['id']}",
                json={"rua": "Invadida"},
                headers=hb,
            ).status_code
            == 404
        )
        assert client.delete(f"/crm/clients/{codigo_b}/addresses/{addr['id']}", headers=hb).status_code == 404


# ── Tags manuais (§9.2) ─────────────────────────────────


class TestTags:
    def test_criar_e_listar(self, client, tenants):
        h = tenants["crm_tenant_a"]
        nome = f"Cobra na entrega {next(_seq)}"
        resp = client.post("/crm/tags", json={"nome": nome, "cor": "#ff0000"}, headers=h)
        assert resp.status_code == 201, resp.text
        assert resp.json()["nome"] == nome

        listed = client.get("/crm/tags", headers=h)
        assert listed.status_code == 200
        assert any(t["nome"] == nome for t in listed.json()["tags"])

    def test_duplicidade_case_insensitive_na_mesma_empresa(self, client, tenants):
        h = tenants["crm_tenant_a"]
        nome = f"Porteiro {next(_seq)}"
        assert client.post("/crm/tags", json={"nome": nome}, headers=h).status_code == 201
        dup = client.post("/crm/tags", json={"nome": f"  {nome.upper()} "}, headers=h)
        assert dup.status_code == 409, dup.text

    def test_mesmo_nome_em_empresas_diferentes_e_permitido(self, client, tenants):
        nome = f"Porteiro {next(_seq)}"
        assert client.post("/crm/tags", json={"nome": nome}, headers=tenants["crm_tenant_a"]).status_code == 201
        resp = client.post("/crm/tags", json={"nome": nome}, headers=tenants["crm_tenant_b"])
        assert resp.status_code == 201, resp.text

    def test_atribuir_e_pesquisar_clientes_por_tag(self, client, tenants):
        h = tenants["crm_tenant_a"]
        codigo_1 = _create_client(client, h)
        codigo_2 = _create_client(client, h)
        tag = client.post("/crm/tags", json={"nome": f"Atacado {next(_seq)}"}, headers=h).json()

        assert client.put(f"/crm/clients/{codigo_1}/tags/{tag['id']}", headers=h).status_code == 200
        # Idempotente: reatribuir não duplica nem falha.
        assert client.put(f"/crm/clients/{codigo_1}/tags/{tag['id']}", headers=h).status_code == 200

        of_client = client.get(f"/crm/clients/{codigo_1}/tags", headers=h).json()["tags"]
        assert len(of_client) == 1

        by_tag = client.get(f"/crm/tags/{tag['id']}/clients", headers=h)
        assert by_tag.status_code == 200
        codigos = [c["codigo"] for c in by_tag.json()["clients"]]
        assert codigos == [codigo_1]
        assert codigo_2 not in codigos

        assert client.delete(f"/crm/clients/{codigo_1}/tags/{tag['id']}", headers=h).status_code == 200
        assert client.get(f"/crm/tags/{tag['id']}/clients", headers=h).json()["total"] == 0

    def test_tag_arquivada_nao_pode_ser_atribuida(self, client, tenants):
        h = tenants["crm_tenant_a"]
        codigo = _create_client(client, h)
        tag = client.post("/crm/tags", json={"nome": f"Temporária {next(_seq)}"}, headers=h).json()
        assert client.post(f"/crm/tags/{tag['id']}/archive", headers=h).status_code == 200
        assert client.put(f"/crm/clients/{codigo}/tags/{tag['id']}", headers=h).status_code == 404

    def test_tag_de_outro_tenant_nao_aparece(self, client, tenants):
        tag_b = client.post("/crm/tags", json={"nome": f"Só da B {next(_seq)}"}, headers=tenants["crm_tenant_b"]).json()
        tags_a = client.get("/crm/tags", headers=tenants["crm_tenant_a"]).json()["tags"]
        assert all(t["id"] != tag_b["id"] for t in tags_a)


# ── VIP (§9.3) ──────────────────────────────────────────


class TestVip:
    def test_marcar_e_desmarcar_gera_historico(self, client, tenants):
        h = tenants["crm_tenant_a"]
        codigo = _create_client(client, h)

        resp = client.put(f"/crm/clients/{codigo}/vip", json={"is_vip": True, "note": "Contrato anual"}, headers=h)
        assert resp.status_code == 200, resp.text
        assert resp.json()["is_vip"] is True
        assert resp.json()["vip_since"] is not None

        resp = client.put(f"/crm/clients/{codigo}/vip", json={"is_vip": False}, headers=h)
        assert resp.json()["is_vip"] is False
        assert resp.json()["vip_since"] is None

        detail = client.get(f"/crm/clients/{codigo}/vip", headers=h).json()
        assert detail["is_vip"] is False
        assert len(detail["history"]) == 2
        assert detail["history"][0]["para_vip"] is False
        assert detail["history"][1]["para_vip"] is True

    def test_alteracao_sem_mudanca_nao_polui_historico(self, client, tenants):
        h = tenants["crm_tenant_a"]
        codigo = _create_client(client, h)
        client.put(f"/crm/clients/{codigo}/vip", json={"is_vip": True}, headers=h)
        client.put(f"/crm/clients/{codigo}/vip", json={"is_vip": True, "note": "só anotação"}, headers=h)
        detail = client.get(f"/crm/clients/{codigo}/vip", headers=h).json()
        assert len(detail["history"]) == 1
        assert detail["vip_note"] == "só anotação"

    def test_vip_isolado_por_tenant(self, client, tenants):
        codigo = _create_client(client, tenants["crm_tenant_a"])
        resp = client.get(f"/crm/clients/{codigo}/vip", headers=tenants["crm_tenant_b"])
        assert resp.status_code == 404


# ── Preço por segmento (§9.4) ───────────────────────────


class TestSegmentPrices:
    def test_sem_heranca_entre_segmentos(self, client, tenants):
        h = tenants["crm_tenant_a"]
        produto = f"GAS13-{next(_seq)}"
        resp = client.put(
            "/crm/segment-prices",
            json={"product_codigo": produto, "segmento": "RESTAURANT", "preco": 95.0},
            headers=h,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["segmento"] == "RESTAURANT"

        listed = client.get("/crm/segment-prices", params={"product_codigo": produto}, headers=h)
        assert listed.status_code == 200
        segments = [p["segmento"] for p in listed.json()["prices"]]
        assert segments == ["RESTAURANT"], "preço de restaurante não pode aparecer em outro segmento"

    def test_upsert_atualiza_em_vez_de_duplicar(self, client, tenants):
        h = tenants["crm_tenant_a"]
        produto = f"GAS45-{next(_seq)}"
        client.put(
            "/crm/segment-prices",
            json={"product_codigo": produto, "segmento": "SCHOOL", "preco": 300.0},
            headers=h,
        )
        client.put(
            "/crm/segment-prices",
            json={"product_codigo": produto, "segmento": "SCHOOL", "preco": 280.0},
            headers=h,
        )
        prices = client.get("/crm/segment-prices", params={"product_codigo": produto}, headers=h).json()["prices"]
        assert len(prices) == 1
        assert prices[0]["preco"] == 280.0

    def test_preco_negativo_recusado(self, client, tenants):
        resp = client.put(
            "/crm/segment-prices",
            json={"product_codigo": "X", "segmento": "CONSUMER", "preco": -1},
            headers=tenants["crm_tenant_a"],
        )
        assert resp.status_code == 422

    def test_remover_preco_volta_ao_padrao(self, client, tenants):
        h = tenants["crm_tenant_a"]
        produto = f"AGUA20-{next(_seq)}"
        client.put(
            "/crm/segment-prices",
            json={"product_codigo": produto, "segmento": "COMPANY", "preco": 12.0},
            headers=h,
        )
        assert client.delete(f"/crm/segment-prices/{produto}/COMPANY", headers=h).status_code == 200
        assert client.delete(f"/crm/segment-prices/{produto}/COMPANY", headers=h).status_code == 404

    def test_preco_isolado_por_tenant(self, client, tenants):
        produto = f"SO-B-{next(_seq)}"
        client.put(
            "/crm/segment-prices",
            json={"product_codigo": produto, "segmento": "RESTAURANT", "preco": 50.0},
            headers=tenants["crm_tenant_b"],
        )
        prices_a = client.get("/crm/segment-prices", headers=tenants["crm_tenant_a"]).json()["prices"]
        assert all(p["product_codigo"] != produto for p in prices_a)


# ── Resolução de preço no pedido (unidade) ──────────────


class _FakeProduct:
    def __init__(self, codigo="GAS13", preco=100.0):
        self.codigo = codigo
        self.preco = preco
        self.nome = "Gás 13kg"
        self.ativo = True
        self.estoque = 100


class _FakePricing:
    def __init__(self, table):
        self.table = table

    def price_for(self, product_codigo, segmento):
        return self.table.get((product_codigo, (segmento or "").upper()))


class TestOrderPriceResolution:
    def _use_case(self, pricing):
        from app.application.order.use_cases import CreateOrderUseCase

        return CreateOrderUseCase(
            order_repo=None,
            order_item_repo=None,
            client_repo=None,
            product_repo=None,
            inventory_repo=None,
            pricing_repo=pricing,
        )

    def test_usa_preco_do_segmento_quando_existe(self):
        uc = self._use_case(_FakePricing({("GAS13", "RESTAURANT"): 95.0}))
        assert uc._unit_price(_FakeProduct(), "RESTAURANT") == 95.0

    def test_usa_preco_padrao_quando_segmento_nao_tem_preco(self):
        uc = self._use_case(_FakePricing({("GAS13", "RESTAURANT"): 95.0}))
        # Residência não herda o preço de restaurante.
        assert uc._unit_price(_FakeProduct(preco=100.0), "CONSUMER") == 100.0

    def test_sem_pricing_repo_mantem_comportamento_antigo(self):
        uc = self._use_case(None)
        assert uc._unit_price(_FakeProduct(preco=100.0), "RESTAURANT") == 100.0

    def test_cliente_sem_tipo_usa_preco_padrao(self):
        uc = self._use_case(_FakePricing({("GAS13", "RESTAURANT"): 95.0}))
        assert uc._unit_price(_FakeProduct(preco=100.0), None) == 100.0
