# GasFlow — Homologação PostgreSQL (ambiente descartável)

Data: 2026-12-24 · Branch `main` · Checkpoint de origem `bd961f952ce976b74f5d7f0456e8703d625d1459`.
Nenhum serviço de produção foi tocado (push, deploy, migrations em produção e banco real fora do escopo).

## Ambiente isolado

| Item | Valor |
|---|---|
| Imagem | `postgres:16-alpine` |
| Container | `gasflow-pg-homolog` (removido ao final, sem volume persistente) |
| Armazenamento | `--tmpfs /var/lib/postgresql/data` (descartável) |
| Porta | `127.0.0.1:55432:5432` (dedicada, separada da operação) |
| Banco / usuário | `gasflow_test` / `gasflow_test` (credenciais só de teste) |
| Segundos bancos | `gasflow_prev` (upgrade a partir de schema anterior) |
| Variável do app | `DATABASE_URL=postgresql+psycopg2://gasflow_test:gasflow_test_pw@127.0.0.1:55432/gasflow_test` |

Somente dados sintéticos foram usados (tenants `pg_*` e produtos únicos por teste).

## Alembic

Comandos executados em `backend/` (com `DATABASE_URL` apontando para o container de teste):

```
python -m alembic heads
python -m alembic history
python -m alembic upgrade head          # banco vazio
python -m alembic downgrade a2b3c4d5e6f7
python -m alembic upgrade head
python -m alembic upgrade d7f3b5a9c1e2  # banco novo gasflow_prev
python -m alembic upgrade head
```

Resultados:

- `alembic heads`: **uma única head**: `c4d5e6f7a8b9 (head)`.
- Cadeia final: `f1a2b3c4d5e6` → `a1b2c3d4e5f6` → `a2b3c4d5e6f7` → `c4d5e6f7a8b9`.
- `c3d4e5f6a7b8_merge_ai_and_cash_heads.py` preservada intacta (mergepoint do histórico).
- Upgrade de banco vazio até head: exit 0.
- Upgrade a partir do schema anterior (`d7f3b5a9c1e2`) até head: exit 0.
- Downgrade para `a2b3c4d5e6f7` e novo upgrade até head: exit 0.
- Verificação no catálogo do PostgreSQL:
  - `inventory.in_transit_quantity`, `inventory.pending_inspection_quantity` presentes;
  - `stock_conferences`, `stock_conference_items`, `stock_returns` presentes;
  - `orders.payment_timing`, `orders.installments`, `orders.route_distance_km` presentes;
  - `alembic_version.version_num = c4d5e6f7a8b9`.

## Concorrência e transações reais (PostgreSQL)

Comando:

```
GASFLOW_PG_TEST_URL="postgresql+psycopg2://gasflow_test:gasflow_test_pw@127.0.0.1:55432/gasflow_test" \
  python -m pytest tests_postgres -q
```

Resultado: **10 passed** (`tests_postgres/test_postgres_concurrency.py`).

| Cenário | Teste | Resultado |
|---|---|---|
| Duas reservas disputando a última unidade | `test_duas_reservas_disputando_ultima_unidade` | 1 sucesso, 1 erro; reserva e saldo consistentes |
| Dois abastecimentos simultâneos | `test_dois_abastecimentos_simultaneos_somam_sem_perda` | soma exata, 2 movimentos ENTRY |
| Ajuste de estoque durante reserva | `test_ajuste_durante_reserva_mantem_invariante` | ajuste abaixo do reservado recusado; `quantity >= reserved` |
| Despacho concorrente do mesmo pedido | `test_despacho_concorrente_nao_duplica_transito` | 1 DISPATCH, trânsito único |
| Conclusão de entrega repetida | `test_conclusao_repetida_finaliza_transito_uma_vez` | 1 SALE, trânsito zerado, vazios creditados 1x |
| Devolução/retorno físico duplicado | `test_retorno_fisico_duplicado_nao_duplica_pendencia` | 1 sucesso, 1 erro (409); 1 linha `stock_returns` |
| Aprovação e rejeição concorrentes | `test_aprovacao_e_rejeicao_concorrentes_decidem_uma_so` | 1 vence, 1 erro (409); 1 movimento de inspeção |
| Rollback após falha de transação | `test_rollback_apos_falha_de_transacao_no_despacho` | nenhum DISPATCH parcial; saldo intacto |
| Conferência × abastecimento simultâneos | `test_conferencia_e_abastecimento_simultaneos_sem_perda` | conferência aplica (14) ou bloqueia 409 (15); sem perda |
| Falha pós-despacho no PostgreSQL | `test_falha_pos_despacho_persiste_transito_sem_vendavel` | FAILED mantém trânsito; retorno físico vai para inspeção |

Locks usados: `SELECT ... FOR UPDATE` na linha de inventário (conferência,
inspeção, abastecimento/ajuste) e na linha da entrega/devolução (retorno
físico, inspeção), UPDATE condicional com guarda (`quantity >= :qty`,
`reserved_quantity >= :qty`, `in_transit_quantity >= :qty`,
`pending_inspection_quantity >= :qty`) e constraints únicas de movimento.

## Como reproduzir

```bash
MSYS_NO_PATHCONV=1 docker run -d --name gasflow-pg-homolog \
  --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_USER=gasflow_test -e POSTGRES_PASSWORD=gasflow_test_pw \
  -e POSTGRES_DB=gasflow_test -p 127.0.0.1:55432:5432 postgres:16-alpine

cd backend
export DATABASE_URL="postgresql+psycopg2://gasflow_test:gasflow_test_pw@127.0.0.1:55432/gasflow_test"
python -m alembic heads
python -m alembic upgrade head
python -m alembic downgrade a2b3c4d5e6f7
python -m alembic upgrade head

export GASFLOW_PG_TEST_URL="$DATABASE_URL"
python -m pytest tests_postgres -q

docker rm -f gasflow-pg-homolog
```

Sem `GASFLOW_PG_TEST_URL` o módulo `tests_postgres` é ignorado na suíte padrão
(aparece como skipped), sem tocar nenhum banco.
