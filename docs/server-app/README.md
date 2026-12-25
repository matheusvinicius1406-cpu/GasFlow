# GasFlow Server — aplicativo Electron independente

Aplicativo desktop dedicado a **administrar e monitorar o Home Server**.
Convivem no mesmo repositório, com entradas e builds separados:

| App | Pasta | appId | Entrypoint |
|---|---|---|---|
| GasFlow Desktop (comercial) | `desktop/` | `com.gasflow.desktop` | `desktop/dist/main/index.js` |
| **GasFlow Server** | **`server-app/`** | **`com.gasflow.server`** | **`server-app/dist/main/index.js`** |
| Driver App | `mobile/` | — | — |

O GasFlow Desktop **não** foi alterado.

## Arquitetura

```text
server-app/
  src/main/       # janela, IPC allowlist, sondagens HTTP (TLS estrito)
  src/preload/    # contextBridge mínimo (5 funções, nenhum canal genérico)
  src/renderer/   # React 19 + Vite 8, sem acesso a Node
  tests/          # node:test (7 URL + 12 segurança + 17 estado do Dashboard + 10 visão consolidada)
  DESIGN.md       # sistema visual específico deste aplicativo
```

- Electron 44, React 19.3, TypeScript 6.0.3, Vite 8.3.
- O renderer **não faz rede**: consultas saem do main via `src/main/probe.ts`
  (timeout 6 s, limite 2 MB). CSP com `connect-src 'none'`.
- `npm start` abre a UI **compilada** (`dist/renderer/index.html`) e a janela
  permanece aberta. O Vite só é usado quando `GASFLOW_SERVER_DEV_URL` é
  passado explicitamente.

## Segurança

| Item | Estado |
|---|---|
| `contextIsolation` / `sandbox` / `nodeIntegration` | `true` / `true` / `false` |
| IPC | allowlist fixa, auditada (`server:status`, `server:overview`, `server:diagnostics`, `server:config:get`, `server:config:set`, `server:auth:*`, `server:audit:list`) |
| Execução de comando / Docker Socket | **não existem** (sem terminal/shell) |
| TLS | validação **sempre ativa**; padrão `https://gasflow.home`; CA interna opcional via `GASFLOW_SERVER_CA_PATH` (aditiva, sem bypass); host remoto exige HTTPS |
| Ações mutáveis | confirmação na UI, lock/cooldown (`MutationGuard`), timeout e trilha de auditoria local append-only (`audit-log.jsonl`), sem tokens/senhas |
| Navegação | somente o `dist/renderer/index.html`; no dev, somente a origem explícita do Vite |
| Permissões | câmera, microfone, geolocalização e notificações negadas por padrão |

> Não há opção de “ignorar certificado”. A validação de cadeia e hostname é
> sempre estrita. Configurações antigas com `allowSelfSigned` são lidas e
> descartadas na próxima gravação; jamais autorizam bypass de TLS.
>
> Para o Caddy interno, o caminho é apontar `GASFLOW_SERVER_CA_PATH` para o
> certificado raiz público da CA interna e usar um endereço coberto pelo
> certificado (`https://gasflow.home` ou o IP da LAN no SAN). A CA é somada às
> raízes do sistema; a verificação nunca é desligada. Instalar a CA no
> Windows/host ou validar contra o Caddy real exige autorização do proprietário
> — ver [`TLS_CA_RUNBOOK.md`](./TLS_CA_RUNBOOK.md).

## Dados

Fontes **reais** consumidas hoje:

| Rota | Conteúdo | Uso na interface |
|---|---|---|
| `GET /health` (também `/api/health`, `/api/v1/health`) | `status`, `service`, `uptime_seconds` | estado do backend, uptime |
| `GET /ready` (também `/api/v1/ready`) | `status` (`ready`/`degraded`), `checks` (`database`, `redis` quando ativo, `whatsapp`), `uptime_seconds` | PostgreSQL, WhatsApp e demais serviços, readiness |
| `GET /api/admin/server/overview` | **implementado na F3.4** (autenticado): CPU/memória/disco via Prometheus, serviços via `up`, banco via `SELECT 1` | CPU, memória, armazenamento, serviços, backups, rede e alertas |

### Canal `server:diagnostics`

Canal de leitura criado na F3.2. O processo principal executa `/health`,
`/ready` e o diagnóstico TLS estrito em paralelo, mede a ida e volta da
readiness e devolve apenas o que o servidor respondeu (`checkedAt`,
`latencyMs`, `health`, `ready`, `tls`). Não há entrada vinda do renderer, não
há canal genérico e nenhum header, token ou credencial atravessa a ponte. O
diagnóstico TLS expõe URL (origem), origem da CA, timestamp, validade,
`subject`, `issuer`, SAN, protocolo/cifra e mensagem segura — nunca desliga a
validação.

Regras aplicadas na interface (`src/renderer/lib/diagnostics.ts`):

- campo ausente → `unknown`, nunca `healthy`;
- mensagem de exceção do servidor **não** é exibida crua (pode conter DSN,
  host ou usuário); só o código HTTP ou “Falha reportada”;
- erro de dependência com backend saudável aparece como **Serviço em falha**,
  não como servidor fora do ar;
- a latência exibida é a medição real da sessão, em memória, sem persistência.

O contrato do endpoint administrativo está em
[`ADMIN_API_CONTRACT.md`](./ADMIN_API_CONTRACT.md). A credencial administrativa
do cliente é lida do ambiente do **processo principal**:

```bash
GASFLOW_SERVER_ADMIN_TOKEN="<token de /auth/login>" npm start
```

O token é anexado somente a `/api/admin/server/overview`; nunca atravessa o
preload, o renderer ou o arquivo de configuração. Sem ele, a resposta é 401 e
a UI mostra “Acesso não autorizado”.

## Comandos

```bash
cd server-app
npm install                 # baixa o binário do Electron
npm run typecheck
npm test                    # 32 testes (7 URL + 16 segurança/IPC + 9 TLS/auditoria/guard/auth)
npm run test:ui             # 21 testes de estado/texto do Dashboard + indicadores TLS
npm run test:overview       # 10 testes da visão consolidada (F3.4)
npm run test:all            # suíte completa (63 testes)
npm run build               # dist/main + dist/preload + dist/renderer
npm start                   # build + abre a janela (permanece aberta)
npm run dist                # instalador NSIS
```

### Homologação automatizada da janela

Abre a janela real, exercita a ponte IPC, captura a tela e encerra:

```bash
GASFLOW_SERVER_SMOKE=1 npx electron .
# evidência em dist/smoke-window.png
```

Variáveis opcionais do modo de fumaça (nenhuma altera a política de segurança):

| Variável | Efeito |
|---|---|
| `GASFLOW_SERVER_SMOKE_SIZE=1440x900` | tamanho da janela (limitado à tela física) |
| `GASFLOW_SERVER_SMOKE_EMULATE=1440x900` | viewport emulado, para inspecionar resoluções maiores que a tela |
| `GASFLOW_SERVER_SMOKE_PAGE=Infraestrutura` | abre uma página pelo rótulo da navegação |
| `GASFLOW_SERVER_SMOKE_SCROLL=430` | rola a área de conteúdo antes da captura |
| `GASFLOW_SERVER_SMOKE_DELAY=65000` | espera antes de capturar (permite mais de um ciclo de 30 s) |
| `GASFLOW_SERVER_SMOKE_HIDDEN=1` | mantém a janela oculta (evita interação durante a espera) |
| `GASFLOW_SERVER_SMOKE_OUT=caminho.png` | destino da captura |

## Homologação — 28/11/2026 (F3.2)

Executada nesta máquina com o binário oficial do Electron:

| Verificação | Resultado |
|---|---|
| `npm run typecheck` | 0 erros (main + renderer) |
| `npm test` | **19/19** — 7 de URL + 12 de segurança |
| `npm run build` | exit 0 |
| Janela abre e renderiza | sim (`did-finish-load`, página ativa registrada no log) |
| Preload + IPC `getConfig` / `setConfig` | sim, round-trip persistido |
| IPC `getStatus` | HTTP 200 com o harness local |
| IPC `getOverview` | HTTP 404 — comportamento esperado |
| IPC `getDiagnostics` | `/health` 200 + `/ready` 200, latência medida |
| Estados de erro | servidor inacessível exibe “Sem conexão” + motivo real |

### Evidências visuais

Em `docs/server-app/evidence/`:

| Arquivo | Cenário |
|---|---|
| `f3.2-dashboard-connected-1280x800.png` | conectado, readiness degradada, 3 medições |
| `f3.2-dashboard-connected-1440x900.png` | mesmo cenário em 1440×900 |
| `f3.2-dashboard-offline-1280x800.png` | servidor inacessível (configuração real) |
| `f3.2-dashboard-lower-1280x800.png` | metade inferior: serviços, latência, visão consolidada |
| `f3.2-infraestrutura-1440x900.png` | sondagem direta de serviços |

As capturas conectadas usaram um **harness local** (`http://127.0.0.1:8099`)
que imita apenas o formato documentado de `/health` e `/ready`; o harness não
faz parte do produto e a configuração do aplicativo foi restaurada depois.

## Homologação — 28/11/2026 (F3.3)

Correção do estado offline do Dashboard. O estado é derivado de
`DiagnosticsState` (`lib/diagnostics.ts` + `lib/dashboardState.ts`):

| Sondagem | Estado do Hero | Título |
|---|---|---|
| `loading` | `unknown` | “Verificando” + “Sondando o servidor…” |
| falha de rede/TLS | `down` | “Sem conexão” + “O servidor não respondeu: motivo” |
| erro HTTP (5xx, 404, 401/403, HTML) | `down` | classe da falha (ver F3.3.1) |
| backend saudável com serviço em falha | `down` | “Serviço em falha” |
| conectado | derivado de `/health` + `checks` de `/ready` | “Operacional” / “Atenção” |

O KPI Backend usa o mesmo estado. O card de serviços distingue carregamento
(neutro), falha (`ErrorState` com motivo sanitizado) e resposta sem serviços.
Nenhuma latência é inventada: o gráfico só existe com duas medições reais.

Testes: `npm test` = **19/19** (F2 intacta) e `npm run test:ui` = **12/12** na
F3.3 (17/17 após a F3.3.1).

| Evidência (F3.3) | Cenário |
|---|---|
| `f3.3-dashboard-offline-1280x800.png` | servidor inacessível: Hero “Sem conexão”, ponto vermelho, motivo real, KPI “Sem conexão”, serviços em falha |
| `f3.3-dashboard-connected-1280x800.png` | conectado (harness), readiness “Pronto”, 3 serviços, 2 medições |
| `f3.3-dashboard-connected-1440x900.png` | mesmo cenário em 1440×900 (viewport emulado) |

A captura offline usou `https://offline-f33.invalid` (host não resolvido) na
configuração real do app; ao final a configuração original foi restaurada e o
harness encerrado (porta 8099 fechada).

## Homologação — 28/11/2026 (F3.3.1)

Revisão semântica da classificação HTTP. `DiagnosticsState` passou a carregar
uma `failure` explícita (`network`, `gateway`, `server`, `auth`, `endpoint`,
`invalid`, `http`; `internal` apenas para falha local da ponte). O estado
visual continua usando os quatro `HealthState` existentes — não foi criado
novo estado de UI. Só a classe `network` afirma que o servidor não respondeu.

| Situação | Classe | Título / mensagem |
|---|---|---|
| ENOTFOUND | `network` | Sem conexão — “Servidor não encontrado” |
| ECONNREFUSED | `network` | Sem conexão — conexão recusada |
| Timeout (6 s) | `network` | Sem conexão — “Tempo esgotado” |
| Erro TLS | `network` | Sem conexão — “Falha de conexão segura: …” |
| HTTP 502/503/504 | `gateway` | Origem indisponível — falha no gateway |
| HTTP 520–530 | `gateway` | Origem indisponível — erro do proxy/gateway |
| HTTP 500 (demais 5xx) | `server` | Falha do servidor — “respondeu com erro interno (HTTP 500)” |
| HTTP 401/403 | `auth` | Acesso não autorizado |
| HTTP 404 | `endpoint` | Endpoint não encontrado |
| HTTP 200 sem corpo válido | `invalid` | Resposta incompatível com a API |
| HTTP 200 com health válido | — | Operacional, conforme os dados reais |
| Readiness degradada | — | Serviço em falha / Atenção conforme os checks |
| `/ready` ilegível com `/health` OK | — | Atenção, nunca “Operacional” |

A lista de gateway é explícita (`502/503/504` e `520–530`), avaliada antes do
5xx genérico: um 500 interno nunca é tratado como origem indisponível. O
mesmo vale para 401/403/404 e para um 200 com HTML no lugar do JSON.

Arquivos alterados: `src/renderer/lib/diagnostics.ts` (classificação),
`src/renderer/lib/dashboardState.ts` (rótulos/frases/hints e readiness),
`src/renderer/lib/useServerData.ts` (falha local `internal`),
`src/renderer/pages/Infrastructure.tsx` (mesma classificação),
`src/main/probe.ts` (mensagens TLS com “Falha de conexão segura”),
`tests/dashboard.test.cjs` (17 testes) e este README.

Testes: `npm test` = **19/19** (12 de segurança + 7 de URL, inalterados) e
`npm run test:ui` = **17/17** (500, 502/503/504, 520/522/530, 401/403, 404,
200 com HTML, DNS, timeout, TLS, readiness parcial, `/health` 500 com `/ready`
válido, dependência degradada vs queda do backend, sanitização e latência).
`npm run typecheck` e `npm run build` terminaram com exit 0.

| Evidência (F3.3.1) | Cenário |
|---|---|
| `f3.3.1-dashboard-offline-1280x800.png` | `https://offline-f331.invalid`: “Sem conexão” + “Servidor não encontrado” |
| `f3.3.1-dashboard-http500-1280x800.png` | harness devolvendo 500: “Falha do servidor” + “respondeu com erro interno (HTTP 500)” |
| `f3.3.1-dashboard-connected-1280x800.png` | harness saudável: “Operacional”, “Pronto”, 3 serviços, 2 medições |

Os harnesses (`stub-backend-f33.cjs` em 8099 e `stub-f331-500.cjs` em 8098)
ficam fora do produto. Ao final as portas foram fechadas e a configuração
original do app foi restaurada (`server-config` idêntico ao backup).

## Homologação — 28/11/2026 (F3.4)

Visão operacional real (`GET /api/admin/server/overview`).

**Backend comprovado:** o stack do Home Server roda no WSL2 `GasFlow-HS`
(`gasflow-hs-lab-*`). O container `gasflow-hs-lab-backend` tem
`com.docker.compose.project.working_dir=/srv/gasflow-native` e usa
`deploy/home-server/.env.lab`. Esse clone pertence ao repositório
`C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow` (branch
`release/monorepo-home-server-cloudflare`, HEAD `6f565b4`). A imagem em
execução foi construída em 2026‑11‑11, antes do HEAD; por isso o endpoint foi
validado em um **container isolado** com o código atual, na mesma rede, banco
e Prometheus do lab — sem substituir o stack em execução.

| Fonte real | Uso |
|---|---|
| Prometheus + node-exporter (`gasflow-hs-lab-prometheus`) | CPU 3 núcleos, RAM 6,2 GB, disco `/dev/sdd` 1,08 TB — escopo **WSL2** |
| métrica `up` | 4 alvos: backend, WhatsApp, PostgreSQL (exporter), node-exporter |
| `SELECT 1` no PostgreSQL | disponibilidade e latência (2 ms na medição) |
| volume `/app/backups` | sem metadado real → `unknown` explícito |
| chamada interna ao frontend | `local_ok` real |

**Testes:** backend `tests/test_server_overview.py` **12/12** (auth 401/403,
resposta válida, métricas parciais, fonte fora, ausência de serviços, ausência
de backup, metadado sanitizado, JSON inválido, somente leitura, sem
credenciais); regressão admin/auth **37/37**; `ruff` sem erros. Cliente:
`npm test` **19/19**, `npm run test:ui` **17/17**, `npm run test:overview`
**10/10**; `npm run typecheck` e `npm run build` exit 0.

| Evidência (F3.4) | Cenário |
|---|---|
| `f3.4-dashboard-connected-1280x800.png` | backend real (container isolado), 4 serviços, readiness realmente degradada (Redis) |
| `f3.4-dashboard-connected-1440x900.png` | mesmo cenário em 1440×900 |
| `f3.4-dashboard-resources-1280x800.png` | CPU 9,4% · 3 núcleos, RAM 24,6% (1,4/5,8 GB), disco 6,4% (943 GB livres), origem/horário, backups e Caddy explícitos |

**Limitações declaradas:** backups reais existem no host
(`/var/backups/gasflow-lab`) mas não são montados no container; containers
seguem `available:false` (sem Docker socket); o stack em execução não foi
reconstruído nesta fase; a captura usou `http://127.0.0.1:8010` (container
isolado), não o túnel público (expirado).

### Situação da conexão real

- **Túnel Cloudflare** configurado (`https://sends-…trycloudflare.com`): estava
  expirado no momento da homologação — daí a captura “offline”, que é o
  comportamento real do app hoje.
- **Loopback** (`https://127.0.0.1`): o Caddy usa CA local e o certificado
  cobre `192.168.0.152`, não `127.0.0.1`. A verificação estrita recusa — como
  deve.
- O console administrativo **não** deve ser publicado pelo túnel.

## Pendências

- Publicar o endpoint no stack em execução (rebuild do backend do lab) —
  validado em container isolado, ainda não aplicado ao serviço em execução.
- Expor metadados de backup ao backend (arquivo `status.json` no volume, sem
  montar os dumps) para sair de `unknown`.
- Fluxo de login/token no app implementado na Onda 7 (`safeStorage` + refresh em 401); validar contra o backend real com credencial do proprietário.
- cAdvisor ou socket proxy somente-leitura para healthcheck real de containers.
- CA interna do Caddy: app aceita CA aditiva via `GASFLOW_SERVER_CA_PATH` e usa `https://gasflow.home` por padrão; instalar a CA no host/validar contra o Caddy real permanece `[!]` pendente de autorização do proprietário.
- Instalador assinado (`npm run dist` não executado nesta homologação; Smart App Control bloqueia NSIS sem Authenticode neste host).
