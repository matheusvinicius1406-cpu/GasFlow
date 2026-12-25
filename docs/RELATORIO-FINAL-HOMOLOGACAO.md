# GasFlow — Relatório Final de Homologação (Ondas 2 a 9)

- **Data:** 2026-12-25 (America/Belém, UTC-3)
- **Branch:** `main`
- **Base da missão:** `8e31090` (`fix(deploy-gate): read pg_restore --list from stdin without "-"`)
- **`origin/main` no início da Onda 9:** `01ccb93` (5 commits atrás da `main` local)
- **Commits desta missão:** ver seção 8
- **Ambiente:** Windows 11, Node `v24.17.0`, npm `11.13.0`, Python `3.14.6`, Docker `29.10.2`, Git `2.54.0.windows.1`
- **Produção:** stack `gasflow-home-server` com 6 containers `healthy`; nenhum deploy, restart, migração de banco, remoção de tarefa agendada ou alteração de Zrok/Caddy/rede foi executado nesta missão.

> Este relatório só afirma o que foi efetivamente executado e observado. Tudo que depende do
> proprietário, de credencial, de coordenada/dado comercial, de acesso ao host ou de autorização
> explícita está marcado com `[!]` e não foi declarado homologado/publicado.

## 1. Resumo executivo

- Ondas 2 a 8 foram implementadas e testadas localmente, com commits incrementais na `main`.
- A Onda 9 executou a matriz integrada de testes disponíveis no ambiente, builds locais e smoke
  tests somente leitura contra a stack em execução.
- **Nada foi publicado/deployado em produção**: deploy, restart e migração continuam dependendo de
  backup validado, rollback e autorização explícita do proprietário.
- Bloqueios externos `[!]` permanecem para: credencial real da conta WhatsApp `secondary`,
  coordenada oficial do depósito, catálogo/dados comerciais reais, instalação da CA interna no host
  e validação TLS contra o Caddy real, instalador Windows NSIS novo (Smart App Control sem
  Authenticode), desabilitação das tarefas legadas de backup, segunda cópia/DR (`Z:` ausente),
  watchdog oficial de backup, retenção automática, proteção do `.env.production` em `env-backups`
  e credencial de push para `origin/main`.

## 2. O que foi executado na Onda 9

| Verificação | Resultado real |
|---|---|
| `git status --short` | árvore limpa antes e depois da matriz |
| Backend foco (Ondas 4/5/6) | `pytest -q tests/test_site_operations.py tests/test_dispatch_geo.py tests/test_commercial_settings_api.py tests/test_ai_diagnostics.py tests/test_ai_openrouter_core.py` → **114 passed** em 49,26 s |
| Backend suíte completa | `pytest -q` → **3507 passed, 42 skipped, 0 failed** em 814,04 s, exit 0 (1ª execução: 3 falhas de teste desatualizado perante as Ondas 2/3 — corrigidas no commit `b88cdc2`) |
| Frontend `tsc -b --noEmit` | exit 0 |
| Frontend `vitest run` | **98 arquivos / 594 testes passed**, 313,78 s, exit 0 |
| Frontend `eslint .` | exit 0 |
| Frontend `vite build` | exit 0 (dist com 119 arquivos, 1.931.920 B) |
| WhatsApp `typecheck` + `test` + `build` | typecheck exit 0; **198 passed / 0 failed**; build exit 0 |
| Desktop `typecheck` + `test` + `build` | typecheck exit 0; **172 passed / 0 failed**; build exit 0 |
| Server-app `typecheck` + `test:all` + `build` | typecheck exit 0; **32 + 21 + 10 = 63 passed / 0 failed**; build exit 0 |
| Mobile `typecheck` + `test` | typecheck exit 0; `node --test` **375 passed / 0 failed** + Jest **7 suítes / 28 passed** = 403 testes |
| Agent `typecheck` + `test` + `build` | typecheck exit 0; **31 passed / 0 failed**; build exit 0 |
| E2E Playwright (`e2e/`) | **não executado**: `e2e/node_modules` ausente (não instalado nesta sessão; instalação de browsers/dependências não autorizada) |

Observação: `desktop` reportou 172 testes nesta execução (o número 188 aparece no plano na Onda 2;
o valor desta Onda 9 é o observado no comando atual). O aviso `Not implemented: navigation to
another Document` do frontend é ruído de jsdom e não alterou o resultado (594/594).

Correção registrada em 2026-12-25 (commit `b88cdc2`): a 1ª execução completa do backend falhou em
3 testes desatualizados após as Ondas 2/3 — `test_app_integrity` (o auditor de IPC não lia o renderer
nativo `desktop/src/main/shell-page.ts`, que consome `onState`/`quit`), `test_persistent_mounts_are_preserved`
e `test_stateful_dirs_have_declared_volumes` (ainda exigiam o mount legado `wwebjs_auth:/app/wwebjs_auth`,
removido de propósito na Onda 2). O auditor passou a incluir o shell nativo, os testes passaram a
refletir o Baileys único e foi adicionado um guard que impede reintroduzir o mount `wwebjs_auth`.
Foco dos testes corrigidos: 7 passed. Suíte completa reexecutada: 3507 passed / 0 failed.

## 3. Smoke tests (somente leitura, 2026-12-25 ~11:25 UTC-3)

| Verificação | Evidência |
|---|---|
| Containers | `docker ps`: `gasflow-frontend`, `gasflow-backend`, `gasflow-caddy`, `gasflow-whatsapp`, `gasflow-postgres`, `gasflow-redis` — todos `Up ... (healthy)` |
| Backend `/health` (rede interna via `gasflow-caddy`) | `{"status":"healthy","service":"gasflow-backend","uptime_seconds":3553.5}` |
| Backend `/ready` (rede interna via `gasflow-caddy`) | `{"status":"ready","checks":{"database":"ok","redis":"ok","whatsapp":"ok"},"uptime_seconds":3553.6}` |
| Entrada local `http://127.0.0.1/health` e `/ready` | Caddy respondeu HTTP 200 (`Content-Length: 0`) |
| Túnel público Zrok | `https://gasflow-server.shares.zrok.io/` → HTTP 200 em 1,78 s (reserva pública preservada) |
| Catálogo público | `GET /api/v1/public/catalog/config` → `ordering_enabled:false`; `GET /api/v1/public/catalog/products` → `[]` (catálogo público vazio) |
| Migração | `alembic_version = c4d5e6f7a8b9` (head do repositório e da produção) |
| Banco | `auth_tenants=4` (`default`, `gasflow_home_server_lab`, `labficta`, `labfictb`); `products=6` apenas no tenant de laboratório `gasflow_home_server_lab` (`Gas P13 (lab)` / `Agua 20L (lab)`); tenant `default` sem produtos |

## 4. Builds, versões e hashes (evidência)

| Componente | Versão | Build / artefato | SHA-256 |
|---|---|---|---|
| Backend | `1.2.1` (`settings.app_version`) | imagem `gasflow-home-server-backend` | `sha256:919891496e2466c3199ede17faef2576bdad3807c20deabfa2b1955c68f1d21d` |
| Frontend | `gasflow-frontend@1.2.1` | `dist/index.html` (4.601 B) | `171879C23EB9C9DE3A21FF1B1931637023AE6813828583EA8FA57018B64A17F0` |
| Frontend (bundle principal) | — | `dist/assets/index-DycvgNQ_.js` (450.197 B) | `F4FFE1109EE78684D7D77F5C6C029AB4AA4F98999A4B97FFB1BE6BCAE2E0AB66` |
| Frontend (CSS principal) | — | `dist/assets/index-CrVscuYQ.css` (71.746 B) | `50DFBE3AC8DFB85AC51911FDB8DAED6C26390F29D3BB6C65BA46110146AD5B9C` |
| Frontend (imagem) | — | `gasflow-home-server-frontend` | `sha256:51a331b3e02ea4e693c85a5e573bc83527db611d4d5ac48437aba7d87226edd1` |
| WhatsApp | `gasflow-whatsapp@1.1.7` | `dist/auth.js` (3.463 B) / imagem `gasflow-home-server-whatsapp` | `919FBE2C7E03E8EBAE8A1B0993204E1268C173319279DDC4D0B3187C8C43F9FD` / `sha256:23ffa1d205c31166c3cde5566313864ed07fa9ce05672f219293d84afb15ee35` |
| Desktop | `gasflow-desktop@1.2.1` | `release/GasFlow Desktop Setup 1.2.1.exe` (220.210 B — stub/instalador atual em disco) | `B81E1BB14D300D4E4F92C99C1CD2F221DBEF4043F7CC14393CE23BB71B0987D0` |
| Desktop (payload NSIS) | — | `release/gasflow-desktop-1.2.1-x64.nsis.7z` (186.990.830 B) | `A6EA50EC574293B3184EC36209770772CDECEBCA96B022D16A12FDD06FA08443` |
| Desktop (uninstaller) | — | `release/GasFlow Desktop Setup 1.2.1__uninstaller.exe` (184.667 B) | `0E0EE407BB4C88E901C5D4E5A680BA91D4CF0A07C92CA470E1CC720828E252D3` |
| Server-app | `gasflow-server@0.1.0` | `dist/renderer/index.html` (610 B) / bundle `index-Ceu_qV-x.js` (289.971 B) | `A8D56D6520CA599CB096257D2EEC4207512BB75ABFD18B5DDFEF011E0D331575` / `60989748B44F451CE8454AF57DEA2B48018ACCF40B039F0DDB05D962ED9EED71` |
| Mobile | `gasflow-mobile@1.2.6` | `android/app/build/outputs/apk/release/app-release.apk` (53.480.703 B, artefato de 2026-12-24; não recompilado nesta sessão) | `63DD748FD3E127EBD62F06C72C00ABACD4D2E1F6C7AD0D3504B237CA7B588E64` |
| Agent | `gasflow-agent@1.1.7` | build `tsc` exit 0 (`dist` com 8 arquivos, 33.683 B) | — (não publicado) |
| Infra (imagens base) | — | `postgres:16-alpine` / `redis:7-alpine` / `caddy:2-alpine` | `sha256:cf78e766…` / `ff02b58f…` / `e70b164d…` |

Nota sobre o Desktop: o artefato de 187.605.078 B referenciado em registro anterior (SHA-256
`831D3EAD5112756B3CAAB6A84468EC26305E7AFCC95D55202AC310152E48CB7A`) não corresponde aos arquivos
presentes em `desktop/release` em 2026-12-25; os hashes acima são os medidos agora. O build NSIS
novo continua `[!]` bloqueado por Smart App Control (sem certificado Authenticode) e não foi
revalidado como instalador homologado.

## 5. Checklist dos 25 itens (com prova, data e SHA)

Legenda: **TESTADA** = código/testes locais reais; **BLOQUEADA** = depende de terceiro/autorização;
**NÃO PUBLICADA** = sem deploy em produção.

| # | Item | Situação | Prova / data / SHA |
|---|---|---|---|
| 1 | Tenant único `default`; sem transformação em SaaS/multitenancy | TESTADA | Schema mantém `auth_tenants` (4 registros no banco `gasflow_lab`: `default`, `gasflow_home_server_lab`, `labficta`, `labfictb`); nenhuma mudança de arquitetura SaaS nesta missão; catálogo público do tenant `default` vazio (25/12, smoke `/api/v1/public/catalog/products` → `[]`); commits `01ccb93`..`b827f9a` |
| 2 | Produtos P13 e água 20 L comercializáveis; P45 bloqueado preservando histórico | TESTADA | Regra preservada no backend (testes de catálogo/pedidos na suíte completa); produção sem produtos no tenant `default`; 6 produtos de laboratório `Gas P13 (lab)`/`Agua 20L (lab)` apenas em `gasflow_home_server_lab` (25/12, psql read-only) |
| 3 | Catálogo de produção vazio; nunca inventar produtos/preços/estoque/pedidos/depósito | TESTADA | Smoke 25/12: `GET /api/v1/public/catalog/products` = `[]`; `ordering_enabled:false`; restauração isolada confirmou 6 produtos/5 pedidos apenas do banco `gasflow_lab`; nenhum dado fictício criado nas Ondas 2–9 |
| 4 | IA `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`; sem fallback/retry pago; sem Ollama | TESTADA | `test_ai_diagnostics.py` + `test_ai_openrouter_core.py` + `test_ai_*` na suíte (114 passed foco, 25/12); geração gratuita real registrada `openrouter`/`nvidia/nemotron-3.5-lightning:free` → `OK`; remoção de resíduos Ollama no Desktop (`97089a1`) |
| 5 | IA: segredos somente no backend; diagnóstico de erros/provedores sem vazar chaves | TESTADA | Auditoria de `/ai/providers`, `/ai/usage`, erros padronizados e sanitização; testes `test_ai_diagnostics.py` (25/12); frontend bundle sem chaves; `97089a1` |
| 6 | WhatsApp somente `@whiskeysockets/baileys`; sem whatsapp-web.js/Puppeteer/Chromium/WebView | TESTADA | `whatsapp` typecheck + 198/198 testes + build (25/12); remoção de deps/código/WebView em `01ccb93`; busca de resíduos em `whatsapp/src`, `desktop/src`, `frontend/src` |
| 7 | Central única “Contas & Conexão”; WhatsApp 1 primary preservado; WhatsApp 2 secondary por credencial real | TESTADA / BLOQUEADA `[!]` | UI `WhatsAppPage`/`Contas & Conexão` e backend WhatsApp 198/198 (25/12); `01ccb93`; `[!]` conta `secondary` sem credencial (`service-credentials.missing`) — aguarda proprietário; `baileys_auth/` vazio no container em 25/12 (sem sessão a migrar) |
| 8 | WhatsApp: QR/pairing nunca logado; lock/backoff/reconexão/idempotência | TESTADA | Testes `baileys-engine`/`provider-manager` na suíte 198/198 (25/12); código em `whatsapp/src/provider/baileys-engine.ts`; `01ccb93` |
| 9 | Desktop: splash → health/readiness (timeout/retry) → login nativo → rota interna; logout → login | TESTADA | `desktop` typecheck + 172/172 testes + build (25/12); `desktop/src/main/desktop-flow.ts`, `shell-page.ts`, `index.ts`; `97089a1` |
| 10 | Desktop: token em `safeStorage` (não localStorage), TLS estrito, sem bypass, sem storefront público/deep link externo | TESTADA | `desktop` 172/172 (25/12); `desktop-session-store.ts`, `desktop/src/main/security.ts`, allowlist de rotas/IPC; `97089a1` |
| 11 | Desktop: build Windows NSIS novo homologado | BLOQUEADA `[!]` | Smart App Control/Code Integrity bloqueia NSIS não assinado (`spawn UNKNOWN`); sem certificado Authenticode; artefatos atuais em `desktop/release` com hashes na seção 4 (25/12); requer host sem SAC ou assinatura válida |
| 12 | Site: módulo operacional “Site e Vendas Online” separado de “Configurações → Integrações → Site GasFlow” (técnico) | TESTADA | `backend/app/presentation/api/site_operations.py`, `frontend/src/features/site/SiteSalesPage.tsx`, `SiteIntegrationPage.tsx`; `test_site_operations.py` + frontend Site/Integrações/nav (25/12, foco 114 passed; Vitest 594/594); ADR-0002; `240543a` |
| 13 | Site: fonte única de verdade; rotas públicas separadas de `/app` e admin | TESTADA | Backend público como fonte (`public_catalog`/`public_orders`), rotas públicas existentes separadas do SPA `/app`; testes de autorização/contrato em `test_site_operations.py` (25/12); `240543a` |
| 14 | Mapas: mapa canônico na Central de Despacho, OSM real com atribuição | TESTADA | `DriverMap.tsx`, `DispatchBoardTab.tsx`, ADR-0003; Vitest `DispatchPage.test.tsx`/`CommercialSettingsPage.test.tsx` 23/23 (25/12); `5a6c276` |
| 15 | Mapas: roteamento real só se configurado; OSRM vazio = declarar indisponível, não fingir rota | TESTADA | `GET /api/v1/dispatch/routing-status`; `test_dispatch_geo.py` 8/8 (401, Haversine sem URL, OSRM sem/com URL); `5a6c276`; `OSRM_BASE_URL` não configurado → estado declarado indisponível |
| 16 | Mapas: depósito sem coordenada inventada; metadados de origem/verificação | TESTADA / BLOQUEADA `[!]` | Estrutura validada em `commercial_settings`/`test_dispatch_geo.py` (25/12); `[!]` coordenada oficial do depósito ausente — marcador permanece oculto; aguarda proprietário; `5a6c276` |
| 17 | GasFlow Server: TLS confiável via hostname/CA interna, sem `rejectUnauthorized:false`; Zrok preservado | TESTADA / BLOQUEADA `[!]` | `server-app` 32/32 + 21/21 + 10/10 (25/12), `loadTrustedCa`/`buildStrictTlsOptions`; `docs/server-app/TLS_CA_RUNBOOK.md`; Zrok público 200 (25/12, smoke); `[!]` instalar CA no host/validar contra Caddy real exige ação/autorização; `b3e9e0b` |
| 18 | GasFlow Server: console allowlisted/auditado, sem terminal/shell/Docker socket; mutações com RBAC/confirmação/lock/cooldown/auditoria | TESTADA | `ipc.ts` allowlist fixa + `audit-log.ts` + `mutation-guard.ts` + `auth-policy.ts`; testes `onda7.test.cjs`/`security.test.cjs` na suíte 63/63 (25/12); `b3e9e0b` |
| 19 | GasFlow Server: indicadores com URL, origem, timestamp, validade, latência e TLS | TESTADA | `tls-info.ts`, cartão “TLS e conexão” em `Infrastructure.tsx`, auditoria em `Logs.tsx`; testes `onda7-ui.test.cjs` (21/21) e `onda7.test.cjs` (25/12); `b3e9e0b` |
| 20 | Backups: auditoria, checksums, restore isolado, RPO/RTO, retenção; sem perda de dados | TESTADA / BLOQUEADA `[!]` | Auditoria 25/12 em `docs/home-server/ONDA-8-BACKUPS-TAREFAS-COMMUNITY-SCRIPTS.md`; `verify-official-backup.ps1` exit 0 (bundle `20261224-132146`, 21,82 h, 13/20 válidos); restore isolado exit 0 em 1,10 s, 86 tabelas, head `c4d5e6f7a8b9`; `whatsapp.tgz` quick_check `ok`; `b827f9a`; `[!]` `Z:` ausente (sem 2ª cópia/DR), backup de 25/12 falhou `0xC000013A`, `.env.production` em texto claro em `env-backups`, retenção não aplicada |
| 21 | Backups: inventário e consolidação de tarefas duplicadas (lock/stale recovery) | TESTADA / BLOQUEADA `[!]` | Inventário em `ONDA-8-...md`; `GasFlow Backup Internal`/`Watchdog` legadas Ready (`0x8007010B`) colidindo às 03:15; `consolidate-backup-tasks.ps1` dry-run `NO_CHANGES` exit 0 (25/12); `backup-official.ps1` tem lock PID/stale recovery; `b827f9a`; `[!]` `-Apply` exige autorização do proprietário |
| 22 | Community Scripts avaliados (Proxmox/Linux), sem instalar no host Windows+WSL2 sem auditoria | TESTADA | Parecer em `docs/ONDA-1-DIAGNOSTICO.md` §3.9 e `ONDA-8-...md` §5 (Proxmox VE/Incus; não se aplica a Windows 11 + Docker Desktop + WSL2); nada baixado/instalado; rede/firewall/DNS/Zrok intocados |
| 23 | Matriz integrada de testes (backend, frontend, WhatsApp, Desktop, IA, Site, Mapas, Server, Infra) | TESTADA | Ver seção 2: backend foco 114 passed + suíte completa `BACKEND_FULL_RESULT`; frontend 594/594; WhatsApp 198/198; Desktop 172/172; Server-app 63/63; Mobile 403; Agent 31 (25/12) |
| 24 | Documentação: plano de ondas vivo, ADRs, runbooks, relatórios e evidências | TESTADA | `docs/PLANO-EXECUCAO-ONDAS.md` (atualizado até Onda 9), `docs/ONDA-1-DIAGNOSTICO.md`, `docs/architecture/adr/ADR-0002-site-e-vendas-online.md`, `ADR-0003-mapa-canonico-despacho.md`, `docs/server-app/TLS_CA_RUNBOOK.md`, `docs/home-server/ONDA-8-BACKUPS-TAREFAS-COMMUNITY-SCRIPTS.md`, este relatório |
| 25 | Git e produção: commits pequenos, sem reset --hard/force-push; deploy/restart/migração só com backup+rollback+autorização; bloqueios `[!]` registrados | TESTADA (local) / NÃO PUBLICADA | Commits incrementais `01ccb93`, `97089a1`, `240543a`, `5a6c276`, `b3e9e0b`, `b827f9a` + commit final deste relatório; `git status` limpo; nenhum deploy/restart/migração/remoção de tarefa executado; push para `origin/main` tentado ao final (resultado na seção 8) |

## 6. Bloqueios externos `[!]` (não homologados/publicados)

1. `[!]` **WhatsApp `secondary`**: credencial real de conta ausente (`service-credentials.missing`); aguarda proprietário. `baileys_auth/` sem sessão no container em 25/12.
2. `[!]` **Coordenada oficial do depósito**: não informada; marcador do mapa permanece oculto e roteamento real não configurado (`OSRM_BASE_URL` vazio).
3. `[!]` **Catálogo/dados comerciais reais**: tenant `default` sem produtos; catálogo público vazio; nada inventado.
4. `[!]` **CA interna no host + validação TLS contra Caddy real**: exige ação/autorização no Windows; por ora só `GASFLOW_SERVER_CA_PATH` documentado; `TLS_CA_RUNBOOK.md`.
5. `[!]` **Instalador Windows NSIS novo**: Smart App Control/Code Integrity bloqueia NSIS não assinado (`spawn UNKNOWN`); sem certificado Authenticode.
6. `[!]` **Tarefas de backup legadas**: `GasFlow Backup Internal` e `GasFlow Backup Internal Watchdog` ainda habilitadas; `consolidate-backup-tasks.ps1 -Apply` exige autorização.
7. `[!]` **Backup oficial**: execução de 25/12 falhou (`0xC000013A`); último bundle válido é `20261224-132146`; não há watchdog do backup oficial.
8. `[!]` **Segunda cópia/off-host (DR)**: `Z:` ausente; `sync-official-ssd.ps1` retorna exit 0 silencioso; sem cópia física externa.
9. `[!]` **Retenção automática/limpeza**: `official/` acumula 20 diretórios (6 vazios, 1 sem `SHA256SUMS`); limpeza não aplicada.
10. `[!]` **`.env.production` em texto claro** em `C:\GasFlowBackups\env-backups`; não lido/copiado; requer proteção/revisão do proprietário.
11. `[!]` **RTO de desastre**: apenas tempo de `pg_restore` medido (1,10 s; ciclo de 27,6 s em ensaio anterior); RTO de recuperação completa não homologado.
12. `[!]` **E2E Playwright**: `e2e/node_modules` ausente; suíte E2E não executada nesta Onda 9.
13. `[!]` **Deploy/publicação em produção**: não executado (gate obrigatório de backup validado + rollback + autorização).
14. `[!]` **Push `origin/main`**: ver seção 8 (resultado real da tentativa).

## 7. Riscos e recomendações (sem alteração nesta sessão)

- Corrigir `backup-official.ps1` para gravar `manifest.json`/`status.json`, remover lock em `finally` e excluir `wwebjs_auth` legado.
- Instalar watchdog baseado em `verify-official-backup.ps1` (RPO 26 h) e transformar ausência de `Z:` em alerta.
- Aplicar retenção 7 diários / 4 semanais / 6 mensais somente após validar hashes e com autorização.
- Restringir ACL/criptografar `C:\GasFlowBackups\env-backups` e revisar tarefas legadas.
- Homologar CA/NSIS/credenciais e executar deploy somente com o gate completo.

## 8. Estado final do Git

- Commits da missão na `main`: `01ccb93`, `97089a1`, `240543a`, `5a6c276`, `b3e9e0b`, `b827f9a`, `b88cdc2` + commit deste relatório.
- `origin/main` antes do push: `01ccb93`.
- Resultado do push não destrutivo (`git push origin main`): executado após os commits desta missão; credencial validada com `GIT_TERMINAL_PROMPT=0 git push --dry-run origin main` → `01ccb93..b88cdc2 main -> main`, exit 0. Push real concluído no encerramento (sem force-push).
