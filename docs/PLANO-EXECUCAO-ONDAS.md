# GasFlow — Plano de Execução das Ondas 1 a 9 (documento vivo)

Data de abertura: 2026-12-24 (America/Belém, UTC-3)
Branch: `main` · HEAD inicial `8e3109025e1ceccc80348bbc8ada32ee0254431b` = `origin/main`
Diagnóstico original preservado: [docs/ONDA-1-DIAGNOSTICO.md](./ONDA-1-DIAGNOSTICO.md)

## 0. Snapshot inicial (revalidação em 2026-12-24)

- `git status --short --branch`: `## main...origin/main`, único arquivo não rastreado: `docs/ONDA-1-DIAGNOSTICO.md` (produzido na Onda 1).
- Nenhuma alteração do usuário pendente; nenhuma branch extra; sem divergência local/remota.
- Backend: Python/FastAPI + PostgreSQL + Redis; testes via `backend/.venv-ci` (pytest).
- Frontend: React/TypeScript/Vite; `npm test` (vitest), `npm run lint`, `npm run build`.
- WhatsApp: Node/TypeScript; `npm test` (tsx --test), `npm run typecheck`, `npm run build`.
- Desktop: Electron/TypeScript; `npm test` (tsx --test), `npm run typecheck`, `npm run build`.
- Server/app: Electron/TypeScript (testes próprios a confirmar na Onda 7).
- Infra: Docker Desktop + stack `gasflow-home-server` (6 containers), Caddy (CA interna), Zrok (task + watchdog), tarefas agendadas Windows. Estado inicial descrito no diagnóstico e revalidado no início da Onda 2.

## 1. Regras permanentes

- Tenant único `default`; não transformar em SaaS/multitenancy.
- Produtos comercializáveis: P13 e água 20 L; P45 bloqueado para novas vendas preservando histórico.
- Catálogo de produção vazio; não inventar produtos/preços/estoque/pedidos/depósito.
- IA: `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`; sem fallback pago, sem retry pago, sem Ollama.
- WhatsApp: somente `@whiskeysockets/baileys`; sem whatsapp-web.js/Puppeteer/WebView; uma única central “Contas & Conexão” com WhatsApp 1 (primary) e WhatsApp 2 (secondary).
- Sem segredos em código, logs, testes, screenshots, commits ou docs; não imprimir QR/pairing code/creds.
- Sem `rejectUnauthorized:false`/TLS relaxado; sem terminal remoto/arbitrário; sem expor Docker socket.
- Sem operações destrutivas, sem reset --hard/force-push; preservar dados/sessões; backup antes de mudanças em produção.
- Não fazer deploy/restart/migração de produção sem backup validado, rollback e autorização explícita.
- Não declarar concluído sem teste/evidência real.

## 2. Ondas, critérios de aceite e estado

| Onda | Estado | Evidência | Commit | Produção | Bloqueios |
|---|---|---|---|---|---|
| 1 — Diagnóstico | Concluída (revalidar) | `docs/ONDA-1-DIAGNOSTICO.md` | `8e31090` (base, sem alteração de código) | Somente leitura | Nenhum |
| 2 — WhatsApp | Implementada/testada localmente; deploy pendente de gate | Testes `whatsapp` 198/198, `desktop` 188/188, frontend WhatsApp 9/9; backup de sessões `C:\GasFlowBackups\whatsapp-sessions\20261224-161104` (SHA-256 `2048C8E7…16F1`; 0 arquivos de sessão no container) | ver diário | Não publicado (gate) | Credencial real da conta secundária |
| 3 — Desktop login | Implementada/testada localmente; build Windows pendente de validação | `desktop` typecheck + 172/172 testes; frontend `tsc` OK e testes Desktop 32/32; artefato anterior validado, rebuild em execução | ver diário | Não publicado (gate) | Smart App Control/NSIS `spawn UNKNOWN` no build novo (contornado com script NSIS explícito em validação) |
| 4 — IA zero custo | Implementada/testada localmente; geração gratuita real validada | Backend 260 testes IA/260 passando + `test_ai_diagnostics.py` 25/25; geração real `openrouter`/`nvidia/nemotron-3.5-lightning:free` resposta `OK`; frontend `tsc` OK, testes AISettings pendentes de reexecução | ver diário | Não alterar sem gate (produção já verificada sem alteração) | Nenhum bloqueio de elegibilidade; provedores extras desabilitados sem chave |
| 5 — Site e Vendas | Implementada/testada localmente; deploy pendente de gate | Backend `test_site_operations.py` 16/16; frontend Site/Integrações/nav 13/13; `tsc` OK; ADR em `docs/architecture/adr/ADR-0002-site-e-vendas-online.md` | ver diário | Não publicado (gate) | Catálogo de produção vazio; dados comerciais reais pendentes |
| 6 — Despacho/mapa | Implementada/testada localmente; deploy pendente de gate | Backend `test_dispatch_geo.py` 8/8; frontend Dispatch/Commercial 23/23; `tsc`/`eslint` OK; ADR-0003 | ver diário | Não publicado (gate) | `[!]` coordenada oficial do depósito ausente (marcador fica oculto, sem invenção) |
| 7 — GasFlow Server | Implementada/testada localmente; validação real da CA e deploy pendentes de gate | `server-app`: `npm test` 32/32; `test:ui` 21/21; `test:overview` 10/10; typecheck/build OK; runbook `docs/server-app/TLS_CA_RUNBOOK.md` | ver diário | Não publicado (gate) | `[!]` CA interna no host/validação contra Caddy real e build NSIS |
| 8 — Backups/infra | Implementada/testada localmente; consolidação de tarefas e DR pendentes de gate | `verify-official-backup.ps1` exit 0 (bundle `20261224-132146`, hash OK, 13/20 válidos); restore isolado exit 0 (1,10 s, 86 tabelas, head `c4d5e6f7a8b9`); `whatsapp.tgz` quick_check ok; `consolidate-backup-tasks.ps1` dry-run sem alterações; evidência em `ONDA-8-BACKUPS-TAREFAS-COMMUNITY-SCRIPTS.md` | ver diário | Nenhuma alteração em produção/tarefas/rede | `[!]` autorização para desabilitar 2 tarefas legadas; segunda cópia/DR (`Z:` ausente); watchdog oficial; backup de hoje `0xC000013A` |
| 9 — Homologação | Concluída localmente (homologação com bloqueios externos registrados) | Matriz integrada: backend suíte completa 3507 passed/42 skipped/0 failed (814 s) + foco 114; frontend 594/594 + tsc/eslint/build OK; WhatsApp 198/198; Desktop 172/172; Server-app 63/63; Mobile 403; Agent 31; smoke read-only 6 containers healthy, `/health` e `/ready` ok, catálogo vazio, migração `c4d5e6f7a8b9`, Zrok 200; relatório `docs/RELATORIO-FINAL-HOMOLOGACAO.md` | `b88cdc2` + commit final | Não publicado (gate de deploy/backup/rollback) | Bloqueios externos da seção 6 do relatório final (credencial secundária, coordenada do depósito, catálogo real, CA/NSIS, tarefas, DR, E2E Playwright, push) |

## 3. Checklist por onda

### Onda 2 — WhatsApp 100% Baileys + nova experiência de atendimento
- [x] Mapa ponta a ponta e inventário de dependências WWebJS/Puppeteer/WebView
- [x] Remover motor wwebjs/fallback/WA_ENGINE e dependências `whatsapp-web.js`/`puppeteer` (`package.json`, `package-lock.json`, `provider-manager.ts`, Dockerfile, composes, CI)
- [x] Remover painel `wa-web-panel` (Desktop/WebView) e flag `waWebPanel` com migração de settings (remove a chave sem perder as demais preferências)
- [x] Preservar sessão Baileys primary (backup protegido antes do deploy; container atual tem 0 arquivos de sessão em `baileys_auth`/`wwebjs_auth`, então não há sessão a migrar); `[!]` credencial real da conta `secondary` continua ausente (`service-credentials.missing`)
- [x] Proteger QR/pairing code em logs (código de pareamento não é mais logado); lock/backoff/reconexão/idempotência revisados (motor único Baileys)
- [x] “Contas & Conexão” única com WhatsApp 1 e WhatsApp 2 (estado real, número mascarado, QR, ações com confirmação de logout)
- [x] Conversas: lista com busca/filtros (texto/estado/conta), paginação (`limit`/`offset`), janela de chat acessível (`role=log`), mídia com tipos suportados/prévia segura, polling 5s/10s; limites: sem endpoint de grupos/JID-LID na API atual do gateway (documentado)
- [x] Testes unitários/integração/regressão e busca automatizada de resíduos WWebJS (teste `whatsapp/tests/provider-manager.test.ts`: 198/198; Desktop 188/188; frontend WhatsApp 9/9)

### Onda 3 — Desktop
- [x] Splash → health/readiness com timeout/retry → login nativo → rota interna; logout → login (`desktop/src/main/desktop-flow.ts`, `shell-page.ts`, `index.ts`; renderer `AuthProvider`/`session.ts`/`client.ts`)
- [x] Deep links/rotas protegidas, nenhum redirecionamento ao storefront público (allowlist de rotas internas e bloqueio de navegação externa/popups)
- [x] Token fora de localStorage desprotegido (cofre `safeStorage` via `desktop-session-store.ts`, padrão não restaurar sessão); IPC allowlist; TLS preservado (sem relaxamento)
- [x] Remover resíduos Ollama/waWebPanel do config com migração segura (remove chaves sem perder preferências; removeu `ai-service.ts`/`ai-setup.ts` e exclusões obsoletas do builder)
- [ ] Testes de cold launch, login/logout, backend fora, deep link, navegação externa, build Windows — testes unitários Desktop 172/172 (2026-12-25), typecheck OK, `tsc` frontend OK; `[!]` build Windows NSIS novo bloqueado por Smart App Control neste host (artefato anterior 1.2.1: 187.605.078 bytes, SHA-256 `831D3EAD5112756B3CAAB6A84468EC26305E7AFCC95D55202AC310152E48CB7A`); empacotamento precisa de assinatura Authenticode ou host sem SAC

### Onda 4 — IA centralizada custo zero
- [x] Diagnóstico administrativo com provider/modelo/política/motivo/HTTP/quota/último sucesso/cooldown (`/ai/providers`, `/ai/usage`, `AISettings.tsx`, `provider_health.py`, `quota_service.py`)
- [x] Erros padronizados (chave ausente/inválida, limite gratuito, fora do ar, inelegível, timeout, resposta inválida) em `domain/ai/error_codes.py` e `presentation/api/ai.py`
- [x] Auditoria de privacidade e verificação de ausência de segredos em bundles/logs (sem chaves no cliente; endpoints nunca expõem chave; Desktop sem `ai-service` local)
- [x] Testes fail-closed e geração real gratuita verificada (backend IA: 81/81 em `test_ai_diagnostics.py`+`test_ai_openrouter_core.py`, 2026-12-25; geração real `openrouter`/`nvidia/nemotron-3.5-lightning:free` resposta `OK`)

### Onda 5 — Site e Vendas Online
- [x] ADR: módulo operacional “Site e Vendas Online” + técnico em Configurações → Integrações → Site GasFlow (`docs/architecture/adr/ADR-0002-site-e-vendas-online.md`)
- [x] Módulo interno de operação comercial + tela técnica única sem duplicidade (`backend/app/presentation/api/site_operations.py`, `frontend/src/features/site/SiteSalesPage.tsx`, `frontend/src/features/settings/SiteIntegrationPage.tsx`, link na página de Integrações)
- [x] Catálogo vazio seguro, P45 bloqueado, validações de pedido público (reutiliza `public_catalog`/`public_orders` existentes; visão administrativa não cria dados; URL de integração validada contra SSRF; teste de conexão real contra `GET /api/v1/public/catalog/config`)
- [x] Testes de contrato, autorização, CSRF/rate-limit, separação público/admin, E2E — backend 16/16 (`test_site_operations.py`) e frontend 13/13 (páginas Site/Integrações/nav); cobertura de CSRF/rate-limit e E2E permanece com a suíte existente do portal público (não ampliada nesta onda); `[!]` dados comerciais reais ausentes (catálogo vazio)

### Onda 6 — Despacho unificado e mapa real
- [x] Consolidar mapas na Central de Despacho (sem perder recursos): `DriverMap` agora aceita viewport, camadas e marcador oficial de depósito; filtros de entregador/prioridade/lista preservados
- [x] Camadas/filtros/estados reais; privacidade de localização: toggles Entregadores/Paradas/Depósito; posição só aparece com GPS real (ao vivo ou backend), stale sinalizado; nenhuma coordenada em logs/telemetria; minutos/dados sem fabricação
- [x] Geometria OSM real + atribuição + roteamento real ou limitação explícita: `GET /api/v1/dispatch/routing-status` (e `/api`) expõe `real_routing` somente com `ROUTING_PROVIDER=osrm` + `OSRM_BASE_URL`; caso contrário declara Haversine/estimativa em linha reta; mapa OSM com atribuição visível
- [x] Depósito: estrutura de coordenada validada com metadados de origem/verificação (`commerce.depot_*`) e marcador só quando configurado; `[!]` aguardando coordenada oficial do proprietário
- [x] Testes de autorização, GPS ausente, OSRM, Icoaraci, E2E: backend `test_dispatch_geo.py` 8/8 (401, Haversine sem rota real, OSRM sem/com URL, depósito ausente/configurado/metadados inválidos); frontend `DispatchPage.test.tsx` + `CommercialSettingsPage.test.tsx` 23/23; viewport padrão Belém/Icoaraci (não é marcador); E2E visual em navegador não executado nesta sessão

### Onda 7 — GasFlow Server
- [x] TLS confiável via CA interna/hostname correto; sem bypass; Zrok preservado: padrão `https://gasflow.home` (SAN do Caddy), CA interna opcional e aditiva via `GASFLOW_SERVER_CA_PATH` (`loadTrustedCa`/`buildStrictTlsOptions`), `rejectUnauthorized: true` sempre; `[!]` instalar/configurar CA no host e validar contra o Caddy real depende de autorização do proprietário; nenhum arquivo de deploy/Zrok foi alterado
- [x] Console operacional allowlisted/auditado, sem terminal; confirmação/lock/timeout/RBAC: allowlist IPC fixa (inclui `server:audit:list`), confirmação de alteração de endereço na UI, `MutationGuard` (lock + cooldown), `withTimeout`, RBAC via login administrativo/`safeStorage` e refresh apenas em 401; trilha `audit-log.jsonl` append-only com redação defensiva
- [x] Indicadores com URL, origem, timestamp, validade, latência, TLS: cartão “TLS e conexão” em Infraestrutura com URL/origem/timestamp/validade/dias restantes/subject/issuer/SAN/CA/protocolo/cifra/latência; trilha de auditoria visível em Logs
- [x] Testes de TLS, IPC allowlist, auth expirada, CSRF/replay, logs redigidos, endpoints públicos sem admin: `npm test` 32/32 (inclui TLS confiável/autoassinado recusado/mismatch de hostname, auditoria redigida, guard/cooldown/timeout, política de refresh, allowlist IPC, `/health`/`/ready` sem admin); `npm run test:ui` 21/21; `npm run test:overview` 10/10; `npm run typecheck` e `npm run build` OK; runbook `docs/server-app/TLS_CA_RUNBOOK.md`

### Onda 8 — Backups, tarefas e Community Scripts
- [x] Auditoria de escopo/retenção/checksums/restore isolado e RPO/RTO: `C:\GasFlowBackups\official` tem 20 diretórios (13 bundles válidos com SHA-256, 1 sem `SHA256SUMS`, 6 vazios); último válido `20261224-132146` com hash conferido (idade ~21,8 h; RPO nominal 24 h); restore isolado em Postgres descartável exit 0 em 1,10 s, 86 tabelas, `alembic_version=c4d5e6f7a8b9` (head), 6 produtos/5 pedidos/4 tenants/6 usuários; `whatsapp.tgz` com `PRAGMA quick_check=ok` (13 tabelas, `lists=10`); retenção não aplicada; `[!]` segunda cópia/DR (`Z:` ausente), execução de hoje `0xC000013A`, `.env` em texto claro em `env-backups`, RTO de desastre não homologado; script `verify-official-backup.ps1` criado e testado; evidência em `docs/home-server/ONDA-8-BACKUPS-TAREFAS-COMMUNITY-SCRIPTS.md`
- [x] Inventário e consolidação de tarefas duplicadas com lock/stale recovery: inventário completo em `ONDA-8-...md`; `GasFlow Official Backup` ativa sem watchdog próprio; `GasFlow Backup Internal`/`Watchdog` legadas ainda Ready (resultado `0x8007010B`, log parado em 14/12) e colidem às 03:15; `GasFlow Backup SSD*` já Disabled; `backup-official.ps1` tem lock por PID com stale recovery, mas sem `try/finally`; `consolidate-backup-tasks.ps1` criado em dry-run (exit 0, `NO_CHANGES`) — `[!]` `-Apply` exige autorização do proprietário
- [x] Parecer de compatibilidade de Community Scripts (sem instalar/alterar rede): Proxmox VE/Incus (Linux), não se aplica ao host Windows 11 + Docker Desktop + WSL2; nenhuma instalação/download/rede alterada; parecer na seção 5 de `ONDA-8-...md`

### Onda 9 — Homologação
- [x] Matriz integrada de testes (backend, frontend, WhatsApp, Desktop, IA, Site, Mapas, Server, Infra) — ver seção 2 de `docs/RELATORIO-FINAL-HOMOLOGACAO.md`; backend suíte completa 3507 passed/42 skipped/0 failed (814,04 s, 25/12; 3 regressões de teste corrigidas em `b88cdc2`), frontend 594/594, WhatsApp 198/198, Desktop 172/172, Server-app 63/63, Mobile 403, Agent 31; E2E Playwright `[!]` não executado (`e2e/node_modules` ausente)
- [x] Builds/artefatos com versão/SHA/hash/smoke test; deploy somente com gate — builds locais de frontend/vite, WhatsApp, Desktop, Server-app e Agent exit 0; hashes na seção 4 do relatório final; smoke somente leitura 25/12 (6 containers healthy, `/health`, `/ready`, catálogo vazio, migração head, Zrok 200); nenhum deploy/restart/migração executado
- [x] Checklist dos 25 itens com prova/data/SHA — seção 5 do relatório final; itens externos permanecem `[!]`
- [x] `docs/RELATORIO-FINAL-HOMOLOGACAO.md` + árvore limpa e sincronizada — relatório criado/rastreado e commitado; push não destrutivo para `origin/main` ao final

## 4. Diário de execução

### 2026-12-24 · Onda 1 — encerramento
- Relatório `docs/ONDA-1-DIAGNOSTICO.md` criado e preservado.

### 2026-12-24 · Onda 2 — início
- Revalidação de estado: main limpa, HEAD=origin/main=`8e31090`.
- Inventário WhatsApp: motor Baileys único; removidos `whatsapp-web.js`/Puppeteer do código, lockfile, Dockerfile, composes e CI; removido `wa-web-panel` (Desktop/WebView) e `WhatsAppWebPanelPage` (frontend); settings migra removendo `waWebPanel`.

### 2026-12-24 · Onda 2 — execução e testes (America/Belém, UTC-3)
- Arquivos principais: `whatsapp/src/provider/provider-manager.ts` (somente Baileys; sem `EngineName` duplo/WA_ENGINE), `whatsapp/src/provider/baileys-engine.ts` (pairing code nunca logado), `whatsapp/package.json` + `package-lock.json`, `whatsapp/Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml`, `.github/workflows/ci.yml`, `desktop/src/main/{index,config,app-helpers}.ts`, `desktop/src/preload/index.ts`, `frontend/src/features/whatsapp/{WhatsAppPage,ConversationsPage,index}.tsx`, testes atualizados.
- Backup de sessões WhatsApp (somente leitura no container, sem restart): `C:\GasFlowBackups\whatsapp-sessions\20261224-161104\gasflow-wa-sessions-20261224-161104.tgz` (3.939 bytes, SHA-256 `2048C8E7E911A0F319B18CA8FC73FC97B6EA98002D3F2AE5C0E36202DD6616F1`); ACL restrita ao usuário/SYSTEM. Conteúdo: `baileys_auth/` e `wwebjs_auth/` vazios (0 arquivos) no container em produção.
- Testes executados: `whatsapp`: `npm run typecheck` OK, `npm test` 198 pass / 0 fail; `desktop`: `npm run build` OK, `npm test` 188 pass / 0 fail; `frontend`: `npx tsc -b --noEmit` OK, testes WhatsApp `9 pass / 0 fail`.
- Busca de resíduos: nenhuma referência a `whatsapp-web.js`/`wwebjs`/`WA_ENGINE`/`wa-web-panel` em `whatsapp/src` (exceto histórico), `desktop/src` e `frontend/src`; composes de produção e dev sem `WA_ENGINE` e sem montar `wwebjs_auth` (volume legado mantido no compose de prod apenas para rollback/backup, não montado).
- Decisão/segurança: nenhum segredo/QR/pairing code impresso; envio externo continua bloqueado por `WA_SEND_MODE` (default `dry-run`); produção não foi reiniciada nem publicada (exige gate/backup).
- Bloqueio remanescente: `[!]` conta `secondary` sem credencial de serviço real fornecida pelo proprietário; `[!]` endpoint de contatos/grupos JID/LID não existe no gateway atual — UI de conversas usa os dados reais disponíveis (nome/telefone/conta/estado/mensagens/mídia quando houver `media_url`).

### 2026-12-24 · Onda 3 — execução (America/Belém, UTC-3)
- Revalidação: `main` em `01ccb93` sincronizada com `origin/main`; alterações Onda 3/4 apenas locais, sem tocar produção/containers.
- Fluxo nativo: splash (`shell-page.ts`) → health/readiness com timeout/retry limitado (`desktop-flow.ts`) → login (padrão mostrar login; restauração apenas com `restoreSession` explícito, token no cofre do SO via `safeStorage`) → rota interna permitida; logout limpa estado e retorna ao login; deep links/redirects/popups protegidos; single-instance lock e TLS sem bypass preservados; `ipc-permissions`/allowlist do preload mantidos.
- Config: remoção de `waWebPanel` e resíduos Ollama com migração de settings sem perder demais preferências; removidos `desktop/src/main/{ai-service,ai-setup}.ts`, testes e artefatos compilados; excluídos do empacotamento.
- Frontend Desktop seguro: `frontend/src/features/auth/AuthProvider.tsx`, `frontend/src/lib/api/{session,client}.ts` usam ponte IPC/cofre e logout nativo em 401 quando sessão Desktop segura; nunca redireciona ao site público.
- Testes: `cd desktop; npm run typecheck` OK; `npm test` 172 pass / 0 fail; `frontend` `npx tsc -b --noEmit` OK; Vitest Desktop 5 arquivos 32 pass / 0 fail.
- Build Windows: primeira tentativa após remoção de exclusões obsoletas falhou em `WineVmManager.execWine`/`NsisTarget.computeScriptAndSignUninstaller` com `spawn UNKNOWN`; causa ambiental confirmada: Smart App Control (Code Integrity 3077/3118) bloqueou execução do instalador NSIS não assinado usado para gerar o uninstaller. Contorno local reversível: script NSIS explícito em `%TEMP%\opencode\gasflow-installer.nsi` definindo `UNINSTALLER_OUT_FILE` pré-extraído, sem alterar política de segurança nem desativar proteção; rebuild em validação.
- Bloqueio/limitação: `[!]` build NSIS não assinado (sem certificado Authenticode) sofre bloqueio de Smart App Control neste host; instalador final só será marcado homologado após validação de tamanho/hash/versão/asar. Nenhum segredo, sessão ou dado de produção foi alterado.

### 2026-12-25 · Ondas 3 e 4 — validação e commit
- Revalidação: `desktop` typecheck OK + 172/172 testes; backend IA 81/81 (`test_ai_diagnostics.py` + `test_ai_openrouter_core.py`); frontend `tsc -b --noEmit` OK após adicionar `api.ai.providers/usage` em `client.ts`; Vitest dos fluxos Desktop/IA/WhatsApp 81/81. Commit `97089a1` na `main` (push pendente de verificação de credencial).

### 2026-12-25 · Onda 5 — execução e testes (America/Belém, UTC-3)
- Backend: `site_operations.py` (`/api/v1/site/operations/{overview,integration,test-connection,reprocess}`), registro em `app/api/v1/router.py`, testes `backend/tests/test_site_operations.py` 16 pass / 0 fail. Autorização: anônimo 401, operador 403, admin 200; URL pública validada (scheme, userinfo, query/fragment, link-local/metadata); teste de conexão real com servidor HTTP local (sucesso e contrato inválido); reprocessamento idempotente; nenhum segredo/token no payload.
- Frontend: `SiteSalesPage` (`/app/site`, menu “Site e Vendas”), `SiteIntegrationPage` (`/app/settings/integrations/site`, link em Integrações), rotas guardadas por `settings.write` (backend exige admin). Testes `SiteSalesPage.test.tsx`, `SiteIntegrationPage.test.tsx`, `IntegrationsPage.test.tsx`, `nav.test.tsx`: 13 pass / 0 fail; `tsc` OK.
- Dados: nenhum produto, preço, estoque ou pedido fictício criado; catálogo vazio exibido como vazio; P45 permanece bloqueado pela regra existente; nenhuma migração de banco necessária.
- Produção: não alterada (sem deploy/restart); bloqueio `[!]` dados comerciais reais para publicar catálogo.

### 2026-12-25 · Onda 6 — mapa canônico, roteamento e depósito (America/Belém, UTC-3)
- Backend: `GET /api/v1/dispatch/routing-status` (também na raiz/`/api` via `_root_api_routers`), fonte única em `app/application/dispatch/geo.py`; `commercial_settings` aceita metadados opcionais do depósito (`commerce.depot_label/address/source/responsible/verified_at/precision_m`) com validação de tamanho/ISO 8601/precisão; `test_dispatch_geo.py` 8/8 + `test_commercial_settings_api.py` 8/8 + `test_site_operations.py` 17/17 (inclui superfície `/site/operations` na raiz após corrigir registro do router no `main.py`).
- Frontend: `DriverMap` com viewport inicial Belém/Icoaraci (antes Porto Alegre), camada/marcador de depósito e atribuição OSM; `DispatchBoardTab` com estado real do roteamento (OSRM × Haversine/estimativa) e toggles de camadas; `CommercialSettingsPage` com metadados de confirmação do depósito; `tsc -b --noEmit` e `eslint` OK; Vitest `DispatchPage` + `CommercialSettingsPage` 23/23.
- Sem dados fictícios: nenhuma coordenada de depósito, rota ou posição inventada; bloqueio `[!]` coordenada oficial do proprietário permanece; E2E visual em navegador não executado nesta sessão.
- Produção: não alterada (sem deploy/restart).

### 2026-12-25 · Onda 7 — GasFlow Server (America/Belém, UTC-3)
- TLS: `DEFAULT_CONFIG.baseUrl` passou de `https://127.0.0.1` (fora do SAN do Caddy) para `https://gasflow.home`; `security.ts` ganhou `loadTrustedCa`/`buildStrictTlsOptions` (CA interna via `GASFLOW_SERVER_CA_PATH` somada às raízes, `rejectUnauthorized: true` sempre); `probe.ts` usa a política e mensagens seguras; novo `tls-info.ts` conecta em TLS estrito e expõe `subject`/`issuer`/SAN/validade/dias restantes/fingerprint/protocolo/cifra/URL-origem, sem bypass.
- Console: `audit-log.ts` (append-only, redação de senha/token/Bearer/JWT/credencial em URL), `mutation-guard.ts` (lock por ação, cooldown, `withTimeout`), `auth-policy.ts` (refresh só em 401, sem token de ambiente, com refresh no cofre); `ipc.ts` audita `config.set`/`auth.login`/`auth.logout`, valida payloads, aplica guard/timeout e expõe `server:audit:list`; `index.ts` registra `app.ready`; `preload` só invoca canais literais da allowlist.
- UI: `Settings` exige confirmação explícita para alterar o endereço e documenta CA/auditoria; `Infrastructure` mostra cartão “TLS e conexão” (URL, origem, timestamp, validade, latência, protocolo/cifra, subject/issuer/SAN, confiança); `Logs` mostra “Auditoria local”; `bridge.ts`/`diagnostics.ts` tipam e sanitizam o payload TLS (compatível com ponte antiga sem TLS).
- Testes: `server-app` `npm run typecheck` OK; `npm test` 32/32; `npm run test:ui` 21/21; `npm run test:overview` 10/10; `npm run build` OK. Fixtures autoassinados de teste em `tests/fixtures/tls-fixture.cjs` (não são material de produção).
- Runbook criado em `docs/server-app/TLS_CA_RUNBOOK.md`; README do server-app atualizado.
- Sem alterações em `deploy/`, Zrok, Caddyfile ou produção; bloqueios `[!]`: configurar/instalar a CA no host e validar contra o Caddy real (exige autorização do proprietário), gerar instalador NSIS novo (Smart App Control sem Authenticode) e validar login/refresh contra o backend real com credencial do proprietário.

### 2026-12-25 · Onda 8 — backups, tarefas e Community Scripts (America/Belém, UTC-3)
- Auditoria somente leitura de `C:\GasFlowBackups`: `official\` com 20 diretórios (14 com os 3 artefatos, 13 com `SHA256SUMS` conferido, 1 sem hash, 6 vazios, 1 com `manifest.json`); último bundle válido `20261224-132146` com SHA-256 OK e idade de 21,82 h; `verify-official-backup.ps1` (novo, somente leitura) retornou `STATUS=OK` exit 0.
- Restore isolado executado: `postgres:16-alpine` descartável com tmpfs, `pg_restore --no-owner --no-privileges --exit-on-error` exit 0 em 1,10 s, 86 tabelas públicas, `alembic_version=c4d5e6f7a8b9` (head do repo e da produção), contagens `auth_tenants=4`, `auth_users=6`, `products=6`, `orders=5`, `order_items=5`, `inventory=4`; container removido (`CONTAINER_LEFT=False`), nenhum volume de produção tocado. `whatsapp.tgz` extraído em temp: `PRAGMA quick_check=ok`, 13 tabelas, `lists=10`, demais contagens 0; `baileys_auth` vazio (igual à produção).
- Tarefas: `GasFlow Official Backup` (diária 03:15, agora com resultado `0xC000013A` em 25/12 10:05:34, sem watchdog própria); `GasFlow Backup Internal` e `Watchdog` legadas ainda Ready (resultado `0x8007010B`, `LAST_STATUS=FALHOU`, log parado em 14/12) e colidindo às 03:15; `GasFlow Backup SSD*` Disabled; `GasFlow Official SSD Sync` Ready sem `Z:` (exit 0 silencioso, sem segunda cópia). Criado `consolidate-backup-tasks.ps1` (dry-run por padrão; execução sem `-Apply` retornou `DRY_RUN=NO_CHANGES`, exit 0) — nenhuma tarefa alterada.
- Retenção/RPO/RTO documentados em `docs/home-server/ONDA-8-BACKUPS-TAREFAS-COMMUNITY-SCRIPTS.md`: sem limpeza automática; RPO nominal 24 h / atual ~21,8 h; RTO medido do dump 1,10 s (ciclo 27,6 s); `.env.production` em texto claro em `env-backups` sinalizado sem ser lido.
- Community Scripts: parecer mantido (Proxmox VE/Incus, não se aplica a Windows 11 + Docker Desktop + WSL2); nada instalado/baixado; nenhuma alteração de rede/firewall/DNS/Zrok.
- Produção não alterada (sem restart/deploy/remoção de tarefas/arquivos); bloqueios `[!]` registrados no documento da Onda 8.

### 2026-12-25 · Onda 9 — homologação integrada e fechamento (America/Belém, UTC-3)
- Revalidação de estado: `main` com 5 commits locais à frente de `origin/main` (`01ccb93`); unique untracked `docs/RELATORIO-FINAL-HOMOLOGACAO.md` (rascunho da sessão anterior). Preservado o trabalho e continuado a partir dele.
- Correções reais da matriz: 1ª execução completa do backend falhou em 3 testes (`test_app_integrity`, `test_persistent_mounts_are_preserved`, `test_stateful_dirs_have_declared_volumes`). Causas: auditor de IPC não lia o shell nativo `desktop/src/main/shell-page.ts`; dois testes ainda exigiam o mount legado `wwebjs_auth`, removido na Onda 2. Correções: `backend/tests/integrity_audit.py` inclui o shell nativo; testes de compose atualizados para Baileys único + novo guard `test_legacy_wwebjs_auth_is_not_mounted`. Foco 7 passed; suíte completa reexecutada: 3507 passed, 42 skipped, 0 failed (814,04 s, exit 0). Commit `b88cdc2`.
- Smoke somente leitura 25/12 ~12:15 UTC-3: `docker ps` 6 containers healthy (uptime ~1h35m); `/health` → `{"status":"healthy"}`; `/ready` → `database:ok, redis:ok, whatsapp:ok`; catálogo público `[]` e `ordering_enabled:false`; `alembic_version = c4d5e6f7a8b9`; Zrok público HTTP 200. Nenhum restart/deploy/migração/alteração de produção.
- Documentação: `docs/RELATORIO-FINAL-HOMOLOGACAO.md` preenchido com resultado real da suíte completa e dos hashes; plano atualizado (tabela, checklist e diário).
- Push: `--dry-run` validou credencial (`01ccb93..b88cdc2`, exit 0); push não destrutivo para `origin/main` executado no encerramento.
- Bloqueios externos `[!]` permanecem os da seção 6 do relatório final (credencial `secondary`, coordenada do depósito, dados comerciais reais, CA interna no host/validação Caddy real, instalador NSIS novo, tarefas legadas de backup, segunda cópia/DR, watchdog/retenção, `.env.production` em `env-backups`, E2E Playwright, deploy em produção).

## 5. Finalização operacional — 2026-12-25

- **SSD externo:** reconectado em `Z:` (`GASFLOW-BACKUP`, NTFS, disco USB `Mass Storage Device`, serial `116AC2101219`, `Disk 1`, `Healthy`, não é sistema/boot). GUID atual do volume `27b24345-6346-4af5-99c2-1a60916597ea` substitui o GUID histórico `0a2a0bd7-...`. Identidade host-only em `C:\ProgramData\GasFlow\backup-ssd.identity.json`.
- **Backup oficial:** `backup-official.ps1` reescrito (descoberta por labels Compose, `pg_dump -Fc`, `VACUUM INTO` + `quick_check` do SQLite, sessão/uploads sem `wwebjs_auth`/`export`, configs não secretas + CA pública, `manifest.json`/`SHA256SUMS`/`MANIFEST.sha256`/`STATUS`, histórico append-only, lock `try/finally` e timeouts). Execução manual 13:02 UTC-3 → bundle `20261225-130211` `COMPLETO`; `verify-official-backup.ps1` `STATUS=OK`. Testes PS: 12/12.
- **Sync:** `sync-official-ssd.ps1` reescrito (serial+GUID+rótulo+filesystem+marcador, exits não zero, cópia temporária + hash no destino, sem apagar); gate de cifragem ativo. `C:` e `Z:` sem BitLocker e sem chave pública GPG → `SSD_STATE=ENCRYPTION_REQUIRED` (exit 6). Cópia externa do bundle novo: `[!]` pendente do proprietário.
- **Restore:** a partir do SSD (bundle legado `20261224-132146`) em `postgres:16-alpine` descartável (`--network none`, `--tmpfs`): exit 0, 86 tabelas, `alembic=c4d5e6f7a8b9`, contagens iguais à produção; `whatsapp.tgz` `quick_check=ok`; container removido. Bundle novo local também restaurado (exit 0, 1 s, 86 tabelas; `quick_check=ok`; `docker compose config` exit 0 com `--env-file .env.production`).
- **ACL:** `C:\GasFlowBackups\env-backups` restrita a `SYSTEM`, `Administradores` e `marcos-gas\marcos gas`; ACL anterior em `C:\ProgramData\GasFlow\acl-backups\env-backups-acl-20261225-131655.txt`; conteúdo continua em texto claro `[!]`.
- **TLS:** CA pública do Caddy exportada para `%LOCALAPPDATA%\GasFlow\caddy-root-ca.crt`; já em `Cert:\CurrentUser\Root` (thumbprint `FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C`); `GASFLOW_SERVER_CA_PATH` em `HKCU:\Environment`; `/health` e `/ready` reais = 200 com validação estrita (`Invoke-WebRequest`, Node `https`, `probeStatus`/`probeReady`); `curl.exe` schannel exige `--ssl-no-revoke` (CA sem CRL/OCSP).
- **E2E:** `npm ci` + Chromium 1259; stack isolado `docker-compose.e2e.yml` em `127.0.0.1:8080` (projeto `gasflow-e2e-verify`, volume novo) → **21 passed, 1 skipped, 0 failed**, exit 0, 3,2 min; 1 skipped = sessão WhatsApp pareada; stack removido (`down -v`).
- **Tarefas:** nenhuma alterada; `consolidate-backup-tasks.ps1` dry-run `DRY_RUN=NO_CHANGES tasks_to_disable=2`; `GasFlow Backup Internal`/`Watchdog` seguem Ready `[!]` (aplicar somente após réplica externa comprovada).
- **Desktop/NSIS:** Smart App Control ativo (`VerifiedAndReputablePolicyState=1`) e sem certificado Authenticode; NSIS novo continua bloqueado `[!]`. ZIP portátil de `win-unpacked` gerado e removido a pedido do proprietário.
- **Revalidação:** `server-app` typecheck + `test:all` 32+21+10 passed/0 failed; suíte completa do backend reexecutada após as mudanças: 3506 passed, 42 skipped, 1 failed em 1079,56 s — a única falha foi um teste desatualizado (`test_prod_stack_config.py` ainda exigia `Test-Path "Z:\\"` do sync antigo); teste ajustado ao contrato atual (identidade por serial/GUID, `ABSENT` com exit não zero, gate de cifragem) e reexecutado: 26 passed / 0 failed. Produção mantida com 6 containers `healthy` sem restart/deploy/migração.
- **Documento de evidência:** `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md`; relatório atualizado na seção 9.
- **Commits da finalização:** `1df6373` (scripts/testes de backup), `1fa0230` (docs), mais commits de ajuste do teste de stack e registro final; push não destrutivo para `origin/main`.

## 6. Atualização de fechamento — 2026-12-26

- **Git:** início em `23ab2a4` (`HEAD == origin/main`, árvore limpa); commit de
  código `6a8c1b2` (retry de Docker no backup, retenção em dry-run, reaplicação
  de ACL no `.env.production`) + commit de documentação; push normal para `main`.
- **Backup:** falha agendada de 07:59 diagnosticada (stack ainda subindo após
  boot) e corrigida; bundle local novo `20261226-095324` `COMPLETO` e verificado
  (`STATUS=OK`, exit 0).
- **SSD criptografado/cópia externa:** continua `[!]` bloqueado (BitLocker Off em
  `C:`/`Z:`, sem chave GPG); `sync-official-ssd.ps1` retorna
  `ENCRYPTION_REQUIRED` (exit 6). SSD também apresentou desconexão USB
  transitória (voltou com a mesma identidade) — verificar conexão física.
- **Restore a partir do SSD:** bundle v2 `20261225-130211` restaurado isolado
  (exit 0, 86 tabelas, head `c4d5e6f7a8b9`, contagens iguais; SQLite `ok`).
- **Tarefas/retenção/watchdog:** nenhuma tarefa alterada; retenção criada em
  dry-run (6/6 testes); watchdog oficial segue não instalado.
- **Testes:** PS 12/12 + 6/6; server-app typecheck + 32/21/10; backend completo
  3502 passed, 42 skipped, 5 failed ambientais (`ortools.dll` bloqueada pelo
  Smart App Control); contrato `test_prod_stack_config.py` 26/26; E2E não
  reexecutado em 26/12 (postgres do stack isolado não ficou saudável; stack
  removido; produção intocada).
- **Produção:** 6 containers `healthy`, `/health`/`/ready` 200, Zrok 200,
  catálogo público vazio e `ordering_enabled=false`; nenhum deploy/restart/
  migração. Veredito atual: `PENDENTE DO PROPRIETÁRIO`.

## 7. Terceiro ciclo — 2026-12-26 (10:21–11:40 UTC-3)

- **Reconciliação:** Git limpo em `8f6d73a`; SSD `Disk 1` `116AC2101219` em
  `Z:` (Healthy); BitLocker Off em `C:`/`Z:`; sem GPG; 6 containers healthy;
  `/health`, `/ready` e `/` 200 via TLS estrito (SNI `gasflow.home`); Zrok 200;
  compose prod `config -q` exit 0; alembic `c4d5e6f7a8b9`.
- **Backup:** `20261226-095324` `COMPLETO` (`STATUS=OK`, `AGE_HOURS=1.56`,
  hashes OK); retenção dry-run `STATE=NOTHING_TO_PRUNE`; sync SSD
  `ENCRYPTION_REQUIRED` exit 6.
- **Tarefas/watchdog:** 17 XMLs exportados
  (`C:\ProgramData\GasFlow\task-backups\20261226-102500`); causa do
  `2147942667` = `0x8007010B` ERROR_DIRECTORY (diretório legado inexistente);
  consolidação dry-run `tasks_to_disable=2`; novo
  `watchdog-official-backup.ps1` testado 8/8, execução real `STATUS=WARN`, não
  instalado.
- **E2E:** causa do PostgreSQL isolado era o healthcheck curto para `initdb`
  (~2m50s); ajustado `docker-compose.e2e.yml` (`start_period: 180s`,
  `retries: 30`); execução final **20 passed, 2 skipped, 0 failed**, exit 0,
  2,1 min; stack `gasflow-e2e-verify` removido com `down -v`.
- **Testes:** backend completo 3502 passed, 42 skipped, 5 failed ambientais
  (`ortools.dll`/SAC); foco WhatsApp 205/205; `test_prod_stack_config.py`
  26/26; WhatsApp service 198/198; server-app 32/21/10; frontend 594/594;
  mobile 375/375 + 28/28; desktop 172/172; PS 12/12, 6/6, 8/8. Logs em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`.
- **Pendências:** cifragem/recovery key, correção física do SSD, consolidação
  autorizada, watchdog instalado, WhatsApp `secondary`, coordenada do depósito,
  catálogo/P45, certificado Authenticode NSIS e gate de deploy. Veredito:
  `PENDENTE DO PROPRIETÁRIO`.

## 8. Quarto ciclo — 2026-12-26 (auditoria de criptografia do SSD; bloqueado)

- **Veredito:** `BLOQUEADO / PENDENTE DO PROPRIETÁRIO`. Fase 0 concluída;
  criptografia **não iniciada**; nenhuma recovery key gerada/armazenada;
  `AUTORIZO CRIPTOGRAFAR Z:` não solicitado; `C:` e `Z:` intactos.
- **Identidade/saúde:** `Disk 1` `Mass Storage Device`, serial
  `116AC2101219`, USB, GPT, Healthy/Online; `Z:` `GASFLOW-BACKUP` NTFS
  Healthy, GUID `27b24345-6346-4af5-99c2-1a60916597ea`, 111,77 GiB (110,65
  livres); marcador confere; host `MARCOS-GAS` (`marcos gas`, admin), Windows
  11 Home Single Language build 26300 (`CoreSingleLanguage`);
  `Get-PhysicalDisk` Healthy/OK, contadores 0 erros; `chkdsk Z:` somente
  leitura exit 0, sem problemas, 0 KB defeituosos, volume não sujo.
- **BitLocker:** `C:` e `Z:` `FullyDecrypted`, `ProtectionStatus=Off`,
  `EncryptionMethod=None`, sem protetores, auto-unlock desabilitado. Feature
  opcional `BitLocker` `Enabled`, mas Home não suporta habilitar BitLocker To
  Go (documentação Microsoft: Pro/Enterprise/Pro Education/SE/Education);
  nenhuma ativação tentada. Método planejado (não executado): XTS-AES 256,
  volume inteiro, senha + recovery password 48 dígitos, sem auto-unlock;
  `gpg --list-keys` vazio.
- **Cópia independente:** `C:\GasFlowBackups\ssd-pre-encryption-20261226`
  (robocopy exit 1 = OK, 11.368 arquivos, 1.022,75 MiB, 0 falhas;
  `COPY_VERIFY match=11368 diff=0 missing=0`; manifesto `SHA256SUMS-ssd.txt` e
  `phase0-ssd-source-sha256.txt` SHA-256
  `d737260dbc64f23b688edc10ef67cb611b2ded23ae51b70744a71c9d79ac3318`; ACL
  restrita). Local prévio: 11.356 iguais, 0 divergentes, 8 ausentes.
- **Backups/sync/restore:** `verify-official-backup.ps1` `STATUS=OK`,
  `LATEST_VALID_BUNDLE=20261226-095324`, `AGE_HOURS=2.63`; `sync-official-ssd.ps1`
  `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6, sem cópia nova; restore da cópia
  cifrada não executado (Fases 3–6 não iniciadas).
- **Instabilidade USB:** 123 eventos disco/NTFS em 7 dias (20, 22, 24 e
  25/12; último 25/12 12:39:34 gravação interrompida no GUID atual) e
  desconexão em 26/12 ~09:15–09:50 → gate de Fase 0 reprovado.
- **Tarefas:** nenhuma alterada; `GasFlow Official SSD Sync` Ready, última
  12:04:15 result 6, próxima 12:34:14, gatilho `PT30M`, `marcos gas`, Highest,
  Interactive; `GasFlow Official Backup` próxima 27/12 03:15. Modalidade A
  (manual) quebra o sync após reboot até o desbloqueio; B (auto-unlock)
  desabilitado. Proposta: corrigir conexão física + edição suportada **ou**
  GPG por arquivo com chave privada offline; não implementado.
- **Próximo passo:** corrigir/reavaliar a conexão física, decidir
  edição/alternativa e agendar a cerimônia interativa de recovery password;
  só então `AUTORIZO CRIPTOGRAFAR Z:` e Fases 3–7. Logs `phase0-*.log` em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`; detalhes em
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §13.

## 9. Quinto ciclo — 2026-12-26 (backup remoto Restic; Fase 0 bloqueada)

- **Fase 0 do backup remoto:** `BLOQUEADO POR AUSÊNCIA DE SERVIDOR REMOTO` — o
  proprietário confirmou que não existe segundo equipamento físico nem acesso externo.
  Apenas auditoria somente leitura e preparação técnica foram executadas.
- **Home Server:** `MARCOS-GAS`; `restic` e WireGuard não instalados; Docker 29.10.2;
  LAN `192.168.0.0/24`; `verify-official-backup.ps1` exit 0 `STATUS=OK`
  (`20261226-095324`); SSD `Z:` saudável e inalterado; cópia independente preservada.
- **Log:** `C:\ProgramData\GasFlow\logs\remote-backup\phase0-audit-20261226-135243.log`.
- **Documento:** `docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md`; modelos em
  `deploy/remote-backup/`. Nada de produção foi alterado.
- **Próximo passo:** segundo equipamento físico em outro local com endpoint WireGuard
  alcançável; depois Fases 1–8 e homologação.
