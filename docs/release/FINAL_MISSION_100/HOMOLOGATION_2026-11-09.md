# Homologação GasFlow 2.0 — evidências de 09/11/2026

Auditoria somente-leitura da branch `integration/gasflow-finalization-2026-11-06`
(HEAD `8080ba2`) para fechar a finalização. Nada foi enviado ao remoto: **sem
`push`, `pull`, `merge`, `tag`, `release` ou `reset/stash/clean`**. Os quatro
worktrees irmãos não foram tocados.

- Repositório remoto: `https://github.com/matheusvinicius1406-cpu/GasFlow.git`
- Commits auditados: `a16fa6d..8080ba2` (8 commits) — `02e11ef`, `084e0e7`,
  `6d44d6b`, `71eed2c`, `9081b9c`, `0280b8d`, `c80f370`, `8080ba2`
- `a16fa6d` confirmado ancestral (`git merge-base --is-ancestor` → exit 0)
- Stash: vazio. Alterações locais não commitadas antes desta auditoria: 4
  arquivos, todos revisados por diff (correção de dialeto da migração
  `c9e1f3b5d7a8`, teste novo de alinhamento de schema, `RUNBOOK.md`,
  `FINAL_GIT_STATE.md`).
- Todos os logs citados ficam em
  `%TEMP%\opencode\gasflow-gate-final-20261109\` (evidências de 06/11 em
  `%TEMP%\opencode\gasflow-gate-20261106-130634\`).

---

## 1. Totais de testes — execução real (09/11/2026)

### 1.1 Backend, grupos isolados (todos `exit=0`)

| Grupo | Comando (seleção explícita de arquivos) | Testes | Resultado | Duração | Log / meta |
|---|---|---|---|---|---|
| WhatsApp | `python -m pytest -q -p no:cacheprovider tests/test_whatsapp_*.py` (9 arquivos) | 213 | 213 passed | 32.65s | `10-tests-whatsapp-rerun.log` / `.meta.txt` |
| CRM | `... tests/test_contacts_crm.py tests/test_crm.py tests/test_crm_extras.py` | 63 | 63 passed | 17.73s | `11-tests-crm-rerun.log` |
| Idempotência | `... tests/test_idempotency_tenant_scope.py` | 8 | 8 passed | 6.49s | `12-tests-idempotency-rerun.log` |
| WebSocket | `... tests/test_websocket_tenant_channel.py` | 10 | 10 passed | 6.26s | `13-tests-websocket-rerun.log` |
| Integridade | `... tests/test_app_integrity.py tests/test_migrations_schema_alignment.py` | 7 | 7 passed | 41.51s | `14-tests-integrity-rerun.log` |
| Driver API | `... tests/test_driver_api.py` | 93 | 93 passed | 6.03s | `15-tests-driver-api-rerun.log` |
| Realtime/PubSub | `... tests/test_realtime.py tests/test_realtime_pubsub.py` | 25 | 25 passed | 11.48s | `16-tests-realtime-rerun.log` |
| **Soma dos grupos** | — | **419** | **419 passed, 0 failed** | ~2 min | — |

Os comandos exatos de cada grupo estão gravados em `NN-<grupo>.cmd.txt`.

### 1.2 Backend, suíte oficial completa

```
python -m pytest -q -m "not live and not slow" -p no:cacheprovider
```

- **21 failed, 2645 passed, 15 skipped, 17 deselected** em 2860.95s
  (**47m40s**), `exit=1` — `20-backend-full.log` (meta: `exit=1 dur=47:45`).
- Coleta total (collect-only): **2698 testes** — `02-collect-all.txt`.
- Os 17 deselectados são os marcados `live`/`slow` (ex.: geocodificação ao vivo,
  contatos geocode live) — **não fazem parte** desta seleção oficial.

### 1.3 Demais suítes

| Suíte | Comando | Resultado | Log |
|---|---|---|---|
| Frontend (oficial) | `npx vitest run --pool=forks --maxWorkers=2` | **90 arquivos / 528 testes passed**, `exit=0`, 241.45s | `24b-frontend-full-2workers.log` |
| WhatsApp (Node) | `npm test` | 187 pass / 0 fail | `21-whatsapp-full.log` |
| Desktop | `npm test` | 189 pass / 0 fail | `22-desktop-full.log` |
| Mobile | `npm test` | 166 pass / 0 fail | `23-mobile-full.log` |
| Mobile (tipos) | `tsc --noEmit` | `exit=0` | `25-mobile-typecheck.log` |
| Lint backend | `ruff check app tests` | `All checks passed!` | execução de 09/11 |

Obs.: a primeira execução do frontend (`24-frontend-full.log`) falhou por
indisponibilidade de worker forks (`Failed to start forks worker`) em 10
arquivos; os mesmos 10 arquivos passaram no rerun dirigido
(`24-frontend-retry.log`, 10 files/81 tests, `exit=0`) e a execução completa
com `--maxWorkers=2` passou integralmente — o gargalo era memória (máquina
2C/4T, 12 GB), não código.

---

## 2. De onde vêm "235" e "259" — nenhum dos dois é uma execução

| Número | Origem verificada |
|---|---|
| **259** | Soma aritmética das contagens citadas **nas mensagens de commit**: 44 (`084e0e7`: 19+11+14) + 22 (`6d44d6b`) + 8 (`71eed2c`) + 137 (`71eed2c`: "existentes de driver/entrega") + 10 (`c80f370`) + 35 (`c80f370`) + 3 (integridade). Soma exata = 259. |
| **235** | **Não corresponde a nada reprodutível.** Nem a um subconjunto dos números acima (259 − 24 = 235 exige um subconjunto que some 24 — não existe) nem a qualquer seleção de arquivos cuja coleta totalize 235. |

Conferência por seleção real (`group_totals.py`, `solve_counts.py`,
`families.py` sobre `02-collect-all.txt`):

| Número de commit | Corresponde a uma seleção real? | Seleção real equivalente |
|---|---|---|
| 22 (CRM) | **sim** | `tests/test_crm_extras.py` = 22 |
| 8 (idempotência) | **sim** | `tests/test_idempotency_tenant_scope.py` = 8 |
| 10 (WebSocket) | **sim** | `tests/test_websocket_tenant_channel.py` = 10 |
| 35 (realtime/WS) | **sim** | `test_realtime.py` (17) + `test_realtime_pubsub.py` (8) + `test_websocket_tenant_channel.py` (10) = 35 |
| 3 (integridade) | **sim** | `tests/test_app_integrity.py` = 3 |
| 44 (WhatsApp) | **não** | nenhum subconjunto de `test_whatsapp_*` soma 44; a família real tem **213** |
| 137 (driver/entrega) | **não** | família real: `test_driver_*` = **196** (11 arquivos), `test_delivery_*` = **180** (9 arquivos) |

**Conclusão:** 235 e 259 são números de *mensagem de commit*, não de execução.
Os totais executáveis estão na tabela 1.1/1.2/1.3: **419 em grupos isolados,
2645 passed / 21 failed / 15 skipped / 17 deselected na suíte completa do
backend, 528 no frontend, 187 no WhatsApp, 189 no Desktop, 166 no Mobile.**

---

## 3. As 21 falhas da suíte completa — classificação por bisseção

Reexecução do subconjunto falho em quatro pontos da história
(`29-fail-repro-subset.log`, `30-fail-a16fa6d.log`, `31-fail-02e11ef.log`,
`32-fail-084e0e7.log` — worktree temporário `wt-a16fa6d`, removido ao final):

| # | Falha(s) | Qtd | Classe | Evidência / causa raiz |
|---|---|---|---|---|
| 1 | `test_printer_api.py` (ciclo do agente, retry, status) | 7 | **Regressão real de contrato** | `084e0e7` trocou `require_whatsapp_service` (chave global) por `X-GasFlow-Account` + `X-GasFlow-Key`. Testes legados mandam só a chave → **401**. `32-fail-084e0e7.log` já mostra as 7 falhas. |
| 2 | `test_sync_batch_auth.py` | 4 | **Regressão real de contrato** | Mesma causa; log mostra `POST /whatsapp/contacts/sync-batch -> 401`. |
| 3 | `test_p0_regression.py::test_legacy_db_boot_...` | 1 | **Defeito real de código** | `084e0e7` adicionou `SystemRole.SERVICE` ao enum (8 membros) e `AuthService._init_defaults` itera `for sys_role in SystemRole` → persiste **8** roles; o catálogo `ROLE_MATRIX` (`rbac_seed.py`) tem **7**. O próprio docstring do enum diz que `SERVICE` "não é persistida em `auth_roles`" — o código viola a invariante. Falha: `roles padrão ausentes: 8/7`. |
| 4 | `test_persistence_validation.py::test_idempotency_tenant_isolation` | 1 | **Teste desatualizado vs. mudança intencional** | O teste documenta o contrato antigo ("current implementation uses global key uniqueness") e exige `repo_b.exists(...)`; `71eed2c` + `e5a7c9d1f3b6` passaram a isolar por tenant → `exists` sem tenant não encontra. O teste precisa ser **invertido** para exigir o isolamento (o que fortalece, não enfraquece). |
| 5 | `test_delivery_readiness_mobile_contracts.py::test_mobile_version_payload_covers_app_interface` | 1 | **Teste órfão** | `a16fa6d` apagou `mobile/src/logic/mobileUpdate.ts` (refatorado em `updateManifest.ts`/`updateService.ts`/`updateCache.ts`); o teste ainda lê o arquivo ausente (`UPDATE_TS`). Já falhava em `a16fa6d` (`30-fail-a16fa6d.log`). |
| 6 | `test_ops01b_homeserver_profile.py::test_volume_names_are_unchanged_from_production` | 1 | **Teste sobre-ristrito vs. mudança aditiva** | `02e11ef` criou o volume `gasflow_secrets` (`docker-compose.homeserver.yml:102,196`); o teste exige **igualdade exata** de conjuntos de volumes com produção. Não há perda/renome de dado — a intenção do teste (renomear volume = perder dados) continua válida se a asserção passar a exigir `prod ⊆ homeserver`. |
| 7 | `test_routing_optimizer.py` | 5 (full) / 1 (isolado) | **Ambiente (AppLocker) + lacuna de robustez** | `python -c "from ortools.constraint_solver import pywrapcp"` → **AppLocker bloqueia `_pywrapcp`** (`43-ortools-import-probe.log`). No arquivo isolado: 7 passam (fallback gracioso) e 1 falha porque espera `provider == "haversine"` (`41-`/`42-routing-optimizer-alone.log`). Na suíte completa: 5 falham com `OSError: WinError 4551` porque `optimizer._solve` só captura `ImportError`, e o AppLocker levanta `OSError` em outro ponto do carregamento. |
| 8 | `test_provider_benchmark.py::test_create_evolution_adapter` | 1 | **Benchmark de tempo (máquina)** | `assert 218.2ms < 100ms`; isolado falha em outro teste com `205.1ms < 200ms` (`40-benchmark-alone.log`) — é import frio em i3-10110U, não regressão. |
| | **Total** | **21** | | 12 exigem **decisão de produto** (itens 1–3), 4 são correção de teste (4–6), 5 são ambiente (7–8). |

Nenhuma falha foi "consertada" enfraquecendo asserções; nenhuma alteração de
teste foi feita para fazer a suíte passar.

---

## 4. Migrações da finalização — classificação

Legenda de risco:

- **A** — aditiva pura: cria tabela/índice; nenhum dado existente é lido ou
  alterado no `upgrade`.
- **B** — aditiva com escrita em dados existentes (backfill) ou mudança de
  restrição **sem perda de linha**.
- **C** — destrutiva: remove coluna/tabela/dado. **Nenhuma das três migrações
  é C**, e nenhuma é declarada sem prova.

| Migração | Comportamento do `upgrade` | Classe | Prova |
|---|---|---|---|
| `b7d3e1f9a2c4` (`whatsapp_accounts`) | `create_table` + 3 índices; `downgrade` apenas solta | **A** | `30-alembic-upgrade.log` (`exit=0`, cadeia até `head`) |
| `c9e1f3b5d7a8` (`crm_extras`) | `add_column is_vip` + 5 tabelas novas + backfill `UPDATE ... TRUE` | **B** | mesmo log; backfill conferido em `mig-lab.db` |
| `e5a7c9d1f3b6` (`idempotency_tenant_scope`) | `drop_constraint` única → `create_unique_constraint (tenant_id, key)` + índice; nenhuma linha apagada | **B** | mesmo log; unicidade antiga era estritamente mais forte, logo nenhuma linha válida deixa de ser válida |

Estado da prova (sem extrapolar):

- **Cadeia executada de ponta a ponta em SQLite isolado**: `alembic upgrade head`
  → `exit=0`, `alembic current` = `e5a7c9d1f3b6 (head)`, 28 revisões, root
  `12f8390d5be4`. Log: `30-alembic-upgrade.log`.
- **SQL do dialeto alvo (PostgreSQL) gerado e inspecionado** na sessão de 06/11:
  `12-migrations-pg-offline-3.sql` mostra o problema original
  (`BOOLEAN DEFAULT 0/1`) e `13-...fixed.sql` / `15-migrations-pg-offline-final.sql`
  mostram a correção (`BOOLEAN DEFAULT false/true`). É **análise estática**.
- **Execução em PostgreSQL: NÃO FEITA.** Sem servidor, sem `psql`/`pg_dump`, sem
  daemon Docker. A tentativa de gerar a cadeia completa em modo offline para
  PostgreSQL falha antes, em `e4f7a9b1c3d5` (`seed_rbac`: `rowcount` é `None`
  fora de execução real) — `31-alembic-pg-offline.sql`. Portanto **nenhuma das
  três pode ser classificada como executada no banco alvo**.

---

## 5. Runtime do Home Server — bloqueio exato (somente leitura)

- Docker CLI 29.9.2 / Compose v5.6.1 instalados; **daemon parado**: `docker info`
  → `failed to connect ... npipe:////./pipe/dockerDesktopLinuxEngine` (09/11).
  Serviço `com.docker.service` Stop/Manual. Sem Podman/nerdctl/colima; WSL
  `Ubuntu-24.04` e `docker-desktop` parados e sem `dockerd`.
- **Por que não iniciar o daemon:** a varreadura dos VHDX (`scan_wsl_vhdx.py`,
  `scan_docker_data.py`) mostra, no disco do Docker, containers de terceiros
  `twenty` (`restart: always`) e `gasflow-e2e-*`, mais `gasflow-whatsapp` e o
  lab antigo `gasflow-hs-lab_*`. Subir o Docker Desktop reativaria projetos
  **não autorizados** por esta execução.
- **Não existe runtime isolado nesta máquina** (nenhum engine alternativo). Por
  isso o item `gasflow-hs-finalization` segue **bloqueado**: sem runtime, não há
  banco, healthcheck, backup nem restore executáveis.
- **Validação estática das três pilhas** (nenhum container sobe), com o project
  name exigido `gasflow-hs-finalization` e `--env-file deploy/home-server/.env.lab`:

  | Pilha | Comando | Resultado |
  |---|---|---|
  | lab | `docker compose -p gasflow-hs-finalization -f docker-compose.prod.yml -f docker-compose.homeserver.yml -f docker-compose.homeserver.lab.yml --env-file deploy/home-server/.env.lab config --quiet` | **exit=0** |
  | lan | idem `-f docker-compose.homeserver.lan.yml` | **exit=0** |
  | tunnel | idem `-f docker-compose.homeserver.tunnel.yml` | **exit=0** |

  Log: `51-compose-stack-config.log`. Sem `TUNNEL_TOKEN` a pilha de túnel **falha
  fechada** (interpolação obrigatória) — comportamento correto. Os arquivos
  `docker-compose.homeserver*.yml` sozinhos falham por design (são *overlays*,
  precisam do `prod` + `homeserver` na mesma invocação).
- **Alternativa segura para destravar** (nenhuma executada aqui, por exigir
  ação humana/autorização): um runtime isolado (máquina/VM ou engine sem os
  containers herdados), com `--project-name gasflow-hs-finalization`, banco
  dedicado e backup→restore comprovados antes de qualquer aprovação.
- `.env.lab` está no `.gitignore` (linha 98); só `.env.lab.example` é versionado.

---

## 6. APK 1.2.2

- `mobile/android/app/build/outputs/apk/release/app-release.apk`:
  **52.737.456 bytes**, SHA-256
  `c1500df3eef4fc0eb3d2fc8c9dc29d0a042d4fca993a39b806102262c71cea3e`.
- `versionName=1.2.2`, `versionCode=5`, `applicationId=com.gasflowdriver`,
  assinado `CN=GasFlow Driver` (v2; sem v3/v4). `mobile/version.json` = 1.2.2/5;
  `mobile_version.json` (raiz) ainda 1.2.1 — divergência a resolver antes de
  publicar.
- **Risco:** contém 5 ABIs, mas `librnscreens.so` só existe em `arm64-v8a`;
  `ScreensModule` chama `System.loadLibrary("rnscreens")` → instalar esse APK
  em aparelho não-arm64 tende a quebrar. **Não distribuir** sem rebuild
  `-PreactNativeArchitectures=arm64-v8a` ou correção das demais ABIs.
- **Não validado em aparelho físico** (sem `adb`/dispositivo nesta máquina).

---

## 7. Segurança (revisão estática de 09/11)

- `ruff check app tests` → `All checks passed!`.
- Varredura de segredos no diff completo `a16fa6d..HEAD` (760.312 bytes,
  20.231 linhas): **0 casamentos** para chaves AWS/OpenAI/GitHub/Slack,
  chaves privadas, JWTs e atribuições genéricas de senha/token
  (`secret_scan.py` / `secret_scan.txt`).
- Nenhum `.env`, `.pem`, `.key` ou `id_rsa` versionado no intervalo; os 4
  arquivos com "secret" no nome são **código + testes**
  (`desktop/src/main/secrets-store.ts`, `whatsapp/src/service-credentials.ts`
  e seus testes).
- Testes de segurança da suíte completa (`test_security.py`, 89 casos;
  `test_sec01b_admin_security_closure.py`; matrizes de auth negativa) —
  **nenhum entre as 21 falhas**; todos passaram.
- Ressalva: é revisão **estática**. Não houve varredura dinâmica (sem runtime)
  nem teste de carga/DDoS.

---

## 8. Bloqueios permanentes desta execução (não executado ⇒ não aprovado)

| Bloqueio | Motivo exato |
|---|---|
| Stack do Home Server + healthchecks reais | sem runtime isolado e daemon parado (§5) |
| Backup + restore executados | depende do stack |
| Migrações em PostgreSQL | sem servidor/`psql`/`pg_dump`/Docker (§4) |
| Pareamento/envio real do WhatsApp | número de teste dedicado (ação humana) |
| APK em aparelho | sem dispositivo/USB |
| E2E Playwright | `e2e/node_modules` ausente |
| Testes `live`/`slow` | 17 deselectados pela seleção oficial |
| Modo central do Desktop ↔ Home Server | sem Home Server executando |

---

## 9. Tabela final de decisão (09/11/2026)

| Módulo | Código | Testes automatizados | Runtime | Decisão |
|---|---|---|---|---|
| Frontend web | auditado (`a16fa6d..8080ba2`) | **528/528** em 90 arquivos, `exit=0` | não exige | **APROVADO** |
| Backend — núcleo (não-auth) | auditado | 2645 passed na suíte oficial | não exige | **APROVADO COM RESSALVAS** (21 falhas classificadas §3) |
| Contrato de serviço WhatsApp (impressão/sync) | `084e0e7` | **11 falhas** (401) | — | **REPROVADO** (regressão real; decisão: atualizar `print-worker.ts`/`relay-ingest.ts` + testes, ou restaurar compatibilidade) |
| Seed de roles vs enum (`SERVICE`) | `084e0e7` | **1 falha** (8/7) | — | **REPROVADO** (invariante do enum violada em `_init_defaults`) |
| Idempotência multi-tenant | `71eed2c` + `e5a7c9d1f3b6` | 8/8 no grupo; 1 teste desatualizado | SQLite ok | **APROVADO COM RESSALVAS** (inverter `test_idempotency_tenant_isolation`) |
| Contratos mobile ↔ backend | `a16fa6d` | 1 teste órfão (`mobileUpdate.ts`) | — | **APROVADO COM RESSALVAS** (apontar o teste para `updateManifest.ts`/`updateService.ts`) |
| Perfil Home Server (compose) | `02e11ef` | 1 teste sobre-ristrito (`gasflow_secrets`) | `config --quiet` **exit=0** | **APROVADO COM RESSALVAS** (asserção `prod ⊆ homeserver`) |
| CRM | `6d44d6b` | 63/63 | não exige | **APROVADO** |
| Realtime/WebSocket | `c80f370` | 10/10 + 25/25 | não exige | **APROVADO** |
| WhatsApp (serviço Node) | auditado | 187/187 | não exige | **APROVADO COM RESSALVAS** |
| WhatsApp (integração real) | auditado | testes de contrato ok | **não executado** | **PENDENTE** (pareamento/envio reais) |
| Desktop (agente/central) | `9081b9c` | 189/189 | impressão contra backend **401** | **PENDENTE** (depende da decisão do contrato `084e0e7`) |
| Desktop ↔ Home Server (modo central) | `9081b9c` | 36 novos citados; desktop 189 pass | **sem Home Server** | **PENDENTE** |
| Mobile / APK 1.2.2 | auditado | 166/166 + `tsc` ok | **sem aparelho** | **PENDENTE** (e APK universal com `librnscreens.so` só em arm64) |
| Migrações `b7d3e1f9a2c4`, `c9e1f3b5d7a8`, `e5a7c9d1f3b6` | corrigido (`sa.false()`/`sa.true()`) | alinhamento 7/7 | **SQLite ok / PostgreSQL não** | **APROVADO COM RESSALVAS** (classe A/B, prova limitada ao SQLite) |
| Home Server (banco, healthchecks, backup/restore) | auditado | — | **bloqueado** (§5) | **PENDENTE** |
| Segurança | auditado | 0 falhas de segurança; ruff ok; 0 segredos no diff | sem runtime | **APROVADO COM RESSALVAS** (estático; sem teste dinâmico) |
| Otimizador de rota / benchmark | auditado | 6 falhas de ambiente (AppLocker/timing) | — | **PENDENTE** (máquina/política, não código) |
| E2E Playwright | auditado | não executado | `node_modules` ausente | **PENDENTE** |

---

## 10. O que esta auditoria **não** fez

Não houve `push`, `pull`, `merge`, `tag`, `release`, `reset`, `clean`, `stash`
ou rebase; nenhum worktree irmão foi alterado; nenhum container foi iniciado;
nenhuma asserção foi enfraquecida e nenhum teste foi alterado para passar. Os
quatro arquivos alterados localmente antes desta auditoria são correções e
documentação revisadas por diff e commitadas à parte.
