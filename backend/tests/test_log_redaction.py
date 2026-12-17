"""Redação de credencial nos logs (B4) — unidade do sanitizador.

O teste de canário ponta a ponta (curl + grep nos logs do Caddy, nginx e
backend) roda na homologação; aqui garantimos a regra que ele vai procurar.
"""

import logging

from app.core.logging import RedactingFilter, _redact_text, sanitize_path

CANARY = "GASFLOW_LOG_CANARY_7c92f1"


class TestSanitizePath:
    def test_token_de_rastreamento_publico(self):
        assert sanitize_path(f"/public/tracking/{CANARY}") == "/public/tracking/<redacted>"

    def test_token_de_convite(self):
        assert sanitize_path(f"/public/referral/invite/{CANARY}") == "/public/referral/invite/<redacted>"

    def test_segmento_longo_desconhecido_e_redigido(self):
        assert sanitize_path(f"/driver/{CANARY}/route") == "/driver/<redacted>/route"

    def test_uuid_continua_visivel(self):
        # UUID é identificador de recurso; esconder pioraria o diagnóstico.
        uuid = "550e8400-e29b-41d4-a716-446655440000"
        assert sanitize_path(f"/orders/{uuid}") == f"/orders/{uuid}"

    def test_rotas_comuns_intactas(self):
        assert sanitize_path("/auth/login") == "/auth/login"
        assert sanitize_path("/api/v1/orders") == "/api/v1/orders"


class TestRedactText:
    def test_query_string_com_token(self):
        assert CANARY not in _redact_text(f"GET /ws?token={CANARY}&channel=driver:1")

    def test_varios_parametros_sensiveis(self):
        saida = _redact_text(f"a?access_token={CANARY}&refresh_token={CANARY}&key={CANARY}")
        assert CANARY not in saida
        assert saida.count("<redacted>") == 3

    def test_texto_sem_segredo_nao_muda(self):
        texto = "GET /health -> 200"
        assert _redact_text(texto) == texto

    def test_cpf_telefone_email_e_coordenadas(self):
        saida = _redact_text(
            "cliente CPF 123.456.789-09 tel 11988887777 email maria@exemplo.com lat=-23.550520 lng=-46.633308"
        )
        for bruto in ("123.456.789-09", "11988887777", "maria@exemplo.com", "-23.550520", "-46.633308"):
            assert bruto not in saida
        assert "<cpf>" in saida
        assert "<email>" in saida
        assert "<telefone:**77>" in saida
        assert "lat=<redacted>" in saida

    def test_header_authorization_redigido(self):
        saida = _redact_text(f"Authorization: Bearer {CANARY}")
        assert CANARY not in saida
        assert "<redacted>" in saida

    def test_json_com_telefone_e_cpf(self):
        saida = _redact_text('{"cpf":"123.456.789-09","phone":"(11) 98888-7777"}')
        assert "123.456.789-09" not in saida
        assert "98888-7777" not in saida


class TestRedactingFilter:
    def _record(self, msg, args=()):
        return logging.LogRecord("uvicorn.error", logging.INFO, __file__, 1, msg, args, None)

    def test_redige_mensagem_simples(self):
        record = self._record(f"WebSocket /ws?token={CANARY} [accepted]")
        RedactingFilter().filter(record)
        assert CANARY not in record.getMessage()

    def test_redige_argumentos_de_formatacao(self):
        # Uvicorn usa %s: redigir só `record.msg` deixaria o token passar.
        record = self._record("WebSocket %s [accepted]", (f"/ws?token={CANARY}",))
        RedactingFilter().filter(record)
        assert CANARY not in record.getMessage()

    def test_registro_sem_segredo_preserva_formatacao(self):
        record = self._record("started %s", ("ok",))
        RedactingFilter().filter(record)
        assert record.getMessage() == "started ok"

    def test_registro_com_pii_tambem_e_redigido(self):
        record = self._record("busca CPF 123.456.789-09 tel 11988887777")
        RedactingFilter().filter(record)
        assert "123.456.789-09" not in record.getMessage()
        assert "11988887777" not in record.getMessage()
