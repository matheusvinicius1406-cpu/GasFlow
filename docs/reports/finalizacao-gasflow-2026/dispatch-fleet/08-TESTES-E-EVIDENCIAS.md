# 08 — Testes e Evidências

**Ambiente de execução:** Windows, `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow`, 16/12/2026.
**Venv backend:** `backend/.venv-ci/Scripts/python.exe`.
**Frontend:** Node/npm em `frontend/`.
**E2E:** `e2e/`, stack Docker Compose descartável (`docker-compose.e2e.yml`: nginx + frontend, FastAPI + Alembic, PostgreSQL 16, Redis) e Chromium Playwright headless.

## Backend

### Homologação focada (resultado final)

```powershell
.\.venv-ci\Scripts\python.exe -m pytest `
  tests/test_dispatch_center.py `
  tests/test_dispatch_homolog.py `
  tests/test_realtime.py -q -p no:cacheprovider
```

Resultado: **34 passed, 2 warnings** em **63.87s**:

- `tests/test_dispatch_center.py`: 8 testes de integração/regra da Central de Despacho (resumo/centro/viagens/desempenho sem dados fabricados; VIEWER read-only 403; atribuição/reatribuição transacional auditada; status terminal não libera motorista com outra entrega ativa; bloqueio/liberação por estoque; bloqueio por capacidade do veículo; edição de viagem com prioridade/atraso/observação/versão/409/terminal; comparação de desempenho com mesmo dia da semana anterior).
- `tests/test_dispatch_homolog.py`: 9 testes de homologação (ver lista abaixo).
- `tests/test_realtime.py`: 17 testes do barramento/websocket/invalidação, com asserções atualizadas para `DELIVERY_UPDATED`, `DISPATCH_ASSIGNED` e `ROUTE_OPTIMIZED` assinados no bridge.

Cobertura dos 9 testes de homologação backend:

1. `test_duas_atribuicoes_concorrentes_mesma_entrega` — threads com `Barrier`; resultado `[200, 409]`, uma única timeline `ASSIGNED`, uma auditoria, motorista perdedor permanece AVAILABLE.
2. `test_versao_antiga_no_repositorio_nao_sobrescreve` — `UPDATE ... WHERE version` condicional recusa versão antiga.
3. `test_repeticao_de_atribuicao_com_versao_antiga_nao_duplica_efeitos` — retry retorna 409 sem duplicar eventos, auditoria ou timeline.
4. `test_motorista_ocupado_aceita_paradas_e_indisponivel_recusa` — BUSY aceita múltiplas paradas; PAUSED/OFFLINE retornam 409; liberação ao concluir/cancelar a última parada com `driver_released` correto.
5. `test_falha_no_meio_da_transacao_nao_deixa_estado_parcial` — erro injetado na auditoria reverte entrega, versão, timeline, motorista e eventos.
6. `test_eventos_de_atribuicao_reatribuicao_e_viagem` — publica `DELIVERY_ASSIGNED`/`DISPATCH_ASSIGNED`/`DRIVER_AVAILABLE`/`DELIVERY_UPDATED`; edição sem mudança não publica evento.
7. `test_delivery_updated_e_dispatch_assinados_e_roteados_para_websocket` — bridge entrega eventos aos canais tenant/driver do websocket.
8. `test_driver_nao_ve_falhas_entregues_totais_de_colegas` — escopo DRIVER não vaza entregas/falhas/alertas de colegas (limpeza em `finally`).
9. `test_driver_permissoes_de_mutacao_e_localizacao_propria` — 403 em assign/trip/performance/localização de terceiro; localização própria 200; sem token 401.

### Correção de fragilidade de ordem na suíte

Na execução completa, `test_desempenho_compara_mesmo_dia_da_semana_anterior` falhou porque outros testes da suíte compartilham o SQLite da sessão e deixam uma entrega `DELIVERED` de hoje, que alterava o total global (`3` em vez de `2`). O teste foi corrigido para validar os totais globais por **delta sobre a linha de base** (mantendo asserções exatas do dia alvo e da semana anterior, que não são afetadas).

Reexecução do cenário de poluição após a correção:

```powershell
.\.venv-ci\Scripts\python.exe -m pytest `
  tests/test_delivery_readiness_arrive_flow.py `
  tests/test_dispatch_center.py::test_desempenho_compara_mesmo_dia_da_semana_anterior -q
```

Resultado: **7 passed, 2 warnings** em **27.31s**.

### Execução completa da suíte backend (registro honesto)

```powershell
.\.venv-ci\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Resultado: **3016 passed, 41 skipped, 14 failed, 5 warnings** em **1418.96s** (0:23:38). Composição das 14 falhas:

- **1 falha do escopo, corrigida:** o teste de desempenho acima (fragilidade de ordem); revalidado após a correção.
- **13 falhas pré-existentes / ambientais em módulos não tocados por esta entrega:**
  - 4 em `tests/test_server_identity.py`: `ModuleNotFoundError: No module named 'cryptography'` no venv de teste;
  - 2 em `tests/test_init_db_dialect_selection.py`: stub PostgreSQL recebe chamada de `connect()` da implementação atual de `init_db` (arquivo não alterado nesta entrega);
  - 6 em `tests/test_ops01b_homeserver_profile.py` / `tests/test_ops01c_lab_pre_homologation.py`: perfis LAB esperam bind literal `127.0.0.1` / portas loopback e encontram os compose files atuais (não alterados nesta entrega);
  - 1 em `tests/test_provider_benchmark.py::TestProviderFactory::test_create_baileys_adapter`: limiar de tempo 175,14ms > 100ms (sensibilidade a CPU do host).

A suíte completa não foi reexecutada do zero após a correção do único teste do escopo; o escopo foi reexecutado em conjunto fechado (34 passed) e no cenário de poluição (7 passed). Warnings são depreciações Starlette/FastAPI `TestClient`, não relacionadas à entrega.

### Regressão prévia (execução anterior à homologação)

```powershell
.\.venv-ci\Scripts\python.exe -m pytest `
  tests/test_dispatch_center.py tests/test_driver_self_actions.py `
  tests/test_delivery_authorization.py tests/test_delivery_readiness_arrive_flow.py `
  tests/test_driver_crud.py tests/test_driver_delivery_phone.py -q
```

Resultado: **61 passed, 2 warnings** em **127.76s** (8 de despacho + 53 regressões de entregadores/entregas/autorização).

## Migração (`a9d4e2f7c1b0_delivery_priority`)

Script de homologação em SQLite isolado: `C:\Users\mathe\AppData\Local\Temp\opencode\dispatch-homolog-20261216\homolog_migration.py`.
Evidências: `...\migration-homolog\migration-homolog-report.txt` e `migration-homolog-checks.json`.

Resultado: **38/38 verificações OK**:

- **Cenário A (banco novo):** `upgrade head` cria schema com `priority VARCHAR(10) NOT NULL DEFAULT 'NORMAL'`; integridade OK; reexecução e downgrade no-op OK.
- **Cenário B (banco legado em `d2_006` sem coluna):** linhas legadas preservadas; `upgrade head` adiciona a coluna mantendo dados/índices/contagens; legados recebem `NORMAL`; novos valores aceitos; `integrity_check=ok`; reexecução idempotente; base carimbada `d2_006` com coluna presente reexecuta sem erro; `downgrade d2_006` é no-op preservando coluna/dados/valores; upgrade final OK; simulação de banco carimbado sem DDL recria a coluna.
- **PostgreSQL 16 real (stack E2E descartável):** o container backend executou `alembic upgrade head` na base zerada, incluindo `Running upgrade d2_006 -> a9d4e2f7c1b0`; consulta ao banco confirmou `alembic_version = a9d4e2f7c1b0` e coluna `priority: character varying, default 'NORMAL'::character varying, NOT NULL`.
- Nenhuma migração foi executada em produção.

## Frontend

### Testes direcionados (resultado final)

```powershell
npx vitest run src/features/dispatch/__tests__/DispatchPage.test.tsx src/lib/realtime.test.ts
```

Resultado: **2 arquivos, 28 passed** (17 de `DispatchPage` + 11 de `realtime`).

Cobertura relevante dos 17 testes de `DispatchPage` (14 originais + 3 adicionados na homologação):

- carregamento, erro com retry e 403;
- resumo, mapa com coordenadas reais, “Sem coordenadas”, “Sem itens de produto registrados” e alerta de atraso;
- filtro por entregador, capacidade real na opção, centralização da próxima parada;
- atribuição com `expected_version` e prévia de capacidade do destino;
- erro 409 de estoque/capacidade sem esconder a entrega;
- posição ao vivo via WebSocket no mapa;
- aviso offline;
- edição de viagem (prioridade, observação, atraso +30 min) e avanço de status;
- **novo:** `StopEditor` envia apenas campos alterados (editar só observação envia `{ id, expected_version, notes }`, sem `priority`/`scheduled_at`; atalho +30 min envia só `scheduled_at`, sem reenviar prioridade/observação);
- **novo:** navegação das abas por teclado (`ArrowRight`, `ArrowLeft`, `Home`, `End`), `aria-selected`, `aria-controls` apenas na aba ativa, `role="tabpanel"` e foco;
- **novo:** 403 em Viagens exibe `PermissionDenied` (“Sem permissão”);
- estado vazio de viagens; Entregadores com tabelas de carga/veículo, nota de ausência de kg e reatribuição; desempenho comparativo com troca de dia e `—` para atraso nulo; 403 em desempenho.

Mapa/rastreamento:

```powershell
npx vitest run src/components/map/DriverMap.test.tsx src/features/tracking/__tests__/trackingPages.test.tsx
```

Resultado: **2 arquivos, 17 passed**.

### Suíte completa frontend

```powershell
npx vitest run
```

Resultado: **92 arquivos, 549 testes passed** em **362.36s**. Aviso de `test.poolOptions` (depreciação Vitest 4) e `Not implemented: navigation to another Document` (jsdom), sem falhas; warnings de `act(...)` em páginas legadas já existentes.

### Typecheck e build

```powershell
npx tsc -b
npx vite build
```

Resultado:

- `tsc -b`: **sem erros**.
- `vite build`: **2834 módulos transformados**, gerado `dist/index.html`, CSS `84.40 kB` (gzip `19.20 kB`) e JS `1,695.08 kB` (gzip `460.97 kB`) em **6.17s**; aviso apenas de chunk principal >500 kB (pré-existente).

## E2E em navegador real (Chromium + stack Docker)

Teste criado: `e2e/tests/dispatch.spec.ts` (2 cenários, API/UI reais via nginx/PostgreSQL).

Preparação e execução:

```powershell
docker compose -f docker-compose.e2e.yml up -d --build
docker compose -f docker-compose.e2e.yml up -d --wait
cd e2e
npx playwright test tests/dispatch.spec.ts --reporter=list
```

Resultado final: **2 passed (26.6s)** em Chromium headless:

1. **Fluxo operacional completo (admin autenticado):** cria entregador e entrega reais via API; abre `/dispatch`; confirma as 4 abas (Despacho, Viagens, Entregadores, Desempenho); localiza a entrega na fila pelo cartão com seletor “Atribuir a” (sem confundir com o alerta); seleciona o motorista, confirma `PATCH /api/delivery/deliveries/{id}/assign` 200 e toast; confirma entrega em “Entregas em rota” com seletor “Reatribuir para” e nome do entregador; abre Viagens, seleciona a viagem do motorista criado, edita prioridade para `URGENT` e observação, confirma `PATCH .../trip` 200, toast “Viagem atualizada” e prioridade “Urgente”; abre Entregadores, vê o cartão do entregador e a nota “O sistema não registra peso (kg)”; abre Desempenho e vê “Volume diário” e “Disponibilidade da equipe”; zero erros de página (`pageerror`).
2. **Entregador (DRIVER):** cria motorista e entrega, atribui, faz login real com senha temporária, altera senha (`/api/auth/change-password` 200), acessa `/dispatch` com token do entregador, vê a própria entrega em rota e, ao abrir Desempenho, recebe 403 real do backend e vê “Sem permissão”; zero erros de página.

Observações de ambiente:

- O volume PostgreSQL E2E antigo (43h, de execução anterior) entrou em recuperação lenta/`unhealthy` no host; o ambiente **descartável** E2E foi recriado com `docker compose -f docker-compose.e2e.yml down -v` antes de subir a base limpa. Nenhum dado de produção/homologação real foi tocado; o banco E2E é temporário e isolado.
- O `/dispatch` foi validado em viewport padrão desktop headless; não houve validação manual em 360/390px, dispositivo físico, leitor de tela ou GPS real.

## Arquivos alterados/criados nesta entrega

Modificados (13):

- `backend/app/domain/events/event_bus.py`
- `backend/app/infrastructure/realtime/websocket.py`
- `backend/app/infrastructure/repositories/delivery_persistence_model.py`
- `backend/app/infrastructure/repositories/delivery_persistence_repository.py`
- `backend/app/presentation/api/logistics/delivery_ops.py`
- `backend/tests/test_realtime.py`
- `frontend/src/App.tsx`
- `frontend/src/components/layout/nav.tsx`
- `frontend/src/components/map/DriverMap.tsx`
- `frontend/src/lib/api/client.ts`
- `frontend/src/lib/api/hooks.ts`
- `frontend/src/lib/realtime.test.ts`
- `frontend/src/lib/realtime.ts`

Novos:

- `backend/app/application/dispatch/center_service.py`
- `backend/migrations/versions/a9d4e2f7c1b0_delivery_priority.py`
- `backend/tests/test_dispatch_center.py`
- `backend/tests/test_dispatch_homolog.py`
- `e2e/tests/dispatch.spec.ts`
- `frontend/src/features/dispatch/` (página, abas, hooks/format/types e `__tests__/DispatchPage.test.tsx`)
- `docs/reports/finalizacao-gasflow-2026/dispatch-fleet/` (10 relatórios)

## Git e preservação

- `HEAD` = `37ea792e59b89d7e1d869fd6b010cd586df899aa`; branch `main`; nenhum commit, push, merge, rebase, reset destrutivo ou `git clean` executado.
- `origin/freebuff/e5230337b778a35c8f9fb716` = `8301685228368439c0b98b9c915c9eb1faa71730` (Fleet, não mergeada).
- `origin/freebuff/4a3c215075575f74de1c4c68` = `b30b6f91cb4b9a05613e7e8e83e4cba6aa15cbce` (mobile, preservada, não mergeada).
- Alterações locais mantidas sem commit, incluindo o arquivo pré-existente não rastreado `docs/reports/gasflow-host-android-2026-12-11/exec-20261214-1616/lab-offline-after-sync.txt`, não tocado.
- Baseline e evidências de homologação em `C:\Users\mathe\AppData\Local\Temp\opencode\dispatch-homolog-20261216\`.

## Limites da evidência

- Sem validação manual humana em dispositivo/browser 360/390px, leitor de tela, GPS real ou auditoria Lighthouse/axe.
- Sem teste de carga/concorrência multiprocesso contra PostgreSQL de produção; a concorrência foi validada com threads/`Barrier` no repositório/API em SQLite de teste.
- Websocket: barramento/bridge validados em testes backend; o E2E não validou push ao vivo entre dois navegadores/reconexão.
- Migration validada em SQLite isolado (nova e legada) e em PostgreSQL 16 zerado via E2E; não aplicada em clone de produção nem com volume real de dados.
- A suíte completa backend mantém 13 falhas pré-existentes/ambientais em módulos fora do escopo, listadas acima.
