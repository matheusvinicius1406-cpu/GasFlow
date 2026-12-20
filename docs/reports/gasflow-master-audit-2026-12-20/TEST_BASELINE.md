# Baseline de Testes — 2026-12-20

## 1. Execuções realizadas nesta auditoria

| Verificação | Comando | Resultado |
|---|---|---|
| Ruff backend | `python -m ruff check app tests` (em `backend/`) | **Passou** — `All checks passed!` |
| Vulture backend | `python -m vulture app --min-confidence 80` | **Passou** — sem achados |
| Teste focado de IA/OpenRouter | `python -m pytest tests/test_ai_openrouter_core.py -q` | **55 passed** em 8,75 s |
| `npm run version:check` mobile | `npm run version:check --prefix mobile` | **OK** — `1.2.6 (9) sincronizado` |
| Suíte completa backend | `python -m pytest tests/ -q` | **1 failed, 3.252 passed, 41 skipped** em 2.265,85 s (37 min 45 s); falha pré-existente em `test_delivery_readiness_mobile_contracts.py::test_home_server_url_guidance_is_documented` (espera `https://gasflow-server.shares.zrok.io` em `mobile/src/logic/endpoints.ts`) |
| Desktop | `npm test` em `desktop/` (Node test via tsx) | **200 passed, 0 failed** (16,6 s) |
| WhatsApp | `npm test` em `whatsapp/` | **198 passed, 0 failed** (321,8 s) |
| Agent | `npm test` em `agent/` | **27 passed, 0 failed** (22,4 s) |
| Mobile — Node | `node --test "tests/**/*.test.ts"` (parte de `npm test`) | **375 passed, 0 failed** (22,1 s) |
| Mobile — Jest UI | `jest --runInBand` (`test:ui`) | **7 suítes, 28 testes passed, 0 failed** (71,4 s) |
| Relay | `python -m pytest tests -q` em `relay/` | **29 passed, 0 failed**, 1 warning de depreciação Starlette/httpx (2,88 s) |
| Frontend — suíte completa | `npm test` em `frontend/` (Vitest) | **89 arquivos / 500 testes passed**; exit code 1 por 4 erros não tratados de `[vitest-pool] Failed to start forks worker` (timeout ao iniciar worker) em 4 arquivos durante execução paralela com o pytest completo e `mypy` |
| Frontend — 4 arquivos isolados | `npx vitest run <4 arquivos>` | **4 arquivos / 53 testes passed**, 0 erros (19,3 s); cobre os 4 arquivos que falharam por timeout de worker |
| Server-app | `npm test` em `server-app/` | **19 passed, 0 failed** (1,56 s) |
| `mypy app` | `python -m mypy app` em `backend/` | **3 erros em 2 arquivos** (396 arquivos verificados): `openrouter_client.py:125,134` e `openrouter_provider.py:318`; não corrigidos nesta rodada |
| E2E Playwright | `e2e` | Não executado; `e2e/node_modules` ausente |
| Build Docker / deploy | — | Não executado nesta auditoria |

Aviso recorrente do pytest: `pytest_asyncio` emite `PytestDeprecationWarning` porque `asyncio_default_fixture_loop_scope` não está definido em `pytest.ini`; ainda não é erro, mas deve ser eliminado (item P3).

## 2. Infraestrutura de testes do backend (estática)

- `backend/tests`: **186 arquivos `test_*.py`** + 4 arquivos de suporte = 190 `.py`.
- `conftest.py`:
  - limpa variáveis operacionais e credenciais de IA do ambiente;
  - fixa `ADMIN_PASSWORD`, `ENVIRONMENT=test`, backends em memória e `GASFLOW_INIT_DB_ALEMBIC=0`;
  - cria engine SQLite isolado em arquivo temporário e rejeita engine não isolado/não SQLite por trava de segurança;
  - faz `create_all`/`drop_all` por sessão e limpa tabelas operacionais por módulo;
  - reseta rate limiter antes/depois de cada teste.
- 75 arquivos usam `TestClient`; 44 criam engine SQLite `:memory:` próprio.
- Cobertura estática por tema: auth/negativos/refresh/JWT/QR/RBAC/isolamento de tenant (36 arquivos), IA (9), drivers (15), WhatsApp (11), migrations/init_db (6), tracking público, referral/signup, leads, webhooks, mobile version, backup/retention/guardian e integridade de rotas (`test_app_integrity.py`).

## 3. Evidência de CI configurada

`.github/workflows/ci.yml` executa em push/PR para `main`:

1. **backend:** Python 3.14, install requirements/dev, `ruff check app tests`, `mypy app`, `vulture app --min-confidence 80`, `pytest tests/ -q`.
2. **frontend:** Node 24, `npm ci`, `npm run build` (`tsc -b && vite build`), `npm run lint`, `npm test` (Vitest).
3. **whatsapp:** Node 24, typecheck, build, lint, testes Node.
4. **mobile:** Node 24, typecheck, `npm test` (`node --test` + Jest UI).
5. **agent:** typecheck, build, testes.
6. **desktop:** typecheck, build, testes.
7. **migrations:** PostgreSQL 16 limpo, `alembic upgrade head` duas vezes.
8. **trivy:** build de imagens e scan CRITICAL/HIGH com exit-code 1.

Workflows adicionais: `build-push.yml`, `e2e.yml`, `mobile-ci.yml`, `mobile-release.yml`, `release.yml`.

## 4. Banco e migrations

- Live container `gasflow-postgres`: banco `gasflow_lab`, PostgreSQL 16.15.
- `alembic current` no container: `a9d4e2f7c1b0 (head)`; head único em `migrations/versions`.
- 40 revisões; CI valida upgrade do zero e idempotência em PostgreSQL. Nenhuma migration nova foi criada nesta auditoria.

## 5. Limitações e riscos do baseline

- A suíte completa do backend terminou com **1 falha pré-existente** (`test_home_server_url_guidance_is_documented`, contrato estático do endpoint público) e **41 skips**; os demais **3.252** testes passaram. O tempo total foi de 37 min 45 s, incluindo testes de otimização de rotas com benchmarks pesados.
- A execução do frontend em paralelo com a suíte completa do backend e `mypy` sofreu 4 timeouts de inicialização de worker do Vitest; 89 arquivos/500 testes concluíram com sucesso e os 4 arquivos restantes passaram em reexecução isolada (4 arquivos, 53 testes), totalizando 93 arquivos/553 testes aprovados. A suíte completa do frontend ainda não teve uma execução única limpa (exit 0) nesta rodada.
- `mypy app` acusou 3 erros de tipagem pré-existentes em `backend/app/infrastructure/ai/openrouter_client.py` (linhas 125 e 134) e `openrouter_provider.py` (linha 318), apesar de o CI configurar `mypy app`; a divergência entre o CI documentado e o estado local não foi investigada nesta rodada.
- Não foram executados builds Android/Desktop, E2E, testes de dispositivo físico (Galaxy S10) nem testes contra o banco de produção. O relatório anterior registra homologação física pendente.
- O bloqueio de login administrativo por memberships ambíguas não é uma falha de teste de código; é um estado de dados que impede validação autenticada ponta a ponta sem correção autorizada.
- Após qualquer sprint corretivo, repetir os comandos pertinentes e registrar evidência antes do commit/push.
