# GasFlow — Matriz de Aceite (verificação local)

| Requisito | Evidência | Status |
|---|---|---|
| RBAC individual; estoque negado por padrão | `tests/test_rbac_individual_permissions.py`, `tests/test_security.py` | PASS |
| Revogação imediata e auditoria | `test_override_grant_and_immediate_revocation`, histórico/auditoria em `admin.py` | PASS |
| `Product.estoque` não altera saldo | bloqueio 422 em `PUT /products` + `UpdateProductUseCase` ignora; `created_by` em operações | PASS |
| Reserva na confirmação, cancelamento pré-despacho | `test_pedido_reserva_estoque_na_confirmacao`, `test_confirmacao_impede_venda_dupla_do_disponivel` | PASS |
| Despacho → trânsito → entrega sem duplicar | `test_order_delivery_integration.py`, `test_delivery_debit.py` | PASS |
| `FAILED` devolve trânsito e libera reserva | `_apply_delivery_stock_effect` + testes integração | PASS |
| Conferência com divergência justificada e auditoria | `tests/test_stock_conference_returns.py` (4) | PASS |
| Devolução `PENDING_INSPECTION` nunca vendável; aprovação/rejeição | `tests/test_stock_conference_returns.py` | PASS |
| Frete ≤4 km R$0; >4 km R$5 por pedido | `test_delivery_fee_boundaries`, `test_public_order_above_4km_charges_fixed_fee_per_order` | PASS |
| Água ≤2,8 km; misto >2,8 remove só água com aviso/recálculo | `test_water_allowed_boundaries`, `test_mixed_order_above_water_limit_removes_only_water`, teste API | PASS |
| Rota real sem fallback; indisponibilidade bloqueia | `test_street_route_is_real_osrm_without_fallback`, `test_public_order_route_unavailable_blocks` | PASS (ativo quando coordenadas do depósito configuradas) |
| `PREPAID` só PIX; `ON_DELIVERY` métodos válidos | `test_payment_timing_rules`, testes API | PASS |
| Preços 120/125/130 (65+65), água 10/12 sem 2x, snapshot | `test_price_table_and_installments`, `test_public_order_card_2x_snapshots_total_and_installments` | PASS |
| Horário por dia + fuso `America/Belem` | `CommercialConfig.weekly_schedule`, seed `commerce.weekly_schedule`, `timezone` default | PASS (configurável; sem UI dedicada) |
| Bairros iniciais (10) editáveis | seed `commerce.delivery_neighborhoods` | PASS |
| Catálogo público: disponível/indisponível, sem dados internos, versão para polling | `test_public_catalog_remains_public`, `test_public_catalog_version_changes_after_commit` | PASS (SSE/WS público não implementado) |
| Migrations aditivas com upgrade/downgrade | `f1a2b3c4d5e6`, `a1b2c3d4e5f6`, `a2b3c4d5e6f7`, `c4d5e6f7a8b9` | PASS (SQLite: `alembic upgrade head`, `downgrade a2b3c4d5e6f7` e re-`upgrade head` em banco descartável; PostgreSQL descartável não executado) |
| Ruff / Mypy / frontend build | `ruff check` ok; `mypy app` 406 arquivos ok; `tsc -b` + `vite build` ok | PASS |
| Sem commit/push/deploy; política IA custo zero preservada | nenhum commit/push; `AI_ZERO_COST_ONLY` intocado | PASS |

Pendências comerciais abertas listadas em `GASFLOW_IMPLEMENTATION_REPORT.md` (não presumidas).
