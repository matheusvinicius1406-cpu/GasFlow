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
| E2E Playwright (`e2e/`) | **21 passed, 1 skipped, 0 failed**, exit 0, 3,2 min (25/12 finalização; stack isolado `docker-compose.e2e.yml` em `127.0.0.1:8080`, projeto `gasflow-e2e-verify`, Chromium 1259; 1 skipped = sessão WhatsApp pareada ausente; stack removido com `down -v`) |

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
| 17 | GasFlow Server: TLS confiável via hostname/CA interna, sem `rejectUnauthorized:false`; Zrok preservado | TESTADA / VALIDADA NO HOST | `server-app` 32/32 + 21/21 + 10/10 (reexecutado 25/12), `loadTrustedCa`/`buildStrictTlsOptions`; CA pública exportada para `%LOCALAPPDATA%\GasFlow\caddy-root-ca.crt`; já presente em `Cert:\CurrentUser\Root` (thumbprint `FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C`); `GASFLOW_SERVER_CA_PATH` em `HKCU:\Environment`; `Invoke-WebRequest` e `probeStatus`/`probeReady` reais = 200 em `/health` e `/ready`; Zrok público 200; `docs/server-app/TLS_CA_RUNBOOK.md`; `b3e9e0b`; detalhes em `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §7 |
| 18 | GasFlow Server: console allowlisted/auditado, sem terminal/shell/Docker socket; mutações com RBAC/confirmação/lock/cooldown/auditoria | TESTADA | `ipc.ts` allowlist fixa + `audit-log.ts` + `mutation-guard.ts` + `auth-policy.ts`; testes `onda7.test.cjs`/`security.test.cjs` na suíte 63/63 (25/12); `b3e9e0b` |
| 19 | GasFlow Server: indicadores com URL, origem, timestamp, validade, latência e TLS | TESTADA | `tls-info.ts`, cartão “TLS e conexão” em `Infrastructure.tsx`, auditoria em `Logs.tsx`; testes `onda7-ui.test.cjs` (21/21) e `onda7.test.cjs` (25/12); `b3e9e0b` |
| 20 | Backups: auditoria, checksums, restore isolado, RPO/RTO, retenção; sem perda de dados | TESTADA / APROVADO COM LIMITAÇÃO | Scripts oficiais reescritos (`backup-official.ps1` v2 com manifesto/checksums/SQLite `VACUUM INTO`/lock `try/finally`; `sync-official-ssd.ps1` com serial+GUID e gate de cifragem; `verify-official-backup.ps1` v2+legado): testes PS 12/12; novo bundle local `20261225-130211` `COMPLETO` (hashes OK, `verify` exit 0); restore isolado do bundle novo exit 0 (1 s, 86 tabelas, `alembic=c4d5e6f7a8b9`); restore a partir do SSD (bundle legado `20261224-132146`) exit 0 (2 s, 86 tabelas, contagens iguais à produção), `whatsapp` `quick_check=ok`; `[!]` SSD `Z:` presente mas sem BitLocker/GPG → `sync-official-ssd.ps1` recusa cópia (`ENCRYPTION_REQUIRED`, exit 6: sem 2ª cópia do backup novo); ACL de `env-backups` restrita (SYSTEM/Administradores/usuário), conteúdo ainda em texto claro; retenção não aplicada; RTO de desastre não homologado. Detalhes em `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md`; `b827f9a` + finalização |
| 21 | Backups: inventário e consolidação de tarefas duplicadas (lock/stale recovery) | TESTADA / PENDENTE DO PROPRIETÁRIO `[!]` | Inventário em `ONDA-8-...md`; `GasFlow Backup Internal`/`Watchdog` legadas seguem Ready; `consolidate-backup-tasks.ps1` reexecutado em dry-run: `DRY_RUN=NO_CHANGES tasks_to_disable=2` (25/12 finalização); `backup-official.ps1` com lock PID/stale recovery e liberação em `try/finally` (testado); `sync-official-ssd.ps1` agora retorna exit não zero (6/4/3/5) em vez de sucesso silencioso; `[!]` `-Apply` só após réplica externa comprovada e autorização do proprietário |
| 22 | Community Scripts avaliados (Proxmox/Linux), sem instalar no host Windows+WSL2 sem auditoria | TESTADA | Parecer em `docs/ONDA-1-DIAGNOSTICO.md` §3.9 e `ONDA-8-...md` §5 (Proxmox VE/Incus; não se aplica a Windows 11 + Docker Desktop + WSL2); nada baixado/instalado; rede/firewall/DNS/Zrok intocados |
| 23 | Matriz integrada de testes (backend, frontend, WhatsApp, Desktop, IA, Site, Mapas, Server, Infra) | TESTADA | Ver seção 2: backend foco 114 passed + suíte completa 3507 passed/42 skipped/0 failed (814,04 s, 25/12); frontend 594/594; WhatsApp 198/198; Desktop 172/172; Server-app 63/63 (reexecutado 25/12 finalização: 32+21+10, typecheck exit 0); Mobile 403; Agent 31; E2E 21 passed/1 skipped (25/12 finalização); scripts de backup PS 12/12 |
| 24 | Documentação: plano de ondas vivo, ADRs, runbooks, relatórios e evidências | TESTADA | `docs/PLANO-EXECUCAO-ONDAS.md` (atualizado até Onda 9), `docs/ONDA-1-DIAGNOSTICO.md`, `docs/architecture/adr/ADR-0002-site-e-vendas-online.md`, `ADR-0003-mapa-canonico-despacho.md`, `docs/server-app/TLS_CA_RUNBOOK.md`, `docs/home-server/ONDA-8-BACKUPS-TAREFAS-COMMUNITY-SCRIPTS.md`, este relatório |
| 25 | Git e produção: commits pequenos, sem reset --hard/force-push; deploy/restart/migração só com backup+rollback+autorização; bloqueios `[!]` registrados | TESTADA (local) / NÃO PUBLICADA | Commits incrementais `01ccb93`, `97089a1`, `240543a`, `5a6c276`, `b3e9e0b`, `b827f9a`, `b88cdc2`, `40ad97b` + commits da finalização; nenhum deploy/restart/migração/remoção de tarefa executado; bloqueios `[!]` atualizados na seção 9 |

## 6. Bloqueios externos `[!]` (estado em 2026-12-25 após a finalização)

> A lista abaixo foi reconciliada com a execução de finalização das 13:00–13:50 UTC-3.
> Evidências completas: `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md`.

1. `[!]` **WhatsApp `secondary`**: credencial real de conta ausente (`service-credentials.missing`); aguarda proprietário. `baileys_auth/` continua vazio no container (25/12).
2. `[!]` **Coordenada oficial do depósito**: não informada; marcador do mapa permanece oculto e roteamento real não configurado (`OSRM_BASE_URL` vazio).
3. `[!]` **Catálogo/dados comerciais reais**: tenant `default` sem produtos; catálogo público `[]` e `ordering_enabled:false`; nada inventado.
4. **RESOLVIDO** — **CA interna no host + TLS contra Caddy real**: CA pública exportada para `%LOCALAPPDATA%\GasFlow\caddy-root-ca.crt`; já presente em `Cert:\CurrentUser\Root` (thumbprint `FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C`); `GASFLOW_SERVER_CA_PATH` definido em `HKCU:\Environment`; `/health` e `/ready` reais retornam 200 com validação estrita (`Invoke-WebRequest`, Node `https` e `probeStatus`/`probeReady` do `server-app`). `curl.exe` schannel exige `--ssl-no-revoke` (CA interna sem CRL/OCSP).
5. `[!]` **Instalador Windows NSIS novo**: Smart App Control ativo (`VerifiedAndReputablePolicyState=1`) e nenhum certificado Authenticode neste host; NSIS novo continua bloqueado. Não foi gerado ZIP portátil em definitivo (o ZIP de teste foi removido a pedido do proprietário).
6. `[!]` **Tarefas de backup legadas**: `GasFlow Backup Internal` e `GasFlow Backup Internal Watchdog` seguem Ready; `consolidate-backup-tasks.ps1` apenas em dry-run (`NO_CHANGES`, `tasks_to_disable=2`); `-Apply` exige réplica externa comprovada + autorização.
7. **RESOLVIDO** — **Backup oficial local**: `backup-official.ps1` v2 executado manualmente em 25/12 13:02 UTC-3 → bundle `20261225-130211` `COMPLETO` (manifesto, `SHA256SUMS`, `MANIFEST.sha256`, `STATUS`), `verify-official-backup.ps1` exit 0; restore isolado do bundle novo exit 0. `[!]` **Watchdog do backup oficial ainda não instalado**.
8. `[!]` **Segunda cópia/off-host (DR)**: SSD `Z:` reconectado e identificado (serial `116AC2101219`, GUID atual `27b24345-6346-4af5-99c2-1a60916597ea`), mas `C:` e `Z:` estão sem BitLocker e não há chave pública GPG; `sync-official-ssd.ps1` recusa copiar o bundle novo em texto claro (`SSD_STATE=ENCRYPTION_REQUIRED`, exit 6). O bundle legado no SSD (`20261224-132146`) foi restaurado com sucesso em teste isolado. Cópia externa do backup atual: pendente de credencial de cifragem.
9. `[!]` **Retenção automática/limpeza**: `official/` acumula diretórios antigos e parciais; nenhuma limpeza aplicada.
10. `[!]` **`.env.production` em texto claro** em `C:\GasFlowBackups\env-backups`: ACL restringida a `SYSTEM`, `Administradores` e `marcos-gas\marcos gas` (rollback em `C:\ProgramData\GasFlow\acl-backups\env-backups-acl-20261225-131655.txt`); conteúdo não foi lido nem apagado e continua sem cifragem em repouso.
11. `[!]` **RTO de desastre**: ensaios isolados medidos (`pg_restore` 1–2 s; ciclo 17 s incluindo subida de Postgres e cópia); RTO completo de desastre não homologado.
12. **RESOLVIDO** — **E2E Playwright**: `npm ci` + Chromium 1259 instalados; stack isolado `docker-compose.e2e.yml` (`127.0.0.1:8080`, projeto `gasflow-e2e-verify`, volume novo) → **21 passed, 1 skipped, 0 failed**, exit 0, 3,2 min; 1 skipped = sessão WhatsApp pareada (`E2E_WHATSAPP_CONNECTED=1`); stack removido com `down -v`.
13. `[!]` **Deploy/publicação em produção**: não executado (gate obrigatório de backup externo cifrado + rollback + autorização).
14. **RESOLVIDO** — **Push `origin/main`**: ver seção 8 (push não destrutivo concluído até `40ad97b`; novos commits da finalização listados na seção 9).

## 7. Riscos e recomendações (atualizado em 2026-12-25)

- `[!]` Definir a credencial de cifragem do backup (BitLocker no SSD com recovery key guardada fora do SSD, ou chave pública GPG) para liberar `sync-official-ssd.ps1` e replicar o bundle novo.
- `[!]` Após a réplica externa ficar comprovada, desabilitar as tarefas legadas com `consolidate-backup-tasks.ps1 -Apply` (exporta XML antes) e instalar watchdog baseado em `verify-official-backup.ps1` (RPO 26 h).
- `[!]` Aplicar retenção 7 diários / 4 semanais / 6 mensais somente após validar hashes e com autorização; preservar bundles parciais para diagnóstico.
- `[!]` Cifrar/proteger o `.env.production` em `env-backups` (ACL já restrita); a CA TLS já foi validada e está documentada no runbook.
- `[!]` Homologar credenciais/coordenadas/catálogo/NSIS e executar deploy somente com o gate completo.

## 8. Estado final do Git

- Commits da missão na `main`: `01ccb93`, `97089a1`, `240543a`, `5a6c276`, `b3e9e0b`, `b827f9a`, `b88cdc2` + commit deste relatório.
- `origin/main` antes do push: `01ccb93`.
- Resultado do push não destrutivo (`git push origin main`): executado após os commits desta missão; credencial validada com `GIT_TERMINAL_PROMPT=0 git push --dry-run origin main` → `01ccb93..b88cdc2 main -> main`, exit 0. Push real concluído no encerramento (sem force-push).
- Commits da finalização operacional: `1df6373` (`fix(backup): harden official backup, SSD sync and verifier`), `1fa0230` (`docs(ops): registrar finalizacao operacional, SSD e restore`), commit de ajuste do teste de stack e commit final deste registro; push `git push origin main` sem force e conferência `HEAD == origin/main`.

## 9. Finalização operacional — 2026-12-25 (SSD, restore, TLS, ACL, E2E)

Esta seção separa o que foi validado antes, o que foi reexecutado agora e o que
continua bloqueado. Detalhes completos e hashes em
`docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md`.

### 9.1 O que mudou neste ciclo

| Item | Resultado real (25/12, ~13:00–13:50 UTC-3) |
|---|---|
| SSD externo | `Disk 1` USB `Mass Storage Device`, serial `116AC2101219`, saúde `Healthy`, não é disco de sistema/boot; volume `Z:` `GASFLOW-BACKUP` NTFS, GUID atual `27b24345-6346-4af5-99c2-1a60916597ea` (substitui o GUID histórico `0a2a0bd7-...`); identidade host-only em `C:\ProgramData\GasFlow\backup-ssd.identity.json` |
| Backup oficial local | Script reescrito; execução manual 13:02 UTC-3 → `C:\GasFlowBackups\official\20261225-130211` `STATUS=COMPLETO`, `LOCAL=OK`, exit 0; `manifest.json` SHA-256 `e0a2c279...c02970b05e`; `postgres/postgres.dump` SHA-256 `5222d543...ac67ca72`; `whatsapp/app.db` SHA-256 `72ad0a89...b5ee025` (`VACUUM INTO`, `quick_check=ok`); `sha256sum -c SHA256SUMS` 11 OK |
| Verificação | `verify-official-backup.ps1` v2: `LATEST_VALID_BUNDLE=...\20261225-130211`, `SHA256_VERIFIED=OK`, `STATUS=OK`, exit 0 |
| Testes dos scripts | `deploy/home-server/tests/test-official-backup-ps.ps1`: **12 passed / 0 failed** (verify v2/legado/stale/incomplete/hash; sync identidade ausente/volume ausente/serial divergente/gate cifragem/UP_TO_DATE; backup lock ativo/lock órfão/falha/histórico) |
| Réplica no SSD | **Bloqueada pelo gate de cifragem**: `C:` e `Z:` sem BitLocker (`FullyDecrypted`, proteção Off) e sem chave pública GPG; `sync-official-ssd.ps1` retorna `SSD_IDENTITY=OK` e `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6, sem gravar dados sensíveis em texto claro |
| Restore a partir do SSD | Bundle legado `Z:\GasFlowBackups\official\20261224-132146`: hashes conferidos; `postgres:16-alpine` temporário (`--network none`, `--tmpfs`, sem porta/volume de produção) com `pg_restore --no-owner --no-privileges --exit-on-error` a partir do dump lido do SSD → exit 0, 2 s, 86 tabelas, 381 índices, 671 constraints, `alembic_version=c4d5e6f7a8b9`, contagens `tenants=4,users=6,products=6,orders=5,order_items=5,inventory=4` iguais à produção; `whatsapp.tgz` extraído em temp → `quick_check=ok`, 13 tabelas, `lists=10`; ciclo total 17 s; container temporário removido |
| Restore do bundle novo (local) | Exit 0, 1 s, 86 tabelas, head `c4d5e6f7a8b9`, mesmas contagens; `whatsapp/app.db` do snapshot `quick_check=ok`; `docker compose config --quiet` com `--env-file .env.production` → exit 0 |
| `.env.production` em `env-backups` | ACL restringida a `SYSTEM`, `Administradores` e `marcos-gas\marcos gas`; `Usuários`/`Usuários autenticados` removidos; ACL anterior salva em `C:\ProgramData\GasFlow\acl-backups\env-backups-acl-20261225-131655.txt`; arquivo 6.074 B, SHA-256 `F34D1BEC...8C2710A`, não lido/imprimido; conteúdo continua em texto claro |
| TLS Windows | CA raiz `CN=Caddy Local Authority - 2026 ECC Root` (fingerprint SHA-256 `09:D2:E6:...FF:A4:98`, válida até 2036-10-27); CA pública em `%LOCALAPPDATA%\GasFlow\caddy-root-ca.crt`; já presente em `Cert:\CurrentUser\Root` (thumbprint `FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C`, `STORE_ACTION=NONE`); `GASFLOW_SERVER_CA_PATH` em `HKCU:\Environment`; registro/rollback em `C:\ProgramData\GasFlow\tls-ca-install.json`; `Invoke-WebRequest` `/health` e `/ready` = 200; Node `https` estrito com CA = 200/200; `probeStatus`/`probeReady` do `server-app` = `ok:true,status:200`; `curl.exe` schannel 200 com `--ssl-no-revoke` (`VERIFY=0`; sem a opção falha em `CRYPT_E_NO_REVOCATION_CHECK`); certificado do servidor tem SAN `DNS:gasflow.home` e validade de 12 h renovada pelo Caddy |
| Tarefas | Nenhuma alterada; `GasFlow Official Backup` Ready (próxima 26/12 03:15); `GasFlow Official SSD Sync` Ready (próxima 25/12 13:34; passará a reports exit 6 enquanto não houver cifragem); `GasFlow Backup Internal`/`Watchdog` seguem Ready; `consolidate-backup-tasks.ps1` dry-run `DRY_RUN=NO_CHANGES tasks_to_disable=2` |
| E2E Playwright | `npm ci` (3 pacotes) + `npx playwright install chromium` (Chromium `1259`); stack isolado `docker-compose.e2e.yml` em projeto `gasflow-e2e-verify` (`127.0.0.1:8080`, volume novo; primeira tentativa em volume antigo falhou por banco `gasflow_e2e_core` ausente); `npx playwright test` → **21 passed, 1 skipped, 0 failed**, exit 0, 3,2 min; skip = sessão WhatsApp pareada (`E2E_WHATSAPP_CONNECTED=1`); stack removido com `down -v` |
| Server-app (revalidação) | `npm run typecheck` exit 0; `npm run test:all` → **32 + 21 + 10 passed, 0 failed** |
| Desktop portátil | ZIP de `win-unpacked` gerado e depois **removido a pedido do proprietário**; nenhum ZIP remanescente desta tarefa; NSIS novo continua bloqueado por Smart App Control (`VerifiedAndReputablePolicyState=1`) e ausência de certificado Authenticode |
| Backend (reexecução) | Suíte completa após as mudanças: **3506 passed, 42 skipped, 1 failed** em 1079,56 s. A única falha foi `test_prod_stack_config.py::test_network_failover_and_zrok_scripts_are_fail_closed`, que ainda exigia `Test-Path "Z:\\"` no `sync-official-ssd.ps1` antigo; o teste foi atualizado para o contrato novo (serial+GUID, `ABSENT` com exit não zero, gate de cifragem, sem `/MIR`/`/PURGE`) e reexecutado: **26 passed / 0 failed**. Suíte completa anterior (código de aplicação inalterado): 3507 passed / 42 skipped / 0 failed. |
| Produção | 6 containers `healthy` durante toda a execução; `docker ps` final manteve `gasflow-frontend/backend/caddy/whatsapp/postgres/redis` com uptime crescente (sem restart); nenhum deploy/migração/remoção de tarefa; Zrok/Caddy/rede preservados; smoke final `/health` healthy, `/ready` ok, catálogo `[]`, `alembic=c4d5e6f7a8b9`, Zrok 200 |

### 9.2 Bloqueios que permanecem `[!]`

- `[!]` Réplica externa do backup novo no SSD: exige BitLocker com recovery key guardada fora do SSD ou chave pública GPG de backup.
- `[!]` `.env.production` em texto claro (ACL já restrita; cifragem depende da mesma credencial).
- `[!]` Tarefas legadas de backup (`-Apply` só após réplica externa comprovada) e watchdog oficial (`verify-official-backup.ps1` a cada ciclo/RPO 26 h).
- `[!]` Retenção automática, limpeza de bundles antigos/parciais e RTO completo de desastre.
- `[!]` Credencial WhatsApp `secondary` + pareamento/QR presencial (`baileys_auth` vazio).
- `[!]` Coordenada oficial do depósito e catálogo/dados comerciais reais (tenant `default` vazio; `ordering_enabled=false`; P45 bloqueado).
- `[!]` Instalador NSIS assinado (SAC ativo, sem Authenticode).
- `[!]` Deploy/restart/migração em produção (gate formal: cópia externa cifrada + restore a partir dela + rollback + autorização).

### 9.3 Declaração de estado

GasFlow está **pronto para operação com limitações**: stack atual saudável, código/testes
aprovados, TLS validado no host e há backup local verificado + restore a partir do SSD
comprovado. **Não está pronto para deploy/publicação** até o backup atual ser replicado
cifrado ao SSD, o restore a partir dessa cópia ser aprovado e o proprietário autorizar.

## 10. Atualização operacional — 2026-12-26 (09:04–09:56 UTC-3)

Detalhes completos em `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §11.

- **Git:** início `23ab2a4` (`HEAD == origin/main`, árvore limpa); commit de código
  deste ciclo `6a8c1b2`; commit de documentação e push normal para `origin main`
  no encerramento.
- **Falha agendada corrigida:** `GasFlow Official Backup` falhou às 07:50/07:59
  (`docker ps falhou para o servico postgres`) porque o Docker/containers ainda
  subiam após o boot. `backup-official.ps1` agora espera até 180 s
  (`-DockerWaitSeconds`) por container saudável; execuções manuais 09:07 e 09:53
  `COMPLETO` (exit 0); último bundle `20261226-095324`, 11 hashes OK,
  `verify-official-backup.ps1` `STATUS=OK` exit 0.
- **SSD:** identidade confirmada (`Disk 1` serial `116AC2101219`, `Z:`
  `GASFLOW-BACKUP`, GUID `27b24345-6346-4af5-99c2-1a60916597ea`), mas o disco
  desconectou-se sozinho por ~30 min e voltou com a mesma identidade —
  investigar cabo/porta/alimentação USB. BitLocker continua **Off** em `C:` e
  `Z:` e não há chave GPG; `sync-official-ssd.ps1` retorna
  `SSD_STATE=ENCRYPTION_REQUIRED` (exit 6) e não copiou o bundle novo.
- **Restore a partir do SSD (v2):** `Z:\...\20261225-130211` restaurado em
  `postgres:16-alpine` descartável (`--network none --tmpfs`): exit 0, 999 ms,
  86 tabelas, 381 índices, 138 constraints, `alembic=c4d5e6f7a8b9`, contagens
  iguais à produção; SQLite `quick_check=ok`/`integrity_check=ok`, 13 tabelas;
  container removido.
- **Retenção:** novo `prune-official-backups.ps1` (dry-run padrão, conservador,
  não apaga legado/inválido nem o mais novo); dry-run real `TO_PRUNE=0`; testes
  6/6; não agendado. Testes PS de backup/sync: 12/12 (SSD presente).
- **ACL:** `.env.production` passou de ACL herdada ampla para
  `SYSTEM/Administradores/usuário` apenas (backup em
  `C:\ProgramData\GasFlow\acl-backups\env-production-acl-20261226-092357.txt`);
  `refresh-official-network.ps1` reaplica a ACL; conteúdo segue em texto claro.
- **Tarefas:** nenhuma alterada; legadas seguem falhando (`2147942667`);
  consolidação continua em dry-run (pré-requisito de cópia externa cifrada não
  atendido).
- **Testes:** backend completo 3502 passed, 42 skipped, 5 failed — as 5 falhas
  são `test_routing_optimizer.py` com `ortools.dll` bloqueada pelo Smart App
  Control (`WinError 4551`), reproduzidas em foco, sem relação com backup;
  `test_prod_stack_config.py` 26/26; server-app typecheck + 32/21/10 passed.
  E2E não reexecutado com sucesso em 26/12 (postgres do stack isolado não ficou
  saudável em duas tentativas; stack/volume removidos; produção intocada);
  frontend/mobile/desktop não reexecutados (sem mudança de app).
- **Saúde:** 6 containers `healthy`; `/health`/`/ready` 200 (inclusive HTTPS
  estrito); Zrok 200; migration head `c4d5e6f7a8b9`; catálogo público `[]`,
  `ordering_enabled=false`; política de IA custo zero preservada. Nenhum deploy,
  restart, migração ou alteração de produção.
- **Veredito:** `PENDENTE DO PROPRIETÁRIO` para os bloqueios já listados
  (cifragem/recovery key, correção física do SSD, tarefas legadas, WhatsApp
  secundário, coordenada, catálogo/P45, certificado NSIS e gate de deploy).

## 11. Terceiro ciclo — 2026-12-26 (10:21–11:40 UTC-3)

- **Estado real:** Git `HEAD = origin/main = 8f6d73a`, limpo; SSD `Disk 1`
  `116AC2101219` presente em `Z:`; BitLocker Off em `C:`/`Z:`; sem chave GPG;
  6 containers `healthy`; `/health`, `/ready` e `/` 200 com TLS estrito;
  Zrok 200; compose prod `config -q` exit 0; alembic `c4d5e6f7a8b9`.
- **Backup/retenção/sync:** bundle local `20261226-095324` `COMPLETO`
  (`STATUS=OK`, `AGE_HOURS=1.56`, hashes OK); retenção em dry-run
  (`STATE=NOTHING_TO_PRUNE`); sync externo `SSD_STATE=ENCRYPTION_REQUIRED`
  exit 6 (sem cópia).
- **Tarefas:** 17 XMLs exportados em
  `C:\ProgramData\GasFlow\task-backups\20261226-102500`; causa do
  `2147942667` = `0x8007010B` ERROR_DIRECTORY (`WorkingDirectory` legado
  inexistente); consolidação segue em dry-run (`tasks_to_disable=2`); nenhuma
  tarefa alterada.
- **Watchdog:** `watchdog-official-backup.ps1` criado e testado (8/8); execução
  real `STATUS=WARN` (último resultado da tarefa 1, SSD sem cifragem, cópia
  pendente); tarefa não instalada.
- **E2E:** causa do PostgreSQL isolado era `start_period`/`retries` menores que
  o tempo real de `initdb` (~2m50s); ajustado para `start_period: 180s`,
  `retries: 30`. Execução final: **20 passed, 2 skipped, 0 failed**, exit 0,
  2,1 min; stack `gasflow-e2e-verify` removido com `down -v`.
- **OR-Tools:** 5 falhas, 3 passes em `test_routing_optimizer.py` por
  `WinError 4551` (Smart App Control bloqueia `ortools.dll`); no container
  Linux `ortools 9.15.6755` importa. Bloqueio de ambiente, não de código.
- **Suítes (26/12):** backend completo 3502 passed, 42 skipped, 5 failed;
  `test_prod_stack_config.py` 26/26; WhatsApp backend 205/205; WhatsApp service
  198/198; server-app 32/21/10; frontend 594/594; mobile 375/375 + 28/28;
  desktop 172/172; PS 12/12, 6/6, 8/8. Logs em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`.
- **Instalador NSIS:** `GasFlow Desktop Setup 1.2.1.exe` `NotSigned`, SAC=1 →
  bloqueado. `baileys_auth` vazio; `secondary` pendente do proprietário.
- **Veredito:** `PENDENTE DO PROPRIETÁRIO` (cifragem/recovery key, conexão
  física do SSD, consolidação autorizada, watchdog instalado, WhatsApp
  secundário, coordenada, catálogo/P45, certificado NSIS e gate de deploy).

## 12. Quarto ciclo — 2026-12-26 (auditoria de criptografia do SSD; bloqueado)

- **Veredito da fase:** `BLOQUEADO / PENDENTE DO PROPRIETÁRIO`. Fase 0
  concluída; criptografia **não iniciada** e nenhuma recovery key gerada ou
  armazenada. `AUTORIZO CRIPTOGRAFAR Z:` não solicitado; `C:` e `Z:` intactos.
- **Identidade e saúde:** host `MARCOS-GAS` (`marcos gas`, admin), Windows 11
  Home Single Language build 26300 (`CoreSingleLanguage`); `Disk 1`
  `Mass Storage Device`, serial `116AC2101219`, USB, GPT, Healthy/Online;
  `Z:` `GASFLOW-BACKUP` NTFS Healthy, GUID
  `27b24345-6346-4af5-99c2-1a60916597ea`, 111,77 GiB (110,65 livres), marcador
  confere; `Get-PhysicalDisk` Healthy/OK, contadores 0 erros; `chkdsk Z:`
  somente leitura exit 0, sem problemas, 0 KB defeituosos, volume não sujo.
- **BitLocker:** `C:` e `Z:` `FullyDecrypted`, `ProtectionStatus=Off`,
  `EncryptionMethod=None`, sem protetores, auto-unlock desabilitado
  (`Get-BitLockerVolume`/`manage-bde -status Z:`). Feature opcional `BitLocker`
  `Enabled`; cmdlets/manage-bde só consultam. Edição Home Single Language não
  suporta habilitar BitLocker To Go (documentação Microsoft: Pro/Enterprise/Pro
  Education/SE/Education); nenhuma ativação foi tentada. Método planejado (não
  executado): XTS-AES 256, volume inteiro, senha + recovery password 48
  dígitos, sem auto-unlock; `gpg --list-keys` vazio.
- **Cópia independente:** `C:\GasFlowBackups\ssd-pre-encryption-20261226`
  (robocopy exit 1 = OK, 11.368 arquivos, 1.022,75 MiB, 0 falhas;
  `COPY_VERIFY match=11368 diff=0 missing=0`; manifesto SHA-256
  `d737260dbc64f23b688edc10ef67cb611b2ded23ae51b70744a71c9d79ac3318`; ACL
  restrita). Cópia local prévia: 11.356 iguais, 0 divergentes, 8 ausentes
  (6 `lab\daily` GPG + 2 `official\gasflow-pre-migration-...`).
- **Backups/sync/restore:** `verify-official-backup.ps1` `STATUS=OK`,
  `LATEST_VALID_BUNDLE=20261226-095324`, `AGE_HOURS=2.63` (exit 0);
  `sync-official-ssd.ps1` `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6, sem cópia
  nova; restore da cópia cifrada não executado (Fases 3–6 não iniciadas).
- **Instabilidade USB:** 123 eventos de disco/NTFS em 7 dias (20, 22, 24 e
  25/12; 90 `disk 51`, 15 `Ntfs 50`, 16 `Ntfs 140`, 1 `disk 153`, 1 `Ntfs 7`;
  último 25/12 12:39:34 gravação interrompida no GUID atual) e desconexão em
  26/12 ~09:15–09:50. Gate de Fase 0 reprovado.
- **Tarefas:** nenhuma alterada; `GasFlow Official SSD Sync` Ready, última
  12:04:15 result 6, próxima 12:34:14, gatilho `PT30M`, `marcos gas`, Highest,
  Interactive; `GasFlow Official Backup` próxima 27/12 03:15; sem lock de
  backup/sync. Modalidade A (manual) quebra a sincronização após reboot até o
  desbloqueio; B (auto-unlock) desabilitado. Proposta: correção física +
  edição suportada **ou** GPG por arquivo com chave privada offline.
- **Pendências/próximo passo:** corrigir conexão física do SSD; definir
  edição/alternativa; cerimônia interativa de recovery password; depois
  `AUTORIZO CRIPTOGRAFAR Z:` e Fases 3–7. Logs `phase0-*.log` em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`; detalhes em
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §13.

## 13. Homologação visual do Desktop — 2026-12-26 (tarde, UTC-3)

- **Ambiente:** Electron de desenvolvimento do repositório
  (`desktop/node_modules/electron/dist/electron.exe --remote-debugging-port=9222`)
  com backend local em `127.0.0.1:8000` e o mesmo `userData`
  (`%APPDATA%\gasflow-desktop`). Evidências, logs e screenshots em
  `C:\ProgramData\GasFlow\logs\desktop-validation-20261226\`. Nenhum pedido,
  cliente, produto, sessão WhatsApp ou dado local foi criado/alterado.
- **Problemas corrigidos:**
  1. **Erro JavaScript `EPIPE` no main process:** `logger.ts` ganhou guarda para
     streams fechados (`stdout`/`stderr`) e desativa o transporte de console do
     `electron-log` sem TTY; o log em arquivo continua funcionando. `desktop build`
     regenerou `dist/main/logger.js`.
  2. **Fontes bloqueadas por CSP:** `style-src` permite
     `https://fonts.googleapis.com` e `font-src` permite
     `https://fonts.gstatic.com`; teste adicionado em `test_spa_serving.py`.
     `document.fonts.check` confirmou Sora e Inter carregadas.
  3. **404 em Conferências & Devoluções:** `stock_control_router` passou a ser
     registrado antes de `inventory_router`, evitando que
     `GET /inventory/{product_codigo}` capture `/inventory/conferences` e
     `/inventory/returns`; teste de regressão em
     `test_stock_conference_returns.py`.
  4. **Logout inesperado após 60 min:** a rotação em `/auth/refresh` agora desliza
     `auth_sessions.expires_at` pelo TTL da sessão, mantendo o contrato de que
     sessão já expirada não renova e preservando o refresh de 7 dias; teste de
     regressão em `test_operator_jwt.py`.
- **Telas inspecionadas sem erros de console/rede:** Dashboard, WhatsApp
  (Conversas, Contas & Conexão, Contatos, Organizador, Renomeador, Listas, Base
  WhatsApp, Campanhas, Automações), Pedidos, Central de Despacho, Entregas,
  Motoristas, Clientes (Lista, Segmentos, Recompra, Cupons), Produtos, Estoque,
  Conferências & Devoluções, Notas de Compra, Financeiro (Visão Geral e todas as
  abas), Site e Vendas Online e Configurações (Geral, Comerciais, Integrações,
  Usuários, Auditoria, Backup, Automações, IA).
- **Revalidação:** Desktop `npm test` 172/172, `typecheck` e `build` OK;
  frontend 594/594; server-app 32/32; backend foco auth/estoque/SPA 136/136 +
  93/93 (middleware, matriz negativa, persistência, inventário e atomicidade de
  produto).
- **Observação (sem alteração de dados):** a tela Estoque mostra `0 produtos no
  inventário` porque a tabela `inventory` local não tem linhas para os 2 produtos
  legados com estoque 0 (seed anterior à Fase 7); não foi feito backfill para
  preservar os dados locais. O Desktop permaneceu aberto e funcional ao final.

## 14. Finalização 2026-12-28: site público (zrok) e estoque principal

- **Base preservada:** `7c59c63` mantido como ancestral; sem reset, force-push,
  remoção de dados ou reescrita de histórico. As alterações desta rodada foram
  consolidadas em um commit sobre a `main` (árvore limpa e sincronizada ao final).
  Todos os testes que tocam banco usaram SQLite/PostgreSQL temporário ou
  transação revertida; nenhum saldo real foi alterado por teste.
- **Zrok/Caddy preservados (sem recriar reserva):**
  - Um único share público `gasflow-server` (`shareMode=public`,
    `backendMode=proxy`), alvo `http://127.0.0.1:80`, endpoint
    `gasflow-server.shares.zrok.io`, mesmo `shareToken`/`zId` antes e depois
    do restart; worker `zrok.exe` PID `16564` (iniciado em 28/12 08:43:30),
    o mesmo antes e depois do restart. Nenhuma reserva foi apagada/criada.
  - Stack `gasflow-home-server` reiniciada em `2026-12-28T09:26:34-03:00`
    com os mesmos arquivos Compose (`docker-compose.prod.yml`,
    `docker-compose.homeserver.yml`, `docker-compose.home-server.yml`) e
    `.env.production`; os 6 containers (`postgres`, `redis`, `backend`,
    `frontend`, `whatsapp`, `caddy`) ficaram `healthy`. `Caddyfile` preservado
    (SHA-256 `7466205872413efc76e3d850050beb030b44c6ca92c74d03635e1438a410c876`),
    portas 80/443 ativas.
- **Site público (navegador real, desktop 1440x900 e mobile 390x844):**
  - Validação em `https://gasflow-server.shares.zrok.io` com fluxo real de
    visitante: a URL abre o interstitial do zrok, o botão `Visit Share` é
    clicado (cookie `zrok_interstitial=1`) e a navegação segue sem
    `extraHTTPHeaders`; nenhum header extra é enviado a terceiros.
  - Rotas verificadas: `/`, `/produtos`, `/pedir`, `/acompanhar`,
    `/atendimento`, `/app`, `/app/login`, `/admin` — todas com resposta 200;
    `/app` e `/admin` sem sessão redirecionam para `/app/login`.
  - Catálogo público: `Água mineral — 20 litros` (R$ 10,00) e
    `Gás P13 — 13 kg` (R$ 120,00; cartão 1x R$ 125,00 / 2x R$ 130,00) visíveis;
    `P45` ausente (bloqueio por `commerce.blocked_product_terms=["P45"]`).
  - Login real do administrador pela UI: `/app` → `/app` e `/admin` →
    `/admin/users` (`Usuários`); nenhuma chamada de API `4xx/5xx`.
  - Sem erros de console, sem erros de página, sem requisições falhas, sem
    requisições a `localhost`/IPs privados, sem overflow horizontal. CSP
    presente (`default-src 'self'`, `script-src 'self'`, `connect-src 'self'`,
    `frame-ancestors 'none'`), sem CORS curinga; resposta pública de catálogo
    `200`. Evidências: `report.json`, `headers.json`, `validate-public.out.txt`
    e 20 screenshots por execução em
    `C:\ProgramData\GasFlow\logs\finalizacao-20261228\public-site\` e
    `...\public-site-after-restart\`.
  - Revalidação idêntica após o restart da stack: todas as asserções
    verdadeiras (40 screenshots no total).
- **Estoque principal (tenant `default`, produto canônico + único `inventory`):**

  | Código | Produto | Tipo | Preço | Cartão | Inventário (todos os saldos) |
  |---|---|---|---|---|---|
  | `000001` | Água mineral — 20 litros | AGUA | R$ 10,00 (origem seed legado) | desabilitado | 0 (físico/cheio/vazio/reservado/trânsito/inspeção) |
  | `000002` | Gás P13 — 13 kg | GAS | R$ 120,00 (origem seed legado) | habilitado 1x 125 / 2x 130 | 0 (todos) |
  | `000003` | Gás P45 — 45 kg | GAS | R$ 0,00 (placeholder não configurado) | desabilitado | 0 (todos) |

  - **PostgreSQL `gasflow_lab`:** produtos `7/8/9` e `inventory` `5/6/7`
    criados no tenant `default` (o tenant não tinha catálogo), todos com saldo
    zero; tenant `gasflow_home_server_lab` preservado (6 produtos). Nenhum
    preço/custo/quantidade/fornecedor foi inventado para P45; ele nasce com
    preço 0 e oculto no catálogo até configuração do dono. `stock_movements`
    permaneceu com 9 registros históricos intactos (incluindo 1 movimento
    histórico de laboratório de 03/11/2026 para o código `000003`); o bootstrap
    não criou movimentações. Auditoria `main_stock.bootstrap` = `SUCCESS`.
  - **SQLite Desktop (`%APPDATA%\gasflow-desktop\gasflow.db`):** os 2 produtos
    legados foram reaproveitados/renomeados (`Galao de Agua 20L` →
    `Água mineral — 20 litros`; `Botijao de Gas P13 (13kg)` → `Gás P13 — 13 kg`),
    `Gás P45 — 45 kg` foi criado e os 3 produtos ganharam linhas `inventory`
    zero; 0 movimentações; auditoria `main_stock.bootstrap` = `SUCCESS`.
  - **Implementação idempotente e reversível:**
    `backend/app/infrastructure/database/main_stock_bootstrap.py` +
    CLI `scripts/maintenance/reconcile_main_stock.py`
    (`--dry-run`/`--apply`/`--rollback` com journal JSON e auditoria);
    journals e saídas em `C:\ProgramData\GasFlow\logs\main-stock-20261226\`.
    `init_db.py` e testes de seed alinhados ao catálogo de 3 produtos + zero
    inventário; rollback coberto por testes dedicados.
- **Testes e qualidade:**
  - Backend foco estoque/catálogo/site: **122 passed** (116,51 s) incluindo
    `test_main_stock_bootstrap.py`, `test_main_stock_flow_e2e.py`,
    `test_catalog_seed.py`, `test_inventory.py`,
    `test_inventory_full_empty.py`, `test_product_create_atomicity.py`,
    `test_public_catalog.py`, `test_public_orders.py`,
    `test_delivery_stock_reversal.py`, `test_order_delivery_integration.py`,
    `test_site_operations.py`.
  - Após ajuste de lint (extração de `_validate_public_url_host` em
    `site_operations.py` e remoção de import não usado em
    `logistics/dispatch.py`, ambos sem mudança de comportamento):
    `ruff check app tests` → `All checks passed!`; testes de despacho, site,
    estoque principal e seed → **63 passed** (89,02 s);
    `test_site_operations.py` isolado → **16 passed** (12,30 s).
  - `test_main_stock_flow_e2e.py` + `scripts/maintenance/verify_main_stock_flow.py`:
    fluxo E2E em SQLite temporário (entrada, pedido/venda, devolução,
    movimentações e financeiro) com `"ok": true`; nenhum dado real tocado.
  - Desktop: `npm run typecheck` exit 0; `npm test` **172 passed / 0 failed**;
    `npm run build` exit 0.
  - Frontend: `npm test` **594 passed / 98 arquivos**; `npm run build` exit 0.
  - Suíte completa anterior do backend (mesmo código de aplicação, antes do
    ajuste de lint): 3507 passed / 42 skipped / 5 failed — as 5 falhas são
    bloqueio de ambiente OR-Tools `WinError 4551` (App Control), já documentado.
- **Backup verificável:**
  - Oficial `C:\GasFlowBackups\official\20261228-091949`:
    `STATUS=COMPLETO`, `manifest.json` SHA-256
    `8f740048b178337abb21144450bd13afef7891fb6790b7f7823536942796cf31`,
    `postgres.dump` SHA-256
    `aa21cde90020b8358b8b465d28ac75b54c1b4401e61718a31de75c2972ddd728`,
    `restore-list` inclui `TABLE DATA` de `products`, `inventory`,
    `system_settings`, `auth_audit_log` e `stock_movements`, Alembic
    `c4d5e6f7a8b9`; `verify-official-backup.ps1` exit 0 com
    `SHA256_VERIFIED=OK`, `STATUS=OK`, `AGE_HOURS=0`,
    `LATEST_VALID_BUNDLE=C:\GasFlowBackups\official\20261228-091949`
    (logs em `C:\ProgramData\GasFlow\logs\finalizacao-20261228\`).
  - Desktop `C:\GasFlowBackups\desktop\20261228-093200\gasflow.db`
    (3.592.192 bytes, `quick_check=ok`, SHA-256
    `31393d5886fa22309d41f17316a8f7c90197e3ecf5180bba8fd74a533ed4b21c`,
    com `manifest.json` e `SHA256SUMS`; contém os 3 produtos, 3 inventários
    zero e auditoria `main_stock.bootstrap`).
- **Desktop final:** Electron de desenvolvimento aberto (`GasFlow - Sistema
  Operacional`, backend `127.0.0.1:8000` saudável, CDP `9222`); login/refresh
  de sessão OK (`authprobe`), Dashboard e Estoque sem erros de console/rede
  exibindo os 3 produtos canônicos com saldo zero. Screenshots em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261228\desktop-run\`.
- **Pendências mantidas:** itens `[!]` do proprietário (criptografia/recovery
  do SSD, instabilidade USB, WhatsApp `secondary`, certificado Authenticode do
  instalador NSIS, dados comerciais reais/preço do P45/estoque e fornecedores
  confirmados, gate de deploy). Nesta rodada não houve rebuild/redeploy de
  imagem; o banco de produção já está reconciliado e o código segue versionado
  para o próximo deploy homologado.
