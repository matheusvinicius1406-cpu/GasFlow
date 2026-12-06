# GASFLOW — Relatório de Prontidão para Finalização (M0)

- **Data da auditoria:** 10/11/2026 (UTC 14:25 · local 11:25) · **revalidação: 11/11/2026** (local ~09:00–09:45 · UTC ~12:00–12:45)
- **Worktree auditado:** `GasFlow-integration`
- **Branch na linha de base (10/11):** `integration/gasflow-finalization-2026-11-06`
- **Branch na revalidação (11/11):** `feature/d2-qr-device-binding-v2` (checkout de 10/11 16:28:16; mesmo SHA de commit)
- **HEAD (ambos os dias):** `599e2d377465703e6871084c092104d90bba3707` — nenhum commit novo, nenhum commit não autorizado
- **Escopo:** auditoria somente-leitura de repositório, Home Server, runtime, PostgreSQL, rede local, Cloudflare Tunnel e Driver App.
- **Natureza:** nenhuma alteração de código, commit, push, PR, tag, release, migração, banco, Docker, túnel, DNS, firewall ou secret foi executada. As únicas escritas são este relatório e `GASFLOW_PROGRESS.md` (exigidos pelas fases 9 e 10). Os testes e probes de 11/11 rodam contra bancos temporários/escopados (`-p no:cacheprovider`); nenhum banco real foi modificado.

## Legenda de classificação

| Rótulo | Significado |
|---|---|
| **COMPROVADO** | Executado nesta auditoria ou com log/artefato verificável e critério de aceite atendido. |
| **IMPLEMENTADO, MAS NÃO TESTADO** | Código/configuração existe e foi inspecionado, sem execução real do critério. |
| **PARCIAL** | Parte do critério foi comprovada; falta a etapa que fecha o aceite. |
| **BLOQUEADO** | Existe dependência externa ou de ambiente que impede a execução agora. |
| **NÃO IMPLEMENTADO** | Não existe no código/configuração atual. |

---

## Resumo executivo

**Veredito: o GasFlow NÃO está pronto para a etapa de integração final — e a revalidação de 11/11 encontrou duas regressões novas em relação à linha de base de 10/11.** O código e a documentação do Home Server estão em estado avançado, mas as classes de evidência abaixo faltam ou regrediram:

1. **A suíte completa do backend não foi executada no HEAD `599e2d3`, e o estado de 10/11 regrediu.** A última execução completa (09/11, HEAD `8080ba2`) teve **2645 passed / 21 failed**. A fase de correção de 10/11 validou **764 testes de 43 arquivos** (escopo), não os 2.698 da coleta completa. Em **11/11**, reexecuções determinísticas mostram **11 falhas + 7 errors** em relação à linha de base: as correções do fix gate foram **revertidas** da árvore (ver §2.5) e a cadeia Alembic ficou com **2 heads** (ver §4.1).
2. **Nenhum runtime isolado existe nesta máquina.** O daemon do Docker Desktop está parado e iniciá-lo reativaria containers de terceiros (`twenty`, `gasflow-e2e-*`). A distro WSL2 `GasFlow-HS` foi criada em 10/11, mas está **Stopped** e sem Docker Engine. Sem runtime, não há PostgreSQL real, healthcheck, backup nem restore executáveis.
3. **A migração para PostgreSQL nunca foi executada — e nem mais em SQLite.** A cadeia Alembic tinha 30 revisões e head único na linha de base; em 11/11 ela tem **31 revisões e 2 heads** (`b9c7d5e3f1a2` + `d2_001`, untracked), e `alembic upgrade head` falha com `Multiple head revisions are present`. O backup validado em 04/11 estava em `a4b5c6d7e8f9`, ainda mais atrás do head atual.
4. **A rede local aponta para um IP obsoleto — que mudou de novo.** `GASFLOW_LAN_IP=192.168.0.211`, mas o host esteve em **192.168.0.152** (10/11) e está em **192.168.0.156** (11/11); `CORS_ORIGINS` cita `192.168.0.204`. Do jeito que está, o Caddy não consegue publicar `:443` e o certificado não cobre o IP atual. O DHCP não tem reserva.
5. **O Cloudflare Tunnel está bloqueado por pré-requisitos externos.** `cloudflared` 2026.9.1 está instalado, mas não há `cert.pem` (conta não autenticada), não há `TUNNEL_TOKEN` e não há domínio registrado no repositório.
6. **O Driver App tem um APK assinado e íntegro, porém universal com `librnscreens.so` só em arm64**, nunca instalado em aparelho físico e com pipeline de publicação nunca executado. O trabalho D2 de vinculação QR está **não commitado** (arquivos untracked) e a migração `d2_001` dele é a causa dos 2 heads.

O que **está** comprovado: árvore Git íntegra e sem commits não autorizados (HEAD `599e2d3` inalterado nos dois dias); configuração Compose válida estaticamente (`config -q` exit 0); portas internas fechadas no desenho; APK assinado com o certificado de produção esperado. **As correções locais de segurança de 10/11 (que fortaleciam autorização) não estão mais na árvore** — ver §2.5.

### Painel de prontidão (revalidação M0 — 11/11/2026)

| Trilha | % | Barra | Situação |
|---|---:|---|---|
| Home Server | 10% | `█░░░░░░░░░` | 1 de 10 marcos |
| Cloudflare Tunnel | 0% | `░░░░░░░░░░` | 0 de 10 marcos |
| Driver App | 10% | `█░░░░░░░░░` | 1 de 10 marcos (marco 2 rebaixado em 11/11 — ver abaixo) |
| **Geral** | **6,7%** | `▌░░░░░░░░░` | média simples das três trilhas |

**Rebaixamento do marco 2 do Driver App:** em 10/11 o painel publicado em `GASFLOW_PROGRESS.md` registrava Driver App 20% (marco 2 "Login e autenticação" marcado concluído pela sessão paralela D2). A revalidação de 11/11 o rebaixou para **PARCIAL**: a implementação QR existe em código, mas está **não commitada**, o backend com a migração `d2_001` quebra o boot Alembic (2 heads) e o teste novo que protege a área (`test_roles_catalog_consistency`) falha no estado atual (2 failed + 4 errors). Sem boot verde, sem E2E e sem execução dos testes mobile pela auditoria, o marco não fecha.

Justificativa e evidências marco a marco: `GASFLOW_PROGRESS.md`.

---

## 1. Estado Git — **COMPROVADO**

### 1.1 Branch, HEAD e ancestralidade

| Item | Valor (10/11 — linha de base) | Valor (11/11 — revalidação) |
|---|---|---|
| Branch atual | `integration/gasflow-finalization-2026-11-06` | **`feature/d2-qr-device-binding-v2`** |
| HEAD | `599e2d377465703e6871084c092104d90bba3707` | `599e2d377465703e6871084c092104d90bba3707` (inalterado) |
| Commits após o HEAD | **nenhum** (`git log 599e2d3..HEAD` vazio) | **nenhum** |
| Stash | vazio | vazio |
| Tags no HEAD | nenhuma | nenhuma |
| Reflog (topo) | os 4 commits esperados | checkout de 10/11 16:28:16 para `feature/d2-qr-device-binding-v2` (SHA não mudou) |

**A branch divergiu sem mudar o SHA.** Em 10/11 16:28:16, o reflog registra `checkout: moving from integration/gasflow-finalization-2026-11-06 to feature/d2-qr-device-binding-v2` — ambos apontam para `599e2d3`. Nenhum commit foi perdido; porém as alterações que estavam na árvore (fix gate) foram **sobrescritas pelo checkout** três minutos depois (ver §1.4 e §2.5).

Os quatro commits de Service Credentials são **ancestrais do HEAD** (`git merge-base --is-ancestor`, exit 0 nos quatro):

| Commit | Data | Assunto |
|---|---|---|
| `61aca95` | 09/11 15:01 | feat(security): credenciais de serviço independentes para impressão e relay |
| `efcc563` | 09/11 15:17 | feat(security): rotação, revogação e recuperação de credenciais de serviço |
| `af0be2c` | 09/11 15:18 | feat(desktop): credencial de dispositivo no modo central e chave CSPRNG |
| `599e2d3` | 09/11 15:18 | docs(security): ciclo de vida das credenciais de serviço e modo central |

### 1.2 Os oito worktrees (11/11)

| Caminho | HEAD | Branch | Estado |
|---|---|---|---|
| `GasFlow` | `bc41c68` | `sec-02-whatsapp-gateway` | não tocado |
| `GasFlow-cve-fix` | `3247952` | `fix/security-body-parser-cve` | não tocado |
| `GasFlow-d2-qr-implementation` | `599e2d3` | `GasFlow-d2-qr-implementation` | **novo desde 10/11**; `git status` com `D` em massa (1389 linhas); `auth_service.py` untracked ≠ HEAD |
| `GasFlow-freebuff` | `92e3d50` | `parallel/freebuff-mobile-p0` | não tocado |
| `GasFlow-integration` | `599e2d3` | **`feature/d2-qr-device-binding-v2`** | **auditado**; branch mudou em 10/11 16:28 |
| `GasFlow-integration/GasFlow-d2-qr-binding` | `599e2d3` | (detached HEAD) | **novo, aninhado**; `D` em massa, estado incompleto |
| `GasFlow-integration/mobile-worktree` | `599e2d3` | (detached HEAD) | **novo, aninhado**; `D` em massa, estado incompleto |
| `GasFlow-opencode` | `d256ac6` | `parallel/opencode-data` | não tocado |

Na linha de base (10/11) havia **5 worktrees**; em 11/11 são **8** — três criados pela sessão D2, dois deles aninhados dentro de `GasFlow-integration` em estado inconsistente. Nenhum worktree irmão foi lido além da listagem de metadados do Git. Nenhum foi alterado por esta auditoria.

### 1.3 Alterações desde `599e2d3`

O HEAD **é** `599e2d3`; portanto “desde `599e2d3`” significa a árvore de trabalho local, não commits novos.

**Em 10/11 (linha de base)** a árvore tinha as 10 alterações do fix gate:

```
 M backend/app/application/security/auth_service.py
 M backend/app/presentation/api/core/admin.py
 M backend/tests/test_persistence_validation.py
 M backend/tests/test_security.py
 M backend/tests/test_sync_batch_auth.py
 M desktop/dist/main/config.js
 M desktop/dist/main/config.js.map
 M desktop/src/main/config.ts
 M desktop/tests/config.test.ts
?? backend/tests/test_roles_catalog_consistency.py   (322 linhas)
```

`git diff HEAD --stat` (10/11): **9 arquivos, +399 / −90**. Total com o novo arquivo: 10 arquivos.

**Em 11/11 (revalidação)** esse diff **desapareceu** — os 9 arquivos modificados voltaram ao conteúdo do HEAD (mtimes 10/11 16:31:10–16:31:16). O estado atual é:

```
 M backend/app/infrastructure/repositories/auth_model.py      (+36)
 M backend/app/presentation/api/core/auth.py                  (+172)
?? D1_1_DRIVER_AUTH_INTEGRATION_REPORT.md
?? D1_DRIVER_APP_MILESTONE_REPORT.md
?? GASFLOW_FINALIZATION_READINESS_2026-11-10.md
?? GASFLOW_PROGRESS.md
?? GasFlow-d2-qr-binding/                 (worktree aninhado)
?? M1_INTEGRATION_CLOSURE_REPORT.md
?? M2_2_RUNTIME_RECOVERY_REPORT.md
?? M2_RUNTIME_ISOLATION_REPORT.md
?? backend/app/application/qr/challenge_service.py
?? backend/app/infrastructure/repositories/qr_challenge_repository.py
?? backend/migrations/versions/d2_001_auth_qr_challenges.py
?? backend/tests/test_roles_catalog_consistency.py   (sobreviveu, untracked)
?? mobile-worktree/                       (worktree aninhado)
?? mobile/src/components/QRCodeScanner/QRCodeScanner.tsx
```

`git diff HEAD --stat` (11/11): **2 arquivos, +207 / −1** — trabalho D2 de vinculação QR, não commitado. Os relatórios `D1`, `D1_1`, `M1`, `M2`, `M2_2`, este painel e o READINESS são `??` (nunca commitados). **Nenhum commit foi criado pela auditoria.**

### 1.4 Revisão do conteúdo

- `auth_service.py` e `admin.py`: **reforçam** autorização. `SERVICE` deixa de ser persistida em `auth_roles`, não pode ser atribuída a usuário por nome nem por id, e não aceita PATCH de permissões (400). Nenhuma rejeição foi removida.
- `test_security.py`: substitui `len(roles) == len(SystemRole)` pelo contrato real (`enum − SERVICE == ROLE_MATRIX`). É mais estrito, não mais permissivo.
- `test_roles_catalog_consistency.py`: novo, cobre consistência enum×matriz, não persistência e rejeições.
- `test_sync_batch_auth.py`: fixtures passam a registrar credencial real de conta; o contrato antigo (chave global) era incompatível com o isolamento multiempresa de `084e0e7`. Nenhum caminho de autenticação foi afrouxado.
- `test_persistence_validation.py`: exige unicidade `(tenant_id, key)` e testa a constraint no banco.
- `desktop/src/main/config.ts`: troca `Math.random()+Date.now()` por `randomBytes(32)` (CSPRNG, 256 bits) para `waApiKey` e `backendAdminPassword`.
- `desktop/dist/main/config.js(.map)`: **rebuild fiel** de `src/main/config.ts` (24 fontes em `src/main` → 48 arquivos `js`+`map` em `dist/main`).
- `desktop/tests/config.test.ts`: formato, entropia, ausência de `Math.random`, amostra de 500 sem colisão.

**Nenhum test foi marcado `skip`/`xfail`.** Busca por esses marcadores nos cinco arquivos de teste alterados: 0 ocorrências.

> **⚠ Revertido em 10/11 16:31 (constatado na revalidação de 11/11):** a revisão acima descreve o estado da árvore **na linha de base de 10/11**. Em 11/11 os nove arquivos modificados voltaram ao conteúdo do HEAD (`Math.random` na linha 105 de `config.ts`, `len(roles) == len(SystemRole)` em `test_security.py` etc.) — ver §1.3 e §2.5. As correções não foram perdidas: o patch está preservado.

### 1.5 `desktop/dist` está versionado indevidamente?

**Não.** O versionamento é intencional e consistente:

- `.gitignore` linhas 52–55 documentam a exceção `!desktop/dist/`;
- `desktop/package.json` tem `"main": "dist/main/index.js"`;
- os testes do Desktop carregam `../dist/main/*.js` (ex.: `agent-bridge.test.ts`, `ai-service.test.ts`, `app-helpers.test.ts`);
- **51 arquivos rastreados = 51 arquivos presentes** em `desktop/dist` (sem `win-unpacked`, sem `builder-debug.yml`, ambos ignorados).

Não há artefato residual de build sendo versionado. O rebuild é necessário para que os 199 testes do Desktop enxerguem a correção.

---

## 2. Estado da integração — **PARCIAL**

### 2.1 Reconciliação das contagens de teste (logs originais)

Fonte: `%TEMP%\opencode\gasflow-fix-gate-599e2d3\`. Todos os grupos com `EXIT=0`.

| Grupo | Log | Passed | Falhas |
|---|---|---:|---:|
| Backend grupo 1 (15 arquivos) | `05_backend_regression/group1.log` | 328 | 0 |
| Backend grupo 2 (14 arquivos) | `05_backend_regression/group2.log` | 144 | 0 |
| Backend grupo 3 (14 arquivos) | `05_backend_regression/group3.log` | 292 | 0 |
| **Backend — soma dos grupos** | — | **764** | **0** |
| Desktop (`npm test`) | `06_desktop_regression/run.log` | 199 | 0 |
| Desktop build/typecheck | `04_legacy_key_audit/build.log` | — | 0 |
| Frontend (vitest, 90 arquivos) | `07_frontend_regression/run.log` | 528 | 0 |
| Frontend typecheck | `07_frontend_regression/tsc.log` | — | 0 |

**Divergência encontrada no `FIX_GATE_REPORT.md`:** ele declara “904 testes backend” e total “1.631”, mas os 904 = 764 + 140, e os 140 testes dirigidos (`roles` 100 + `sync_batch` 14 + `idempotency` 26) foram **reexecutados dentro dos grupos 1 e 2**:

- grupo 1 contém `test_security.py` e `test_roles_catalog_consistency.py`;
- grupo 2 contém `test_persistence_validation.py`, `test_idempotency_tenant_scope.py` e `test_sync_batch_auth.py`.

**Total único real: 764 + 199 + 528 = 1.491 testes, 0 falhas — válidos para a manhã de 10/11, com o fix gate ainda na árvore.** O número 1.631 conta 140 testes duas vezes. (A reconciliação independente em `%TEMP%\opencode\gasflow-m0-audit-2026-11-10\01_reconciliacao_contagens.txt` chega ao mesmo resultado.) **Na revalidação de 11/11, com o fix gate revertido, parte desses testes voltou a falhar — ver §2.5.**

### 2.2 O que o 764 cobre — e o que não cobre

- São **43 de 150 arquivos** de `backend/tests/*.py`.
- A coleta completa do backend tem **2.698 testes** (`02-collect-all.txt`, 09/11).
- A última suíte completa foi em **09/11, HEAD `8080ba2`**: **2645 passed, 21 failed, 15 skipped, 17 deselected** (`20-backend-full.log`, exit=1).
- **Não existe execução completa no HEAD `599e2d3`.**

Portanto “0 falhas” vale para o escopo de 764 testes, não para o backend inteiro. O rótulo “Backend total” no relatório do fix gate é enganoso.

### 2.3 Falhas que continuam determinísticas no HEAD

Sem executar a suíte, duas falhas são demonstráveis por inspeção:

1. `test_ops01b_homeserver_profile.py::test_volume_names_are_unchanged_from_production` exige **igualdade exata** de conjuntos de volumes. Produção tem 9 volumes; o overlay Home Server adiciona `gasflow_secrets` (10). A asserção atual (`set(homeserver) == set(prod)`) falha por construção.
2. `test_delivery_readiness_mobile_contracts.py::test_mobile_version_payload_covers_app_interface` lê `mobile/src/logic/mobileUpdate.ts`, **arquivo removido** em `a16fa6d` (refatorado em `updateManifest.ts`/`updateService.ts`/`updateCache.ts`). O teste é órfão e falha ao abrir o arquivo.

Além delas, as 5 falhas de `test_routing_optimizer.py` são de ambiente (AppLocker bloqueia `_pywrapcp`; `optimizer` captura só `ImportError`, não `OSError`) e 1 de `test_provider_benchmark.py` é limite de tempo (218 ms vs 100 ms em i3-10110U).

O gate pós-commits (já em `599e2d3`) tinha **6 falhas**: `test_p0_regression` (1), `test_sync_batch_auth` (4) e `test_persistence_validation` (1); o fix gate as corrigiu — **mas essas correções foram revertidas da árvore em 10/11 16:31 e, na reexecução de 11/11, 5 das 6 voltaram a falhar (ver §2.5)**. As 7 de `test_printer_api` da suíte de 09/11 passaram no escopo do fix gate (38 testes de impressão/relay). **Não** foram reexecutadas no HEAD: as 5 de routing, 1 de benchmark, 1 teste órfão e 1 de ops01b. Por isso o backend completo **não pode ser chamado de verde**.

### 2.4 Commits não autorizados

**Nenhum.** HEAD permanece `599e2d3`; não há commits, stash, tag, push ou PR. As alterações locais (trabalho D2 + relatórios) são revisáveis e não commitadas.

### 2.5 Regressões identificadas na revalidação de 11/11 — **COMPROVADO**

A revalidação de 11/11 reexecutou os mesmos testes da linha de base e encontrou **duas regressões** determinísticas em relação a 10/11. Logs originais no Apêndice.

**Regressão A — as correções do fix gate foram revertidas da árvore.**

O reflog registra, em 10/11 16:28:16, `checkout: moving from integration/gasflow-finalization-2026-11-06 to feature/d2-qr-device-binding-v2`. Três minutos depois (mtimes 10/11 16:31:10–16:31:16) os 9 arquivos modificados do fix gate voltaram ao conteúdo do HEAD:

- `test_security.py` voltou a `assert len(roles) == len(SystemRole)`; `ROLE_MATRIX` só existia na árvore;
- `desktop/src/main/config.ts` (linha 105) e `dist/main/config.js` (linha 44) voltaram a `Math.random()` em vez de `randomBytes(32)`;
- `auth_service.py`, `admin.py`, `test_sync_batch_auth.py`, `test_persistence_validation.py`, `config.test.ts` — sem diff em relação ao HEAD.

As correções **nunca foram commitadas**: `git log --all -S "ROLE_MATRIX"` e `-S "randomBytes(32)"` → vazios; stash vazio. **Não foram perdidas:** o patch completo (7 arquivos, 31,6 KB) está preservado em `%TEMP%\opencode\gasflow-fix-gate-599e2d3\08_final_git_state\diff_src_tests.patch` e pode ser reaplicado com `git apply` — operação fora do escopo desta missão somente-leitura.

**Evidência de reexecução em 11/11:**

| Teste | Resultado | Log |
|---|---|---|
| `test_sync_batch_auth.py` + `test_persistence_validation.py` | **5 failed, 20 passed** (89,04 s, exit 1) | `05_fixgate_regress_1111.log` |
| `test_roles_catalog_consistency.py` (untracked, criado em 10/11) | **2 failed, 5 passed, 4 errors** (817,03 s, exit 1 — mesma contagem na execução direta, 90,59 s) | `07_roles_catalog_1111.log` |
| `test_security.py` (versão do HEAD) | 89 passed (70,06 s) | autoconsistente com o estado revertido |

`test_roles_catalog_consistency` foi escrito para validar exatamente as correções revertidas — por isso falha (2 failed + 4 errors) no estado atual. As 5 falhas reexigidas são as mesmas do gate pós-commits: `test_service_key_accepted`, 3 de timestamp em `test_sync_batch_last_interaction` e `test_idempotency_tenant_isolation`. **A 6ª falha do gate (enum × matriz em `test_p0_regression`) NÃO voltou** — esse teste passa hoje; `test_p0_regression` falha agora por outro motivo: os 2 testes de boot com a Alembic de 2 heads (abaixo).

**Regressão B — a cadeia Alembic ficou com 2 heads.**

O trabalho D2 (não commitado) adicionou `backend/migrations/versions/d2_001_auth_qr_challenges.py` (mtime 10/11 16:43:47) com `down_revision="f3a9c1e7d204"` — revisão que já tinha filho (`c4e8a2f6b1d7`). Dois filhos = dois ramos = dois heads. Na linha de base (10/11 manhã) a cadeia tinha **30 revisões e head único**; o 31º arquivo surgiu às 16:43 de 10/11 — depois da auditoria e depois do revert do fix gate. Em 11/11:

```
$ python -m alembic heads        # 11/11, exit 0
b9c7d5e3f1a2 (head)
d2_001 (head)
```

Probe de `upgrade` em banco temporário (não toca em `gasflow.db`):

```
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
CommandError: Multiple head revisions are present for given argument 'head'; please specify a specific target revision, '<branchname>@head' to narrow to a specific head, or 'heads' for all heads
```

**Impacto (reexecuções de 11/11):** o boot do backend que depende de `alembic upgrade head` (`init_db.py::_run_alembic_upgrade`) falha — `test_init_db_alembic_boot.py::test_run_alembic_upgrade_creates_fresh_schema` e `::test_run_alembic_upgrade_restores_env` estão **FAILED**: `test_init_db_alembic_boot` + `test_schema_migration` → **2 failed, 12 passed** (log `08_boot_alembic_1111.log`); `test_p0_regression` → **2 failed, 5 passed**, ambos os falhos sendo `test_legacy_db_boot_migrates_and_seeds_without_data_loss` e `test_fresh_db_boot_creates_and_seeds_everything` (log `09_p0_regression_1111.log`); `test_migrations_schema_alignment` → 1 passed, **3 errors** (log `10_schema_alignment_1111.log`); rodada conjunta dos três arquivos: **4 failed, 17 passed** (759 s). Nenhum banco local aplicou `d2_001`: o `gasflow.db` do backend nem tem tabela `alembic_version`; o do Desktop está em `a4b5c6d7e8f9`.

**Consolidação determinística de 11/11:** 11 falhas + 7 errors (5 do fix gate revertido + 4 do Alembic + 3 errors de schema-alignment; o teste novo `roles_catalog` acrescenta 2 failed + 4 errors). Nada disso foi causado por esta auditoria.

---
## 3. Estado do Home Server — **PARCIAL** (configuração validável; runtime nunca executado neste ciclo)

### 3.1 Máquina e ambiente

| Item | Medido nesta auditoria | Comentário |
|---|---|---|
| CPU | 4 threads lógicas (Intel64 Family 6 Model 166) | i3-10110U = 2C/4T |
| RAM | 11,82 GB total · 4,47 GB livres | Desktop + Ollama rodando |
| Disco | 930,3 GB total · 686,8 GB livres | um único disco (HDD) |
| SO | Windows 11 build 26200 | — |
| Docker CLI | 29.9.2 | instalado |
| Daemon | **parado** — `npipe:////./pipe/dockerDesktopLinuxEngine` não existe | **não iniciado** por esta auditoria |
| WSL | `Ubuntu-24.04` (Stopped), `docker-desktop` (Stopped) | sem `dockerd` na Ubuntu |
| Runtime alternativo | nenhum Podman/nerdctl/Rancher | — |
| `.wslconfig` | 6 GB / 3 CPUs / swap 2 GB | já ajustado ao host |
| Processos relevantes | `gasflow-backend.exe` em `127.0.0.1:8000`; Ollama em `127.0.0.1:11434` | não tocados |

O Docker Desktop **não foi iniciado**. A razão está documentada em `docs/operations/RUNBOOK.md`: subir o daemon reativaria containers de projetos não autorizados (`twenty` com `restart: always`, `gasflow-e2e-*`), o que a autorização proíbe.

### 3.2 Estrutura da pilha

| Arquivo | Papel |
|---|---|
| `docker-compose.prod.yml` | base: postgres, redis, backend, frontend, whatsapp; obs sob profile |
| `docker-compose.homeserver.yml` | limites de RAM/CPU, rotação de log, healthchecks, `no-new-privileges`, volume `gasflow_secrets` |
| `docker-compose.homeserver.lab.yml` | projeto `gasflow-hs-lab`, containers `-lab`, `127.0.0.1:8088`, `restart: "no"`, DSN fixo `gasflow_lab` |
| `docker-compose.homeserver.lan.yml` | Caddy como borda TLS, `:443` só no IP privado + loopback, rede `edge` |
| `docker-compose.homeserver.tunnel.yml` | cloudflared sob profile `tunnel`, saída apenas, `--origin-ca-pool` |
| `deploy/home-server/Caddyfile` | TLS interno, cabeçalhos, `X-GasFlow-Client-IP`, redação de log |
| `deploy/home-server/.env.lab` | segredos de laboratório; **gitignored** (`.gitignore:98`) |
| `deploy/home-server/.env.lab.example` | template versionado |
| `scripts/home-server/*` | backup, restore, gate de migração, resiliência, verificação LAN/HTTPS |

### 3.3 Validação estática reexecutada hoje

```
docker compose -p gasflow-hs-lab \
  -f docker-compose.prod.yml -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml -f docker-compose.homeserver.lan.yml \
  --env-file deploy/home-server/.env.lab config -q
-> EXIT 0
```

Com o overlay de túnel e **sem** `TUNNEL_TOKEN`:

```
error while interpolating services.cloudflared.command:
required variable TUNNEL_TOKEN is missing a value
-> EXIT 1 (fail-closed, comportamento correto)
```

### 3.4 Portas publicadas no arquivo resolvido

| Serviço | Publica |
|---|---|
| `frontend` | `127.0.0.1:8088 -> 80` |
| `caddy` | `192.168.0.211:443 -> 443` **e** `127.0.0.1:443 -> 443` |
| `postgres` | **nenhuma** |
| `redis` | **nenhuma** |
| `backend` | **nenhuma** |
| `whatsapp` | **nenhuma** |
| `cloudflared` | **nenhuma** (só saída) |

O desenho está correto: nenhum serviço interno escuta em `0.0.0.0`. **Porém** o bind do Caddy usa `192.168.0.211`, IP que o host não possui hoje (ver §7).

### 3.5 Volumes, redes e dependências

- **10 volumes** com prefixo do projeto: `postgres_data`, `whatsapp_data`, `whatsapp_auth`, `baileys_auth`, `whatsapp_uploads`, `whatsapp_export`, `backups_data`, `gasflow_secrets`, `caddy_data`, `caddy_config`.
- `redis` **sem volume** (contadores efêmeros, por desenho).
- Redes: `internal` (bridge) e `edge` (`internal: true`, `172.30.0.0/24`, só Caddy + cloudflared).
- Dependências: `frontend -> backend (service_healthy)`; `backend -> postgres/redis (service_healthy)`; `caddy -> frontend (service_healthy)`; `whatsapp` **independente** do backend.
- `restart: unless-stopped` no perfil real; `"no"` no laboratório.

### 3.6 PostgreSQL, Redis e WhatsApp

| Serviço | Configuração observada |
|---|---|
| PostgreSQL 16-alpine | limite 640 MB, `shm_size 128mb`, `stop_grace_period 60s`, `pg_isready`, sem porta publicada; sem tuning de `max_connections`/`shared_buffers` |
| Redis 7-alpine | limite 128 MB, sem volume, sem `maxmemory` (risco documentado de OOM-kill), `redis-cli ping` |
| WhatsApp | Baileys (rollback wwebjs), `WA_SEND_MODE=dry-run` por padrão, `WA_BROADCAST_ENABLED=false`, `/api/health`, sem porta publicada, 5 volumes |

### 3.7 Healthchecks

- core: postgres, redis, backend (`/health`, `start_period 120s`), frontend (`/`), whatsapp (`/api/health`), caddy (`:2019/config/`);
- observabilidade: prometheus, alertmanager, grafana (adicionados no overlay);
- `start_period` compatível com HDD lento; `stop_grace_period` explícito no Postgres.

### 3.8 Orçamento de recursos

| Bloco | Soma dos limites |
|---|---:|
| core (postgres+redis+backend+frontend+whatsapp) | 2.688 MB |
| observabilidade | +672 MB |
| total com obs | 3.360 MB |

Com ~4 GB de Windows 11, sobram ~4,4 GB de folga em 11,8 GB — **mas** o Ollama está em execução e pode consumir vários GB ao carregar modelo. Ele não é dependência da pilha e deve ser parado durante a homologação.

### 3.9 Imagens e hardening

- `backend/Dockerfile`: `USER gasflow` (não-root) ✔
- `frontend/Dockerfile`: nginx roda como root (padrão da imagem) — melhoria futura
- `whatsapp/Dockerfile`: `node:26-slim` sem `USER` — roda como root — melhoria futura
- `no-new-privileges` em todos os serviços do overlay; nenhum `privileged`; nenhum socket Docker montado.

### 3.10 Evidência histórica de runtime (04/11/2026)

`docs/home-server/evidence/` registra uma execução real anterior: 6/6 containers healthy, Caddy em `192.168.0.211:443` e `127.0.0.1:443`, frontend em `127.0.0.1:8088`, HTTPS 9/9, resiliência validada (redis 8 s, frontend 10 s, caddy 17 s, postgres 23 s), migração em `a4b5c6d7e8f9`. **Não é homologação do HEAD atual**: o banco estava cinco migrações atrás, antes dos 4 commits de Service Credentials, e o runtime está parado desde então.

**Conclusão:** configuração implementada e validada estaticamente; runtime do HEAD atual **não testado**.

---

## 4. Situação do PostgreSQL — **BLOQUEADO**

### 4.1 Migrações

| Item | Valor |
|---|---|
| Revisões Alembic | **31** (era 30 na linha de base de 10/11) |
| Heads | **2**: `b9c7d5e3f1a2` (`service_credential_rotation`) + `d2_001` (`auth_qr_challenges`, untracked) |
| Cadeia validada em SQLite | ~~sim~~ — **NÃO mais em 11/11**: `alembic upgrade head` falha com `Multiple head revisions are present` (ver §2.5) |
| Cadeia validada em PostgreSQL | **não** |

As três migrações da finalização (`b7d3e1f9a2c4`, `c9e1f3b5d7a8`, `e5a7c9d1f3b6`) são aditivas. A `c9e1f3b5d7a8` teve o `server_default` booleano corrigido (`false`/`true`) porque `BOOLEAN DEFAULT 0/1` é recusado pelo PostgreSQL. **A correção foi validada por SQL offline e por SQLite, não por execução no dialeto alvo.**

### 4.2 O que depende de PostgreSQL real

1. `server_default` booleano e backfill `TRUE` da `c9e1f3b5d7a8`.
2. `drop_constraint`/`create_unique_constraint` de `(tenant_id, key)` em `e5a7c9d1f3b6` (sintaxe e nomes de constraint).
3. `seed_rbac` / `rowcount` — falha em modo offline porque `rowcount` é `None` fora de execução real (registrado em `31-alembic-pg-offline.sql`).
4. Tipos JSONB, índices parciais e `ON CONFLICT` usados pela aplicação.
5. Alembic head × boot do backend: em produção o backend recusa iniciar fora do head; no laboratório o overlay roda `alembic upgrade head` antes do uvicorn.

### 4.3 Dados existentes e onde estão

| Banco | Tamanho | Situação |
|---|---:|---|
| `%APPDATA%\gasflow-desktop\gasflow.db` (+ WAL) | 3,59 MB + 0,43 MB WAL | **dados reais do Desktop** (Marcos Gás), modificado em 10/11 08:10 |
| `backend/gasflow.db` | 1,51 MB | banco de trabalho do backend |
| `whatsapp/data/app.db` | 122 KB | SQLite do gateway |
| `data/prototype-contacts/app.db` | 2,19 MB | protótipo legado |

Não há PostgreSQL com dados nesta máquina. A migração SQLite → PostgreSQL tem ferramenta declarativa (`scripts/home-server/data/mapping.py`) e testes com mock (`test_ops01d_pg.py`), mas **nunca foi executada contra PostgreSQL real**. A política de `tenant_id` nulo é `block` por padrão; nada é copiado em silêncio.

### 4.4 Estratégia de preservação

1. Congelar escritas (parar backend/WhatsApp; fechar o Desktop ou aceitar snapshot consistente).
2. `pg_dump -Fc` do banco de origem + hash + manifesto.
3. Cópia **off-host** (HD externo/NAS) — pré-requisito ainda não atendido.
4. Restauração em banco descartável e comparação de tabelas/índices/constraints/`alembic_version`/contagem por tabela.
5. Só então `alembic upgrade head` no banco promovido, com novo backup imediatamente antes.

### 4.5 Classificação

| Subitem | Classificação |
|---|---|
| Cadeia Alembic em SQLite | **COMPROVADO** |
| SQL offline para PostgreSQL | **COMPROVADO** (análise estática) |
| Execução em PostgreSQL real | **BLOQUEADO** (sem runtime/servidor) |
| Migração dos dados do Desktop/Marcos Gás | **IMPLEMENTADO, MAS NÃO TESTADO** |
| Política de retenção | **NÃO IMPLEMENTADO** |

---

## 5. Backup e restauração — **PARCIAL**

### 5.1 O que existe

- `scripts/home-server/verify_backup_restore.sh`: dump `custom` dentro do container, cópia para fora do repositório, validação `PGDMP` + tamanho + SHA-256, manifesto, banco descartável `gasflow_hs_restore`, `pg_restore --exit-on-error`, comparação de tabelas/índices/constraints/`alembic_version` e contagem por tabela, `DROP` ao final.
- `scripts/home-server/data/pg_backup.py`, `pg_restore.py`, `pg_deploy_gate.py`: versões Python com guardas (recusa senha em DSN, recusa destino dentro do repo, recusa relatório sobrescrito, exige `--confirm-off-host`).
- `pg_deploy_gate.py`: **backup verificado antes da migração**; `--execute` sem `--confirm-off-host` → exit 2.

### 5.2 Evidência real de 04/11/2026

| Item | Valor verificado |
|---|---|
| Dump | 240.467 bytes |
| SHA-256 | `a990eeedde0629f53a2a11b14c08f9bd16d4de83817e85b8c9d679cec4305f4b` |
| Tabelas | 69 = 69 |
| Índices | 299 = 299 |
| Constraints | 113 = 113 |
| `alembic_version` | `a4b5c6d7e8f9` nos dois |
| Divergências por tabela | 0 em 69 |
| Off-host | **`false`** (mesmo disco) |

O dump e o manifesto existem em `%TEMP%\gasflow-hs-backup\20261104T125554Z\`. **O log bruto da restauração não foi preservado** — só a tabela em `docs/home-server/OPERATIONS.md`. Por isso a restauração é classificada como parcial, não comprovada neste relatório.

### 5.3 Lacunas

1. **Off-host real:** o host tem um disco. Backup no mesmo disco não protege contra perda física. Pendência P1.
2. **Automação:** não há agendamento (Task Scheduler/cron). O script é manual.
3. **Retenção:** não há política de retenção/rotação; 7 diretórios de 03–04/11 acumulam em `%TEMP%`.
4. **Falha durante backup:** os scripts falham fechado e não sobrescrevem, mas não há teste de interrupção (queda de energia no meio do dump).
5. **Segredos:** `gasflow_secrets` (3 chaves) não entra no `pg_dump`; a cópia é manual e não estava no último backup.
6. **Cobertura:** o backup validado é do banco de laboratório, não dos dados reais do Desktop.

### 5.4 Classificação

| Subitem | Classificação |
|---|---|
| Ferramenta de backup/restore | **COMPROVADO** (código + execução histórica) |
| Restauração em banco descartável | **PARCIAL** (documentada, sem log bruto; head antigo) |
| Backup automatizado | **NÃO IMPLEMENTADO** |
| Destino off-host | **BLOQUEADO** (sem segundo disco/rede) |
| Política de retenção | **NÃO IMPLEMENTADO** |
| Preservação dos dados reais | **IMPLEMENTADO, MAS NÃO TESTADO** |

---
## 6. Arquitetura de isolamento recomendada — **ANÁLISE** (nada implementado)

### 6.1 Requisito

Executar o Home Server sem compartilhar daemon, volumes, redes e containers de outros projetos; com data root, rede e recuperação independentes; sem iniciar o Docker Desktop.

### 6.2 Opções avaliadas

| Opção | Isolamento real | Custo/risco | Veredito |
|---|---|---|---|
| **A. Distro WSL2 dedicada + `dockerd` nativo** | **Alto**: engine próprio, data-root próprio, imagens/volumes/rede próprios; Docker Desktop permanece parado | Requer instalar `docker.io` na distro; WSL2 compartilha o VM e o `.wslconfig`; publicar `:443` na LAN exige rede espelhada ou `netsh portproxy` | **Recomendada** |
| **B. Podman (machine/WSL) rootless** | Alto: storage e engine separados, rootless | Instalação nova; compatibilidade Compose via `podman compose`; rede/portas <1024 exigem rootlesskit; menos testado no projeto | Alternativa |
| **C. VM Hyper-V/Ubuntu Server com `dockerd`** | **Máximo**: kernel, disco e rede separados | 2C/4T e 12 GB não comportam Windows + Desktop + VM com folga; VHDX em HDD; licenciamento/gerenciamento extra | Só se isolamento máximo for obrigatório |
| **D. Docker Desktop com outro “data root”/projeto** | **Nenhum**: mesmo daemon; subir o Desktop reativa `twenty`/`gasflow-e2e-*` | Viola a restrição da missão | **Rejeitada** |
| **E. Segunda máquina física** | Máximo | Hardware indisponível | Fora de escopo |

### 6.3 Desenho recomendado (opção A)

```
Windows 11 (host)
├── Docker Desktop .......... PARADO (não tocar)
├── WSL2 VM
│   ├── Ubuntu-24.04 ........ parada
│   └── Ubuntu-GasFlow ...... NOVA, dockerd nativo
│        ├── data-root: /var/lib/docker  (VHDX próprio)
│        ├── project name: gasflow-hs-finalization
│        ├── rede: gasflow-hs-finalization_internal + edge 172.30.0.0/24
│        ├── volumes: gasflow-hs-finalization_*  (nunca gasflow-hs-lab_*)
│        └── stack: postgres, redis, backend, frontend, caddy (+cloudflared)
└── GasFlow Desktop (127.0.0.1:8000, SQLite) ... intocado
```

Regras de ouro:

1. `-p gasflow-hs-finalization` sempre, em todo comando.
2. Nunca `docker context use desktop-linux`; usar o endpoint da distro dedicada.
3. Nunca `down -v` em volume que não tenha o prefixo do projeto novo.
4. Backups em diretório fora do repositório e fora do VHDX.
5. Antes de qualquer `up`, conferir `docker ps -a` **do engine novo** (deve estar vazio).

### 6.4 Riscos da opção recomendada

| Risco | Impacto | Mitigação |
|---|---|---|
| WSL2 NAT não expõe porta para a LAN | clientes não alcançam `https://<IP-do-host>` (hoje `192.168.0.156`) | rede espelhada (`networkingMode=mirrored`) no `.wslconfig` ou `netsh interface portproxy` — testar antes de configurar o Caddy |
| VM WSL única compartilhada entre distros | reiniciar WSL afeta a Ubuntu comum | não usar a Ubuntu comum durante a homologação; `wsl --shutdown` só em janela combinada |
| RAM 6 GB no WSL + stack 2,7 GB + build | OOM no build | buildar imagens antes, com Ollama parado; ou puxar do GHCR |
| HDD 5400 rpm | I/O de Postgres e build lentos | aceitar; SSD é melhoria OPS-01E |
| Duas fontes de Docker no host | confusão operacional | script único com `DOCKER_HOST` explícito; nunca usar o contexto `desktop-linux` |

### 6.5 Pré-condições de execução

- autorização para instalar a distro/engine (ação de sistema, fora do repositório);
- janela sem uso do Desktop;
- 20 GB livres (já há 686 GB);
- decisão sobre rede espelhada × portproxy.

---

## 7. Rede local, Caddy e conflitos — **PARCIAL / BLOQUEADO por IP obsoleto**

### 7.1 Estado atual medido

| Item | Valor |
|---|---|
| IP do host (10/11) | **192.168.0.152** (rota padrão) |
| IP do host (11/11) | **192.168.0.156** — o DHCP mudou de novo em 24 h; existe também `192.168.56.1` (adaptador virtual, não é a LAN) |
| `GASFLOW_LAN_IP` no `.env.lab` | **192.168.0.211** |
| `CORS_ORIGINS` no `.env.lab` | `https://gasflow.home,https://192.168.0.204,http://127.0.0.1:8088,http://localhost:8088` |
| `gasflow.home` no hosts | **ausente** |
| Resolução DNS de `gasflow.home` | **NXDOMAIN** |
| Porta 80 | livre |
| Porta 443 | livre |
| Porta 8088 | livre |
| Porta 8000 | **ocupada** pelo `gasflow-backend.exe` (Desktop) em loopback |
| Porta 11434 | **ocupada** pelo Ollama em loopback |
| Portas 5432/6379/3000 | livres no host |

**Consequência direta:** com `GASFLOW_LAN_IP=192.168.0.211`, o Caddy tenta bindar um IP que não existe → falha ao subir; e o certificado interno teria SAN para `.211`, não para o IP real (`.152` em 10/11, `.156` em 11/11). O `CORS_ORIGINS` também não cobre o IP atual. **O IP mudou duas vezes em dois dias — sem reserva DHCP, qualquer correção pontual será perdida na próxima renovação.**

### 7.2 Desenho do Caddy

- `local_certs` (CA interna, custo zero); `auto_https disable_redirects` porque a porta 80 é de outros serviços;
- `default_sni {$GASFLOW_LAN_IP}` resolve o handshake sem SNI (Android/navegador por IP);
- sites: `gasflow.home` e `$GASFLOW_LAN_IP`;
- `X-GasFlow-Client-IP` sobrescrito: peer do socket na LAN; `CF-Connecting-IP` **somente** se o peer estiver em `172.30.0.0/24`;
- `X-Forwarded-For` removido; `Authorization`/`Cookie`/query apagados do log;
- HSTS sem `includeSubDomains`.

### 7.3 WebSocket e cabeçalhos

`frontend/nginx.conf` faz proxy de `/ws` com `proxy_http_version 1.1`, `Upgrade`/`Connection`, `proxy_read_timeout 3600s`. O Caddy faz `reverse_proxy` (suporta WS). O backend exige igualdade exata de tenant no canal WS (`c80f370`).

### 7.4 Certificados

- CA exportada em `deploy/home-server/certs/gasflow-home-ca.crt` (631 bytes, **gitignored**);
- chave privada só no volume `caddy_data`;
- instalação no Android/Windows documentada em `HOME_SERVER_NETWORK.md`;
- perder `caddy_data` = reinstalar a CA em todos os aparelhos.

### 7.5 Conflitos com o Desktop e outros projetos

| Recurso | Desktop | Home Server | Conflito |
|---|---|---|---|
| `127.0.0.1:8000` | sim | não publica | nenhum |
| `:80` | outros serviços | Caddy não usa 80 | nenhum |
| `:443` | não usa | Caddy | nenhum (livre) |
| SQLite `%APPDATA%` | sim | Postgres em volume | nenhum |
| Docker Desktop | containers de terceiros | runtime separado (recomendado) | evitado pela opção A |
| Ollama | em execução | não é dependência | RAM, não porta |

### 7.6 O que falta para o acesso local

1. Definir o IP definitivo: reserva DHCP para o IP atual (`192.168.0.156` em 11/11; `.152` em 10/11 — sem reserva ele continua mudando) **ou** restaurar `.211`.
2. Atualizar `GASFLOW_LAN_IP` e `CORS_ORIGINS` no `.env.lab` (ou `.env.production`).
3. Regra de firewall **só** perfil Private, `192.168.0.0/24`, TCP 443.
4. `gasflow.home` via hosts/DNS do roteador (opcional; por IP funciona).
5. Reemitir o certificado com o IP correto e reinstalar a CA nos clientes.

Nada disso foi alterado nesta auditoria.

---

## 8. Cloudflare Tunnel — **BLOQUEADO** (configuração implementada; pré-requisitos ausentes)

### 8.1 Estado verificado

| Item | Estado |
|---|---|
| `cloudflared` no host | **instalado**, versão 2026.9.1 |
| Conta Cloudflare autenticada | **não** — `cloudflared tunnel list` falha: sem `cert.pem` em `~/.cloudflared` |
| Túnel nomeado | **não é possível listar/criar** sem conta |
| `TUNNEL_TOKEN` | **ausente** no `.env.lab` e não há `.env.production` |
| Domínio ativo na Cloudflare | **não registrado no repositório** |
| DNS/hostnames planejados | **não definidos** |
| Quick Tunnel × Named Tunnel | o compose usa **Named Tunnel** (`run --token`), não Quick Tunnel |
| Hostname interno esperado | `https://caddy:443` |

### 8.2 O que está pronto no código

- `cloudflared` só na rede `edge` (interna), sem porta publicada, só conexões de saída;
- `--no-autoupdate`;
- **TLS de origem validado** com `--origin-ca-pool /caddy-data/caddy/pki/authorities/local/root.crt`; **sem `noTLSVerify`**;
- volume `caddy_data` montado **somente leitura** e só a árvore de PKI;
- sem `TUNNEL_TOKEN` o `up` aborta (fail-closed), confirmado hoje;
- Postgres, Redis, WhatsApp e backend **não** estão na rede `edge`.

### 8.3 Inconsistência documental a corrigir

`docs/home-server/HOME_SERVER_NETWORK.md` §6 ainda diz:

> “ingress no Cloudflare: `https://caddy:443` com **No TLS Verify** (CA interna)”

Isso contradiz `docker-compose.homeserver.tunnel.yml` (No TLS Verify = **OFF**, `--origin-ca-pool`). O documento está obsoleto e induz a uma configuração insegura. Corrigir antes de criar o túnel.

### 8.4 Arquitetura desejada × estado

| Requisito | Estado |
|---|---|
| Painel administrativo com Cloudflare Access | **NÃO IMPLEMENTADO** (depende de conta/domínio) |
| API do app com auth própria | desenho pronto (JWT do GasFlow), não exposto |
| Postgres/Redis/WhatsApp sem exposição pública | **COMPROVADO no compose** (sem portas, fora da `edge`) |
| Nenhuma porta no roteador | **COMPROVADO no desenho** (túnel é saída) |
| Sem `noTLSVerify` | **COMPROVADO no compose** |
| Sem credenciais fixas no APK | **COMPROVADO** (sem secrets no código; token em Keystore) |

### 8.5 Dependências exatas para destravar

1. Conta Cloudflare (e-mail/senha ou API token) — **humano**.
2. Domínio ativo na Cloudflare — **humano**.
3. `cloudflared tunnel login` para gerar `cert.pem` — **humano, na máquina**.
4. Criar túnel nomeado + hostnames + `TUNNEL_TOKEN` — depois de 1–3.
5. Cloudflare Access (política de e-mail/IdP) para o painel — decisão de produto.

Sem 1–3, nenhuma data para o túnel é realista.

---

## 9. Driver App — **PARCIAL** (APK válido; fluxos e publicação não homologados)

### 9.1 Identidade e build

| Item | Valor |
|---|---|
| `versionName` | **1.2.2** (`mobile/version.json`) |
| `versionCode` | **5** |
| `applicationId` | `com.gasflowdriver` |
| `minSdk` / `targetSdk` / `compileSdk` | 24 / 34 / 35 |
| Arquiteturas no build | `armeabi-v7a,arm64-v8a,x86,x86_64` (universal) |
| APK presente | 52.737.456 bytes, `app-release.apk` |
| Assinatura | SHA-256 `4710073c…b6bd70c` — **igual ao certificado esperado** |
| Keystore de release | presente, **gitignored** (`.gitignore` do mobile) |
| `mobile_version.json` (raiz) | **1.2.1** — divergente do app 1.2.2 |

### 9.2 Bloqueio de ABI confirmado independentemente

O APK contém 5 ABIs, mas `librnscreens.so` existe **apenas** em `lib/arm64-v8a/`. `ScreensModule` chama `System.loadLibrary("rnscreens")`; em aparelho não-arm64 o app tende a falhar em runtime. O `gradle.properties` mantém o default universal, e o workflow de release **não valida ABI**. O RUNBOOK registra o build comprovado como `-PreactNativeArchitectures=arm64-v8a`.

**Decisão necessária:** publicar arm64-only (correto e imediato) **ou** corrigir o build das demais ABIs. Não distribuir o APK universal atual.

### 9.3 Funcionalidades

| Item | Estado | Evidência |
|---|---|---|
| Login (`POST /auth/login`) | implementado, testes unitários | `src/logic/api.ts`, `tests/auth.test.ts` |
| Comunicação com backend | LAN→nuvem→offline, `/health` 3 s | `connection.ts`, `api.ts` |
| Pedidos e status | `ASSIGNED→EN_ROUTE→ARRIVED→DELIVERED`, inclui `arrive` | `deliveryFlow.ts` |
| Disponibilidade/pausa do entregador | **não implementado no app** | nenhuma rota/tela; backend tem `is_paused` só no dispatch |
| GPS | foreground (`watchPosition`), sem background/foreground service | manifest sem `ACCESS_BACKGROUND_LOCATION` |
| Navegação | **sem turn-by-turn**; sem integração com mapas | `src/` não tem maps/linking de rota |
| Fila offline | persistente, backoff, `client_action_id` UUID | `offlineQueue.ts` |
| Idempotência | `idempotency_key = client_action_id`; backend `(tenant_id,key)` | `api.ts:219` |
| Comprovante de entrega | **só** `MANUAL_CONFIRMATION`; sem foto/assinatura no app | `wired.tsx:767` |
| Notificações | **sem push/FCM**; sem `POST_NOTIFICATIONS`; só notificação de tracking | manifest + `backgroundTracking.ts` |
| Permissões | INTERNET, FINE/COARSE_LOCATION, REQUEST_INSTALL_PACKAGES | manifest |
| Armazenamento local | token e URL no Keystore; `allowBackup=false`; sem secrets no código | `tokenStorage.ts`, `serverConfig.ts` |
| Cleartext | `usesCleartextTraffic=true` (necessário para LAN HTTP) | manifest |

### 9.4 Pipeline de release e atualização

- `mobile-release.yml`: tag `mobile-v*`; confere tag × `version.json`; bloqueia downgrade; exige 4 secrets; builda assinado; valida `applicationId`/`versionCode`/`versionName`/certificado; gera manifesto; cria Release; publica `mobile/stable.json` no Pages.
- **Nunca executado**: sem tag, sem Release, sem Pages, sem secrets configurados. Docs `RELEASE.md` confirmam “não executado”.
- O app lê `https://matheusvinicius1406-cpu.github.io/GasFlow/mobile/stable.json` (schema v1), não o `mobile_version.json` legado.
- **Lacuna:** o pipeline não verifica ABI e não instala em aparelho; a validação física é manual.

### 9.5 Divergências e pendências

1. `mobile_version.json` 1.2.1 × app 1.2.2 — resolver/retirar o manifesto legado antes de publicar.
2. APK universal com `librnscreens` só arm64 — **não distribuir**.
3. Nenhum teste em aparelho físico (sem `adb`/dispositivo nesta auditoria).
4. `usesCleartextTraffic=true` é amplo; restringir a domínios/IPs locais se possível.
5. Sem disponibilidade/pausa, sem push, sem background location e sem comprovante com foto/assinatura — critérios 4, 7, 8 e 10 do painel não fecham.
6. **(11/11)** O trabalho D2 de vinculação QR (`auth.py` +172, `auth_model.py` +36, `challenge_service.py`, `qr_challenge_repository.py`, `QRCodeScanner.tsx`, migração `d2_001`) está **não commitado**, e a migração `d2_001` dele quebra o boot Alembic com 2 heads (§2.5). O marco 2 do painel ("Login e autenticação integrados") foi **rebaixado para PARCIAL** até essa consolidação. Os 25 testes mobile (auth 13 + session 12) não foram reexecutados por esta auditoria.

### 9.6 Classificação

| Subitem | Classificação |
|---|---|
| Auditoria/arquitetura | **COMPROVADO** (esta missão) |
| APK assinado e íntegro | **COMPROVADO** (assinatura e versão) |
| Compatibilidade de ABIs | **BLOQUEADO** (universal quebrado em non-arm64) |
| Login/pedidos/status | **IMPLEMENTADO, MAS NÃO TESTADO** em aparelho |
| Offline/idempotência | **IMPLEMENTADO, MAS NÃO TESTADO** ponta a ponta |
| Disponibilidade/pausa | **NÃO IMPLEMENTADO** |
| Comprovante com foto/assinatura | **NÃO IMPLEMENTADO** (só confirmação manual) |
| Push/notificações | **NÃO IMPLEMENTADO** |
| Publicação/Pages/Release | **IMPLEMENTADO, MAS NÃO TESTADO** (nunca executado) |
| Teste físico | **NÃO IMPLEMENTADO** |

---
## 10. Bloqueios — lista priorizada

| ID | Bloqueio | Severidade | Evidência | Destrava com |
|---|---|---|---|---|
| B1 | Suíte completa do backend não executada no HEAD; **11 falhas + 7 errors determinísticas em 11/11** (fix gate revertido + 2 heads) + 6 de ambiente | **Crítica** | §2.2–2.5; `05_fixgate_regress_1111.log` | Reaplicar `diff_src_tests.patch`, eliminar o 2º head, execução completa |
| B2 | Não existe runtime isolado; daemon do Docker parado | **Alta** | §3.1, §6 | Distro WSL2 dedicada + dockerd (fase 3) |
| B3 | Migrações nunca executadas em PostgreSQL | **Alta** | §4.1 | Runtime + `alembic upgrade head` em PG real |
| B4 | `GASFLOW_LAN_IP` (.211) ≠ IP do host (.156 em 11/11, .152 em 10/11); CORS cita .204; DHCP sem reserva | **Alta** | §7.1 | Reserva DHCP + atualizar env + reemitir cert |
| B5 | Backup sem destino off-host (um disco) | **Alta** | §5.3 | HD externo/NAS |
| B6 | Cloudflare sem conta/domínio/token | **Alta** | §8.1 | Conta + domínio + `tunnel login` |
| B7 | APK universal com `librnscreens` só arm64; sem teste físico | **Alta** | §9.2 | Build arm64-only + aparelho |
| B8 | App sem disponibilidade/pausa, sem push, sem comprovante com foto/assinatura, sem background location | **Média** | §9.3 | Decisão de produto + implementação |
| B9 | WhatsApp real não pareado (exige número de teste) | **Média** | RUNBOOK §5.3 | Ação humana com número dedicado |
| B10 | `HOME_SERVER_NETWORK.md` §6 contradiz “No TLS Verify = OFF” | **Média** | §8.3 | Corrigir documentação antes do túnel |
| B11 | Instalador do Desktop sem assinatura Authenticode | **Média** | RUNBOOK §5.6 | Certificado de code signing |
| B12 | HDD 5400 rpm é o gargalo de I/O | **Média** | README §10 | SSD SATA (OPS-01E) |
| B13 | `mobile_version.json` 1.2.1 × app 1.2.2 | **Baixa** | §9.1 | Remover/atualizar manifesto legado |
| B14 | Sem política de retenção de backup | **Baixa** | §5.3 | Definir N cópias/dias e implementar |
| B15 | Cadeia Alembic com **2 heads** (`d2_001` untracked) — `alembic upgrade head` falha e o boot do backend quebra | **Crítica** | §2.5, §4.1 | Ação da sessão D2: merge/remover `d2_001` e unificar heads |
| B16 | Correções do fix gate **revertidas** (nunca commitadas; patch preservado de 31,6 KB) | **Crítica** | §2.5 | `git apply` do patch + commit com autorização |
| B17 | 8 worktrees (3 novos, 2 aninhados incompletos); branch divergida `feature/d2-qr-device-binding-v2`; trabalho D2 não commitado | **Média** | §1.1–1.3 | Consolidar D2 em branch própria antes da integração |

---

## 11. Dependências externas (fora do controle do código)

| Dependência | Para quê | Quem fornece | Estado |
|---|---|---|---|
| Conta Cloudflare + domínio ativo | túnel nomeado, Access, DNS | humano | **ausente** |
| `TUNNEL_TOKEN` | conector | humano, após conta | **ausente** |
| Aparelho Android físico + USB/adb | teste de instalação, GPS, offline, update | humano | **ausente nesta máquina** |
| HD externo/NAS | backup off-host | humano | **ausente** |
| Número WhatsApp de teste | pareamento e envio dry-run/live | humano | **não informado** |
| Autorização para instalar runtime isolado | distro/engine novo | humano (sistema) | **pendente** |
| Autorização para commit/push/tag/Release | publicar integração/app | humano | **pendente** |
| Reserva DHCP ou IP fixo no roteador | `GASFLOW_LAN_IP` estável | humano (rede) | **pendente** |
| Decisão ABI (arm64-only × corrigir todas) | APK distribuível | produto | **pendente** |
| Decisão de escopo do comprovante (foto/assinatura?) | marco 7 do app | produto | **pendente** |
| Decisão disponibilidade/pausa do entregador | marco 4 do app | produto | **pendente** |
| Certificado Authenticode do Desktop | SmartScreen | humano | **pendente** |

---

## 12. Plano de execução — 10 a 15/11/2026

Premissa: **não reduzir critérios de segurança para cumprir prazo**. Se uma dependência externa não chegar, a data daquele item muda — o restante continua.

> **Status em 11/11:** o plano abaixo foi escrito em 10/11. A revalidação de 11/11 mostrou que o dia 10/11 **não fechou o gate de saída** (a suíte não está verde: 11 falhas + 7 errors, ver §2.5) e acrescentou dois bloqueios novos (B15 e B16). **Antes de qualquer item de 11/11 em diante, é preciso: (a) reaplicar o patch do fix gate, (b) eliminar o 2º head da Alembic e (c) reexecutar a suíte completa.** Os itens abaixo seguem válidos após essa correção; as datas reais correm para a direita.

### 10/11 (linha de base — parcialmente concluída)

**Servidor**
1. Revisar e **commitar** os 10 arquivos locais (exige autorização).
2. Corrigir `test_volume_names_are_unchanged_from_production` para `prod ⊆ homeserver` (a intenção — não renomear volume — permanece).
3. Corrigir/remover o teste órfão `test_mobile_version_payload_covers_app_interface`.
4. Rodar a **suíte completa** `pytest -m "not live and not slow"` no HEAD e preservar o log.
5. Classificar as falhas de ambiente (AppLocker/ortools e benchmark) sem “consertar” asserção.

**App (em paralelo, sem conflito de arquivo com o backend)**
6. Decidir ABI (recomendado: arm64-only agora).
7. Decidir escopo de disponibilidade/pausa e comprovante.

**Gate de saída:** suíte completa com 0 falhas de código (ambiente documentado) e commit da integração.

### 11/11 — runtime isolado e PostgreSQL persistente

**Servidor (exclusivo)**
1. Criar distro WSL2 dedicada (`Ubuntu-GasFlow`) com `dockerd` nativo e data-root próprio.
2. Garantir que o Docker Desktop **não** sobe; conferir `docker ps -a` vazio no engine novo.
3. Subir **só** postgres + redis com `-p gasflow-hs-finalization`.
4. Provar persistência: `down` (sem `-v`) + `up`, dados intactos; restart do host.
5. Medir RAM real × limites; parar Ollama durante a janela.

**App (paralelo)**
6. Criar worktree/branch próprio para o app (não editar `GasFlow-integration` enquanto o servidor trabalha).
7. Build arm64-only e validação de assinatura/versão.

**Gate de saída:** Postgres healthy e persistente em runtime isolado.

### 12/11 — migrações reais, backup e restauração

**Servidor (exclusivo)**
1. `alembic upgrade head` no PostgreSQL real; conferir `alembic current = b9c7d5e3f1a2`.
2. Comparar schema migrado × models (tabelas/índices/constraints).
3. Backup `pg_dump -Fc` + hash + manifesto + cópia **off-host**.
4. Restaurar em banco descartável; comparar 100% das tabelas; dropar.
5. Definir e implementar retenção (ex.: 7 diários + 4 semanais) e testar falha no meio do dump.

**App (paralelo)**
6. Testes unitários/tipos com a versão final; nada depende do servidor.

**Gate de saída:** migração + backup + restore comprovados, com log bruto e `off_host: true`.

### 13/11 — rede local e fluxos completos

**Servidor**
1. Reserva DHCP para o IP escolhido; atualizar `GASFLOW_LAN_IP` e `CORS_ORIGINS`.
2. Subir Caddy; validar `https://<ip>` e `https://gasflow.home` (se DNS/hosts).
3. `verify_lan_https.py` 9/9 com a CA; firewall só Private/`192.168.0.0/24`/443.
4. Smoke: login, pedido, estoque, painel, `/ready`, WebSocket.
5. Parear WhatsApp com **número de teste**; `WA_SEND_MODE=dry-run`.

**App (paralelo)**
6. Instalar APK arm64 no aparelho; login, pedidos, status, GPS, fila offline contra a LAN.

**Gate de saída:** fluxo ponta a ponta na LAN, HTTPS válido e WS funcionando.

### 14/11 — Cloudflare Tunnel (condicional) ou resiliência

**Se conta/domínio/token existirem:**
1. `cloudflared tunnel login`; criar túnel nomeado; DNS dos hostnames.
2. Ingress `https://caddy:443` com **No TLS Verify = OFF** e `--origin-ca-pool`.
3. Access na frente do painel; API com auth própria do GasFlow.
4. Provar ausência de exposição de Postgres/Redis/WhatsApp e nenhuma porta no roteador.
5. Testes externos: painel, API, WebSocket.

**Se não existirem:** usar o dia para resiliência (reboot, falha de Redis, perda de sessão), monitoramento e documentação; **não** simular túnel.

**App:** continuar testes físicos e dry-run do pipeline de release (sem publicar).

**Gate de saída:** túnel externo validado **ou** bloqueio explicitamente registrado e homologação LAN concluída.

### 15/11 — homologação final

1. Homologação operacional do servidor (reinício, recuperação, backup, segurança, runbook).
2. Homologação do app em aparelho físico (instalação limpa + upgrade 1.2.1→1.2.2).
3. Recalcular `GASFLOW_PROGRESS.md` com evidências.
4. Emitir relatório final com o que ficou bloqueado e a data realista.

**Realismo:** 15/11 é viável para **homologação LAN** se 11–13 passarem limpos. **Cloudflare e frota física não são garantidos** sem as dependências de §11; nesse caso, a homologação de 15/11 é parcial e o relatório deve dizer isso.

### Paralelização sem conflito

| Trilha | Branch/worktree sugerido | Depende de |
|---|---|---|
| Servidor | `integration/gasflow-finalization-2026-11-06` (após commit) | runtime isolado |
| App | novo worktree a partir do commit de integração | APK/build; da LAN só em 13/11 |
| Cloudflare | mesmo worktree do servidor, só config | LAN estável + conta/domínio |

Regra: **um agente por worktree**. Servidor e app não devem editar o mesmo diretório ao mesmo tempo.

---

## 13. Critérios objetivos de conclusão

### Servidor

- [ ] Suíte completa do backend no HEAD: **0 failed** (excluindo `live`/`slow`), exit 0, log preservado.
- [ ] `docker compose config -q` exit 0 para lab, LAN e túnel (com token).
- [ ] 6/6 serviços core `healthy`; `/health` e `/ready` 200.
- [ ] Postgres persiste após `down`/`up` e reboot; `alembic current = b9c7d5e3f1a2`.
- [ ] Migração executada em PostgreSQL real sem erro de dialeto.
- [ ] Backup `PGDMP`, SHA-256, manifesto e **cópia off-host** (`off_host: true`).
- [ ] Restore em banco descartável com **0 divergências** e log bruto.
- [ ] Retenção e falha de backup testadas.
- [ ] `https://<ip>` e `https://gasflow.home` válidos com a CA interna; 9/9 no verificador.
- [ ] Nenhum bind em `0.0.0.0`; firewall só Private/`192.168.0.0/24`/443.
- [ ] Reinício de redis/frontend/caddy/postgres com recuperação e dados preservados.

### Cloudflare

- [ ] Conta autenticada (`cert.pem`) e domínio ativo.
- [ ] Túnel nomeado + conector estável.
- [ ] TLS de origem validado (sem `noTLSVerify`).
- [ ] DNS/hostnames resolvendo.
- [ ] Access no painel; API com auth GasFlow.
- [ ] Postgres/Redis/WhatsApp sem exposição; nenhuma porta no roteador.
- [ ] Testes externos de painel, API e WebSocket.
- [ ] Recuperação do conector e runbook.

### Driver App

- [ ] APK arm64 (ou todas as ABIs corrigidas) assinado com `4710073c…`.
- [ ] Instalação limpa e upgrade 1.2.1→1.2.2 preservando sessão/URL/fila.
- [ ] Login e `/driver/me` contra o backend real.
- [ ] Pedidos e transições `start/arrive/complete/fail`.
- [ ] Disponibilidade/pausa (se o escopo for mantido).
- [ ] GPS em primeiro plano e fila offline com replay idempotente.
- [ ] Comprovante conforme escopo decidido.
- [ ] Notificações conforme escopo decidido.
- [ ] Pipeline de release/Pages executado em ambiente controlado.
- [ ] Teste físico completo e homologação.

---

## Recomendação da próxima fase (M1)

**Nome sugerido:** M1 — *Repor as regressões, fechar integração e criar runtime isolado.*

Ordem recomendada (atualizada em 11/11):

1. **Repor as duas regressões de 11/11** (B15/B16): reaplicar `diff_src_tests.patch` e resolver o 2º head (`d2_001`); depois, reexecutar a suíte completa — só então pensar em commit.
2. **Consolidar o trabalho D2** em branch própria (hoje espalhado em 8 worktrees, 2 aninhados e incompletos), com autorização para commit.
3. **Rodar a suíte completa** no HEAD final e tratar as falhas de ambiente com decisão explícita (aceitar/documentar, não mascarar).
4. **Criar o runtime isolado** (a distro `GasFlow-HS` já existe; falta o Docker Engine), provando que o Docker Desktop e os projetos de terceiros permanecem parados.
5. **Subir Postgres persistente** e só então migrar/backup/restore.
6. Em paralelo, **resolver o APK arm64** e iniciar testes físicos.
7. Cloudflare entra **somente** quando conta, domínio e token existirem; até lá, a trilha fica em 0% por definição, não por falta de código.

Os dois pontos de decisão mais importantes são **B15/B16 (regressões)** e **B4 (IP)**: as regressões impedem qualquer gate de qualidade; sem o IP correto, tudo que envolve Caddy/HTTPS/LAN falha na porta de entrada, independentemente de o restante estar correto.

---

## Apêndice — evidências consultadas

| Evidência | Caminho |
|---|---|
| Relatório do gate de correção | `%TEMP%\opencode\gasflow-fix-gate-599e2d3\FIX_GATE_REPORT.md` |
| Logs dos 3 grupos backend | idem `05_backend_regression/group{1,2,3}.log` |
| Desktop 199 / frontend 528 | idem `06_desktop_regression/run.log`, `07_frontend_regression/run.log` |
| Reconciliação independente | `%TEMP%\opencode\gasflow-m0-audit-2026-11-10\01_reconciliacao_contagens.txt` |
| Suíte completa 09/11 (21 falhas) | `%TEMP%\opencode\gasflow-gate-final-20261109\20-backend-full.log` |
| Gate pós-commits (6 falhas) | `%TEMP%\opencode\gasflow-gate-599e2d3-postcommits\` |
| Evidência Home Server 04/11 | `docs/home-server/evidence/` |
| Backup 04/11 | `%TEMP%\gasflow-hs-backup\20261104T125554Z\` |
| Runbook e operações | `docs/operations/RUNBOOK.md`, `docs/home-server/OPERATIONS.md` |
| Rede e Caddy | `docs/home-server/HOME_SERVER_NETWORK.md`, `deploy/home-server/Caddyfile` |
| APK | `mobile/android/app/build/outputs/apk/release/app-release.apk` |
| **(11/11)** Fix gate revertido — 5 failed, 20 passed | `%TEMP%\opencode\gasflow-m0-audit-2026-11-10\05_fixgate_regress_1111.log` |
| **(11/11)** Roles catalog — 2 failed, 5 passed, 4 errors | idem `07_roles_catalog_1111.log` |
| **(11/11)** Boot/schema Alembic — 2 failed, 12 passed (`test_run_alembic_upgrade_*`) | idem `08_boot_alembic_1111.log` |
| **(11/11)** `test_p0_regression` — 2 failed, 5 passed (boot) · `test_migrations_schema_alignment` — 1 passed, 3 errors | idem `09_p0_regression_1111.log`, `10_schema_alignment_1111.log` |
| **(11/11)** `alembic heads` (2 heads) + probe `Multiple head` + IP + 8 worktrees | idem `06_alembic_heads_1111.log` |
| **(11/11)** Patch de recuperação do fix gate (7 arquivos, 31,6 KB) | `%TEMP%\opencode\gasflow-fix-gate-599e2d3\08_final_git_state\diff_src_tests.patch` |
| Relatórios das sessões paralelas (10/11, pré-revert) | `M1_INTEGRATION_CLOSURE_REPORT.md`, `M2_RUNTIME_ISOLATION_REPORT.md`, `M2_2_RUNTIME_RECOVERY_REPORT.md`, `D1_DRIVER_APP_MILESTONE_REPORT.md`, `D1_1_DRIVER_AUTH_INTEGRATION_REPORT.md` |

> Este relatório não substitui homologação. Ele registra, sem maquiar, o que foi verificado, o que não foi e por quê.

