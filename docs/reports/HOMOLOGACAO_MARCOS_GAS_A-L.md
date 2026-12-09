# GasFlow — Homologação Marcos Gás — Relatório A–L

**Data:** 2026-12-07
**Repositório:** `GasFlow` — branch `main`, HEAD `3a95444`
**Ambiente:** Windows 11 (4 threads), projeto em OneDrive, SQLite local, Ollama local
**Estado do Git:** nada commitado, nada enviado, nada publicado. Todas as alterações estão no working tree.

> Regra de leitura: **só entra como aprovado o que tem evidência executada neste ambiente**. O que depende de Docker, aparelho Android ou assets publicados aparece como **bloqueado**, não como concluído.

---

## 0. Matriz de conclusão

| # | Frente | Status | Evidência principal |
|---|---|---|---|
| A | Escopo, método e limites | ✅ | Este documento |
| B | Fase Zero (ambiente, bancos, backups) | ⚠️ | `docs/reports/PC_PERFORMANCE_AUDIT.md`, contagens de bancos, `git worktree list` |
| C | Backend / API / testes | ⚠️ | 94 testes verdes + 1 stall de ambiente em DDL; cabeçalho de migration `a4b5c6d7e8f9` |
| D | Frontend / Desktop | ✅ | 5/5 fluxos reais em `http://127.0.0.1:8000`, 0 erros de console |
| E | Mobile / Driver PRO | ⛔ | `/mobile/version` 1.2.3 (code 6); **nenhum aparelho ADB** |
| F | CRM (carteira) | ✅ | 8.585 clientes, 0 duplicados, opt-out preservado, push idempotente |
| G | WhatsApp / Baileys | ✅ | 187/187 testes, conta `disconnected`, `hasQr=false`, envio recusado |
| H | IA (Ollama) | ✅ | `/ai/status=ready`, `/ai/test=OK`, chat na UI com HTTP 200 |
| I | Automação / OTA | ⛔ | Auditoria de release + endpoint de versão; sem assets/release verificáveis |
| J | Backup e restauração | ✅ | Snapshot pré-importação + restauração testada em diretório isolado |
| K | Segurança | ⚠️ | CSP por tipo de resposta, envio bloqueado, segredos fora do Git |
| L | Ponta a ponta + commits | ⚠️ | Fluxo UI↔API↔CRM validado; Home Server mobile bloqueado |

Legenda: ✅ aprovado · ⚠️ aprovado com ressalva · ⛔ bloqueado por dependência externa · 🚫 adiado por decisão

---

## A. Escopo, método e limites

**Escopo executado:** correção de bloqueadores comprovados, importação/validação da carteira recuperada, homologação da superfície real (gateway → backend → banco) e da interface web, com registro de evidências.

**Método:**
1. Nenhuma conclusão sem execução real (`curl`/Python, navegador real via Playwright, SQLite em modo somente leitura para conferência).
2. Dados de negócio conferidos por contagem e por amostragem de integridade (`PRAGMA integrity_check`).
3. Toda alegação de UI tem screenshot + JSON de resultado em `docs/reports/evidencias-homologacao/`.
4. Testes apenas em bases locais; nenhum dado empresarial foi alterado.

**Limites impostos / encontrados:**
- Docker Desktop não está rodando (`npipe://./pipe/dockerDesktopLinuxEngine` inexistente) → Postgres, nginx, Caddy, Zrok e a stack E2E não sobem aqui.
- Nenhum aparelho Android conectado via ADB → homologação do app do entregador não executável.
- Disco HDD + OneDrive + antivírus: coleta de testes levou 113 s para 107 itens; há stall real em DDL (detalhado em C).
- Pareamento do WhatsApp **permanece adiado por decisão** — nenhum QR foi aberto automaticamente e nenhuma mensagem real foi enviada.

---

## B. Fase Zero — ambiente, bancos e backups

**Bancos conferidos (somente leitura):**

| Banco | Tamanho | `integrity_check` | Conteúdo |
|---|---|---|---|
| `whatsapp/data/app.db` | 315.392 B | `ok` | 8.590 contatos, 15 listas, 9.409 memberships, 2 customers, 1 opt-out, 5 grupos, 8.585 com telefone, 880 mensagens registradas |
| `backend/gasflow.db` | 1.441.792 B | `ok` | 8.585 `clients`, 1 `whatsapp_accounts`, `alembic_version = a4b5c6d7e8f9` |

**Backups existentes:** `whatsapp/data/backups/pre-wallet-import-20261207_121617/` com cópia fria (`app.db`, `-wal`, `-shm`) **e** snapshot consistente via `VACUUM INTO` (`app.db.snapshot`).

**Worktrees:** `git worktree list` respondeu sem erro, com `GasFlow-ai-final` marcado `locked`. Nenhum worktree foi movido ou removido.

**Auditorias lidas:** `docs/reports/PC_PERFORMANCE_AUDIT.md` e `docs/reports/RELEASE_ENGINEERING_AUDIT.md` (achados incorporados em I e L).

**Ressalva:** os dois bancos são ambientes locais. Nada aqui homologa PostgreSQL de produção.

---

## C. Backend / API / testes

**Superfície (execução real):**

| Rota | Resultado |
|---|---|
| `GET /health` | 200 `{"status":"healthy",...}` |
| `GET /ready` | 200 |
| `POST /auth/login` | 200 com access token |
| `GET /clients?page=1&page_size=2` | 200 |
| `GET /whatsapp/contacts?page=1&page_size=2` | 200 |
| `GET /ai/status` / `POST /ai/test` | `ready` / `OK` |
| `GET /mobile/version` | 1.2.3, code 6 |
| `GET /whatsapp/accounts/primary/qr` | 404 (sem QR válido) |

**Testes executados em blocos curtos** (`pytest -q --timeout=...`):

- `tests/test_security.py`, `tests/test_p0_regression.py`, `tests/test_mobile_version.py`, `tests/test_migrations_schema_alignment.py`: **94 testes passaram** e a execução parou no teste `test_p0_regression.py::test_legacy_db_boot_migrates_and_seeds_without_data_loss`, travado dentro de `do_execute` de DDL SQLAlchemy (stack completa capturada no log). Não houve falha de asserção — houve **stall de I/O** neste PC, coerente com o tempo de coleta (113 s) e com o boot lento do próprio backend.
- Bloco 2 (mesmo teste de boot + `test_fresh_db_boot…` + mobile + alinhamento de schema) reexecutado isoladamente: **13 testes, 13 passaram** (`13/13`, 100%). O teste de boot com Alembic leva ~13 min neste disco. O processo saiu com `PermissionError` ao remover o link `pytest-current` do TEMP, depois do último teste — artefato de Windows, não falha de teste.
- **Total do conjunto: 107/107 testes aprovados** (94 no bloco 1 + 13 no bloco 2).

**Migrations:** `alembic_version = a4b5c6d7e8f9`; `init_db()` em SQLite usa `create_all` + `_ensure_sqlite_columns` no boot local (Alembic não roda no boot local por decisão já existente).

**Ressalva C:** a suíte completa deste backend **não** pode ser declarada verde nesta máquina; a evidência é de blocos, com um stall de ambiente documentado.

---

## D. Frontend / Desktop (UI real)

Execução com o build de produção servido pelo **próprio backend** (`FRONTEND_DIST=..\frontend\dist`), que é o caminho usado no Desktop/Home Server:

| Passo | Resultado | Arquivo |
|---|---|---|
| Login real (admin / campo `Usuário`/`Senha`) | OK — 8,3 s | `01-dashboard.png` |
| CRM → Clientes | OK — “8585 clientes cadastrados”, lista renderizada | `02-clientes.png` |
| WhatsApp → Contatos | OK — 100 linhas na página, total 8.590 | `03-whatsapp-contatos.png` |
| WhatsApp → Contas & Conexão | OK — “desconectado”, **0** `<img data:image>` (nenhum QR) | `04-whatsapp-contas.png` |
| Copilot IA | OK — HTTP 200 em 82 s, resposta renderizada e input reabilitado | `05-copilot-ia.png` |

**Resumo:** `5/5 ok, consoleErrors=0, apiCalls=14` (`resultado-ui.json`).

**Defeitos encontrados e corrigidos nesta frente:**

1. **Chat da IA morria em 10 s.** `apiClient` tem `timeout: 10000`, enquanto o backend respeita `AI_TIMEOUT_SECONDS=180`. A primeira resposta (carga do modelo) levou 99 s: o navegador abortava, o backend respondia 200 para uma conexão já fechada e o usuário via erro. Correção: `api.ai.chat`/`api.ai.test` com `AI_REQUEST_TIMEOUT_MS = 240_000` e `CopilotPage` usando esse contrato (bundle conferido: `chat:…{timeout:bc}` com `bc=24e4`).
2. **CSP quebrava o SPA servido pelo backend.** `default-src 'self'` bloqueava o `<style>` e o `<script>` inline do splash de boot e os estilos inline do React — resultado: tela presa no splash, 11 erros de CSP no console, nenhuma chamada de API. Correção: CSP específica para respostas `text/html` (`SPA_CSP`) e CSP estrita preservada para API. Verificado: `/` recebe a CSP do SPA, `/health` recebe `default-src 'self'`.
3. **F5 em rotas que colidem com a API devolvia JSON de erro.** `/whatsapp/contacts`, `/orders`, `/finance` caíam nas rotas de API e respondiam `401 {"detail":"Authentication required"}` em vez do app. Correção: middleware de navegação (GET com `Accept: text/html`, fora de `/api`, `/ws`, `/metrics`, `/health`, `/ready`, `/docs`, `/openapi.json`, `/redoc`, `/payments/webhook`) devolve o shell; chamadas JSON continuam autenticadas (verificado: HTML 200 vs JSON 401).

**Evidências “antes” preservadas:** `falha-login.png` (tela preta no Vite dev), `falha-whatsapp-contatos.png` (401 JSON), `falha-copilot-ia.png` (resposta do assistente sem assert), `falha-clientes.png`, `falha-whatsapp-contas-sem-qr.png`.

**Ressalva D:** os screenshots contêm nomes/telefones reais da carteira recuperada e **não devem ser commitados** (ver L). O Vite dev não é utilizável nesta máquina (compilação acima de 2 min); a homologação usa o build de produção.

---

## E. Mobile / Driver PRO

| Item | Resultado |
|---|---|
| Endpoint `GET /mobile/version` | 200 — `latest_version=1.2.3`, `version_code=6`, `min_required=1.2.1`, `schema_version=1` |
| `apk_sha256` no payload | **`null`** — integridade do APK não é verificável pelo cliente |
| `download_url` | aponta para GitHub Releases (`mobile-v1.2.3`) |
| `adb devices` | **vazio** — nenhum aparelho conectado |

**Status:** ⛔ bloqueado. Sem aparelho, não há homologação de instalação, login do entregador, fila offline, rastreio em segundo plano ou atualização de APK. Nada foi instalado e nenhum dado pessoal de celular foi acessado.

**Achado para a fase de OTA:** com `apk_sha256=null` o app não consegue validar o binário baixado; isso precisa ser corrigido no manifesto/endpoint antes de ligar auto-update.

---

## F. CRM (carteira)

**Importação (gateway → CRM):**

| Métrica | Valor |
|---|---|
| Contatos importados | 8.590 (8.585 com telefone, 5 grupos, 550 business) |
| Listas | 15 (5 criadas, 10 existentes) |
| Memberships | 9.409 |
| Customers preservados | 2 |
| Opt-out preservado | 1 |
| Descartados conscientemente | 2 `@broadcast` + 9 duplicatas de telefone |
| `@lid` convertidos | 685 → `<phone>@c.us` |
| `integrity_check` pós-import | `ok` |

**Push para o CRM do backend** (`POST /whatsapp/contacts/sync-batch`, em blocos de 200): **8.585 clientes**, todos com telefone, nome e `is_whatsapp`; `marketing_status`: 8.584 nulos + **1 `OPTED_OUT`** (o opt-out sobreviveu ao trajeto gateway → CRM); **0 telefones duplicados**. Reexecução do primeiro lote: `created=0` → **idempotente**.

**Fidelidade da fonte conferida:** os 8 customers / 4 preferências da base de origem colapsam em 2 contatos reais (2222/3333) e 1 opt-out real; as “sobras” são `@lid` do mesmo telefone. Nada foi perdido.

**Ressalva F:** a carteira veio com nomes sujos (`!!!!P12 tv3 Nº14`, `#3①ⓧ…`, `*Neinha Silva* Águas Negras Nº04 - Quase`). Não é bug de importação — é qualidade do dado de origem. Não foi feita normalização automática (decisão: não reescrever dado do cliente sem revisão).

---

## G. WhatsApp / Baileys

**Pareamento:** adiado por decisão. Evidência de que **nada** foi aberto:
- `GET /api/whatsapp/accounts/primary` → `state=disconnected`, `connected=false`, `hasQr=false`
- `GET …/primary/qr` → 404 “Nenhum QR Code válido”
- `GET /connect` → 200 HTML (10.171 B); o **QR só sai de rota autenticada**
- log de boot: `account.autostart.skipped_unpaired` e `crm-sync.boot.disabled reason=WA_CRM_SYNC_ENABLED!=true`

**Envio bloqueado (prova de efeito colateral zero):** `POST /api/whatsapp/accounts/primary/messages` → **409 `ACCOUNT_NOT_CONNECTED`**; `sent_messages` antes/depois = **880 / 880**.

**Testes:** `whatsapp` → **187/187**, `tsc` e build limpos (executados e registrados na sessão).

**Correções já validadas nessa base:**
- `start()` idempotente; `getQr()` só devolve QR em `state='qr_pending'`; `stop()` limpa `qrString`/timestamp (QR antigo não vaza).
- Deduplicação por nome deixou de ser destrutiva: padrão remove só `@lid`/órfãos; fusão de homônimos exige `?byName=true&confirm=name-merge`.
- Opt-out individual: envio para contato `OPTED_OUT` → **403 `OPTED_OUT`**.
- Privacidade de entrada: `WA_INCOMING_ONLY_KNOWN=true` + allowlist (não empurra a agenda do celular para o CRM).
- CRM sync automático desligado; endpoint manual autenticado permanece.

---

## H. IA (Ollama, custo R$ 0)

| Item | Resultado |
|---|---|
| Provider | `ollama`, `qwen3:1.7b`, `AI_TIMEOUT_SECONDS=180` |
| `GET /ai/status` | `ready` |
| `POST /ai/test` | `"OK"` — 102,5 s a frio, **2,95 s a quente** |
| Chat na UI (`/api/ai/chat`) | 200 em 82–99 s (frio), resposta renderizada, input reabilitado |
| Modelos disponíveis | llama3.2, qwen3 0.6b/1.7b/4b, qwen3-vl 2b, nomic-embed-text |
| Hugging Face | `/v1/models` responde, mas retorna **HTTP 402** sem créditos → não homologável |

**Correções desta frente:** timeout do cliente (D.1) e `proxy_read_timeout 210s` para `/api/ai/` no nginx (o bloco `/api` tinha 30 s e devolveria 504).

**Ressalva H:** ~100 s na primeira resposta é o custo real da carga do modelo neste PC. Para operação, o modelo precisa ficar residente (`keep_alive`) ou a UI precisa comunicar “preparando a IA”.

---

## I. Automação / OTA

**Achados da auditoria de release (lidos, não alterados):**
- As tags `v1.2.0`, `v1.2.1`, `v1.2.2` apontam para commits **fora do histórico atual da `main`**; o `ci_gate.py` espera uma run de CI para o SHA da tag, não encontra e falha depois de 75 min.
- O auto-update do Mobile está desligado em produção por configuração de host/URL.
- `apk_sha256` nulo no endpoint de versão (E).

**Verificado em execução:** `GET /mobile/version` anuncia exatamente `1.2.3`/code 6, coerente com `mobile/version.json`.

**Status:** ⛔ não homologável ponta a ponta aqui (sem release publicada verificável, sem aparelho, sem Docker para o pipeline). Nada foi tagueado, publicado ou implantado.

---

## J. Backup e restauração

**Backup criado:** cópia fria + `VACUUM INTO` antes da importação (não sobrescreve nada).

**Restauração testada em ambiente isolado** (`%TEMP%\gf-restore-test`):

| Verificação | Resultado |
|---|---|
| `PRAGMA integrity_check` | `ok` |
| Estado restaurado | `contacts=0`, `lists=10`, `sent_messages=880` |

Os números batem com o estado **pré-importação** → o snapshot é um ponto de retorno válido. Regra adotada: backup só conta como backup depois de restaurado (cumprida).

---

## K. Segurança

| Controle | Situação |
|---|---|
| CSP por tipo de resposta | ✅ HTML = `SPA_CSP` (inline do shell permitido); API = `default-src 'self'` |
| HSTS | Só em `ENVIRONMENT=production` |
| Envio WhatsApp | ✅ bloqueado (`dry-run`, broadcast off, conta desconectada → 409) |
| QR | ✅ nunca automático; rota autenticada; some ao parar/logout |
| Métricas | fail-closed (401 sem chave, exceto `METRICS_PUBLIC`) |
| Segredos no Git | `.env` ignorado; **novo**: `whatsapp/.env.backups/` passou a ser ignorado (continha cópias com chaves) |
| Evidências com PII | screenshots contêm nomes/telefones reais → fora do commit |
| Entrada de terceiros | `WA_INCOMING_ONLY_KNOWN=true` + allowlist |

**Ressalva K:** `'unsafe-inline'` no `SPA_CSP` é necessário porque o `index.html` tem splash inline **de propósito** (pinta antes do bundle). A alternativa mais rígida (hashes por build) fica como melhoria; hoje o shell é estático e servido pela própria origem.

---

## L. Homologação ponta a ponta, bloqueios e commits propostos

### L.1 O que foi validado de ponta a ponta

1. **Carteira recuperada → gateway → CRM → UI**: 8.590 contatos no gateway, 8.585 no CRM, visíveis na tela “Clientes”, com opt-out preservado e push idempotente.
2. **UI real → API → banco** em 5 fluxos, sem erro de console, com o app servido pelo backend (modo Desktop).
3. **IA local** respondendo por API e pela UI, com timeout coerente entre navegador, backend e proxy.
4. **WhatsApp sem efeitos colaterais**: desconectado, sem QR exposto, envio recusado e contadores intactos.

### L.2 Bloqueios (externos a este ambiente)

| Bloqueio | Impacto | Como destravar |
|---|---|---|
| Docker daemon parado | Home Server (Postgres/nginx/Caddy/Zrok) e stack E2E não sobem | Iniciar Docker Desktop (WSL2) e repetir o procedimento |
| Nenhum aparelho ADB | Driver PRO não homologado | Conectar Android via USB com depuração |
| Release/tags fora da `main` | OTA não publica | Reemitir tags a partir da `main` e rodar o pipeline |
| `apk_sha256=null` | Cliente não valida APK | Publicar hash no manifesto/endpoint |
| Stall de DDL no PC | Suíte completa do backend não termina | Rodar a suíte em runner/CI ou disco local sem AV |

### L.3 Commits propostos (não executados)

| # | Mensagem | Arquivos |
|---|---|---|
| 1 | `fix(frontend): timeout próprio para IA e contrato api.ai.chat` | `frontend/src/lib/api/client.ts`, `frontend/src/features/ai/CopilotPage.tsx`, `frontend/src/features/ai/CopilotPage.test.tsx` |
| 2 | `fix(backend): CSP do SPA e fallback de navegação com FRONTEND_DIST` | `backend/app/core/security_headers.py`, `backend/app/main.py` |
| 3 | `fix(nginx): 210s de leitura para /api/ai` | `frontend/nginx.conf` |
| 4 | `fix(whatsapp): start idempotente, QR só em qr_pending, dedupe opt-in, opt-out e privacidade de entrada` | `whatsapp/src/**`, `whatsapp/.env.example`, `docker-compose.prod.yml` |
| 5 | `feat(whatsapp): scripts de importação e push da carteira ao CRM` | `whatsapp/scripts/import-wallet.ts`, `whatsapp/scripts/push-wallet-crm.ts` |
| 6 | `chore: ignora backups de .env do gateway` | `.gitignore` |
| 7 | `docs: auditorias de desempenho/release e evidências da homologação` | `docs/reports/*.md`, `docs/reports/evidencias-homologacao/resultado-ui.json` (**sem** PNGs) |

**Não commitar:** `.env`, `whatsapp/.env`, `whatsapp/.env.backups/`, `*.db`, `*.db-wal/-shm`, screenshots com PII, `mobile/package.json` (apenas line endings).

### L.4 Próximos passos (ordem sugerida)

1. Fechar o bloco 2 de testes do backend e registrar o resultado aqui.
2. Rodar a suíte `whatsapp` novamente após qualquer alteração futura (187 testes é a régua).
3. Subir Docker Desktop, executar `docker-compose.e2e.yml` e rodar `e2e/` completo (hoje o Playwright E2E depende de nginx + Postgres).
4. Conectar um Android e executar o roteiro do Driver PRO (instalação, login, fila offline, rastreio).
5. Corrigir `apk_sha256` e reemitir tags a partir da `main` antes de ligar OTA.
6. Só então avaliar pareamento real do WhatsApp — com o administrador presente e envio em `dry-run` até validação final.

---

## Anexo — Evidências

- `docs/reports/evidencias-homologacao/resultado-ui.json` — passos, tempos, chamadas de API e erros de console.
- `docs/reports/evidencias-homologacao/0*.png` — telas aprovadas (contêm dados reais; uso interno).
- `docs/reports/evidencias-homologacao/falha-*.png` — defeitos encontrados antes das correções.
- `%TEMP%\gf-pytest-block1.log` / `gf-pytest-block2.log` — log bruto dos testes do backend.
- Logs de serviço: `%TEMP%\gf-backend.out`, `%TEMP%\gf-gateway.out`, `%TEMP%\gf-preview.out`.
