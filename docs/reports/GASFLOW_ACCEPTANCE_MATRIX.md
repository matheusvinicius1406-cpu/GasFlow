# GasFlow — Matriz de Aceite (homologação em ambiente isolado)

Data: 2026-12-24 · Branch `main` · Checkpoint `bd961f9`.
Legenda: **IT** Implementado e testado (SQLite/isolado); **IH** Implementado e
homologado no PostgreSQL descartável; **IN** Implementado, mas não homologado;
**AP** API funcional, interface pendente; **BD** Bloqueado por decisão
comercial; **BI** Bloqueado por infraestrutura; **NI** Não implementado.

| Requisito | Evidência reproduzível | Status |
|---|---|---|
| RBAC individual; estoque negado por padrão; revogação imediata | `tests/test_rbac_individual_permissions.py`, `tests/test_security.py`, `tests/test_stock_conference_returns.py` | IT |
| Admin consulta/administra tudo; abastecimento exclusivo do admin | `tests/test_commercial_settings_api.py` (401/403/200), `require_admin` em `/inventory/{codigo}/entries` | IT |
| `Product.estoque` não altera saldo; `created_by` nas operações | `PUT /products` bloqueia 422; `UpdateProductUseCase`; movimentos com `created_by` | IT |
| FAILED antes do despacho: só libera reserva, sem trânsito | `test_falha_antes_do_despacho_libera_reserva_sem_transito` | IT |
| FAILED pós-despacho mantém trânsito, não vende, não libera reserva | `test_falha_pos_despacho_mantem_transito_e_nao_vendavel` + teste PostgreSQL | IH |
| Retorno físico parcial: trânsito → pendência de inspeção (409 em excesso/duplicado) | `test_retorno_fisico_parcial_e_inspecao_aprovada_rejeitada`, `test_retorno_fisico_duplicado_nao_duplica_pendencia` (PG) | IH |
| Pendência de inspeção indisponível para venda | `pending_inspection_quantity` fora de `available_quantity`; catálogo público | IT |
| Aprovação por admin e por funcionário autorizado; 403 sem permissão | `test_aprovacao_exige_permissao_individual`, `test_retorno_fisico_...` | IT |
| Aprovação × rejeição concorrentes decidem uma só | `test_aprovacao_e_rejeicao_concorrentes_decidem_uma_so` (PG) | IH |
| Rejeição exige motivo/destinação e não volta ao vendável | `test_return_pending_inspection_never_sellable_then_approved_or_rejected` | IT |
| Evento duplicado / repetição de inspeção / versão antiga | `test_evento_failed_duplicado_nao_altera_saldo`, inspeção idempotente + 409 | IT |
| Rollback transacional em falha de estoque | `test_falha_de_estoque_na_entrega_faz_rollback_transacional`, `test_rollback_apos_falha_de_transacao_no_despacho` (PG) | IH |
| Reservas concorrentes pela última unidade | `test_duas_reservas_disputando_ultima_unidade` (PG) | IH |
| Abastecimentos simultâneos sem perda | `test_dois_abastecimentos_simultaneos_somam_sem_perda` (PG) | IH |
| Ajuste × reserva, despacho concorrente, entrega repetida, conferência × abastecimento | `tests_postgres/test_postgres_concurrency.py` | IH |
| `alembic heads` única head; upgrade vazio/do schema anterior; downgrade/re-upgrade | `GASFLOW_POSTGRES_HOMOLOGATION.md` | IH |
| Conferência abertura/fechamento, divergência justificada, 409 se saldo mudou | `tests/test_stock_conference_returns.py` | IT |
| Frete ≤4 km R$ 0; >4 km R$ 5; água ≤2,8 km; misto remove só água | `tests/test_commercial_rules.py`, `tests/test_public_orders.py` | IT |
| OSRM estrito sem fallback; indisponibilidade bloqueia | `test_street_route_is_real_osrm_without_fallback`, `test_public_order_route_unavailable_blocks` | IT |
| Preços 120/125/130 (65+65), água 10/12 sem 2x, snapshot, sem float | `tests/test_commercial_rules.py` | IT |
| Pagamentos: antecipado só PIX; na entrega PIX/dinheiro/débito/crédito | `test_payment_timing_rules` | IT |
| Horários por dia + fuso `America/Belem`; bairros iniciais (10) | `config.py`, seeds, `test_commercial_rules.py` | IT |
| Configurações comerciais pelo Desktop (8 subseções, admin-only, validação, persistência, histórico) | `tests/test_commercial_settings_api.py` (9), `CommercialSettingsPage.test.tsx` (4), `tsc`/`eslint`/`vite build` | IT |
| `ordering_enabled` não alterado automaticamente | `test_ordering_enabled_cannot_be_changed_by_commercial_api` | IT |
| Catálogo sincronizado (versão muda após preço/estoque; página consulta polling) | `test_price_edit_and_stock_bump_catalog_version_and_public_catalog`, `test_public_catalog_version_changes_after_commit` | IT |
| Catálogo sem dados internos (só disponível/indisponível) | `tests/test_public_catalog.py` | IT |
| Homologação visual no Electron real (17 rotinas) | não executada (sem janela interativa nesta rodada) | IN |
| E2E integral da jornada (seção 13) em Electron + PostgreSQL descartável | cobertura isolada das peças; jornada única não executada | IN |
| Coordenadas oficiais do depósito | campo configurável pelo admin; valor oficial não fornecido | BD |
| Pedido mínimo | `commerce.minimum_order = null` | BD |
| Distância máxima do P13 | não definida | BD |
| Preço débito × crédito | pendente; 1x compartilhado | BD |
| Parcelamento em compra mista | pendente | BD |
| Destinação de reprovado na inspeção | texto livre | BD |
| Funcionários autorizados reais | nenhum concedido (correto) | BD (operacional) |
| Grafia definitiva de Maracuera | mantida a grafia atual, editável | BD |
| WhatsApp real / Agent / credenciais de produção | fora de escopo; produção intocada | BI |
| Suíte completa sem falha inexplicada | 3455 passed, 27 skipped, 15 deselected, 0 failed | IT |
| Ruff / Mypy / builds / desktop tests | Ruff ok; Mypy 407 ok; Vite ok; desktop 200 ok | IT |
