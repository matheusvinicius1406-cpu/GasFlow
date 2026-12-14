# GASFLOW — RELATÓRIO FINAL DE ENCERRAMENTO

Data: 2026-12-14
Branch: `main`
Repositório: `matheusvinicius1406-cpu/GasFlow` (privado)

Este relatório registra **apenas o que foi executado e observado** nesta janela.
O que não foi executado aparece como não executado.

---

## 1. Estado inicial (verificado, não presumido)

```
git rev-parse HEAD          → 7102cf3dae4afd229c2bbae12425dcfa03e0730c
git rev-parse origin/main   → 7102cf3dae4afd229c2bbae12425dcfa03e0730c
git status --short          → vazio (árvore limpa)
git remote -v               → origin https://github.com/matheusvinicius1406-cpu/GasFlow.git
```

Os seis commits informados existem (`c32d2c8`, `3dfdd5c`, `9fe64d1`, `dd30f57`,
`c5c1f49`, `7102cf3`) e estavam publicados. O backup local
`../GasFlow-backups/pre-commit-20261213` existe.

Nenhum `reset --hard`, `clean -fd` ou `push --force` foi usado.

## 2. Commits recebidos da IA mobile (verificados)

```
branch: freebuff/e3d7d333250fe1929730eb3f
cafb44846c3731e338d8124557280f5a336deeb6  docs(mobile): record branch, commit and push in the HUD report
d386281e4fe8dcf7fcc85f77d4967835614f0204  feat(mobile): refine GasFlow driver HUD and visual system
base:    79a32ec2d19f8fdba6e8752c6acdca50d317efeb
```

Diff contra a base: 32 arquivos, 727 inserções. Inclui `routeViewState.ts`,
fontes Sora/Inter em `mobile/android/app/src/main/assets/fonts`,
`theme/index.ts`, `GlassTabBar`, `RouteTodayScreen`, `DeliveryCard`,
`MetricCard`, e testes `routeViewState.test.ts`.

## 3. Integração realizada

- Branch temporária `integration/mobile-hud` criada a partir de `main`.
- Merge `--no-ff` da branch mobile: **1 conflito**, em `mobile/App.tsx`.
  - Lado da `main`: pino de identidade do servidor (`server_id`) no Keystore.
  - Lado mobile: tipografia base (`Text.defaultProps` com Inter).
  - Resolução: **os dois blocos preservados** (pino e tipografia), nenhuma
    implementação descartada.
- `mobile/src/containers/wired.tsx` e `DeliveryDetailScreen.tsx` fizeram
  auto-merge em regiões diferentes (dashboard/HUD no primeiro, timeline e
  styles no segundo) — revisados antes do commit.
- Merge commit: `7030db5`. Os commits originais da IA mobile (`d386281`,
  `cafb448`) permanecem no histórico.
- Não existem duas implementações concorrentes: descoberta dinâmica
  (`serverDiscovery.ts`, `connectionManager.ts`), pin de identidade, HUD,
  barra inferior, fontes, tokens e estados do dashboard ficaram numa única
  versão.

Validação do mobile depois da integração:

| Verificação | Resultado |
|---|---|
| `npx tsc --noEmit` | exit 0, sem erro |
| `npm test` (`node --test`) | **313 testes, 313 passam, 0 falham** |
| `npm run version:check` | OK — 1.2.5 (8) sincronizado (após correção abaixo) |

**Correção feita:** `sync-version.mjs --check` comparava texto cru e acusava
drift em todo arquivo já commitado num checkout Windows (CRLF). Agora compara
ignorando fim de linha. Commit `4ffd2d0`.

## 4. Backend — suíte completa atual

Executada depois da integração, do zero:

```
python -m pytest -q
→ 3005 passed, 41 skipped, 3 warnings in 1416.89s (0:23:36)
→ EXIT 0
```

Log: `docs/reports/pytest-full-20261214.log` (ignorado pelo Git, mantido
localmente).

Os dois testes que falhavam no relatório anterior passam agora:
`test_mobile_sources_have_no_hardcoded_private_hosts` e
`test_ops01b_homeserver_profile.py` (34/34).

### Correção aplicada: boot com PostgreSQL em recuperação

`init_db()` roda no import de `app.main`. Com o PostgreSQL respondendo
`FATAL: the database system is starting up` (crash recovery após desligamento
sujo), o processo morria e o Docker reiniciava o container em ciclo.

Agora existe `_esperar_banco()`: espera limitada (`DB_BOOT_WAIT_SECONDS`,
padrão 180 s), com backoff, **somente** para erros transitórios (starting up,
connection refused, timeout). Erro de credencial ou de schema falha na hora.
A política de healthcheck não mudou.

Testes novos: `backend/tests/test_init_db_boot_wait.py` — **5/5 passam**.
Commit `9e96854`.

### Readiness / liveness (verificado ao vivo)

Instância local (`uvicorn`, SQLite de desenvolvimento, porta 8010):

| Rota | Resultado |
|---|---|
| `GET /health` | **200** `{"status":"healthy","service":"gasflow-backend","uptime_seconds":383.4}` |
| `GET /ready` | **200** `{"status":"ready","checks":{"database":"ok","whatsapp":"error: timed out"}}` |
| `GET /.well-known/gasflow-server.json` | **200** com `server_id`, `fingerprint`, `lan_endpoints:["http://192.168.0.218:8090"]` |

O WhatsApp não é dependência crítica de readiness; o banco é. O caminho 503
(banco indisponível) está coberto por `tests/test_readiness_status.py` — **3/3
passam** — mas não foi observado ao vivo nesta janela.

Arquivos temporários da verificação foram removidos.

## 5. Frontend

| Verificação | Resultado |
|---|---|
| `npx vitest run` | **91 arquivos, 531 testes passam, 0 erros, exit 0** |
| `npm run build` (`tsc -b && vite build`) | exit 0 (~36 s) |

**Os erros do Vitest foram investigados, não ignorados.** A execução anterior
mostrava 3 avisos; a execução de hoje mostrou **9 erros não tratados** e exit 1,
todos do mesmo tipo:

```
Error: [vitest-pool]: Failed to start forks worker for test files ...
Caused by: [vitest-pool-runner]: Timeout waiting for worker to respond
```

Causa: pool de forks padrão abrindo um worker por núcleo; cada arquivo cria um
jsdom (~4 s) e, com outro processo pesado na máquina, o boot do worker estoura.

Correção: `frontend/vitest.config.ts` limita o pool (2 forks), define
`testTimeout`, `hookTimeout` e `teardownTimeout`. Reexecução **sem** outro
processo pesado: 91/91 arquivos, 531/531 testes, exit 0, zero erros.
Commit `775e57b`.

Não houve troca de stack nem mudança de identidade visual. Aparência não foi
revisada no navegador nesta janela.

## 6. Desktop

```
npm run typecheck → exit 0
npm run build     → exit 0
npm test          → 200 testes, 200 passam, 0 falham
```

`desktop/dist` foi regerado pelo build atual; o Git não registrou diferença de
conteúdo (só fim de linha), ou seja, o dist versionado corresponde ao fonte.
Migração para Tauri continua **não recomendada** sem medição.

## 7. Home Server (recuperado nesta janela)

Estado ao começar a segunda janela: PostgreSQL em crash recovery havia 35+ min,
backend em `Restarting` (12 reinícios), Docker Desktop ligado.

Estado ao terminar a janela, lido com `docker ps`:

```
gasflow-hs-lab-postgres   Up (healthy)
gasflow-hs-lab-redis      Up (healthy)
gasflow-hs-lab-backend    Up (healthy)  192.168.0.218:8090->8000/tcp
gasflow-hs-lab-whatsapp   Up (healthy)
gasflow-hs-lab-frontend   Up (healthy)
gasflow-hs-lab-caddy      Up (healthy)
```

A recuperação do PostgreSQL terminou sozinha. Nenhum volume foi apagado,
nenhum banco foi recriado, nenhuma migration destrutiva foi executada.
Disco no fim: 622 GB livres de 931 GB.

### Defeitos reais encontrados e corrigidos

1. **`/.well-known/gasflow-server.json` respondia 500 no container.**
   `app/application/security/server_identity.py` importa `cryptography`, que não
   estava em `backend/requirements.txt`. Passava no venv de desenvolvimento e
   falhava na imagem. `cryptography>=42.0.0` foi adicionado.
2. **O discovery anunciava o IP do bridge do Docker.**
   Rodando em container, `_private_ipv4_addresses()` devolvia o IP interno
   (`172.21.0.5`) — o celular nunca alcança esse endereço. Agora, dentro de
   container, a detecção automática devolve lista vazia e os endpoints vêm de
   `GASFLOW_LAN_ENDPOINTS`.
3. **O endpoint anunciado (`http://<ip>:8090`) não era publicado.**
   `docker-compose.homeserver.lan.yml` publicava só a 443 do Caddy. O backend
   agora publica `${GASFLOW_LAN_IP}:${GASFLOW_LAN_PORT:-8090}:8000`.
4. **O Caddy não subia com o endurecimento do compose.**
   `cap_drop: ALL` mais a file capability do binário oficial davam
   `exec /usr/bin/caddy: operation not permitted`. Foi adicionado
   `cap_add: [NET_BIND_SERVICE]`; o container passou a `healthy` e emitiu
   certificado local para `192.168.0.218`.

### Evidências de `/health`, `/ready` e descoberta (container)

```
GET /health  -> 200 {"status":"healthy","service":"gasflow-backend",...}
GET /ready   -> 200 {"status":"ready","checks":{"database":"ok","redis":"ok","whatsapp":"ok"}}
GET /.well-known/gasflow-server.json -> 200
  server_id        2b127ee8-8905-447b-9c5f-b447cf178bf9
  fingerprint      sha256:278eea58b4dc0414ef375207e612b9d8c71c46b2f40534846368dbae923d139c
  lan_endpoints    ["http://192.168.0.218:8090"]
  public_endpoint  https://gasflow-server.shares.zrok.io
GET /api/v1/mobile/version -> 200 latest_version 1.2.5
```

O `server_id` foi criado às `16:39:46Z` e continuou idêntico depois de recriar
o container — persistência do volume `gasflow-hs-lab_gasflow_secrets` comprovada.

Frontend e borda, verificados do host:

```
http://127.0.0.1:8088/   -> 200  (frontend no loopback do lab)
https://127.0.0.1/       -> 200  (Caddy, certificado local)
https://192.168.0.218/   -> sem resposta (ver abaixo)
```

### Bloqueio real da LAN: perfil de rede "Public" no Windows

`Get-NetConnectionProfile` mostra `CLARO_5GA4FFB2 / Wi-Fi / Public`. O firewall
bloqueia qualquer bind no IPv4 da Wi-Fi. Prova isolada, sem envolver o GasFlow:

```
docker run -p 127.0.0.1:18099:9000   -> http://127.0.0.1:18099   = 200
docker run -p 192.168.0.218:18098:9000 -> http://192.168.0.218:18098 = timeout
```

Ação necessária (exige o dono da máquina, muda configuração de sistema):
`Set-NetConnectionProfile -InterfaceAlias "Wi-Fi" -NetworkCategory Private`
(como administrador) ou liberar a porta 8090 no firewall só para a sub-rede
local. Depois disso o S10 alcança `http://192.168.0.218:8090`.

## 8. Acesso externo (Zrok)

`https://gasflow-server.shares.zrok.io/health` = **502** no fim da janela.
Busca feita: não existe binário `zrok` no Windows, nem em `~/.zrok`, nem em
`%LOCALAPPDATA%\zrok`, nem em `C:\ProgramData\zrok`, nem no WSL; também não há
serviço nem processo de agente. Sem executável e sem ambiente autenticado não
há como republicar o share reservado — e recriar o share não é permitido.

Caminho alternativo documentado no repositório:
`docker-compose.homeserver.tunnel.yml` (cloudflared) exige `TUNNEL_TOKEN`.

Ação necessária: instalar o CLI do Zrok, habilitar o ambiente da conta
(`zrok enable <token>`) e publicar `gasflow-server` apontando para `caddy:443`.
Nenhum token foi lido, impresso ou commitado.

## 9. Rede dinâmica

| Item | Evidência |
|---|---|
| Persistência do `server_id` | mesmo UUID antes e depois de recriar o container |
| Fingerprint estável | `sha256:278eea58…` idêntico nas duas leituras |
| Endpoints descobertos | `["http://192.168.0.218:8090"]`, sem loopback e sem bridge |
| Filtro de interfaces virtuais | `tests/test_server_identity.py` 11/11 (VirtualBox 192.168.56, QEMU 10.0.2, link-local, bridge em container) |
| Preferência pela interface principal | teste novo: rota default em `172.20.10.5` entra; `127.0.0.1` não entra |
| Descoberta no app | `node --test tests/serverDiscovery.test.ts tests/serverUrl.test.ts` → 14/14, exit 0 |
| Reconfiguração após mudança de rede | não executada (não havia aparelho para acompanhar) |

## 10. IA multi-provider

Inventário (só nomes e presença, nenhum valor lido):

| Variável em `.env` | Situação |
|---|---|
| `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY` | vazia |
| `SAMBANOVA_API_KEY`, `COHERE_API_KEY`, `ZAI_API_KEY` | vazia |
| Ambiente do usuário do Windows | nenhuma variável `*_API_KEY` ou `AI_*` |
| Ambiente do container do backend | nenhuma chave de IA |

Testes executados agora, sem credencial:

```
python -m pytest tests/test_ai.py tests/test_ai_multi_provider.py
  tests/test_ai_openrouter_core.py tests/test_ai_operational_boundaries.py
  tests/test_ai_provider.py tests/test_ai_providers.py tests/test_ai_security_fixes.py
  -q -m "not slow and not live"
-> 173 passed, exit 0
```

Isso cobre seleção de provider, fallback, timeout, 402/429, Cost Guard e
privacidade contra transporte falso. Chamada real segue **bloqueada por
credencial**; Ollama não foi usado e nenhuma despesa foi gerada.

## 11. WhatsApp (Baileys)

`GET /api/health` autenticado no container:

```json
{"ok":true,"uptimeSeconds":3704,
 "whatsapp":{"accounts":[
   {"id":"primary","name":"Marcos Gás","status":{"state":"disconnected","connected":false,"hasQr":false},"phone":null},
   {"id":"secondary","name":"Marcos Gás 2","status":{"state":"disconnected","connected":false,"hasQr":false},"phone":null}],
  "total":2}}
```

Ou seja: HTTP 200 no health **não** significa sessão conectada — as duas contas
estão desconectadas e sem QR pendente. `/api/ready` responde 200 porque o
provider manager tem contas carregadas, não porque há sessão.

`WA_BROADCAST_ENABLED=false` no container: disparo fica em dry-run
(`broadcast.outbound_dry_run`). Nenhuma mensagem foi enviada a cliente.

Para reconectar é preciso pareamento por QR com o aparelho do responsável
(`/connect` no gateway) — ação do dono do número.

## 12. Mobile e Samsung S10

`adb devices` → vazio nas duas verificações da janela. Nada foi instalado nem
homologado no aparelho: login, HUD, entregas, câmera, QR, comprovantes e
reconexão continuam **não testados**.

O APK que existe na árvore está pronto e íntegro:

```
app-release.apk   versionName 1.2.5  versionCode 8  minSdk 24
package           com.gasflowdriver
assinatura        V2, CN=GasFlow Driver, O=GasFlow, C=BR
sha256            9de24fe6d93ab312db99ac21144158f8056126861f2e4fd760a420054f57ad44
```

`mobile/android/keystore.properties` existe (fora do git) e o `build.gradle`
assina o release com ele. Nenhum certificado foi substituído e nenhum dado de
app foi apagado.

`npm run version:check` → `1.2.5 (8) sincronizado`, exit 0.

## 13. Atualizações (OTA)

`GET /api/v1/mobile/version` → `latest_version 1.2.5`, `min_required 1.2.1`,
`download_url` **vazio**: nada anuncia um arquivo que não existe. O repositório
continua privado; nenhum asset foi publicado e nenhum download anônimo foi
habilitado. Download, validação de SHA-256 e instalação por OTA **não foram
testados** — sem APK publicado não há o que baixar.

## 14. Commits e push desta janela

| Hash | Mensagem |
|---|---|
| `a1b4f52` | fix(server): install cryptography for the discovery identity and accept a legitimate 172.x primary interface |
| `2e2911b` | fix(home-server): publish the backend on the LAN port the discovery announces and never announce the Docker bridge IP |
| `10a9379` | fix(home-server): let Caddy start as non-root with cap_drop ALL (file capability on the binary) |

Push normal (sem force) feito nesta janela.

## 15. Tabela de aceitação

| Área | Código | Testes | Build | Homologação | Estado |
|---|---|---|---|---|---|
| Backend | Sim | 3005/3005 + 173 de IA + 11 de identidade | imagem reconstruída e no ar | `/health`, `/ready`, `/.well-known`, `/api/v1/mobile/version` 200 | Concluído e comprovado |
| Home Server | Sim (4 correções) | — | 6 containers `healthy` | Postgres recuperado; descoberta e frontend respondendo | Concluído e comprovado |
| LAN a partir do celular | Config pronta | — | porta 8090 publicada | Bloqueada pelo perfil "Public" do Windows | Bloqueado externamente |
| Acesso externo | Config pronta | — | — | Zrok 502; CLI ausente | Bloqueado por credencial |
| Rede dinâmica | Sim | 11 + 14 testes | — | Troca de rede real não executada | Parcialmente concluído |
| Frontend | Sim | 531/531 | Sim (exit 0) | `http://127.0.0.1:8088/` 200; interface não vista no navegador | Parcialmente concluído |
| Desktop | Sim | 200/200 | Sim (exit 0) | App não aberto nesta janela | Parcialmente concluído |
| Mobile | Sim | 313/313 + 14 de descoberta + typecheck | APK 1.2.5 assinado | Nenhuma no aparelho | Bloqueado por dispositivo |
| IA multi-provider | Sim | 173/173 sem chave | — | Chamada real sem credencial | Bloqueado por credencial |
| WhatsApp | Sem alteração | — | Serviço `healthy` | 2 contas desconectadas, sem QR | Parcialmente concluído |
| Atualizações | Sim | `version:check` 1.2.5 (8) | APK assinado | OTA sem download publicado; não testado | Parcialmente concluído |

## 16. Ações que dependem do usuário (exatas)

1. **LAN/Windows** — mudar a rede `CLARO_5GA4FFB2` para perfil Privado
   (`Set-NetConnectionProfile -InterfaceAlias "Wi-Fi" -NetworkCategory Private`,
   como administrador) ou liberar a porta 8090 só na sub-rede local.
2. **Zrok** — instalar o CLI e habilitar o ambiente da conta, depois publicar o
   share reservado `gasflow-server` apontando para o Caddy.
3. **S10** — conectar por USB com depuração ativada e autorizar o computador.
4. **IA** — informar chaves gratuitas (Groq, Gemini, OpenRouter free) em `.env`;
   nenhum valor foi lido desta máquina.
5. **WhatsApp** — parear por QR com o aparelho do responsável, fora do horário
   de atendimento.
