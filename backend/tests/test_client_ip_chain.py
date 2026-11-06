"""Cadeia de IP confiável (B1) — o cliente não escolhe a própria identidade.

Regra sob teste: o único dado que o cliente não controla é o peer do socket.
Header de IP (`X-GasFlow-Client-IP`, `X-Forwarded-For`, `CF-Connecting-IP`)
só vale quando o peer pertence a `CLIENT_IP_TRUSTED_PROXIES`.
"""

import pytest
from starlette.datastructures import Headers
from starlette.requests import Request

from app.core import client_ip as cip

PROXY = "172.21.0.3"  # nginx na rede interna do Compose
EDGE = "172.30.0.5"  # cloudflared na rede edge
EXTERNAL = "203.0.113.7"  # cliente real (TEST-NET-3, RFC 5737)
INTERNAL_NET = "172.21.0.0/16"


class _Conn:
    """Dublê mínimo de `HTTPConnection` (serve para Request e WebSocket)."""

    def __init__(self, host, headers=None):
        self.client = type("C", (), {"host": host})() if host else None
        self.headers = Headers(headers or {})


def _req(peer=EXTERNAL, headers=None) -> Request:
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "path": "/auth/me",
        "raw_path": b"/auth/me",
        "query_string": b"",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": (peer, 40000) if peer else None,
        "server": ("testserver", 80),
        "scheme": "http",
    }
    return Request(scope)


@pytest.fixture
def trusting(monkeypatch):
    """Autoriza a rede interna como proxy (config real do Home Server)."""
    monkeypatch.setenv(cip.TRUSTED_PROXIES_ENV, INTERNAL_NET)
    return INTERNAL_NET


class TestPeerDireto:
    def test_ipv4_do_peer(self):
        assert cip.client_ip(_req()) == EXTERNAL

    def test_ipv6_do_peer(self):
        assert cip.client_ip(_req(peer="2001:db8::1")) == "2001:db8::1"

    def test_ipv4_mapeado_em_ipv6_e_normalizado(self):
        # Sem normalizar, o mesmo cliente cai em dois buckets diferentes.
        assert cip.client_ip(_req(peer="::ffff:203.0.113.7")) == EXTERNAL

    def test_sem_peer_conhecido(self):
        assert cip.client_ip(_req(peer=None)) == "unknown"

    def test_peer_com_porta(self):
        assert cip.client_ip(_req(peer=f"{EXTERNAL}:51234")) == EXTERNAL


class TestPeerNaoAutorizado:
    """Sem proxy autorizado, header de IP é texto livre — e é ignorado."""

    def test_header_ignorado_sem_proxy_configurado(self, monkeypatch):
        monkeypatch.delenv(cip.TRUSTED_PROXIES_ENV, raising=False)
        req = _req(headers={cip.CLIENT_IP_HEADER: "1.1.1.1"})
        assert cip.client_ip(req) == EXTERNAL

    def test_header_ignorado_quando_peer_fora_do_cidr(self, trusting):
        req = _req(headers={cip.CLIENT_IP_HEADER: "1.1.1.1"})
        assert cip.client_ip(req) == EXTERNAL

    def test_x_forwarded_for_forjado_nao_e_lido(self, trusting):
        req = _req(headers={"X-Forwarded-For": "1.1.1.1, 2.2.2.2"})
        assert cip.client_ip(req) == EXTERNAL

    def test_cf_connecting_ip_forjado_nao_e_lido(self, trusting):
        # Só o Caddy pode afirmar o IP do Cloudflare; cliente direto não.
        req = _req(headers={"CF-Connecting-IP": "1.1.1.1"})
        assert cip.client_ip(req) == EXTERNAL

    def test_cidr_invalido_nao_autoriza_ninguem(self, monkeypatch):
        monkeypatch.setenv(cip.TRUSTED_PROXIES_ENV, "nao-e-um-cidr")
        req = _req(headers={cip.CLIENT_IP_HEADER: "1.1.1.1"})
        assert cip.client_ip(req) == EXTERNAL


class TestPeerAutorizado:
    def test_usa_o_header_gravado_pelo_proxy(self, trusting):
        req = _req(peer=PROXY, headers={cip.CLIENT_IP_HEADER: EXTERNAL})
        assert cip.client_ip(req) == EXTERNAL

    def test_header_ausente_cai_no_peer_do_proxy(self, trusting):
        assert cip.client_ip(_req(peer=PROXY)) == PROXY

    def test_header_malformado_cai_no_peer(self, trusting):
        req = _req(peer=PROXY, headers={cip.CLIENT_IP_HEADER: "not-an-ip"})
        assert cip.client_ip(req) == PROXY

    def test_cadeia_com_multiplos_ips_usa_o_primeiro(self, trusting):
        req = _req(peer=PROXY, headers={cip.CLIENT_IP_HEADER: f"{EXTERNAL}, 10.0.0.1"})
        assert cip.client_ip(req) == EXTERNAL

    def test_header_com_porta_e_normalizado(self, trusting):
        req = _req(peer=PROXY, headers={cip.CLIENT_IP_HEADER: f"{EXTERNAL}:5555"})
        assert cip.client_ip(req) == EXTERNAL

    def test_header_ipv6(self, trusting):
        req = _req(peer=PROXY, headers={cip.CLIENT_IP_HEADER: "2001:db8::7"})
        assert cip.client_ip(req) == "2001:db8::7"

    def test_edge_e_interno_podem_ser_autorizados_juntos(self, monkeypatch):
        monkeypatch.setenv(cip.TRUSTED_PROXIES_ENV, f"{INTERNAL_NET}, 172.30.0.0/24")
        req = _req(peer=EDGE, headers={cip.CLIENT_IP_HEADER: EXTERNAL})
        assert cip.client_ip(req) == EXTERNAL


class TestWebSocket:
    def test_mesmo_resolvedor_para_websocket(self, trusting):
        conn = _Conn(PROXY, {cip.CLIENT_IP_HEADER: EXTERNAL})
        assert cip.client_ip(conn) == EXTERNAL

    def test_websocket_de_peer_nao_autorizado_ignora_header(self, trusting):
        conn = _Conn(EXTERNAL, {cip.CLIENT_IP_HEADER: "1.1.1.1"})
        assert cip.client_ip(conn) == EXTERNAL


class TestClienteNaoEscolheOProprioBucket:
    """O ponto de segurança, dito de forma direta."""

    def test_cliente_externo_nao_muda_o_ip_que_sera_limitado(self, trusting):
        # Cliente tentando se passar por 1.1.1.1 a cada requisição.
        vistos = {cip.client_ip(_req(headers={cip.CLIENT_IP_HEADER: ip})) for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3")}
        assert vistos == {EXTERNAL}
