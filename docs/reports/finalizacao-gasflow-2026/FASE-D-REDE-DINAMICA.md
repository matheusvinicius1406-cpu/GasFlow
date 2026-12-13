# GASFLOW — FASE D: Independência de IP e rede dinâmica

Data: 2026-12-13

## D.1 Problema real

O APK 1.2.5 tinha `http://192.168.0.218:8090` gravado no build. Se o DHCP
mudasse o IP do Home Server, o app ficava sem LAN até um build novo.

## D.2 O que foi implementado

### Identidade estável do servidor (backend)

`backend/app/application/security/server_identity.py`

- `server_id` (UUID) + par de chaves **Ed25519**, gerados uma vez e persistidos
  em `GASFLOW_IDENTITY_DIR` (no compose: `/var/lib/gasflow-secrets`, volume
  nomeado que sobrevive a restart/rebuild).
- `fingerprint` = SHA-256 de `server_id` + chave pública, prefixo `sha256:`.
- `sign_payload()` permite assinar o payload do QR de pareamento.
- `lan_endpoints()` usa `GASFLOW_LAN_ENDPOINTS` quando definido; senão detecta o
  IPv4 da rota default e descarta adaptadores virtuais (Docker 172.16/12,
  VirtualBox 192.168.56/24, QEMU 10.0.2/24, link-local).

### Documento público de descoberta

`GET /.well-known/gasflow-server.json` (e `/api/v1/.well-known/gasflow-server.json`)

```json
{
  "schema": "gasflow.server.v1",
  "server_id": "91e62bbe-3866-44ca-a5c6-8e9ab4b233c7",
  "name": "GasFlow Home Server",
  "api_version": "v1",
  "app_version": "1.2.1",
  "public_endpoint": "https://gasflow-server.shares.zrok.io",
  "lan_endpoints": ["http://192.168.0.218:8090"],
  "fingerprint": "sha256:1e6a56fb…",
  "issued_at": "2026-12-13T16:13:55.282109+00:00"
}
```

Nenhum segredo no documento; `Cache-Control: max-age=30` para não servir IP
velho por muito tempo.

### App do entregador

`mobile/src/logic/serverDiscovery.ts` (módulo puro, testável):

- baixa o documento do endpoint conhecido (público e/ou último usado);
- valida o formato e descarta loopback;
- fixa o `server_id` no primeiro contato (TOFU) no Keystore;
- recusa um servidor com `server_id` diferente, mesmo no IP certo;
- converte os `lan_endpoints` em candidatos de conexão;
- junta candidatos sem duplicar e mantém a ordem.

`connectionManager.ts`: o app tenta os candidatos atuais, roda a descoberta em
paralelo e, se todos falharem, espera a descoberta antes de declarar offline.
O IP LAN novo passa a ser aprendido sozinho.

`App.tsx`: pino de identidade no Keystore (`gasflow.driver.server.id`).

### IP fora do código

`mobile/version.json` → `lanFallbackBaseUrl: ""`.
Build de laboratório: `GASFLOW_LAN_FALLBACK=http://<ip>:8090 node scripts/sync-version.mjs`.

## D.3 Evidências executadas

| Verificação | Resultado |
|---|---|
| `pytest tests/test_server_identity.py` | 7/7 passam |
| Testes de descoberta no app | 9/9 passam (14 com `endpoints.test.ts`) |
| Suíte mobile completa | 306/306 passam |
| Typecheck mobile | exit 0 |
| Documento servido pelo backend de laboratório (8010) | 200, JSON acima |
| Mesmo documento pelo relay 8090 | 200 |
| `server_id` estável após reiniciar o backend | sim (mesmo UUID e fingerprint) |
| Filtro de adaptador virtual | 192.168.56.1 deixou de ser anunciado |

## D.4 O que ainda depende do usuário/servidor

- **Endpoint público está fora**: `https://gasflow-server.shares.zrok.io/health`
  respondeu **502** hoje. Enquanto o share do Zrok não estiver online, o app
  não consegue descobrir a LAN nova pelo público.
- **Home Server em Docker** ainda não foi reconstruído com as variáveis novas
  (`GASFLOW_IDENTITY_DIR`, `GASFLOW_LAN_ENDPOINTS`). O compose já está
  atualizado; falta `docker compose up -d backend` no WSL.
- **Troca real de IP/DHCP/Wi-Fi no S10** não foi executada nesta janela.

## D.5 Limites honestos

- O documento de descoberta não é assinado no transporte LAN (HTTP). A
  identidade é provada pelo `server_id`/fingerprint no primeiro contato; um
  ataque ativo na LAN no exato primeiro pareamento ainda é possível (TOFU).
- Descoberta mDNS/DNS-SD não foi usada: o resolvedor do Android 12 não resolve
  `.local` em `fetch`, e o projeto não tem módulo nativo para NSD.

## Estado da fase

| Item | Estado |
|---|---|
| Identidade estável do servidor | IMPLEMENTADA e TESTADA |
| Documento de descoberta | IMPLEMENTADA e TESTADA em laboratório |
| App aprende LAN dinamicamente | IMPLEMENTADA; TESTADA por unidade |
| IP fora do código | IMPLEMENTADO |
| Homologação com troca real de IP | NÃO EXECUTADA |
| Acesso externo (Zrok) | BLOQUEADO (502 no share) |
