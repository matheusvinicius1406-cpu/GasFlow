# GasFlow — Relatório de Implementação (8 fases, ambiente local/isolado)

Data: 2026-12-23 · Branch: `main` · Checkpoint **local** (sem push/deploy).
Base: HEAD `ef728ef019c8aa5d77fa4a72c31e64bf0ccd5305`.

## Resumo por fase

| Fase | Escopo | Status |
|---|---|---|
| 0 | Baseline, testes, Ruff/Mypy | Concluída |
| 1 | RBAC: catálogo `inventory.conference` / `inventory.return_inspect`, remoção de herança `inventory.*` de papéis não-admin, seed + migration `f1a2b3c4d5e6` | Concluída (backend) |
| 2 | Override individual `user_permissions_override` (grant/revoke/list/histórico), revogação imediata (invalida cache), auditoria, bloqueio de auto-promoção/wildcard, UI Desktop de permissões individuais em `UsersPage` | Concluída |
| 3 | `inventory` como única autoridade de saldo; `Product.estoque` legado rejeitado em `PUT /products` e ignorado em update; `created_by` em todas as operações; ajuste preserva vazios; entrega/reversão de vazios só para GLP (não água); locks de linha | Concluída (backend) |
| 4 | Reserva na **confirmação** (não na criação), liberação no cancelamento pré-despacho, despacho registra trânsito (`in_transit_quantity`, movimento `DISPATCH`, reserva `DISPATCHED`), entrega finaliza trânsito sem duplicar baixa, `FAILED` devolve trânsito ao depósito e libera reserva órfã | Concluída (backend) |
| 5 | Conferência de abertura/fechamento (`stock_conferences`, `stock_conference_items`): rascunho, comparação registrado×físico×reservado×trânsito, divergência com motivo obrigatório, confirmação autorizada com movimento `CONFERENCE` auditado, bloqueio 409 se saldo mudou após coleta, idempotência | Concluída (backend + UI Desktop) |
| 6 | Devoluções `stock_returns` em `PENDING_INSPECTION` (`pending_inspection_quantity`, fora do vendável/catálogo), aprovação volta ao vendável, rejeição exige motivo/destinação e não volta, idempotência/409, permissão `inventory.return_inspect` | Concluída (backend + UI Desktop) |
| 7 | Regras comerciais: frete ≤4 km R$0 / >4 km R$5 fixo por pedido; água ≤2,8 km e remoção só da água em misto acima de 2,8 km com aviso/recálculo; rota real OSRM estrita sem fallback Haversine (falha bloqueia); `PREPAID` só PIX × `ON_DELIVERY` PIX/dinheiro/débito/crédito; parcelamento só crédito até 2x e água não parcela; preço recalculado no backend (tabela do produto, sem float); snapshot de condições no pedido (`payment_timing`, `installments`, `route_distance_km`); horário por dia da semana (`weekly_schedule`), fuso default `America/Belem`, lista inicial de 10 bairros; versão pública do catálogo para polling (`GET /public/catalog/version`) | Concluída parcialmente (ver pendências) |
| 8 | Testes, lint, mypy, build frontend, relatórios | Concluída parcialmente |

## Migrations aditivas (encadeadas)

- `f1a2b3c4d5e6` — RBAC individual de estoque.
- `a1b2c3d4e5f6` — `inventory.in_transit_quantity`.
- `a2b3c4d5e6f7` — `inventory.pending_inspection_quantity`, `stock_conferences`, `stock_conference_items`, `stock_returns`.
- `c4d5e6f7a8b9` — `orders.payment_timing`, `orders.installments`, `orders.route_distance_km`.

Todas têm `upgrade`/`downgrade`, usam `server_default`/checagem de existência, compatíveis SQLite/PostgreSQL. Nenhum backfill inventado.

Nota: o snapshot comercial foi renomeado de `c3d4e5f6a7b8` para `c4d5e6f7a8b9` porque `c3d4e5f6a7b8` já era usado pelo merge pré-existente `c3d4e5f6a7b8_merge_ai_and_cash_heads.py`, causando ciclo no Alembic. A revisão pré-existente foi preservada intacta.

## Testes e qualidade

- `pytest -q -m "not live"` (suíte completa backend): 3362 passed, 26 skipped, 1 falha antiga de expectativa `test_security` ajustada para a nova regra (estoque não herdado). Rodada final direcionada: **173 passed** cobrindo RBAC, comercial, público, entrega/estoque, conferência/devoluções e segurança.
- Novos testes: `test_rbac_individual_permissions.py` (7), `test_stock_conference_returns.py` (4), `test_commercial_rules.py` (22, inclui fronteiras 2.799/2.8/2.801/3.5/4/4.001/5 km, OSRM sem fallback, timing/pagamento, preços 120/125/130 e 65+65, remoção de água em misto, versão do catálogo).
- Ruff: `All checks passed!` (app + novos testes/migrations).
- Mypy: `Success: no issues found in 406 source files`.
- Frontend: `tsc -b` e `vite build` com sucesso; ESLint dos arquivos alterados sem erros.
- Migrations: `alembic heads` retorna head único `c4d5e6f7a8b9`; em SQLite descartável, `upgrade head` → `downgrade a2b3c4d5e6f7` → `upgrade head` concluíram com exit 0.

## Pendências / decisões que NÃO foram presumidas

1. Preço de cartão em débito vs crédito: implementado usando o mesmo `preco_cartao_1x` do produto (editável). Confirmar se débito deve ter preço próprio.
2. Parcelamento em compra mista P13+água: bloqueado apenas quando o pedido é só água; combinação mista com 2x permanece sujeita à definição comercial (hoje permitida para o total com preço de cartão do produto).
3. Transação com condições de pagamento distintas: não suportada (pedido único, um método/parcelamento).
4. Nomes dos funcionários autorizados: nenhum concedido; tudo negado por padrão.
5. Endereço/coordenadas do depósito: não presumido. `resolve_depot_coordinates` usa `COMMERCIAL_DEPOT_LAT/LNG` ou settings `commerce.depot_latitude/longitude`; enquanto ausente, o cálculo de rota/frete por distância não é aplicado (mantém taxa configurada legada) — ativar exige informar as coordenadas oficiais.
6. Grafia de Maracuera: usada a grafia do enunciado; lista inicial seedada no settings.
7. Pedido mínimo: continua configurável (não foi definido valor).
8. Limite máximo de distância do P13: acima de 4 km cobra R$5; não foi imposto teto máximo.
9. Destino físico de produto reprovado na inspeção: campo `destination` livre + motivo; não há integração com descarte/estoque de avariados.
10. Comportamento se roteamento indisponível: bloqueia o pedido (422) quando a regra de distância está ativa; sem fallback para linha reta.
11. `P45`: bloqueado para novas vendas via `commerce.blocked_product_terms` (default `P45`), histórico preservado.
12. Atualização automática do catálogo público: implementada via endpoint de versão para polling/reconexão. SSE/WebSocket dedicado ao catálogo público não foi adicionado (a infra WS existente exige autenticação); o site deve comparar `version` e recarregar.
13. UI Desktop: permissões individuais, métricas de inventário (físico/cheios/vazios/reservado/trânsito/inspeção/disponível) e página de Conferências & Devoluções implementadas. Tela dedicada de configurações comerciais (horários por dia/bairros/preços) não foi construída nesta rodada — settings continuam editáveis via API/`system_settings`.
14. PostgreSQL descartável para validar migrations/concorrência em PostgreSQL não foi executado nesta rodada (somente SQLite nos testes).
15. Homologação em produção permanece indisponível conforme auditoria (tenant vazio, sem dispositivo/WhatsApp/Agent).
