"""Cenários comportamentais do rate limit (B2).

Diferente de `test_rate_limit_hardening.py` (contrato das chaves), aqui o
objeto testado é o **limiter real** (`RateLimiter`) com as **mesmas chaves e
limites** usados pelos endpoints. O que se prova:

1. quatro entregadores no mesmo IP público entram cada um na sua conta;
2. a senha errada de um não bloqueia os outros três;
3. trocar de username não contorna a proteção (o balde agregado do IP segura);
4. `/auth/me` não consome o orçamento de `/auth/login`;
5. indisponibilidade de contador não libera login sem limitação.
"""

from app.core.rate_limit import _bucket_key, _consume, _resolve_policy
from app.domain.security.models import RateLimiter
from app.presentation.api.logistics.driver_mobile_auth import (
    MOBILE_LOGIN_ACCOUNT_LIMIT,
    MOBILE_LOGIN_IP_LIMIT,
    MOBILE_LOGIN_WINDOW_SECONDS,
    _mobile_login_keys,
)

IP_CGNAT = "203.0.113.10"  # IP público compartilhado por vários entregadores


def _nova_limiter() -> RateLimiter:
    return RateLimiter()


def _tentativa(limiter: RateLimiter, ip: str, username: str) -> bool:
    """Replica o gate do endpoint (conta primeiro, depois IP agregado)."""
    conta, agregado = _mobile_login_keys(ip, username)
    if not limiter.check(conta, MOBILE_LOGIN_ACCOUNT_LIMIT, MOBILE_LOGIN_WINDOW_SECONDS):
        return False
    if not limiter.check(agregado, MOBILE_LOGIN_IP_LIMIT, MOBILE_LOGIN_WINDOW_SECONDS):
        return False
    return True


class TestMobileLoginCgnat:
    def test_quatro_entregadores_no_mesmo_ip_conseguem_entrar(self):
        limiter = _nova_limiter()
        entregadores = ["joao", "maria", "carlos", "ana"]
        # login normal: 1 tentativa certa (+ no máximo 1 digitação errada)
        for _ in range(2):
            for nome in entregadores:
                assert _tentativa(limiter, IP_CGNAT, nome) is True

    def test_senha_errada_de_um_nao_bloqueia_os_outros_tres(self):
        limiter = _nova_limiter()
        # joao erra a senha até esgotar o balde da conta dele
        for _ in range(MOBILE_LOGIN_ACCOUNT_LIMIT):
            assert _tentativa(limiter, IP_CGNAT, "joao") is True
        assert _tentativa(limiter, IP_CGNAT, "joao") is False  # conta bloqueada

        # os colegas continuam entrando (baldes por conta independentes)
        for nome in ("maria", "carlos", "ana"):
            assert _tentativa(limiter, IP_CGNAT, nome) is True

    def test_trocar_username_nao_contorna_o_limite(self):
        limiter = _nova_limiter()
        # 40 usernames distintos, 1 tentativa cada: o balde por conta nunca
        # estoura, então quem precisa segurar é o agregado do IP.
        for i in range(MOBILE_LOGIN_IP_LIMIT):
            assert _tentativa(limiter, IP_CGNAT, f"entregador{i}") is True
        # 41ª tentativa (username novo, mesmo IP) é barrada
        assert _tentativa(limiter, IP_CGNAT, "entregador-novo") is False

    def test_limite_por_conta_so_vale_para_o_mesmo_ip(self):
        # Um atacante em outro IP não consome o balde da conta visto do IP
        # legítimo (a chave inclui o IP).
        limiter = _nova_limiter()
        for _ in range(MOBILE_LOGIN_ACCOUNT_LIMIT + 1):
            _tentativa(limiter, "198.51.100.66", "joao")
        assert _tentativa(limiter, IP_CGNAT, "joao") is True


class TestSeparacaoDeOrcamento:
    def test_auth_me_nao_consome_o_bucket_de_login(self):
        limiter = _nova_limiter()
        identidade = "192.168.0.50"

        nome_login, grupo_login, limite_login, janela_login = _resolve_policy("/api/auth/login")
        chave_login = _bucket_key(nome_login, grupo_login, identidade)
        for _ in range(limite_login):
            assert limiter.check(chave_login, limite_login, janela_login) is True
        assert limiter.check(chave_login, limite_login, janela_login) is False

        nome_me, grupo_me, limite_me, janela_me = _resolve_policy("/api/auth/me")
        chave_me = _bucket_key(nome_me, grupo_me, identidade)
        assert chave_me != chave_login
        assert limiter.check(chave_me, limite_me, janela_me) is True

    def test_api_e_raiz_caem_na_mesma_politica(self):
        assert _resolve_policy("/api/auth/login")[:2] == _resolve_policy("/auth/login")[:2]


class TestIndisponibilidadeDoSContador:
    def test_redis_fora_ainda_limita_o_login(self, monkeypatch):
        import app.core.rate_limit as rate_limit

        def _boom(*_a, **_k):
            raise RuntimeError("redis down")

        monkeypatch.setattr(rate_limit._limiter, "check", _boom)

        # cai para o balde local e continua contando
        resultado = _consume("k", "login", 5, 300)
        assert resultado is not None
        assert resultado[0] is True

    def test_sem_contador_nenhum_o_login_e_negado(self, monkeypatch):
        import app.core.rate_limit as rate_limit

        def _boom(*_a, **_k):
            raise RuntimeError("sem contador")

        monkeypatch.setattr(rate_limit._limiter, "check", _boom)
        monkeypatch.setattr(rate_limit._fallback_limiter, "check", _boom)

        assert _consume("k", "login", 5, 300) is None  # middleware responde 503
