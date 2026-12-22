# GASFLOW — Estabilização de Testes, Warnings e Windows

**Data:** 22/12/2026 (ciclo 5)
**Base:** commit `94e832ea72e887c4f3c2094b3c584cfca3b3108b`
**Escopo:** qualidade de testes, dependências de teste e estabilidade local. Sem alteração de regra de negócio, sem deploy no Home Server e sem regenerar `desktop/dist`.

## 1. Causa raiz do timeout local no Windows

- O Vitest local estava desatualizado (`node_modules` com 5.0.1, lock com 5.1.2); `npm ci` alinhou o ambiente.
- A configuração usava `pool: 'forks'` com `isolate: true`. Nesse modo o Vitest cria um processo filho por arquivo: 95 processos na suíte completa.
- No Windows os forks morriam na inicialização com `3221225794` (`0xC0000142`, `STATUS_DLL_INIT_FAILED`). A execução anterior terminou com **78 arquivos / 453 testes**, porém **17 erros de worker**, `exit 1` e tempo de **231,90 s** (o log anterior de execução completa estourou o limite de 300 s).
- O processo Node do Jest watch do VS Code (`PID 12504`) já existia antes da execução e não pertence ao Vitest. Depois da suíte nova, nenhum processo Vitest ficou órfão.

## 2. Configuração do Vitest: antes e depois

| Opção | Antes | Depois |
|---|---|---|
| `pool` | `forks` | `threads` |
| `isolate` | padrão (`true`) | `true` (explícito) |
| `maxWorkers` / `minWorkers` | 2 / 1 | 2 / 1 |
| `poolOptions.forks` | `maxForks: 2, minForks: 1` | removido (opção removida no Vitest 4) |
| Timeouts | 20 s / 30 s / 15 s | mantidos |

- **Medição:** o pool `threads` mantém o isolamento por arquivo sem criar 95 processos filhos. A suíte completa no Windows passou com **95 arquivos / 576 testes / exit 0 / 0 erros de worker** em **212,69 s** (tempo de parede 215 s).
- **`isolate: false` foi testado e rejeitado:** com workers compartilhados, DOM e módulos vazaram entre arquivos e **27 testes falharam** por elementos duplicados. Não foi usado.
- O limite de 2 workers corresponde aos 2 núcleos físicos (4 lógicos) da máquina; não houve aumento de timeout.

## 3. Correção dos warnings de `act(...)`

Nenhum warning foi silenciado, nenhum teste foi removido/ignorado e nenhum componente foi alterado para agradar o teste.

- `CouponsPage.invite-link.test.tsx`: o cenário `calls API on failed token generation` agora aguarda a mensagem visual `Falha ao gerar token de convite.` e o botão `Gerar token` reabilitado, e verifica os argumentos do `POST`.
- `CampaignWizardPage.test.tsx`: cliques e inputs via `fireEvent` (envolvidos em `act`) e espera pelo estado final de cada etapa; os 10 cenários foram preservados.
- `ChangePasswordGate.test.tsx`: espera o gate desaparecer depois do logout assíncrono.
- `DriverGpsGate.test.tsx`, `DeliveryCharts.test.tsx`, `ProdutosSection.test.tsx`, `ProjecaoSection.test.tsx`, `TendenciaSection.test.tsx`, `SegmentsPage.test.tsx`, `CampaignHistoryPage.test.tsx`, `AutomationsPage.test.tsx`: `fireEvent` no lugar de `.click()` direto e `findBy`/`waitFor` para o estado final; o teste de retry de `DeliveryCharts` agora também comprova o recarregamento bem-sucedido.
- Resultado: **0 mensagens `not wrapped in act`** na suíte completa e no teste isolado de `CouponsPage`.

## 4. Starlette / HTTPX no backend

- Versões observadas: FastAPI `0.168.2`, Starlette `1.10.0`, `httpx` `0.29.0` no ambiente de CI; o Docker de produção fixa FastAPI `0.162.4`/Starlette `1.10.0` via `constraints.txt`.
- O Starlette 1.10 usa `httpx2` no `TestClient` quando instalado e só emite `StarletteDeprecationWarning` no fallback para `httpx`.
- **Solução:** `httpx2==2.18.1` declarado em `backend/requirements-dev.txt` (somente testes; a aplicação continua com `httpx` em produção). Não foi usado filtro de warning nem monkey patch.
- **Testes de regressão:** `backend/tests/test_http_testclient_dependency.py` confirma que o `TestClient` usa `httpx2` e que uma requisição real não emite aviso de depreciação.
- `backend/pytest.ini` define `asyncio_default_fixture_loop_scope = function`, removendo o `PytestDeprecationWarning` do pytest-asyncio (não há fixtures async com escopo próprio).
- Suíte completa: **3359 passed, 41 skipped**, `exit 0` (3357 da linha de base + 2 testes novos); Ruff, Mypy (402 arquivos) e Vulture aprovados.
- Warnings restantes: 3 `DeprecationWarning` do SWIG/OR-Tools (`SwigPyPacked`, `SwigPyObject`, `swigvarlink`) em `test_routing_optimizer.py`, de biblioteca de terceiros e sem relação com HTTP/testes.

## 5. Script de validação local

`scripts/validate-local.sh` executa frontend e backend separadamente:

- `./scripts/validate-local.sh frontend|backend|all` ou `frontend:test`, `backend:static`, etc.
- Grava um `.log` e um `.exit` por etapa em `${GASFLOW_VALIDATION_DIR:-${TMPDIR:-/tmp}/gasflow-validation}`.
- Captura o código de saída real; o resumo só aparece depois que o processo termina.
- `GASFLOW_STEP_TIMEOUT` (opcional) usa `timeout` com grupo de processos apenas da etapa; não encerra processos alheios.
- Não usa log como prova de sucesso e não mata Node/Python de outras execuções.

## 6. Resultados locais (commit base `94e832e` + este ciclo)

| Verificação | Resultado |
|---|---|
| Frontend build (`tsc + vite`) | exit 0 |
| Frontend lint | exit 0 |
| Frontend Vitest isolado (`CouponsPage.invite-link`) | 3/3, sem `act(...)` |
| Frontend Vitest completo (Windows) | **95 arquivos, 576 testes, exit 0**, sem warnings de `act`, sem `DEPRECATED`, sem erros de worker, sem processo órfão |
| Backend Ruff | All checks passed |
| Backend Mypy | Success, 402 arquivos |
| Backend Vulture | exit 0, zero findings |
| Backend Pytest | **3359 passed, 41 skipped**, exit 0, sem Starlette/pytest-asyncio warning |

## 7. Warnings fora do escopo mantidos

- Mobile/Driver (`node --test`): avisos preexistentes de `Animated(View)` em `act(...)` e `MODULE_TYPELESS_PACKAGE_JSON` no runner de testes — não fazem parte do frontend Vitest/backend nem geram falha. Não foram mascarados nem alterados nesta missão.
- SWIG/OR-Tools: 3 avisos de `DeprecationWarning` da biblioteca binária, sem ação segura no código do projeto.

## 8. Commits e workflows

- Alterações em commits pequenos na `main`, com push normal para `origin/main` (sem force push/reset).
- Resultado dos workflows CI, E2E e Build & Push do commit final registrado no relatório executivo da entrega desta missão.
