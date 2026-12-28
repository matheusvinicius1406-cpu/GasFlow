# GasFlow Relay — deploy no notebook (LAN / Zrok)

O relay roda **no notebook da empresa** (o mesmo que roda o backend GasFlow)
e é exposto pela infraestrutura oficial do Home Server (rede LAN ou
compartilhamento Zrok), sem abrir portas no roteador e com WebSocket nativo.

Arquitetura da cadeia do rastreador:

```
Mobile (GPS 120s, só em rota) ──HTTPS──▶ Zrok/LAN
   ──▶ relay (uvicorn 127.0.0.1:8080) ──WS──▶ desktop ──POST──▶ backend
   ──▶ driver_locations ──▶ mapa do operador (polling 30s)
```

## 1. Subir o relay (notebook)

```bat
cd relay
start-relay.bat
```

- Na **primeira execução** gera o `RELAY_TOKEN` (secreto) e salva em
  `relay\.env` (fora do git — **nunca commitar**).
- O **mesmo token** vai no desktop (`settings.relayToken`) e no mobile
  (`mobile/src/logic/config.ts` → `relayToken`).
- O relay fica em `http://127.0.0.1:8080` (só local — o acesso externo é
  exclusivamente via túnel).

Validação local (opcional):

```bash
curl http://127.0.0.1:8080/health
# → {"status":"ok"}
```

## 2. Expor à rua (Zrok)

A Cloudflare foi removida da infraestrutura do GasFlow na versão 1.4.0.
O canal público oficial é o compartilhamento reservado Zrok
`public:gasflow-server` (`https://gasflow-server.shares.zrok.io`), que
encaminha para o Caddy do Home Server; o relay continua acessível apenas pela
LAN ou pelo túnel/serviço interno configurado no Home Server.
