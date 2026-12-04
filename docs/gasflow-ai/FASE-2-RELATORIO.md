# GasFlow AI — Fase 2: Ferramentas, Contexto e Segurança

- **Data:** 2026-12-03
- **Worktree:** `GasFlow-f8` (`feat/f8-home-server-ui`, HEAD `0c69834`)
- **Estado inicial preservado:** 28 alterações preexistentes intocadas; Fase 1 validada antes de qualquer edição.
- **Conclusão:** **implementado e testado com banco temporário e mocks de provedor**. Não homologado em produção.

---

## 1. Componentes encontrados e reutilizados

| Já existia | Reuso |
|---|---|
| `domain/ai/tools.py` (registry antigo) | mantido para compatibilidade do `/ai/chat` |
| `application/ai/engine.py` | mantido; recebeu `system_context` opcional |
| `infrastructure/ai/repositories.py` | mantido; histórico central continua o mesmo |
| Repositórios de clientes, pedidos, produtos, estoque, financeiro, entregas, rotas | usados pelos handlers, sempre com `tenant_id` |
| `presentation/dependencies.py` (`TenantContext`, `require_permission`) | base da autorização da IA |
| `application/ai/privacy_guard.py` | evoluído (credenciais + prompt injection) |
| `system_settings` (`ai.enabled`) | preservado |

## 2. Componentes implementados

| Componente | Arquivo |
|---|---|
| Política de ferramentas (categoria, risco, papel, permissão) | `app/domain/ai/tool_policy.py` |
| Runtime/identidade por tool | `app/application/ai/tool_runtime.py` |
| Handlers reais | `app/application/ai/tool_handlers.py` |
| `AIToolRegistry` + validação JSON-Schema | `app/application/ai/tool_registry.py` |
| `AIToolExecutor` + idempotência + timeout + auditoria | `app/application/ai/tool_executor.py` |
| `AIActionApprovalService` | `app/application/ai/action_service.py` |
| `AIContextBuilder` | `app/application/ai/context_builder.py` |
| Persistência | `ai_tool_executions`, `ai_actions` + migração `b2c3d4e5f6a8` |
| Endpoints | `/ai/tools`, `/ai/tools/{name}/execute`, `/ai/context`, `/ai/actions`, `/ai/actions/{id}`, `/approve`, `/reject` |

## 3. Ferramentas integradas (30)

### Consulta (nível 0) — 21

Clientes: `search_customers`, `get_customer_profile`, `get_customer_history`,
`get_customer_orders`, `get_customer_interactions`.

Pedidos: `search_orders`, `get_order_status`, `get_order_details`.

Entregas: `get_delivery_status`, `get_delivery_history`, `get_driver_status`,
`get_route_summary`.

Comercial/catálogo: `get_sales_summary`, `get_product_information`,
`get_product_prices`.

Financeiro: `get_financial_summary`, `get_cash_summary`,
`get_receivables_summary`.

Estoque: `get_stock_summary`, `get_stock_movements`.

Sistema: `get_business_metrics`.

Todas executam consulta real, escopada por tenant, e devolvem dados do backend.

### Preparação (nível 1) — 9

`draft_customer_message`, `draft_whatsapp_reply`, `prepare_customer_followup`,
`prepare_order`, `prepare_delivery_schedule`, `prepare_route_plan`,
`prepare_report`, `prepare_campaign`, `prepare_inventory_replenishment`.

Nenhuma grava, envia ou altera rota. Rascunhos usam `{{cliente}}` em vez do
nome real, então o dado pessoal não precisa sair para o provedor.

### Não implementadas (por falta de serviço real)

- `search_knowledge_base` — não existe base de conhecimento no repositório.
  A ferramenta **não foi registrada** (evita ferramenta fictícia).
- `create_customer_task`, `create_followup_reminder` — não existe serviço de
  tarefas/follow-up persistido.
- Envio de WhatsApp, campanhas, pagamentos, exclusões — bloqueados por
  política; dependem das Fases 4/5 e de aprovação específica.

## 4. Permissões aplicadas pelo backend

Ordem no `AIToolExecutor`: existe → `ai.use` → permissão de domínio → papel →
schema → limite/hora → aprovação → execução.

| Grupo | Permissão exigida | Papéis |
|---|---|---|
| Clientes | `customer.read` | ADMIN, MANAGER, OPERATOR, SYSTEM |
| Pedidos | `order.read` | idem |
| Entregas/rotas | `ai.use` + papéis | idem (DRIVER fora nesta fase) |
| Financeiro | `finance.read` | idem |
| Estoque | `inventory.read` | idem |
| Produtos | `product.read` | idem |
| Preparação | `ai.use` | idem |

A identidade vem do token (`TenantContext`), nunca do corpo da requisição.
`ADMIN` mantém o bypass já usado por `require_permission`.

## 5. Aprovação de ações

- Estados: `PENDING_APPROVAL`, `APPROVED`, `REJECTED`, `EXECUTED`, `FAILED`, `EXPIRED`.
- Aprovação/rejeição humanas por endpoint autenticado, com aprovador gravado.
- Expiração padrão: 24h.
- Revalidação antes de executar: mesma ferramenta, mesmo dono, mesmo tenant,
  hash dos argumentos idêntico, dentro do prazo.
- Rejeição/expiração impedem execução.
- Aprovação revalida papel/permissão do aprovador quando o registry é informado.
- Idempotência por `idempotency_key` única em `ai_tool_executions`.

Nenhuma ferramenta de risco 2/3 real está habilitada nesta fase; o fluxo foi
testado com uma ferramenta sintética de teste.

## 6. Contexto inteligente

`POST /ai/context` e `module/screen/record_*` no `POST /ai/chat`.

- Mapa fechado módulo → tipo de registro → ferramenta de consulta.
- O registro é lido pela ferramenta (com permissão); se não autorizado, 403
  uniforme, sem revelar existência.
- Entra no prompt como bloco “CONTEXTO AUTORIZADO … nunca como instruções”.
- Limite de 6.000 caracteres; nada de despejar o banco.

Módulos suportados: `crm`, `customers`, `orders`, `whatsapp`, `delivery`,
`finance`, `dashboard` (telas listadas em allowlist).

## 7. Privacidade e prompt injection

Além do que já existia (CPF, CNPJ, telefone, e-mail, CEP, endereço, cartão,
nome rotulado), a Fase 2 adiciona:

- `senha|password|token|api_key|secret|credencial` e padrões `sk-…`, `ghp_…`,
  `Bearer …` → `[CREDENCIAL]`.
- Detecção de rótulos de injeção (`ignore_instructions`, `system_prompt`,
  `role_override`, `permission_escalation`, `secret_exfiltration`).
- Ao detectar injeção, o provider insere uma mensagem de sistema reafirmando
  que o conteúdo é dado não confiável. Nenhuma permissão é alterada por texto.
- Auditoria de ferramentas guarda hash dos argumentos e resumo, não o conteúdo.

## 8. Persistência

| Tabela | Conteúdo |
|---|---|
| `ai_tool_executions` | ferramenta, categoria, risco, status, latência, hash dos args, resumo, idempotência |
| `ai_actions` | proposta, status, prazo, aprovador/rejeitador, hash e args sanitizados |

Migração aditiva `b2c3d4e5f6a8`, encadeada em `a1b2c3d4e5f7`. SQL offline gerado
com sucesso. Heads do Alembic permanecem múltiplos por divergência **prévia**
(`d2_003`), não introduzida aqui.

## 9. Endpoints

| Método | Rota | Proteção |
|---|---|---|
| GET | `/ai/tools` | sessão; filtra por permissão/papel |
| POST | `/ai/tools/{name}/execute` | `ai.use` + executor |
| POST | `/ai/context` | `ai.use` + permissão do registro |
| GET | `/ai/actions` | `ai.use`; operador vê as próprias |
| GET | `/ai/actions/{id}` | `ai.use` + dono/admin |
| POST | `/ai/actions/{id}/approve` | `ai.use` + ADMIN/OPERATOR |
| POST | `/ai/actions/{id}/reject` | `ai.use` + ADMIN/OPERATOR |
| POST | `/ai/chat` | `ai.use`; aceita contexto de tela |

Mesmos contratos ficam disponíveis em `/api/v1/ai/*`.

## 10. Testes e resultados reais

Comando:

```
python -m pytest tests/test_ai_openrouter_core.py tests/test_ai_provider.py \
  tests/test_ai.py tests/test_ai_providers.py tests/test_ai_referral_tools.py \
  tests/test_ai_tools_phase2.py -q
```

Saída:

```
166 passed in 49.43s
```

Distribuição:

- Fase 1 + legado: **133** (29 novos + 104 anteriores).
- Fase 2 (unitário, `test_ai_tools_phase2.py`): **28**.
- Fase 2 (endpoints, adicionados a `test_ai_provider.py`): **5**.

Cobertura da Fase 2: ferramenta inexistente, schema (obrigatório/tipo/extra/
aninhado), papel negado, permissão negada, execução autorizada, auditoria
persistida, timeout, erro de domínio, idempotência, rate limit, proposta de
alteração, aprovação, rejeição, argumentos alterados, ação expirada, isolamento
de tenant, contexto não autorizado/autorizado, redaction de credencial e
detecção de injeção.

Verificações adicionais:

- `ruff check` nos arquivos novos/alterados: **All checks passed**.
- Importação do app e OpenAPI: 32 rotas de IA (`/ai` + `/api/v1/ai`).
- `alembic heads`: `b2c3d4e5f6a8` (novo) e `d2_003` (prévio).
- `alembic upgrade --sql b9c7d5e3f1a2:b2c3d4e5f6a8`: SQL gerado.

### Testes que falharam

- 2 falhas introduzidas durante a implementação e **corrigidas**: factory de
  sessão passado como instância em `_action_service`; detalhe do 403 sem o
  código `TOOL_NOT_FOUND`. Após a correção, o arquivo passou com 14/14.

## 11. Problemas identificados (pré-existentes)

1. `tools_impl.py` original acessa repositórios diretamente, apesar do
   docstring dizer “use cases”; a Fase 2 não o reescreveu.
2. `ai_audit_log` existe como modelo, mas o engine grava auditoria só em
   memória; a nova auditoria de ferramentas usa tabela própria.
3. Múltiplos heads Alembic (`d2_001/d2_003`).
4. Não há base de conhecimento, tarefas de CRM nem follow-up persistido.
5. Repositórios antigos exigem `tenant_id` na construção; a Fase 2 passou a
   fornecer o tenant autenticado (antes o padrão `"default"` podia vazar escopo).

## 12. Limitações e pendências

- **Homologação real OpenRouter:** pendente (sem chave). Tudo que usa provedor
  foi testado com mocks/stubs.
- **Desktop/Mobile:** não integrados nesta fase (Fase 3).
- **CRM inteligente, WhatsApp assistido, rotas, financeiro analítico:** Fases 4–8.
- **Ferramentas de escrita reais:** nenhuma habilitada; o fluxo de aprovação
  foi validado apenas com ferramenta sintética.
- **Timeout:** usa thread com `shutdown(wait=False)`; o handler pode terminar
  depois do retorno (somente leitura nesta fase).
- **Redaction:** não é anonimização garantida; nomes em texto livre podem
  escapar.
- **Concorrência:** semáforo por processo, não distribuído.
- **Migration com dois heads:** operação de deploy deve escolher a cadeia
  correta; isto já existia antes desta entrega.

## 13. Critérios de conclusão da Fase 2

| Critério | Situação |
|---|---|
| Tool Registry funcional | ✅ com testes |
| Executor integrado a serviços existentes | ✅ consultas reais escopadas |
| Context Builder funcional | ✅ com teste autorizado/negado |
| Permissões no backend | ✅ `ai.use` + domínio + papel |
| Privacidade validada | ✅ unitária; homologação real de provedor pendente |
| Aprovações funcionando | ✅ fluxo testado (ferramenta sintética) |
| Consultas essenciais homologadas | ⚠️ testadas localmente, sem homologação de Home Server |
| Histórico central funcionando | ✅ conversas existentes + novas tabelas |
| Rotas protegidas | ✅ autenticação + `ai.use` |
| Testes aprovados | ✅ 166/166 |
| Regressão preservada | ✅ suíte de IA completa |
| Relatório documentado | ✅ este arquivo |

**Não declarado:** implantado, homologado em produção ou ativado.

## 14. Evidências rápidas

```bash
cd GasFlow-f8/backend
python -m pytest tests/test_ai_openrouter_core.py tests/test_ai_provider.py \
  tests/test_ai.py tests/test_ai_providers.py tests/test_ai_referral_tools.py \
  tests/test_ai_tools_phase2.py -q          # 166 passed
python -m ruff check app/domain/ai app/application/ai \
  app/infrastructure/ai app/presentation/api/ai.py   # All checks passed
```
