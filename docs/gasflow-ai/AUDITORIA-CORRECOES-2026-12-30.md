# GasFlow AI — Auditoria, Correções e Evidências (30/12/2026)

## A. Estado inicial verificado

- Repositório: `C:/Dev/GasFlow`, branch `main`.
- Base desta rodada: commit `2f04544 fix(ai): isolar sessoes, limpar pedidos e garantir idempotencia/aprovacao`,
  1 commit à frente de `origin/main` no início da rodada.
- Commit anterior: `c6b17c7 feat(ai): orquestrador de agentes e agente de atendimento comercial`.
- CI do commit `c6b17c7`: run `52589885208` (workflow `CI`) falhou no job
  `Backend (ruff + vulture + pytest)` por 2 erros de `mypy strict` (corrigidos em `2f04544`):
  1. `tool_handlers.py` — argumento `Any | None` em `_commercial_quote` (esperado `str`).
  2. `orchestrator.py` — atribuição `AgentSpec | None` para variável `AgentSpec`.
- A referência `#488` não existe como run da API do GitHub (`404`).

## B. Correções realizadas nesta rodada

### B1. Persistência de sessões entre workers/reinícios

- Causa raiz: `docker-compose.prod.yml` usa `uvicorn --workers ${BACKEND_WORKERS:-2}` e as sessões
  do orquestrador estavam em memória por processo; requisições em outro worker ou após reinício
  perdiam o carrinho/confirmação.
- Correção:
  - Modelo `AIAgentSessionModel` em `ai_agent_sessions`, com unicidade
    `(tenant_id, user_id, conversation_id)` e `state_json`.
  - Migração aditiva e reversível `b8e1f2a3c4d5_ai_agent_sessions.py`
    (`down_revision = f7a8b9c0d1e2`).
  - `AIOrchestrator` carrega/salva/apaga a sessão no banco quando há `session_factory`; o modo em
    memória permanece apenas para construção sem banco (testes unitários).
  - Sessão guarda também `payment_method`, `payment_timing` e `installments`.
- `get_session`/`clear_session` agora exigem `tenant_id` e `user_id`; a assinatura antiga sem escopo
  foi removida. Testes que chamavam sem escopo foram atualizados.

### B2. Idempotência durável e recuperação de reservas

- Causa raiz: falha de processo podia deixar `ai_tool_executions.status = in_progress` preso; e
  retentativa após timeout de ferramenta de risco podia repetir efeito externo.
- Correção em `tool_executor.py`:
  - Reserva `in_progress` mais antiga que `timeout_seconds + 60s` é marcada `abandoned` e liberada
    para retentativa, **exceto** quando já existe `AIActionModel` com mesmo tenant/idempotency_key em
    `EXECUTING/EXECUTED/FAILED`; nesse caso retorna `AI_EXECUTION_REQUIRES_RECONCILIATION`.
  - Timeout de ferramenta com risco ≥ 2 mantém a chave presa (`release_key=False`), evitando
    repetição automática do efeito.
- `AIActionApprovalService.propose` reutiliza proposta existente para mesma chave de idempotência em
  status ativo (`PENDING_APPROVAL/APPROVED/EXECUTING/EXECUTED`), sem duplicar aprovação pendente.
- Aprovação continua com transição atômica `APPROVED → EXECUTING` via `UPDATE ... WHERE status`.

### B3. Paridade de pagamento/parcelamento no orçamento da IA

- Causa raiz: a IA calculava orçamento só com preço padrão e não aceitava forma de pagamento; o
  pedido criado podia divergir do checkout oficial em preço por forma de pagamento, parcelas e taxa.
- Correção:
  - `IntentRouter` extrai `payment_method` (PIX/DINHEIRO/DEBITO/CREDITO), `payment_timing`
    (antecipado → `PREPAID`) e `installments` (1/2, “2x”, “duas vezes”).
  - `SalesAgent` mantém os campos na sessão, reenvia no orçamento e na criação, inclui no hash do
    orçamento e limpa no reset; códigos `PAYMENT_RULE_VIOLATION`, `WATER_DISTANCE_BLOCKED`,
    `LOCATION_REQUIRED`, `ROUTE_UNAVAILABLE` e `INVALID_LOCATION` são tratados como rejeição.
  - `_commercial_quote` reutiliza as funções oficiais de `app/application/commerce/rules.py`
    (`validate_payment_choice`, `payment_method_canonical`, `unit_price_for_payment`,
    `split_installments`), devolve `payment_method`, `payment_timing`, `installments` e
    `installments_amount`.
  - `create_sales_order` usa o preço unitário **já calculado no backend** (igual ao checkout
    público: `accept_item_price=True` com itens validados) e grava `payment_method`,
    `payment_timing` e `installments` no pedido.
- Sem tabela paralela de preços/pagamento; fonte única continua `commerce/rules.py`.

### B4. Privacidade: fatos mínimos ao provedor externo

- Causa raiz: `_render_with_llm` enviava `outcome.facts` completo ao LLM, incluindo nome do cliente,
  endereço, telefone e códigos internos; o regex do `privacy_guard` não cobre chaves JSON como
  `"cliente"`/`"endereco"`.
- Correção: `_minimize_facts` remove `cliente`, `endereco`, `customer_codigo`, `telefone`, `opcoes`
  e `protocolo` antes de serializar os fatos para o modelo. O backend continua com os dados
  completos para montar a resposta determinística e gravar o pedido.

## C. Segurança — evidência dos testes

- Sessões persistidas: tenant e usuário diferentes com o mesmo `conversation_id` recebem estados
  separados (`items`, `quote`, `customer_codigo`), inclusive após novo `AIOrchestrator`.
- Reinício: novo orquestrador com o mesmo `session_factory` recupera carrinho/confirmação; aprovação
  emitida antes do reinício é executada por instância nova.
- Ferramentas continuam tenant-scoped via `ToolRuntime`; idempotência não vaza execução de outro
  tenant (`AI_IDEMPOTENCY_CONFLICT`).
- Aprovação: tenant + usuário dono + ferramenta + hash dos argumentos + conversa + estado + prazo;
  teste concorrente com duas threads executa o handler uma única vez.
- Reserva abandonada: retentativa recupera a chave; se já há ação crítica iniciada/concluída, exige
  reconciliação e não reexecuta.
- Privacidade: teste confirma que nome, rua, telefone e código do cliente não aparecem nas mensagens
  enviadas ao provedor scriptado; apenas totais/itens/estágio.
- Nenhum provedor novo integrado; nenhuma chamada externa nos testes; `PolicyGate` de custo zero
  intacto.

## D. Provedores gratuitos

Ver `docs/gasflow-ai/PROVEDORES-GRATUITOS-2026-12-30.md`. Nenhum provedor novo foi integrado.
Tentativa de revalidação online nesta data falhou (ferramentas de busca/leitura web indisponíveis);
limites e termos oficiais permanecem **não revalidados** e os provedores condicionais continuam
bloqueados por padrão.

## E. Testes e comandos executados

| Verificação | Comando | Resultado |
|---|---|---|
| mypy strict | `backend/.venv-ci/Scripts/python.exe -m mypy app` | 0 erros em 423 arquivos |
| Ruff (IA + testes + migração) | `python -m ruff check app/application/ai app/infrastructure/ai app/presentation/api/ai.py tests/test_ai_isolation_and_orders.py tests/test_ai_orchestrator_sales.py migrations/versions/b8e1f2a3c4d5_ai_agent_sessions.py` | All checks passed |
| Vulture | `python -m vulture app --min-confidence 80` | zero findings |
| Testes de IA + alinhamento de schema | `pytest tests/test_ai*.py tests/test_migrations_schema_alignment.py -q` | 345 passed |
| Suíte completa do backend | `pytest tests/ -q` | 3580 passed, 41 skipped, 3 warnings (0:15:36) |
| Migração up/down/up | `alembic upgrade head` → `downgrade f7a8b9c0d1e2` → `upgrade head` em SQLite temporário | tabela some no downgrade e volta no upgrade |

Observação: na primeira execução da suíte completa, o único erro foi
`test_p45_retirement.py::test_alembic_upgrade_retires_p45_and_downgrade_restores`, que fixava o
head antigo `f7a8b9c0d1e2`. O teste passou a comparar com o head atual do script Alembic; a suíte
completa foi repetida do zero com 3580 passed.

## F. Limitações e pendências

- Retenção/limpeza automática de `ai_agent_sessions` antigas não foi implementada nesta rodada;
  a tabela cresce por conversa e deve receber política de expurgo (ex.: job/TTL) antes de volume alto.
- Sessão persistida contém dados do orçamento (incluindo nome/endereço do cliente) no banco do
  tenant; o acesso é isolado por tenant/usuário, mas o expurgo e a política de retenção precisam
  ser definidos.
- Fatos enviados ao LLM foram minimizados, mas o texto bruto da última mensagem do usuário ainda
  passa pelo `privacy_guard` (regex) e pode conter PII digitada pelo próprio cliente.
- Aprovação humana continua via `POST /ai/actions/{id}/approve` (sem aprovação pelo próprio modelo).
- Finalização de pedido `EXECUTED`/`FAILED` após falha de ferramenta de risco continua dependendo
  de reconciliação; não há rotina automática de varredura de ações presas em `EXECUTING`.
- Fluxo de WhatsApp/agente não foi alterado nesta rodada; herda isolamento e persistência do
  orquestrador quando usa o mesmo `session_factory`.
- Termos/limites oficiais dos provedores gratuitos não foram revalidados online nesta data.
- Alterações de produção: nenhuma. Migração é aditiva e reversível, ainda não aplicada em produção.
