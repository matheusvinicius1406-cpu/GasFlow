# GasFlow AI Orchestrator + Agente de Atendimento Comercial (29/12/2026)

## Etapa 1 — Inspeção (estado encontrado)

| Componente existente | Responsabilidade | Reutilização |
|---|---|---|
| `application/ai/engine.py` (`AIEngine`) | Chat legado: LLM → intenção → tool do `ToolRegistry` antigo | Não alterado; continua atendendo `/ai/chat` |
| `application/ai/tool_executor.py` (`AIToolExecutor`) | Única porta de execução: allowlist, schema, papel, permissão, cota/hora, idempotência, aprovação (risco ≥ 2), timeout e auditoria em `ai_tool_executions` | Reutilizado integralmente |
| `application/ai/tool_registry.py` (`AIToolRegistry`) | Allowlist de ferramentas com risco, permissão e schema | Estendido com 3 ferramentas comerciais |
| `application/ai/tool_handlers.py` (`HANDLERS`) | Handlers reais tenant-scoped via `ToolRuntime` | Estendido; `get_customer_profile` passou a expor endereço do cliente |
| `application/ai/action_service.py` (`AIActionApprovalService`) | Propostas de ação (risco 2/3) e aprovação/rejeição humana | Reutilizado via `ApprovalManager` |
| `application/ai/context_builder.py` (`AIContextBuilder`) | Contexto por módulo/tela | Mantido para `/ai/chat`; orquestrador tem contexto próprio de turno |
| `application/ai/cost_guard.py`, `provider_factory.py`, `multi_provider.py` | Política de custo zero, provedores gratuitos, circuit breaker | Reutilizados via `get_llm_provider()` |
| `application/ai/privacy_guard.py` (`AIPrivacyGuard`) | Redação de PII e detecção de prompt injection | Reutilizado no roteador e na renderização |
| `application/ai/quota_service.py` | Cotas diárias global/usuário e RPM | Não alterado; erros do provider são mapeados |
| `infrastructure/ai/models.py` (`AIToolExecutionModel`, `AIActionModel`) | Auditoria de ferramentas e propostas | Reutilizados |
| `application/automation/agent_engine.py` | Automações internas com allowlist própria | Não alterado; não é o orquestrador de IA |
| `agent/` (Node/TS) | Scraper de pedidos via API (integração) | Não alterado; confirmado que não é orquestrador de IA |

Limitações encontradas: não havia ferramenta de regras de entrega, nem orçamento comercial completo, nem ferramenta de criação de pedido com risco 2 no registry de IA; sessões de conversa do orquestrador não são persistidas em banco.

## Etapa 2 — Arquitetura implementada

Pacote `backend/app/application/ai/orchestrator/`:

| Módulo | Papel |
|---|---|
| `agents.py` | `AgentRegistry` (allowlist) e `AgentSpec`; apenas `sales` registrado |
| `intent_router.py` | `IntentRouter` determinístico (pt-BR): intenção, produto, quantidade, endereço, telefone e flags de injection |
| `context_builder.py` | `OrchestratorContextBuilder`: contexto do turno só com fatos de ferramentas |
| `policy_gate.py` | `PolicyGate`: custo zero obrigatório, allowlist do agente, permissão e papel |
| `tool_executor.py` | `AgentToolExecutor`: delega ao `AIToolExecutor` após o `PolicyGate` |
| `approval_manager.py` | `ApprovalManager`: encapsula `AIActionApprovalService` |
| `execution_audit.py` | `ExecutionAudit`: turno em `auth_audit` (`ai.orchestrator.turn`), sem conteúdo sensível |
| `sales_agent.py` | Agente de Atendimento Comercial |
| `orchestrator.py` | `AIOrchestrator`: coordena turno, LLM ancorado em fatos, valida resposta e audita |

Ferramentas novas no `AIToolRegistry`:

| Ferramenta | Categoria / risco | Permissão | Descrição |
|---|---|---|---|
| `get_delivery_rules` | QUERY / 0 | `order.read` | Regras reais da configuração comercial |
| `prepare_sales_quote` | PREPARATION / 1 | `order.read` | Orçamento real (produto, preço, estoque, taxa, mínimo, bairro); não grava |
| `create_sales_order` | CONTROLLED_CHANGE / 2 | `order.create` | Cria pedido via `CreateOrderUseCase` somente com aprovação humana registrada |

Fluxo: `POST /ai/agents/sales/chat` (exige `ai.use`) → `IntentRouter` → `PolicyGate` → `SalesAgent` → ferramentas via `AIToolExecutor` → orçamento do backend → LLM (opcional) formata a resposta → validação de preço/prazo/âncoras → `ExecutionAudit`. Confirmação gera proposta de risco 2; aprovação em `POST /ai/actions/{id}/approve`; execução com `approval_id`; idempotência impede pedido duplicado.

## Arquivos modificados/criados

- `backend/app/application/ai/orchestrator/*` (novo pacote, 9 arquivos + `__init__.py`)
- `backend/app/application/ai/tool_handlers.py`
- `backend/app/application/ai/tool_registry.py`
- `backend/app/presentation/api/ai.py` (`GET /ai/agents`, `POST /ai/agents/{agent_name}/chat`)
- `backend/tests/test_ai_orchestrator_sales.py` (novo)
- `docs/gasflow-ai/ORQUESTRADOR-AGENTE-COMERCIAL-2026-12-29.md` (este relatório)

## Etapa 5 — Testes executados

| Verificação | Comando | Resultado |
|---|---|---|
| Testes novos do orquestrador/agente | `python -m pytest tests/test_ai_orchestrator_sales.py -q` | 30 passed |
| Suíte de IA existente + nova | `python -m pytest tests/test_ai*.py -q` | 318 passed |
| Lint dos arquivos alterados | `python -m ruff check ...` | All checks passed |

Cobertura dos itens obrigatórios (todos em SQLite em memória, sem produção nem provedor externo): intenção, extração de produto/quantidade, endereço incompleto, produto indisponível/bloqueado (P45), preço falso do modelo, estoque divergente, resposta inválida, prompt injection, ferramenta fora da allowlist, permissão ausente, pedido duplicado, provedor indisponível, cota excedida, ausência de fallback pago, confirmação/aprovação humana, auditoria sem PII.

## Etapa 4 — Segurança e gratuidade

- `PolicyGate` bloqueia se `AI_ZERO_COST_ONLY` não estiver ativo ou se `AI_ALLOW_PAID_MODELS` estiver ativo.
- Nenhum provedor pago, Ollama ou fallback pago foi habilitado; nenhuma chamada externa foi feita nesta entrega.
- Erros do provedor viram erro controlado (`AI_PROVIDER_UNAVAILABLE` ou `AI_QUOTA_EXCEEDED`) sem segunda tentativa.
- O modelo nunca calcula preço/estoque/taxa: `prepare_sales_quote` e `create_sales_order` usam repositórios e `CreateOrderUseCase`; respostas do modelo com `R$` fora dos fatos, prazo inventado ou bloco de código são descartadas.
- Prompt injection detectado pula o LLM e marca auditoria; nenhuma instrução do texto do usuário altera permissões.
- Sem SQL livre, sem execução de código do modelo, sem segredos no código/logs.
- Sessões do orquestrador ficam em memória do processo (limite 500); reinício perde o estado da conversa.

## Etapa 6 — Resultado

| Item | Estado |
|---|---|
| Inspeção documentada | CONCLUÍDO E COMPROVADO |
| AgentRegistry, IntentRouter, ContextBuilder, PolicyGate, ToolExecutor, ApprovalManager, ExecutionAudit | CONCLUÍDO E COMPROVADO (30 testes) |
| Agente de Atendimento Comercial (orçamento + confirmação + aprovação humana) | CONCLUÍDO E COMPROVADO em teste hermético; NÃO HOMOLOGADO em ambiente isolado com UI/produção |
| Testes obrigatórios (15 itens) | CONCLUÍDO E COMPROVADO |
| Regressão IA | CONCLUÍDO E COMPROVADO (318/318) |
| Homologação visual/API autenticada | NÃO EXECUTADO |
| WhatsApp, telefonia, novos provedores | NÃO INICIADOS (fora do escopo) |

Percentual real de conclusão desta entrega: **7/8 = 87,5%** (único item pendente: homologação em ambiente isolado com API autenticada e UI). Itens fora do escopo não entram no denominador.

Riscos/limitações: estado da conversa em memória (não sobrevive a reinício nem a múltiplas réplicas); endereço do cliente vem do cadastro (correção de endereço exige atualizar cadastro); valor da taxa usa a configuração fixa `commerce.delivery_fee` (regra por distância OSRM não é chamada no orçamento); a resposta do LLM é opcional e degrada para template do backend; nenhuma chamada real ao provedor foi feita após a mudança.
