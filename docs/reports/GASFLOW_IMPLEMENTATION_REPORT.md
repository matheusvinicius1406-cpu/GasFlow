# GasFlow — Relatório de Implementação (8 fases + fechamento P0)

Data original: 2026-12-23 · Atualizado: 2026-12-24 · Branch: `main`
Checkpoint de referência: `bd961f952ce976b74f5d7f0456e8703d625d1459`
(sem push, sem deploy).

## Resumo por fase

| Fase | Escopo | Status |
|---|---|---|
| 0 | Baseline, testes, Ruff/Mypy | Concluída |
| 1 | RBAC: catálogo `inventory.conference` / `inventory.return_inspect`, remoção de herança `inventory.*` de papéis não-admin, seed + migration `f1a2b3c4d5e6` | Concluída |
| 2 | Override individual `user_permissions_override`, revogação imediata, auditoria, bloqueio de auto-promoção/wildcard, UI de permissões | Concluída |
| 3 | `inventory` como única autoridade de saldo; `Product.estoque` legado rejeitado em `PUT /products`; `created_by`; locks | Concluída |
| 4 | Reserva na confirmação, despacho → trânsito → entrega; **correção P0 do FAILED** (ver abaixo) | Concluída e corrigida em 2026-12-24 |
| 5 | Conferências de abertura/fechamento com divergência justificada, 409 se saldo mudou, auditoria | Concluída |
| 6 | Devoluções `PENDING_INSPECTION` fora do vendável; retorno físico de trânsito → inspeção; aprovação/rejeição | Concluída e ampliada em 2026-12-24 |
| 7 | Regras comerciais (frete, água, OSRM estrito, pagamentos, preços, horários, bairros, versão do catálogo) | Concluída (backend) |
| 8 | Testes, lint, mypy, build frontend/desktop, PostgreSQL descartável, relatórios | Concluída em ambiente isolado |

## Correção P0 — FAILED, retorno físico e inspeção (2026-12-24)

Regra anterior (incorreta): `FAILED` devolvia `in_transit_quantity` direto
para `quantity` (vendável) e liberava a reserva imediatamente.

Comportamento novo:

- **Falha antes do despacho**: nenhuma quantidade saiu do depósito; só libera
  a reserva (`release_order_reservations`). Nenhum trânsito é criado.
- **Falha depois do despacho**: `_apply_delivery_stock_effect` mantém a
  quantidade em `in_transit_quantity` e a reserva `DISPATCHED`. Nada vai para
  o vendável. O mesmo vale para cancelamento pós-despacho antes da entrega.
- **Retorno físico**: `POST /inventory/returns` com `delivery_id` (entrega
  `FAILED` ou `CANCELLED`) move `in_transit_quantity` →
  `pending_inspection_quantity`, encerra a reserva `DISPATCHED` e grava
  `RETURN_PENDING` com `created_by`. Retorno parcial é aceito; retorno que
  excede o despachado é 409; duplicado concorrente é serializado por
  `SELECT ... FOR UPDATE` na entrega. Sem `delivery_id`, mantém a devolução
  manual para inspeção.
- **Inspeção**: `POST /inventory/returns/{id}/inspect` com `APPROVED` devolve
  ao vendável (`quantity`/`quantity_full`); `REJECTED` exige motivo e grava
  destinação sem recolocar no vendável. A linha da devolução e o inventário
  são travados (`FOR UPDATE`), updates têm guarda
  `pending_inspection_quantity >= :qty`; repetição é idempotente e decisão
  oposta é 409.
- `pending_inspection_quantity` continua fora de `available_quantity`
  (`quantity - reserved_quantity`) e do catálogo público.

Arquivos: `app/infrastructure/repositories/delivery_persistence_repository.py`,
`app/presentation/api/catalog/stock_control.py`.

Testes novos: `tests/test_failed_return_inspection_flow.py` (falha pré/pós
despacho, trânsito preservado, retorno parcial, duplicado, inspeção
aprovada/rejeitada, permissão individual, revogação, entrega não-FAILED,
retorno sem despacho, rollout/versão antiga).

## Configurações comerciais no Desktop (2026-12-24)

Backend (`app/presentation/api/core/commercial_settings.py`, registrado em
`app/main.py`), todas as rotas com `require_admin` (funcionário 403, anônimo 401):

- `GET /settings/commercial` — produtos (preço normal, cartão 1x/2x,
  bloqueado ex. P45), horários por dia + fuso, bairros, regras de entrega
  (4 km/2,8 km/R$ 5), pagamentos e métodos ativos, política de cancelamento,
  origem de roteamento, status do recebimento e decisões pendentes.
- `PUT /settings/commercial` — valida horários HH:MM e dias 0–6, bairros
  (dedupe/trim, não vazio, preserva "Maracuera"), fuso via `ZoneInfo`,
  coordenadas de depósito em par e faixa válida, `clear_depot`. Grava auditoria
  `COMMERCIAL_CONFIG_UPDATED` (ator, antes/depois). Rejeita campos extras
  (não altera `ordering_enabled`).
- `PUT /settings/commercial/products/{codigo}` — edita preços com validação
  (preço > 0; cartão habilitado exige 1x > 0; 2x ≥ 1x) e audita
  `COMMERCIAL_PRODUCT_UPDATED`.
- `GET /settings/commercial/history` — histórico auditado.

Frontend: `frontend/src/features/settings/CommercialSettingsPage.tsx` na rota
`/app/settings/commercial` e menu **Configurações → Configurações comerciais**,
com 8 subseções, confirmação, cancelar, mensagens de erro/sucesso e pendências
explícitas. Testes: `CommercialSettingsPage.test.tsx` (4).

Catálogo: preço/estoque alterados mudam `GET /public/catalog/version` e o
catálogo público reflete o novo preço/disponibilidade (teste
`test_price_edit_and_stock_bump_catalog_version_and_public_catalog`).

## Migrations (inalteradas nesta rodada, validadas em PostgreSQL)

- `f1a2b3c4d5e6` — RBAC individual de estoque.
- `a1b2c3d4e5f6` — `inventory.in_transit_quantity`.
- `a2b3c4d5e6f7` — `pending_inspection_quantity`, `stock_conferences`,
  `stock_conference_items`, `stock_returns`.
- `c4d5e6f7a8b9` — `orders.payment_timing`, `installments`,
  `route_distance_km`.
- `c3d4e5f6a7b8_merge_ai_and_cash_heads.py` preservada.

Detalhes em `GASFLOW_POSTGRES_HOMOLOGATION.md` (head única
`c4d5e6f7a8b9`, upgrade de vazio e do schema anterior, downgrade e
re-upgrade).

## Testes e qualidade (2026-12-24)

| Verificação | Comando | Resultado |
|---|---|---|
| Suíte backend completa | `python -m pytest -q -m "not live"` | **3455 passed, 27 skipped, 15 deselected, 0 failed** (913,23 s) |
| Testes P0 do fluxo FAILED/retorno/inspeção | `pytest tests/test_failed_return_inspection_flow.py tests/test_stock_conference_returns.py tests/test_order_delivery_integration.py` | 19 passed |
| API de configurações comerciais | `pytest tests/test_commercial_settings_api.py` | 9 passed |
| PostgreSQL descartável (concorrência) | `GASFLOW_PG_TEST_URL=... pytest tests_postgres -q` | 10 passed |
| Ruff | `ruff check app tests tests_postgres` | All checks passed |
| Mypy | `mypy app` | Success: no issues found in 407 source files |
| Frontend TS | `npx tsc -b` | exit 0 |
| Frontend ESLint (alterados) | `npx eslint src/features/settings/CommercialSettingsPage.tsx ...` | exit 0 |
| Vite build | `npx vite build` | exit 0 |
| Testes frontend (settings + sidebar) | `npx vitest run src/features/settings src/components/layout/MobileSidebar.test.tsx` | 35 passed |
| Desktop Electron (testes) | `cd desktop && npm test` | 200 passed |
| Desktop build | `cd desktop && npm run build` | exit 0 |

Correções de isolamento de testes (sem enfraquecer asserções):
`test_commercial_rules` passou a remover os métodos de pagamento criados;
`test_commercial_settings_api` restaura as chaves de settings ao fim;
`test_failed_return_inspection_flow` usa código de pedido de 6 dígitos;
`test_purchase_notes` usa o próprio código criado em vez do primeiro inventário
do banco compartilhado.

## Pendências / decisões não presumidas

Ver `GASFLOW_PENDING_DECISIONS.md` (8 decisões comerciais) e
`GASFLOW_DESKTOP_AUDIT.md` (homologação visual do Electron e E2E integral não
executados). Produção intocada: sem push/deploy/migration em produção.
