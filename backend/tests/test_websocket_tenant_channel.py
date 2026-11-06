"""WebSocket: o canal da sessão tem de ser EXATAMENTE o do seu tenant.

Bug corrigido: `_resolve_ws_channel` validava o tenant com `in` (substring), não
com igualdade. Como as empresas escolhem seus `tenant_id`, um tenant chamado
`gas` podia assinar `tenant:gas-flow` — e `tenant:gasolina` — porque a string do
seu próprio tenant aparecia dentro do nome do canal alheio. Resultado: eventos
em tempo real (pedidos, entregas, financeiro) de outra empresa chegavam ao
painel de quem tinha o prefixo mais curto.
"""

import asyncio


from app.infrastructure.realtime.websocket import _resolve_ws_channel


class _FakeWebSocket:
    """Captura o close sem abrir conexão real."""

    def __init__(self):
        self.closed: tuple[int, str] | None = None

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed = (code, reason)


def _resolve(meta: dict, channel: str):
    ws = _FakeWebSocket()
    result = asyncio.run(_resolve_ws_channel(ws, meta, channel))
    return result, ws


def _admin(tenant_id: str) -> dict:
    return {"tenant_id": tenant_id, "role": "ADMIN", "driver_id": None}


class TestExactChannelMatch:
    def test_canal_do_proprio_tenant_e_aceito(self):
        channel, ws = _resolve(_admin("marcos-gas"), "tenant:marcos-gas")
        assert channel == "tenant:marcos-gas"
        assert ws.closed is None

    def test_sem_canal_informa_o_canal_natural(self):
        channel, ws = _resolve(_admin("marcos-gas"), "")
        assert channel == "tenant:marcos-gas"
        assert ws.closed is None

    def test_prefixo_de_outro_tenant_e_recusado(self):
        """O caso do bug: `gas` não pode entrar em `tenant:gas-flow`."""
        channel, ws = _resolve(_admin("gas"), "tenant:gas-flow")
        assert channel is None
        assert ws.closed is not None and ws.closed[0] == 4003

    def test_sufixo_de_outro_tenant_e_recusado(self):
        channel, ws = _resolve(_admin("flow"), "tenant:gas-flow")
        assert channel is None, "substring ainda autoriza canal alheio"
        assert ws.closed is not None

    def test_canal_de_outro_tenant_sem_colisao_e_recusado(self):
        channel, ws = _resolve(_admin("empresa-a"), "tenant:empresa-b")
        assert channel is None
        assert ws.closed is not None

    def test_canal_de_driver_nao_e_aceito_por_admin(self):
        channel, ws = _resolve(_admin("empresa-a"), "driver:entregador-1")
        assert channel is None
        assert ws.closed is not None


class TestDriverChannel:
    def _driver(self, driver_id: str, tenant_id: str = "empresa-a") -> dict:
        return {"tenant_id": tenant_id, "role": "DRIVER", "driver_id": driver_id}

    def test_driver_entra_no_proprio_canal(self):
        channel, ws = _resolve(self._driver("ent-1"), "driver:ent-1")
        assert channel == "driver:ent-1"
        assert ws.closed is None

    def test_driver_sem_canal_cai_no_proprio(self):
        channel, _ = _resolve(self._driver("ent-1"), "")
        assert channel == "driver:ent-1"

    def test_driver_nao_entra_no_canal_de_outro_entregador(self):
        channel, ws = _resolve(self._driver("ent-1"), "driver:ent-2")
        assert channel is None
        assert ws.closed is not None

    def test_driver_nao_entra_em_canal_de_tenant(self):
        channel, ws = _resolve(self._driver("ent-1"), "tenant:empresa-a")
        assert channel is None
        assert ws.closed is not None
