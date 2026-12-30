# GasFlow AI — Auditoria, Correções e Evidências (30/12/2026)

## A. Estado inicial verificado

- Repositório: `C:/Dev/GasFlow`, branch `main`, sincronizada com `origin/main` no momento da leitura.
- Commit inicial (HEAD): `c6b17c7 feat(ai): orquestrador de agentes e agente de atendimento comercial`.
- `git status`: limpo, sem alterações locais pendentes.
- CI: run `52589885208` (GitHub Actions, workflow `CI`) para o commit `c6b17c7` = **failure** no job
  `Backend (ruff + vulture + pytest)`.
  - O identificador `#488` citado na auditoria não existe como run da API do GitHub (`404`); o run
    que corresponde ao commit `c6b17c7` é `52589885208`.
  - Log da falha: `mypy strict` com exatamente 2 erros:
    1. `app/application/ai/tool_handlers.py:914` — `Argument 2 to "_commercial_quote" has incompatible type "Any | None"; expected "str"`.
    2. `app/application/ai/orchestrator/orchestrator.py:244` — `Incompatible types in assignment (expression has type "AgentSpec | None", variable has type "AgentSpec")`.
- Testes de IA anteriores à mudança: `tests/test_ai*.py` = 332 passed.
- Demais workflows do commit: `E2E` e `Build & Push Images` = success.

## B. Problemas corrigidos

### B1. mypy strict da CI #488 (run 52589885208)

- Causa raiz: dois erros de tipagem reais no código novo do orquestrador/ferramentas.
- Correção:
  - `tool_handlers.prepare_sales_quote`: valida `customer_codigo` com `_ensure` e converte para `str`
    antes de chamar `_commercial_quote`.
  - `orchestrator.handle`: anota `agent_spec: Optional[AgentSpec]` antes do ramo `if agent_name`.
- Resultado local: `python -m mypy app` → `Success: no issues found in 423 source files`.
- Sem `type: ignore` novo, sem afrouxar `mypy.ini`, sem excluir módulos.

### B2. Isolamento de sessões do orquestrador

- Causa raiz: `AIOrchestrator._sessions` armazenava sessões em um dict global com chave apenas
  `conversation_id`. Dois tenants (ou dois usuários) com o mesmo `conversation_id` compartilhavam
  cliente, itens, orçamento e aprovação pendente.
- Correção (`orchestrator.py`):
  - Chave de sessão passou a ser `(tenant_id, user_id, conversation_id)`, derivada da identidade
    autenticada (`ToolIdentity`), nunca do corpo da requisição.
  - `get_session`/`clear_session` aceitam `tenant_id`/`user_id`; a forma antiga permanece compatível
    apenas para leitura de uma sessão única pelo `conversation_id`.
  - Limite de sessões e eviction preservados.
- Testes: `test_sessions_are_isolated_between_tenants_with_same_conversation_id`,
  `test_sessions_are_isolated_between_users_of_same_tenant`.

### B3. Acúmulo de produtos entre pedidos

- Causa raiz: `SalesAgent._clear_pending` limpava apenas orçamento/aprovação. `session["items"]`
  permanecia com os produtos do pedido anterior e era mesclado no próximo orçamento da mesma sessão.
- Correção (`sales_agent.py`):
  - `_clear_pending` limpa quote, confirmação, aprovação, idempotência e assinatura do orçamento.
  - Novo `_reset_order` limpa também `items` e `address`, usado quando o pedido é criado, quando é
    duplicado (idempotência) e quando o usuário cancela.
  - `_quote_flow` invalida o orçamento anterior no início; um novo turno não pode confirmar orçamento
    velho.
  - Continuação explícita no mesmo pedido pendente preserva itens e aplica mudança de quantidade,
    adição e remoção explícita (`remove_items` extraído pelo `IntentRouter`).
- Testes: dois pedidos independentes na mesma sessão, repetição do mesmo pedido após conclusão,
  adição explícita sem duplicar, alteração de quantidade, remoção, cancelar e recomeçar.

### B4. Preço e regras de entrega no backend

- `prepare_sales_quote`/`create_sales_order` usam apenas `product.preco` do banco; campos de preço
  enviados pelo chamador são rejeitados pelo schema (`additionalProperties: false`).
- `_commercial_quote` passou a aplicar as mesmas regras do pedido público:
  - loja aberta no horário configurado;
  - distância real por ruas (OSRM) quando depósito e cliente têm coordenadas;
  - água bloqueada acima de 2,8 km (pedido misto remove apenas a água);
  - taxa por distância (até 4 km R$ 0; acima R$ 5);
  - fallback para a taxa configurada somente quando não há coordenadas de depósito.
- Teste: `test_caller_supplied_price_fields_are_rejected` (e os testes existentes de preço falso do
  modelo continuam passando).

### B5. Idempotência e replay de aprovação

- Causa raiz 1: a consulta de idempotência não filtrava tenant e a chave de pedido era derivada só
  do conteúdo (mesma conversa + mesmos itens = mesma chave para sempre, bloqueando um novo pedido
  legítimo; e colisão entre tenants).
- Correção:
  - `_idempotency_key` inclui tenant e um nonce único por orçamento. Repetir a mesma mensagem de
    orçamento preserva a chave; um pedido concluído e recomeçado gera nova chave.
  - `AIToolExecutor` reserva a chave atomicamente antes de executar (`status="in_progress"`) usando a
    restrição `UNIQUE` já existente em `ai_tool_executions`. Requisições concorrentes/repetidas
    recebem `duplicate`.
  - Falha/timeout/rejeição liberam a chave para retentativa legítima; execução com sucesso mantém.
  - Consulta por chave agora filtra `tenant_id`.
- Causa raiz 2: aprovação podia ser validada sem vínculo com a conversa e sem consumo atômico.
- Correção (`action_service.py`, `tool_executor.py`):
  - `validate_for_execution` verifica `conversation_id` da proposta quando presente
    (`ACTION_CONVERSATION_MISMATCH`).
  - Transição atômica `APPROVED → EXECUTING` via `UPDATE ... WHERE status='APPROVED'`; replay ou
    execução concorrente falha com `ACTION_NOT_APPROVED`.
- Testes: retentativa após falha, chave por tenant, aprovação vinculada à conversa, replay bloqueado,
  aprovação por usuário sem permissão negada.

## C. Segurança — evidência dos testes

- Sessões: tenant diferente e usuário diferente com o mesmo `conversation_id` recebem estados
  separados (`items`, `quote`, `customer_codigo`).
- Ferramentas continuam tenant-scoped via `ToolRuntime`; a chave de idempotência não vaza execução
  de outro tenant (`AI_IDEMPOTENCY_CONFLICT`).
- Aprovação: tenant + usuário dono + ferramenta + hash dos argumentos + conversa + estado + prazo.
  Aprovador sem permissão recebe `ACTION_APPROVER_NOT_ALLOWED`; ação aprovada executa uma única vez.
- Privacidade/custo: nenhum provedor novo foi integrado; nenhuma chamada externa foi feita nos
  testes; `PolicyGate` de custo zero permanece intacto.

## D. Provedores gratuitos

Ver `docs/gasflow-ai/PROVEDORES-GRATUITOS-2026-12-30.md`.

## E. Testes e comandos executados

| Verificação | Comando | Resultado |
|---|---|---|
| mypy strict | `backend/.venv-ci/Scripts/python.exe -m mypy app` | 0 erros em 423 arquivos |
| Ruff (IA + teste novo) | `python -m ruff check app/application/ai app/presentation/api/ai.py tests/test_ai_isolation_and_orders.py` | All checks passed |
| Vulture | `python -m vulture app --min-confidence 80` | zero findings |
| Testes focados IA (novos + orquestrador + tools + segurança) | `pytest tests/test_ai_isolation_and_orders.py tests/test_ai_orchestrator_sales.py tests/test_ai_tools_phase2.py tests/test_ai_security_fixes.py tests/test_ai_operational_boundaries.py -q` | 84 passed |
| Suíte de IA completa | `pytest tests/test_ai*.py -q` | 332 passed |

Observação: a suíte completa do backend e a CI remota não foram executadas nesta entrega; a CI será
reavaliada no push do commit.

## F. Limitações e pendências

- Sessões do orquestrador continuam em memória do processo (limite 500), agora isoladas por tenant e
  usuário. Reinício do processo perde o estado; persistência em banco não foi feita para não alterar
  o modelo de dados nesta rodada.
- Aprovação humana continua via `POST /ai/actions/{id}/approve` (sem aprovação pelo próprio modelo).
- Fluxo de WhatsApp/agente não foi alterado; o endpoint `POST /ai/agents/{agent}/chat` já passa a
  identidade autenticada e se beneficia do isolamento.
- Alterações de produção: nenhuma.
