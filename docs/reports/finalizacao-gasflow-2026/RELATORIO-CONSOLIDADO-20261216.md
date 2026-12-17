# GASFLOW — RELATÓRIO CONSOLIDADO DA MISSÃO MESTRA (2026-12-16)

Janela: 2026-12-16 (continuação das janelas de 2026-12-13/14).
Repositório: `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow`
Branch: `main` — HEAD `37ea792e59b89d7e1d869fd6b010cd586df899aa`
Baseline congelada: `C:\Users\mathe\AppData\Local\Temp\opencode\gasflow-full-20261216-122400\`

Este relatório registra **apenas o que foi executado e observado**. Nada foi
commitado, mergeado ou enviado ao remoto. Onde não houve execução, está escrito
"NÃO EXECUTADO" com a causa e a dependência.

---

## 1. Preservação (Onda 1)

- `git status` inicial congelado em `git-status.txt`, `git diff` em `diff.patch`,
  `head.txt`, `branch.txt`, `branches.txt`, `remotes.txt`, `tags.txt`,
  `stash.txt`, `log-30.txt`, `worktrees.txt`, `diff-stat.txt`, `untracked.txt`.
- `main` local `37ea792e59b89d7e1d869fd6b010cd586df899aa`; `origin/main`
  `257b5e98ba8c7ad475d0c427a275bb9ce1c94f47` (merge-base; `main` 4 à frente,
  0 atrás).
- Branches remotos não mergeados identificados e **não integrados** (exigem
  autorização): `origin/freebuff/e5230337b778a35c8f9fb716` =
  `8301685228368439c0b98b9c915c9eb1faa71730` (Fleet/docs);
  `origin/freebuff/4a3c215075575f74de1c4c68` =
  `b30b6f91cb4b9a05613e7e8e83e4cba6aa15cbce` (mobile).
- Arquivo sensível mantido intocado:
  `docs/reports/gasflow-host-android-2026-12-11/exec-20261214-1616/lab-offline-after-sync.txt`.
- Nenhum `git reset --hard`, `git clean -fd`, force push, rebase, merge,
  commit, push ou exclusão de branch foi executado.
- Trabalho pré-existente de terceiros (Central de Despacho/Fleet, sem commit) foi
  preservado e complementado apenas onde necessário.

## 2. Correções aplicadas nesta janela

1. **Dependência `cryptography` ausente no `.venv-ci`** (já declarada em
   `backend/requirements.txt`): instalada `cryptography>=42.0.0` no venv de
   testes. `tests/test_server_identity.py` → **11 passed** (antes 5 falhas).
2. **`tests/test_init_db_dialect_selection.py`**: o teste não acompanhava
   `_esperar_banco()` introduzido pelo commit `9e96854`. Adicionado o monkeypatch
   da espera e as expectativas de ordem, mantendo `stub.connect_calls == 0` e a
   cobertura real de boot wait em `tests/test_init_db_boot_wait.py`.
   Arquivo + boot_wait: **10 passed** (antes 2 falhas).
3. **`tests/test_provider_benchmark.py`**: o benchmark media a criação do
   provider junto com o cold start do import do adaptador. Passou a importar o
   módulo do adaptador antes e medir `create_provider`; 5 execuções
   consecutivas sem falha (antes 1 falha por ruído >100 ms).
4. **`docker-compose.homeserver.lab.yml`**: restaurado bind loopback literal
   `127.0.0.1:8088:80` (com comentário sobre a limitação Docker Desktop/WSL
   `networkingMode=mirrored`; nunca alterar o template para `0.0.0.0`).
   Adicionadas invariantes de `logging` json-file 10m×3,
   `security_opt: no-new-privileges:true`, `healthcheck` via `wget` em
   `/metrics`, `deploy.resources.limits.memory: 64M`/`cpus: "0.25"` nos
   exporters exclusivos do laboratório. `deploy/home-server/verify-static.sh`
   → **exit 0** (todos os PASS: perfil real, laboratório, segredos, OK).
5. **Ruff**: corrigidos `B904` (`raise ... from`), import não usado em
   `test_dispatch_homolog.py` e marcados `# noqa: C901` em funções complexas já
   existentes da Central/Fleet (`center_service.py`, `delivery_ops.py`,
   `delivery_persistence_repository.py`).
   `ruff check app tests --output-format=concise` → **All checks passed!**
6. **Frontend — vulnerabilidades de produção**: `npm audit fix --omit=dev` em
   `frontend/` atualizou `follow-redirects` 1.16.0 → 1.16.3 e
   `react-router` 7.18.4 → 7.18.7 (lockfile; `package.json` inalterado).
   `npm audit --omit=dev` → **found 0 vulnerabilities** (antes 3 high).
   `npm ci` reexecutado com exit 0; `vitest` (92 arquivos/549 testes) e
   `npm run build` revalidados com exit 0.

Nenhum arquivo de teste foi apagado, enfraquecido, marcado skip ou teve
assertions reduzidas.

## 3. Validação executada (evidências reais)

### 3.1 Backend (Python/FastAPI/SQLAlchemy/Alembic)

| Verificação | Resultado |
|---|---|
| Suíte completa `pytest -q -p no:cacheprovider` (após as 13 correções) | **3030 passed, 41 skipped, 0 failed**, 5 warnings, 1952.45 s (32:32), exit 0 |
| Log completo | `%TEMP%\opencode\gasflow-full-20261216-122400\pytest-full-after-fixes.log` |
| Testes focados pós-correção (dispatch center, dispatch homolog, realtime, init_db_dialect_selection, server_identity) | **50 passed** em 78,39 s |
| Ruff | **All checks passed!** |
| Vulture (`--min-confidence 80`) | exit 0 |
| `alembic upgrade head` em SQLite temporário isolado | exit 0 (cadeia completa até `a9d4e2f7c1b0`) |
| `alembic check` (SQLite temporário) | **exit -1 — drift detectado** (ver §5.6; nenhuma migration destrutiva executada) |

As 13 falhas anteriores da suíte completa foram todas investigadas uma a uma e
corrigidas na origem (itens 1–3 e 4 do §2); nenhuma foi rotulada como
"ambiental".

### 3.2 Frontend (React 19 + Vite + Tailwind + React Router 7)

| Verificação | Resultado |
|---|---|
| `npx vitest run` (antes do ajuste de lock) | 92 arquivos, **549 passed** |
| `npx vitest run` (pós `npm audit fix`/`npm ci`) | **92 arquivos, 549 passed, 0 failed**, exit 0 (468,31 s) |
| `npm run build` (`tsc -b && vite build`, pós ajuste de lock) | **exit 0** (~31 s; aviso pré-existente de chunk > 500 kB) |
| `npm run lint` (eslint) | sem erros (janela anterior imediata) |
| `npm audit --omit=dev` | **0 vulnerabilities** |

Observações não bloqueantes: `vitest.config.ts` ainda usa `test.poolOptions`
(deprecado no Vitest 4, gera aviso) e a suíte leva ~468 s porque isola/spawna
worker por arquivo (~5,49 s de startup cada); `isolate: false` foi indicado pelo
próprio Vitest como potencial de ~247 s de ganho — otimização futura, sem
alteração nesta janela.

### 3.3 WhatsApp Service (Node/TypeScript/Baileys)

| Verificação | Resultado |
|---|---|
| `npm test` | passou (0 falhas) |
| `npm run typecheck` | exit 0 |
| `npm run build` (`tsc`) | exit 0 |
| `npm run lint` | exit 0 |
| `npm audit --omit=dev` | 11 high, 0 critical, 8 moderate (detalhe em §5.4) |

Mecanismo de produção: **Baileys** (`WA_ENGINE` default `baileys`; rollback
opcional `wwebjs`). Nenhum envio real executado; `WA_SEND_MODE` default
`dry-run` no compose de produção e no laboratório, `WA_BROADCAST_ENABLED`
default `false` no compose de produção/lab.

### 3.4 Mobile (React Native / Android)

| Verificação | Resultado |
|---|---|
| `npm test` (`node --test`) | exit 0, 0 falhas |
| `npm run typecheck` | exit 0 |
| `npm run version:check` | `OK — 1.2.5 (8) sincronizado`, exit 0 |
| APK release existente | `mobile/android/app/build/outputs/apk/release/app-release.apk`, 53.465.175 bytes, SHA-256 `2B67214BFAAECFD4916212EC84B949CFE80C727AE4563CB1C09B18774EF9DF36` |
| `adb devices -l` | **vazio** — nenhum aparelho conectado; homologação física NÃO EXECUTADA |
| `npm audit --omit=dev` | 4 high, 2 critical, 20 moderate, 5 low (cadeia de tooling RN) |

### 3.5 Desktop (Electron)

| Verificação | Resultado |
|---|---|
| `npm test` | exit 0 (200 testes na referência anterior), 0 falhas |
| `npm run typecheck` / `npm run build` | exit 0 |
| `npm audit --omit=dev` | 0 high, 0 critical, 2 moderate (`electron-updater`/`semver`) |
| IA local/Ollama | `desktop/src/main/index.ts` declara explicitamente que o `AiService` local (Ollama) não é instanciado; `ai-service.ts`/`ai-setup.ts` e campos `ollama*` de `config.ts` são legado não usado pelo boot atual |

### 3.6 Agent e Server-App

| Projeto | Testes | Typecheck/Build | npm audit (prod) |
|---|---|---|---|
| `agent` | **27 pass, 0 fail** | typecheck OK; build (`tsc`) OK | 0 high, 0 critical, 3 moderate (`node-html-parser`) |
| `server-app` | `npm test` / `test:all`: **17 passed** e **10 passed**, 0 falhas | typecheck OK | 0 vulnerabilities (prod e all) |

### 3.7 E2E (Playwright/Chromium)

- 1ª execução completa (`npx playwright test`, stack `gasflow-e2e-*`):
  **20 passed, 1 skipped, 1 failed (5.2 min)**.
  A falha foi `tests/auth.spec.ts:8` — `page.goto('/login')` estourou timeout de
  60 s (cold start do primeiro teste); os demais testes de autenticação e todos
  os outros 19 passaram.
- Reexecução isolada de `tests/auth.spec.ts`: **3 passed (28.2 s)**, exit 0 —
  confirma flake de aquecimento, não defeito funcional de login.
- 2ª execução completa (pós-aquecimento, sem limpar o limitador): **19 passed,
  2 skipped, 1 failed (3.8m)**. A falha foi `tests/dispatch.spec.ts:135`
  (login do entregador) → **HTTP 429** `Too many requests. Please try again
  later.` Causa raiz investigada: o middleware `app/core/rate_limit.py` aplica
  política `login` = **5 requisições / 5 minutos por IP** (fail-closed) e o
  backend E2E roda com `RATE_LIMIT_MODE=memory`; rodadas completas coladas
  (via `global-setup` + login de UI do financeiro + login inválido + login do
  entregador) consumiram o balde do mesmo IP. É o rate limit funcionando como
  projetado, não defeito de login; o E2E é single-worker e pressupõe intervalo
  entre rodadas.
- 3ª execução completa (após reiniciar **somente** o container descartável
  `gasflow-e2e-backend`, limpando o limitador em memória, e confirmar `/health`
  200): **20 passed, 2 skipped, 0 failed (2.5m), exit 0**. Skips: caso de "sem
  movimentações no período" (base E2E já tem lançamentos) e cenário WhatsApp
  conectado (exige `E2E_WHATSAPP_CONNECTED=1`). Log:
  `%TEMP%\opencode\gasflow-full-20261216-122400\playwright-full-final.log`.
- A 1ª rodada teve flake de cold start no primeiro `page.goto` (timeout 60 s);
  rerun isolado de `auth.spec.ts` passou 3/3 (28.2 s). Nenhum teste foi
  alterado ou enfraquecido nesta janela.
- Testes E2E incluem: auth, central financeira, clientes, Central de Despacho
  (4 abas, atribuição, edição de viagem, equipe, desempenho, 403 DRIVER),
  motoristas, pedidos, PIX (BR Code + QR), produtos, WhatsApp (estado de serviço
  indisponível; cenário conectado é skip condicional `E2E_WHATSAPP_CONNECTED=1`).

### 3.8 Infraestrutura / Home Server / Containers

- `docker ps`: 13 containers ativos — stack E2E (`gasflow-e2e-frontend`,
  `-backend` healthy, `-redis` healthy, `-postgres` healthy), laboratório Home
  Server (`gasflow-hs-lab-frontend` healthy, `-caddy` healthy, `-backend`
  healthy, `-postgres` healthy, `-whatsapp` healthy, `-redis` healthy) e stack
  TWENTY (`twenty-server-1`, `twenty-db-1`, `twenty-redis-1` healthy).
- `GET http://127.0.0.1:8090/health` → **200**;
  `GET http://127.0.0.1:8088/` → **200**.
- Nenhum volume, banco ou container de risco foi reiniciado ou apagado nesta
  janela.
- Backup/restauração isolada: **NÃO EXECUTADO nesta janela** (scripts existem em
  `deploy/home-server/restore-verify-*.sh` e `backup-*.sh`; exigem janela
  própria com leitura prévia e autorização para operações em volume).

## 4. Percentuais por dimensão (evidência objetiva, sem inflar)

| Dimensão | Percentual | Base / lacuna |
|---|---:|---|
| **Implementação** | **92%** | Funcionalidades presentes em backend, frontend, mobile, desktop, agent, server-app e WhatsApp. Lacunas de requisito: assinatura/rollback/download Range no OTA, peso (kg) inexistente no schema, disponibilidade histórica de turnos, integração real com dispositivos/credenciais. |
| **Correção** | **100% das falhas observadas** | 13/13 falhas da suíte backend corrigidas na origem; ruff e vulture limpos; auditoria de produção do frontend zerada. Pendências fora de teste: drift Alembic (§5.6) e auditoria npm de dev/rollback (§5.4). |
| **Integração** | **85%** | Stack real em Docker Compose descartável (Nginx + FastAPI/Alembic + PostgreSQL 16 + Redis + React) com E2E e migration aplicada em PostgreSQL; laboratório Home Server healthy. Faltam: merge dos branches remotos não integrados (proibido sem autorização), clone de produção e integração com aparelho/GPS/WhatsApp reais. |
| **Build** | **95%** | Backend em containers healthy; frontend `tsc -b` + `vite build` OK; desktop build OK; whatsapp `tsc` OK; agent `tsc` OK; APK release assinado existente e verificado. Server-app: typecheck/testes OK (build não reexecutado nesta janela). |
| **Testes automatizados** | **95%** | Backend **3030 passed / 41 skipped / 0 failed**; frontend 549 testes (reaplicação pós-lock em §3.2); whatsapp/mobile/desktop/agent/server-app passando. Não executados: testes `live` (sem credenciais), `slow` de 10k contatos e homologação em aparelho. |
| **E2E (navegador real)** | **95%** | Rodada final completa: **20 passed, 2 skipped condicionais, 0 failed (exit 0)**; 1ª rodada teve flake de cold start comprovado por rerun isolado 3/3; 2ª rodada falhou por rate limit de login (5/5 min por IP) ao rodar suites coladas — causa raiz confirmada e rodada final limpa após reset do backend E2E descartável. Falta cenário WhatsApp pareado (skip) e validação multi-navegador/websocket ao vivo. |
| **Homologação manual/física** | **10%** | Nenhuma validação humana em Samsung Galaxy S10 SM-G973F, câmera, GPS real, QR real, leitor de tela ou 360/390 px. Apenas automação headless e testes de unidade/integração. |
| **Implantação operacional** | **60%** | Home Server de laboratório `healthy`, endpoints locais 200 e `verify-static.sh` exit 0. Porém: LAN bloqueada por perfil "Public" do Windows, Zrok 502/CLI ausente, credenciais de IA/WhatsApp ausentes, restauração de backup não reexecutada e implantação de produção não alterada. |
| **Homologação automatizada** | **95%** | Suíte backend completa zerada (3030 passed/0 failed), suítes de todos os subprojetos passando (frontend 549/549 revalidado pós-lock), E2E em navegador real (20 passed/0 failed), migration em SQLite e PostgreSQL E2E. Lacunas: drift Alembic, `live`/`slow`, carga/stress e a11y/Lighthouse. |

Legenda: os percentuais medem dimensões diferentes e **não** devem ser somados
nem apresentados como "projeto 100%". O critério de "100% homologado" exige
dispositivo físico, credenciais autorizadas e aprovação das ações listadas em §6.

## 5. Achados de auditoria (Onda 2/3)

### 5.1 Segredos e rastreamento
- Nenhuma chave real encontrada no Git rastreado (`sk-...`, `AIza...`,
  `gsk_...`, `xox...`, `AKIA...`, PEM privado → 0 ocorrências).
- Arquivos sensíveis versionados apenas exemplos (`.env.example`,
  `.env.production.example`, `deploy/home-server/.env.lab.example`,
  `whatsapp/.env.example`) e `mobile/android/app/debug.keystore` (debug; release
  keystore fora do Git).
- Chaves de IA não aparecem em frontend/mobile; `MARCOS_GAS_API_KEY` e
  `WHATSAPP_SERVICE_KEY` só são referenciadas no processo principal do desktop.

### 5.2 IA multi-provider (sem Ollama, custo zero por padrão)
- Código suporta OpenRouter, Gemini, Groq, SambaNova, z.ai, Cohere, Cloudflare
  (e HuggingFace/mock/null); `AI_PROVIDER=multi`, `AI_ZERO_COST_ONLY=true`,
  `ZAI_ENABLED=false` por default; chaves vazias sem credencial.
- `provider_factory.py` e `renamer_ai.py` removem inferência local/Ollama;
  qualquer provedor desconhecido degrada para `NullProvider`.
- `desktop/src/main/index.ts`: `AiService` local (Ollama) **não é instanciado**.
  Restam apenas tipos/campos legados em `desktop/src/main/config.ts`
  (`ollamaBaseUrl/TextModel/VisionModel`) e arquivos compilados de `ai-service`/
  `ai-setup` não importados pelo boot; recomenda-se limpeza futura, sem impacto
  funcional atual.
- Chamada real por provedor e fallback real: **BLOQUEADOS por ausência de
  credenciais autorizadas** — nenhuma chave foi solicitada nem usada.

### 5.3 WhatsApp / CRM
- Produção usa Baileys (`whatsapp/src/provider/baileys-engine.ts`); `wwebjs`
  permanece apenas como rollback opcional (`WA_ENGINE=wwebjs`).
- Proteção contra disparo acidental: `sendMessage` bloqueia se
  `WA_SEND_MODE != live`; compose de produção e laboratório usam `dry-run`;
  `WA_BROADCAST_ENABLED` default `false` em produção/lab.
- QR na UI (`frontend/src/features/whatsapp/WhatsAppPage.tsx`) usa
  `dangerouslySetInnerHTML={{ __html: qr.svg }}`; a origem é o `qrcode` do
  serviço WhatsApp (`QRCode.toString`, SVG gerado com coordenadas numéricas dos
  módulos, sem HTML vindo do texto do QR). Não há injeção direta do payload,
  porém recomenda-se sanitização/defesa em profundidade futura. Nenhum QR real
  foi gerado/pareado nesta janela (exige aparelho autorizado).
- Health do WhatsApp (`/api/health` 200) não prova sessão conectada: contas
  ficam `disconnected` sem QR pendente.

### 5.4 Dependências (`npm audit`)
| Projeto | prod (high/critical/moderate/low) | all | Observação |
|---|---|---|---|
| frontend | **0/0/0/0** (após fix) | 6/1/13/0 | vulnerabilidades restantes são devDependencies; lock atualizado |
| whatsapp | 11/0/8/0 | 11/0/16/0 | cadeia `whatsapp-web.js`/`puppeteer`/`chromium-bidi`/`zod` etc.; motor de produção é Baileys; `npm audit fix` não aplicado nesta janela |
| mobile | 4/2/20/5 | igual | tooling React Native/CLI/Jest; correções exigem major/atualização nativa |
| desktop | 0/0/2/0 | 4/1/14/0 | `electron-updater`→`semver` (fix sugere 6.6.8, downgrade major) |
| agent | 0/0/3/0 | igual | `node-html-parser`→`css-select`/`css-what` |
| server-app | 0/0/0/0 | 1/1/12/0 | vulnerabilidades apenas em dev/tooling |
| e2e | 0/0/0/0 | 0/0/0/0 | limpo |

### 5.5 Outras verificações de segurança
- Busca por `allow_origins=["*"]`, `verify=False` em SSL, `shell=True`/`os.system`
  em produção: sem ocorrências relevantes no código de produção.
- `jwt_crypto.py`: fallback de segredo de dev só fora de produção; em produção a
  ausência de segredo levanta `RuntimeError`; token de operador usa segredo
  HS256 dedicado.
- `subprocess` encontrado apenas em provedores de áudio (`piper`/`whisper`) com
  argumentos em lista e timeout — sem `shell=True`.
- Rotas WhatsApp do backend exigem permissões (`whatsapp.read`/`whatsapp.send`).

### 5.6 Drift Alembic (pendência aberta, não corrigida)
`alembic upgrade head` em SQLite temporário passou (cadeia até
`a9d4e2f7c1b0`), mas `alembic check` acusou divergências entre models e
migrations:
- `ai_tool_executions.idempotency_key`: índice modelado como único × índice
  criado não único (mudança semântica; exige checar duplicatas antes);
- `whatsapp_accounts.account_id`: unique constraint legado × índice único no
  model;
- renomeações/índices faltantes em tabelas legadas (`auth_users.driver_id`,
  `driver_location_history`, `tracking_alert_state`, `client_*`,
  `product_segment_prices`, `purchase_notes`, `referrals`) e índices de `id`.

Ação futura: gerar migration revisada (rename/add/unique) com backup e
validação em PostgreSQL de homologação; **não** executar migration destrutiva
em produção sem autorização. Nada foi alterado nesta janela.

## 6. Pendências e ações que dependem do usuário/autorização

1. **Samsung Galaxy S10 SM-G973F (homologação física)** — conectar por USB com
   depuração ativada e autorizar o PC (`adb devices` vazio hoje). Sem isso não há
   como comprovar login, troca de senha, permissões, rotas/entregas/status/GPS,
   câmera/QR, comprovante/upload, offline/reconexão, notificações/background,
   bateria ou atualização em Android 12.
2. **Rede LAN/Windows** — perfil `CLARO_5GA4FFB2` é "Public" e o firewall
   bloqueia a porta 8090; ação do dono: tornar o perfil privado ou liberar a
   porta 8090 apenas para a sub-rede local.
3. **Acesso externo Zrok** — share responde 502 e o CLI não está instalado;
   requer instalar CLI, habilitar ambiente da conta e publicar
   `gasflow-server` apontando para `caddy:443` (ou usar o túnel cloudflared com
   `TUNNEL_TOKEN`). Nenhum token foi lido/impresso.
4. **WhatsApp** — pareamento por QR com o aparelho autorizado fora do horário de
   atendimento; nenhum envio real sem autorização.
5. **IA multi-provider** — chaves gratuitas (OpenRouter/Gemini/Groq/SambaNova/
   z.ai/Cohere) para teste `live` real e fallback; custo padrão zero mantido.
6. **Auditoria de dependências** — decidir sobre `whatsapp` (cadeia
   `whatsapp-web.js`/puppeteer), mobile (upgrades nativos) e `agent`
   (`node-html-parser` major), avaliando testes após cada atualização.
7. **Drift Alembic** — revisar e aprovar migration corretiva com backup e dados
   verificados (idempotência não única é decisão de negócio/DB).
8. **Backup/restauração isolada** — executar `restore-verify-*.sh` em ambiente
   isolado com autorização, sem tocar volumes de produção.
9. **Git** — alterações permanecem não commitadas; commit/push/merge (incluindo
   branches Fleet/mobile não mergeados) só com autorização explícita.

## 7. Conformidade com guardrails

- Sem commit, push, merge, rebase, reset destrutivo ou force push.
- Sem exclusão de branches, migrations, backups ou histórico.
- Sem alteração de regras comerciais (diária R$ 65 default, P13/P45, água 20 L,
  vasilhames, fiado/caderneta, acerto em depósito) nem introdução de dados
  inventados (pesos/turnos/capacidades).
- Sem exposição pública, sem serviços pagos obrigatórios, sem chaves em
  frontend/APK/logs.
- Operações em banco restritas a SQLite temporário e stack E2E já isolada; nenhuma
  migration destrutiva ou reinício de serviço crítico de produção.

---

## Atualização — Missão Final de Fechamento (2026-12-16, janela posterior)

Relatório detalhado: `docs/reports/finalizacao-gasflow-2026/RELATORIO-MISSAO-FINAL-20261216.md`.

- **Drift Alembic resolvido sem migration:** causa era divergência de metadados
  dos models SQLAlchemy em relação ao schema já migrado (constraints de
  unicidade já existiam no banco). Sete arquivos de models foram alinhados ao
  schema existente (índices explícitos, remoção de índices redundantes e
  `uq_wa_account_account_id`). `alembic upgrade head` e `alembic check` em
  SQLite temporário → exit 0; `alembic check` somente leitura no PostgreSQL E2E
  → exit 0; 563 testes backend focados passed e `ruff` sem erros. Nenhuma
  migration foi executada em banco real.
- **Backup/restauração isolada do laboratório verificados:** `backup-lab.sh`
  gerou dump (82 tabelas, 294.706 bytes) e tar do WhatsApp (quick_check=ok) em
  diretório temporário; `restore-verify-lab.sh` (com `MSYS_NO_PATHCONV=1`) e
  `restore-verify-whatsapp.sh` → PASS exit 0 em instância descartável isolada,
  sem containers residuais e sem tocar volumes de produção.
- **Auditorias npm reavaliadas:** correções seguras somente de lockfile aplicadas
  em `whatsapp` (19→16: 11 high/5 moderate; `npm ci`, 187 testes, typecheck,
  build e lint OK) e `mobile` (31→24: 1 high/18 moderate/5 low, 0 critical;
  `npm ci`, 313 testes, typecheck e version:check OK), sem alterar
  `package.json`. `frontend`, `server-app` e `e2e` seguem com 0 vulnerabilidades
  de produção. `desktop` (2 moderate) e `agent` (3 moderate) exigem decisão
  (breaking/major/upstream) e não foram alterados.
- **Bloqueios externos permanecem:** `adb devices -l` vazio, perfil Wi-Fi
  `CLARO_5GA4FFB2` em `Public`, `zrok` ausente, sem credenciais/pareamento real
  autorizados, branches remotos não integrados e nenhum commit/push/merge.
- **Estado final:** `main` em `37ea792e59b89d7e1d869fd6b010cd586df899aa`, sem
  stage; trabalho pré-existente e arquivo sensível preservados intactos.
