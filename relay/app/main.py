"""
GasFlow Relay — camada de nuvem do App do Entregador (MVP).

Papel: ponte entre o mobile (fora do WiFi do depósito) e o desktop.

    Desktop ──WS outbound──▶ /relay/ws?tenant={id}
                              (token no header X-Relay-Token; ver abaixo)
    Mobile  ──HTTPS POST──▶  /driver/location  ──▶ roteia via WS p/ desktop
    Mobile  ──HTTPS GET───▶  /driver/last     ──▶ cache da última posição

O relay é stateless além do registro de desktops em memória: as regras de
negócio (autenticação real, work hours, persistência) ficam no backend do
depósito. Autenticação simples por token compartilhado (env RELAY_TOKEN) —
o mesmo secret configurado no desktop. HTTPS é obrigatório (Fly encerra TLS).

Autenticação do WebSocket: o token deve ir no header ``X-Relay-Token``
(clientes nativos/Electron conseguem setar header no handshake). Como
fallback, aceita-se ``Sec-WebSocket-Protocol: <token>`` (browser) e, por
compatibilidade com o cliente atual, ``?token=`` na query string — este
último é DEPRECADO: query string vaza em log de proxy/túnel e histórico.
Remover o fallback de query assim que o desktop enviar o header.

ATENÇÃO (subprotocol): quando o token vem via ``Sec-WebSocket-Protocol``,
o servidor é obrigado a devolvê-lo no header de RESPOSTA do handshake
(``accept(subprotocol=<token>)``), senão o browser aborta a conexão. Ou
seja, o token trafega também na resposta e pode parar em log de
proxy/túnel/ferramenta de diagnóstico que capture headers — vazamento
análogo ao da query string, só que no sentido contrário. Por isso o
header ``X-Relay-Token`` é o caminho preferido e o subprotocol é só para
cliente que não consegue setar header (browser).

Código local apenas — o deploy no Fly.io fica para o dono do projeto
(fly deploy + secrets), conforme decidido na sessão.
"""

import hmac
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel, Field

app = FastAPI(title="GasFlow Relay", version="0.1.0")

RELAY_TOKEN = os.getenv("RELAY_TOKEN", "")
# Janela de rotação (opcional): durante a troca do token, o anterior
# continua aceito até desktop/mobile atualizarem; depois, remover a env.
RELAY_TOKEN_PREVIOUS = os.getenv("RELAY_TOKEN_PREVIOUS", "")


# ── Registry de desktops conectados ──────────────────────────


class DesktopRegistry:
    """tenant_id → WebSocket ativo. 1 desktop por tenant (MVP)."""

    def __init__(self) -> None:
        self._connections: Dict[str, WebSocket] = {}

    def register(self, tenant_id: str, ws: WebSocket) -> bool:
        """Registra desktop; False se o tenant já tem conexão ativa."""
        if tenant_id in self._connections:
            existing = self._connections[tenant_id]
            if existing.client_state.name == "CONNECTED":
                return False
        self._connections[tenant_id] = ws
        return True

    def unregister(self, tenant_id: str, ws: WebSocket) -> None:
        if self._connections.get(tenant_id) is ws:
            del self._connections[tenant_id]

    def is_online(self, tenant_id: str) -> bool:
        ws = self._connections.get(tenant_id)
        return ws is not None and ws.client_state.name == "CONNECTED"

    async def send_to_desktop(self, tenant_id: str, payload: Dict[str, Any]) -> bool:
        """Envia evento ao desktop; False se offline/erro (caller faz cache)."""
        ws = self._connections.get(tenant_id)
        if not ws or ws.client_state.name != "CONNECTED":
            return False
        try:
            await ws.send_json(payload)
            return True
        except Exception:
            self.unregister(tenant_id, ws)
            return False


registry = DesktopRegistry()

# Cache da última posição por tenant (o desktop busca ao reconectar)
_last_position: Dict[str, Dict[str, Any]] = {}


# ── Auth simples ─────────────────────────────────────────────


def _accepted_tokens() -> List[str]:
    """Tokens configurados (atual e/ou anterior da janela de rotação).

    RELAY_TOKEN_PREVIOUS sozinho também autentica: durante a rotação pode
    existir só ele configurado, e isso não é "relay sem token" (503).
    503 é só quando NENHUM dos dois está configurado (fail-closed).
    """
    return [t for t in (RELAY_TOKEN, RELAY_TOKEN_PREVIOUS) if t]


def _token_valid(token: str) -> bool:
    # Comparação em tempo constante: `!=` vaza, por timing, quantos
    # caracteres iniciais do token estão corretos. compare_digest exige
    # mesmo tipo; encode() evita TypeError com caracteres não-ASCII.
    # any() sobre a lista (sem curto-circuito por candidato errado além do
    # primeiro match) — no máximo 2 candidatos.
    if not token:
        return False
    return any(
        hmac.compare_digest(token.encode("utf-8"), candidate.encode("utf-8"))
        for candidate in _accepted_tokens()
    )


def _check_token(token: str) -> None:
    if not _accepted_tokens():
        raise HTTPException(503, detail="Relay sem RELAY_TOKEN configurado")
    if not _token_valid(token):
        raise HTTPException(401, detail="Invalid relay token")


def _ws_token(ws: WebSocket, query_token: str) -> "tuple[str, Optional[str]]":
    """Extrai o token do handshake WS sem exigir query string.

    Ordem: header X-Relay-Token > Sec-WebSocket-Protocol > ?token=
    (legado/deprecado). Retorna (token, subprotocol_a_aceitar): quando o
    token vem via subprotocol, o servidor precisa devolvê-lo no accept(),
    senão o cliente (browser) aborta a conexão (e o token volta no header
    de resposta — ver docstring do módulo).

    Cliente legado pode oferecer um subprotocol GENÉRICO (ex.:
    "gasflow-relay") junto do ?token= válido: subprotocol que não é o
    token NÃO pode rejeitar a conexão. Por isso cada subprotocol oferecido
    é tentado como token e, se nenhum autenticar, cai para o ?token=.
    """
    header_token = ws.headers.get("x-relay-token", "")
    if header_token:
        return header_token, None
    offered = [
        p.strip()
        for p in ws.headers.get("sec-websocket-protocol", "").split(",")
        if p.strip()
    ]
    for candidate in offered:
        if _token_valid(candidate):
            return candidate, candidate
    return query_token, None


# ── Schemas ──────────────────────────────────────────────────


class LocationPing(BaseModel):
    lat: float
    lng: float
    speed: Optional[float] = None
    heading: Optional[float] = None
    accuracy: Optional[float] = None
    recorded_at: Optional[datetime] = None


class LocationBatch(BaseModel):
    driver_id: str = Field(min_length=1, max_length=64)
    tenant_id: str = Field(min_length=1, max_length=64)
    positions: List[LocationPing] = Field(min_length=1, max_length=100)


# ── Endpoints ────────────────────────────────────────────────


@app.get("/health")
def health():
    # Público (o túnel expõe esta rota): NÃO listar tenant_ids nem quais
    # desktops estão online — isso vaza presença/horário de operação para
    # qualquer um com a URL. Só status + relógio, como o DEPLOY.md já
    # documentava ({"status": "ok"}).
    return {
        "status": "ok",
        "time": datetime.now(timezone.utc).isoformat(),
    }


@app.websocket("/relay/ws")
async def relay_ws(
    ws: WebSocket, tenant: str = Query(default=""), token: str = Query(default="")
):
    """Desktop conecta aqui (outbound) e recebe eventos de localização."""
    ws_token, subprotocol = _ws_token(ws, token)
    try:
        _check_token(ws_token)
    except HTTPException as exc:
        # Antes o HTTPException subia no handshake (resposta HTTP, sem
        # close code WS). Fechar com código próprio é o contrato WS
        # esperado e testável: 4401 = auth, 4503 = relay mal configurado.
        await ws.close(code=4503 if exc.status_code == 503 else 4401)
        return
    if not tenant:
        await ws.close(code=4400)
        return
    await ws.accept(subprotocol=subprotocol)
    if not registry.register(tenant, ws):
        await ws.close(code=4409)  # já existe desktop p/ este tenant
        return
    try:
        # Entrega a última posição em cache ao reconectar (se houver)
        if tenant in _last_position:
            await ws.send_json(
                {"type": "driver:location", "payload": _last_position[tenant]}
            )
        while True:
            # Desktop mantém a conexão; mensagens do desktop (ex.: ack/ping)
            # são aceitas e ignoradas no MVP.
            await ws.receive_text()
    except WebSocketDisconnect:
        registry.unregister(tenant, ws)
    except Exception:
        registry.unregister(tenant, ws)


@app.post("/driver/location")
async def driver_location(
    batch: LocationBatch, x_relay_token: str = Header(default="")
):
    """Mobile envia posições; roteia ao desktop via WS ou cacheia."""
    _check_token(x_relay_token)
    delivered = False
    last_payload: Optional[Dict[str, Any]] = None
    for pos in batch.positions:
        payload = {
            "driver_id": batch.driver_id,
            "lat": pos.lat,
            "lng": pos.lng,
            "speed": pos.speed,
            "heading": pos.heading,
            "accuracy": pos.accuracy,
            "recorded_at": (pos.recorded_at or datetime.now(timezone.utc)).isoformat(),
        }
        last_payload = payload
        delivered = (
            await registry.send_to_desktop(
                batch.tenant_id, {"type": "driver:location", "payload": payload}
            )
            or delivered
        )
    if last_payload is not None:
        _last_position[batch.tenant_id] = last_payload
    return {"accepted": len(batch.positions), "delivered_to_desktop": delivered}


@app.get("/driver/last")
def driver_last(
    tenant: str = Query(default=""), x_relay_token: str = Header(default="")
):
    """Última posição conhecida (desktop pede ao reconectar)."""
    _check_token(x_relay_token)
    return _last_position.get(tenant)
