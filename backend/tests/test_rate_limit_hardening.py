"""Hardening de segurança do rate limit e dos docs públicos.

- Chave do bucket: hash do Bearer token (nunca token cru em chave de Redis
  nem em log).
- IP vem de `app.core.client_ip`: header de IP só é aceito quando o peer é
  um proxy autorizado. `X-Forwarded-For` NÃO é lido em nenhuma hipótese —
  aceitar cadeia vinda de fora é entregar o bucket ao cliente.
- Chave com namespace (ambiente + política + grupo): `/auth/me` não consome
  o orçamento de `/auth/login`.
- Swagger/ReDoc/OpenAPI: ligados fora de produção, desligados com
  ENVIRONMENT=production, e DOCS_ENABLED é autoridade em ambos os lados.
"""

import os

from starlette.requests import Request

from app.core.config import env_flag, settings
import app.core.rate_limit as rate_limit
from app.core.rate_limit import (
    FAIL_CLOSED_POLICIES,
    _bucket_key,
    _client_id,
    _consume,
    _resolve_policy,
)


def _req(headers=None, client=("10.0.0.1", 40000), path="/clients") -> Request:
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": client,
        "server": ("testserver", 80),
        "scheme": "http",
    }
    return Request(scope)


class TestChaveDoBucket:
    def test_token_nunca_fica_cru_na_chave(self):
        token = "hf_" + "x" * 34
        chave = _client_id(_req({"Authorization": f"Bearer {token}"}))
        assert token not in chave
        assert token[:10] not in chave
        assert chave.startswith("tok:")

    def test_mesmo_token_mesmo_bucket_tokens_diferentes_buckets_diferentes(self):
        def chave(token: str) -> str:
            return _client_id(_req({"Authorization": f"Bearer {token}"}))

        assert chave("token-aaa") == chave("token-aaa")
        assert chave("token-aaa") != chave("token-bbb")

    def test_sem_token_usa_ip(self):
        assert _client_id(_req()) == "10.0.0.1"
        assert _client_id(_req(client=None)) == "unknown"

    def test_xff_ignorado_por_padrao(self):
        # Atacante escolheria o IP e fugiria do rate limit.
        req = _req({"X-Forwarded-For": "9.9.9.9"})
        assert settings.rate_limit_trust_proxy is False
        assert _client_id(req) == "10.0.0.1"

    def test_xff_nunca_e_lido_mesmo_com_a_flag_antiga(self, monkeypatch):
        # A flag RATE_LIMIT_TRUST_PROXY não existe mais como caminho de IP:
        # quem decide é o CIDR do peer, não um booleano que confia em todos.
        monkeypatch.setattr(settings, "rate_limit_trust_proxy", True, raising=False)
        req = _req({"X-Forwarded-For": "9.9.9.9, 8.8.8.8"})
        assert _client_id(req) == "10.0.0.1"

    def test_header_proprio_honrado_so_com_proxy_autorizado(self, monkeypatch):
        monkeypatch.setenv("CLIENT_IP_TRUSTED_PROXIES", "10.0.0.1/32")
        req = _req({"X-GasFlow-Client-IP": "9.9.9.9"})
        assert _client_id(req) == "9.9.9.9"

    def test_header_proprio_ignorado_de_peer_fora_do_cidr(self, monkeypatch):
        monkeypatch.setenv("CLIENT_IP_TRUSTED_PROXIES", "172.21.0.0/16")
        req = _req({"X-GasFlow-Client-IP": "9.9.9.9"})
        assert _client_id(req) == "10.0.0.1"


class TestPoliticaEGrupo:
    """Sem grupo, endpoints da mesma família dividem o mesmo balde."""

    def test_login_tem_orcamento_proprio(self):
        nome, grupo, limite, janela = _resolve_policy("/auth/login")
        assert (nome, grupo, limite, janela) == ("login", "auth/login", 5, 300)

    def test_me_nao_consome_o_bucket_de_login(self):
        nome, grupo, _, _ = _resolve_policy("/auth/me")
        assert nome == "read"
        assert grupo != "auth/login"
        assert _bucket_key(*_resolve_policy("/auth/me")[:2], "10.0.0.1") != _bucket_key(
            *_resolve_policy("/auth/login")[:2], "10.0.0.1"
        )

    def test_chave_tem_namespace_de_ambiente_politica_e_grupo(self):
        chave = _bucket_key("login", "auth/login", "10.0.0.1")
        assert chave == f"gasflow:{settings.environment}:login:auth/login:10.0.0.1"

    def test_login_falha_fechado(self):
        # Indisponibilidade do contador não pode virar login sem limite.
        assert "login" in FAIL_CLOSED_POLICIES

    def test_politicas_publicas_e_integracao_tem_politica_propria(self):
        casos = {
            "/public/orders": ("public_write", "public/orders"),
            "/public/contact": ("public_write", "public/contact"),
            "/public/contact/info": ("read", "public/contact/info"),
            "/public/referral/signup": ("public_write", "public/referral/signup"),
            "/public/referral/invite": ("read", "public/referral/invite"),
            "/public/orders/track": ("public_track", "public/orders/track"),
            "/public/orders/track-by-token": ("public_track", "public/orders/track"),
            "/public/tracking/abc": ("public_track", "public/tracking"),
            "/public/tracking/link": ("admin", "public/tracking/link"),
            "/integrations/import": ("integration_import", "integrations/import"),
            "/integrations": ("mutation", "integrations"),
            "/public/catalog/products": ("read", "public/catalog"),
        }
        for path, (politica, grupo) in casos.items():
            nome, g, limite, janela = _resolve_policy(path)
            assert nome == politica, path
            assert g == grupo, path
            assert limite > 0 and janela > 0

    def test_prefixos_api_normalizam_as_novas_rotas(self):
        for prefixo in ("/api", "/api/v1"):
            assert _resolve_policy(f"{prefixo}/public/orders")[:2] == ("public_write", "public/orders")
            assert _resolve_policy(f"{prefixo}/integrations/import")[:2] == (
                "integration_import",
                "integrations/import",
            )

    def test_categorias_sensiveis_falham_fechadas(self):
        for politica in ("login", "public_write", "public_track", "integration_import"):
            assert politica in FAIL_CLOSED_POLICIES
        assert "read" not in FAIL_CLOSED_POLICIES

    def test_bucket_publico_e_integracao_sao_distintos(self):
        chave_publica = _bucket_key(*_resolve_policy("/public/orders")[:2], "10.0.0.1")
        chave_import = _bucket_key(*_resolve_policy("/integrations/import")[:2], "10.0.0.1")
        assert chave_publica != chave_import


class TestIdentidadeIntegracao:
    """Agentes se autenticam por X-Integration-Token; o token nunca fica cru."""

    def _req_import(self, headers=None):
        return _req(headers, path="/integrations/import")

    def test_token_de_integracao_vira_hash_com_namespace(self):
        token = "agente-token-super-secreto-123"
        chave = _client_id(self._req_import({"X-Integration-Token": token}))
        assert chave.startswith("inttok:")
        assert token not in chave
        assert token[:10] not in chave

    def test_integracoes_diferentes_tem_buckets_diferentes(self):
        a = _client_id(self._req_import({"X-Integration-Token": "tok-a"}))
        b = _client_id(self._req_import({"X-Integration-Token": "tok-b"}))
        assert a != b
        assert a == _client_id(self._req_import({"X-Integration-Token": "tok-a"}))

    def test_mesmo_token_em_rota_comum_nao_troca_identidade(self):
        # Header de integração só é honrado em /integrations/import; em outra
        # rota, variar o header não muda o bucket.
        a = _client_id(_req({"X-Integration-Token": "tok-a"}))
        b = _client_id(_req({"X-Integration-Token": "tok-b"}))
        assert a == b == "10.0.0.1"

    def test_sem_token_de_integracao_cai_para_ip(self):
        assert _client_id(self._req_import()) == "10.0.0.1"

    def test_import_negado_quando_sem_contador(self, monkeypatch):
        def _boom(*_a, **_k):
            raise RuntimeError("sem contador")

        monkeypatch.setattr(rate_limit._limiter, "check", _boom)
        monkeypatch.setattr(rate_limit._fallback_limiter, "check", _boom)
        assert _consume("k", "integration_import", 120, 60) is None
        assert _consume("k", "public_write", 20, 60) is None
        assert _consume("k", "public_track", 30, 60) is None


class TestFalhaDoLimiter:
    """Falha de infraestrutura não pode virar desproteção silenciosa."""

    def test_login_cai_para_o_limiter_local(self, monkeypatch):
        def _boom(*_a, **_k):
            raise RuntimeError("redis down")

        monkeypatch.setattr(rate_limit._limiter, "check", _boom)

        resultado = _consume("k", "login", 5, 300)
        assert resultado is not None
        assert resultado[0] is True  # o balde local respondeu

    def test_login_nega_quando_nem_o_local_responde(self, monkeypatch):
        def _boom(*_a, **_k):
            raise RuntimeError("sem contador")

        monkeypatch.setattr(rate_limit._limiter, "check", _boom)
        monkeypatch.setattr(rate_limit._fallback_limiter, "check", _boom)

        assert _consume("k", "login", 5, 300) is None  # chamador responde 503

    def test_politica_nao_sensivel_cai_para_o_limiter_local(self, monkeypatch):
        def _boom(*_a, **_k):
            raise RuntimeError("redis down")

        monkeypatch.setattr(rate_limit._limiter, "check", _boom)
        monkeypatch.setattr(
            rate_limit, "_fallback_limiter", rate_limit.SlidingWindowRateLimiter()
        )

        resultado = _consume("k-fallback", "read", 120, 60)
        assert resultado is not None
        allowed, headers = resultado
        assert allowed is True
        # o balde local respondeu e emite os headers de limite
        assert headers.get("X-RateLimit-Limit") == "120"
        assert headers.get("X-RateLimit-Remaining") == "119"

    def test_politica_nao_sensivel_falha_aberta_so_sem_contador(self, monkeypatch):
        # Documentado: só quando Redis E limiter local falham um endpoint não
        # sensível libera a requisição, para não derrubar a API inteira.
        def _boom(*_a, **_k):
            raise RuntimeError("sem contador")

        monkeypatch.setattr(rate_limit._limiter, "check", _boom)
        monkeypatch.setattr(rate_limit._fallback_limiter, "check", _boom)

        assert _consume("k-failopen", "read", 120, 60) == (True, {})

    def test_cgnat_clientes_diferentes_buckets_diferentes(self):
        # Mesmo IP público, identidades distintas: o balde de um não é o do outro
        # quando há token (o caso do app, que manda Bearer).
        a = _client_id(_req({"Authorization": "Bearer driver-a"}))
        b = _client_id(_req({"Authorization": "Bearer driver-b"}))
        assert a != b


class TestEnvFlag:
    def test_ausente_usa_default(self, monkeypatch):
        monkeypatch.delenv("FLAG_TESTE", raising=False)
        assert env_flag("FLAG_TESTE", True) is True
        assert env_flag("FLAG_TESTE", False) is False

    def test_ligada_desligada(self, monkeypatch):
        for valor in ("1", "true", "TRUE", "on", "yes"):
            monkeypatch.setenv("FLAG_TESTE", valor)
            assert env_flag("FLAG_TESTE", False) is True, valor
        for valor in ("0", "false", "off", "no"):
            monkeypatch.setenv("FLAG_TESTE", valor)
            assert env_flag("FLAG_TESTE", True) is False, valor
        # Vazia conta como ausente (default).
        monkeypatch.setenv("FLAG_TESTE", "")
        assert env_flag("FLAG_TESTE", True) is True

    def test_default_liga_docs_fora_de_producao(self, monkeypatch):
        # Reavalia a MESMA expressão do campo docs_enabled do Settings.
        def _default():
            return env_flag("DOCS_ENABLED", os.getenv("ENVIRONMENT", "development") != "production")

        monkeypatch.delenv("DOCS_ENABLED", raising=False)
        monkeypatch.setenv("ENVIRONMENT", "development")
        assert _default() is True
        monkeypatch.setenv("ENVIRONMENT", "production")
        assert _default() is False
        monkeypatch.setenv("DOCS_ENABLED", "1")
        assert _default() is True  # produção, mas DOCS_ENABLED força abrir
        monkeypatch.setenv("DOCS_ENABLED", "0")
        monkeypatch.setenv("ENVIRONMENT", "development")
        assert _default() is False  # dev, mas DOCS_ENABLED=0 fecha


class TestCoberturaDeFamiliasReais:
    """Famílias reais que antes caíam no default `read` (120/min)."""

    def test_familias_operacionais_e_admin_tem_politica_adequada(self):
        casos = {
            "/admin/users": "admin",
            "/admin/server/overview": "admin",
            "/settings": "admin",
            "/settings/branding": "admin",
            "/ops/backup": "admin",
            "/ops/backup/status": "admin",
            "/ops/guardian/status": "admin",
            "/ops/whatsapp/retention": "admin",
            "/printer/agent/next": "mutation",
            "/printer/agent/status": "mutation",
            "/internal/driver/location/relay": "mutation",
            "/crm/contacts": "mutation",
            "/purchase-notes": "mutation",
            "/segments": "mutation",
            "/reorder/suggestions": "mutation",
            "/communication/templates": "mutation",
            "/automation/rules": "mutation",
            "/lgpd/leads/1/export": "mutation",
            "/leads": "mutation",
            "/dashboard/summary": "read",
            "/mobile/version": "read",
            "/metrics": "read",
        }
        for path, esperado in casos.items():
            nome, _grupo, limite, janela = _resolve_policy(path)
            assert nome == esperado, f"{path}: {nome} != {esperado}"
            assert limite > 0 and janela > 0

    def test_prefixos_api_normalizam_familias_operacionais(self):
        for prefixo in ("", "/api", "/api/v1"):
            assert _resolve_policy(f"{prefixo}/admin/users")[0] == "admin"
            assert _resolve_policy(f"{prefixo}/ops/backup")[0] == "admin"
            assert _resolve_policy(f"{prefixo}/printer/agent/next")[0] == "mutation"
