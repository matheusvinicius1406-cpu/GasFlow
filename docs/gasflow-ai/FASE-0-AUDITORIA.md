# GasFlow AI — Fase 0: Auditoria e Matriz de Integração

- **Data:** 2026-12-03
- **Worktree alvo:** `GasFlow-f8` (branch `feat/f8-home-server-ui`, HEAD `0c69834`, = `origin/main`)
- **Estado inicial preservado:** 28 arquivos modificados/não rastreados já existentes (server-app, deploy, docs, backend) — nenhum foi revertido, apagado ou reformatado.
- **Método:** leitura do código real do backend, rotas, modelos, testes e documentação de operação. Nenhuma conclusão abaixo vem do plano mestre; cada reuso aponta o arquivo.

> Este documento é a evidência da Fase 0. Ele não declara funcionalidade pronta:
> descreve o que existe hoje e o que a Fase 1 realmente pode reaproveitar.

---

## 1. Inventário do repositório

O diretório de trabalho contém **8 worktrees Git** do mesmo repositório:

| Worktree | Branch | Papel |
|---|---|---|
| `GasFlow` | `sec-02-whatsapp-gateway` | checkout principal em commit antigo (31/10) |
| `GasFlow-f8` | `feat/f8-home-server-ui` | **alvo desta implementação**, commit de 27/11 = `origin/main` |
| `GasFlow-integration` | `feature/d2-qr-device-binding-v2` | integração D2 |
| `GasFlow-m2-global` | `campaign/m2-global-50pct` | campanha M2 |
| `GasFlow-d2-qr-implementation` | `GasFlow-d2-qr-implementation` | referência D2 |
| `GasFlow-cve-fix` | `fix/security-body-parser-cve` | correção CVE |
| `GasFlow-freebuff` | `parallel/freebuff-mobile-p0` | P0 mobile |
| `GasFlow-opencode` | `parallel/opencode-data` | backup/recovery |

O `GasFlow-f8` foi escolhido por ser o único com o código mais recente
(`origin/main`) **e** onde está o trabalho em andamento. As 28 alterações
preexistentes continuam intactas.

## 2. Aplicações encontradas

| Aplicação | Diretório | Stack |
|---|---|---|
| Backend / Home Server | `backend/` | FastAPI + SQLAlchemy 2.0 + Alembic, DDD em 4 camadas |
| Frontend web | `frontend/` | React + Vite + TypeScript |
| Desktop | `desktop/` | Electron |
| Mobile (Driver App) | `mobile/` | React Native / Expo |
| Central administrativa | `server-app/` (não rastreado) | Electron + Vite |
| Serviço WhatsApp | `whatsapp/` | Node (Baileys/Cloud API) |
| Relay | `relay/` | serviço de localização/ponte |

**Decisão:** o GasFlow AI é um módulo do backend existente. Nenhum container,
microserviço, servidor ou aplicativo novo foi criado.

## 3. Camadas e arquivos reais do backend

```
backend/app/
├── domain/          entidades e interfaces (sem I/O)
├── application/     casos de uso/serviços
├── infrastructure/  HTTP, SQLAlchemy, providers
└── presentation/    rotas FastAPI, schemas, dependências
```

### IA já existente (reaproveitada, não duplicada)

| Arquivo | O que já faz | Uso na Fase 1 |
|---|---|---|
| `domain/ai/provider.py` | interface `LLMProvider` (generate, structured, health) | implementada pelo `OpenRouterProvider` |
| `domain/ai/tools.py` | registry + permissões + JSON Schema | **não alterado**; será a base da Fase 2 |
| `domain/ai/conversation.py` | conversa/mensagem | **não alterado** |
| `application/ai/engine.py` | orquestra intenção → tool → resposta, auditoria | **não alterado**; passou a usar o provider novo via factory |
| `application/ai/prompts.py`, `context.py` | prompts e contexto | **não alterados** |
| `application/ai/tools_impl.py` | 22 handlers de ferramentas | **não alterado** |
| `application/ai/provider_factory.py` | escolhe mock/ollama/openai/hf | ampliado com `openrouter` |
| `infrastructure/ai/*` | providers OpenAI/HF/mock/null (+ multi) | Ollama removido em 2026-12-04 |
| `presentation/api/ai.py` | `/ai/chat`, `/ai/status`, `/ai/settings`, `/ai/audit`, tools | ampliado com `/ai/usage` |
| `infrastructure/ai/models.py` | `ai_conversations`, `ai_messages`, `ai_audit_log` | + `ai_usage_events` |

Conclusão: **já existia um núcleo de IA funcional com engine, ferramentas e
persistência**. A Fase 1 adiciona o provedor OpenRouter e as travas de custo,
sem reescrever o engine.

## 4. Mapa de reuso — plano mestre → código real

| Componente do plano | Situação real | Ação |
|---|---|---|
| `AIOrchestrator` | `application/ai/engine.py` + `provider_factory.py` | reutilizar; não criar paralelo |
| `ModelRouter` | não existia | **criado** em `application/ai/model_router.py` |
| `OpenRouterProvider` / `Client` | não existia | **criados** em `infrastructure/ai/` |
| `AIPrivacyGuard` | não existia (só auditoria LGPD de exportação/erasure) | **criado** |
| `AIUsageService` / `AIQuotaService` | não existia | **criado** (`quota_service.py`) |
| `AIToolRegistry` / `Executor` | `domain/ai/tools.py` + `engine.py` | reutilizar na Fase 2 |
| `AIConversationService` | `infrastructure/ai/repositories.py` | reutilizar |
| `AIKnowledgeService` | não existe | Fase 8 |
| `AIActionApprovalService` | não existe como serviço próprio; há fila de aprovação genérica (`APPROVAL_QUEUE_MODE`) e confirmação no engine | Fase 2 |
| `AIReportService` | `application/reports`, `infrastructure/pdf/daily_report.py` | reutilizar na Fase 8 |
| `AIRouteAssistant` | `application/routing/optimizer.py` + OSRM self-hosted | reutilizar na Fase 5 |
| `AIEvaluationService` | não existe | Fase 10 |

## 5. CRM, clientes e atendimento (prioridade máxima)

Já existem e devem ser chamados pela IA via ferramentas, nunca por SQL livre:

- `application/client/` — casos de uso de cliente.
- `presentation/api/clients.py`, `clients_extras.py` — CRUD/CRM.
- `presentation/api/whatsapp/contacts.py` — contatos do CRM.
- `application/segmentation/` — segmentação.
- `application/reorder/` — recompra.
- `application/lgpd/use_cases.py` — exportação e exclusão de dados do titular.
- Ferramentas atuais: `get_customer`, `search_customers`, `get_customer_360`,
  `get_order`, `get_inventory`, `get_low_stock`, `get_inventory_summary`,
  `get_payments`, `get_receivables`, `get_financial_summary`,
  `get_sales_summary`, `search_products` (leitura) e `create_order`,
  `add_stock`, `register_payment`, `register_referral` (escrita).

**Não duplicar:** perfil 360, histórico, inativos e recompra serão derivados
desses serviços na Fase 3; a Fase 1 não implementa CRM.

## 6. WhatsApp

- Serviço Node existente em `whatsapp/`.
- Backend: `application/whatsapp/gateway.py` e rotas em
  `presentation/api/whatsapp/` (`gateway`, `cloud_webhook`, `accounts`,
  `contacts`, `automation`).
- Autenticação de serviço por conta (`X-GasFlow-Account` + `X-GasFlow-Key`) já
  implementada em `presentation/dependencies.py`.
- Existe automação de WhatsApp em `application/whatsapp_automation/`.

**Regra confirmada:** a IA usará esse canal; nenhuma segunda integração de
WhatsApp será criada. Envio automático continua bloqueado até a Fase 4/5.

## 7. Logística e rotas

- `application/routing/optimizer.py` — otimização determinística.
- `domain/routing/provider.py` — abstração de provedor.
- OSRM **self-hosted** já configurado (`OSRM_BASE_URL`, circuit breaker,
  `docker-compose.osrm.yml`). Nenhuma API paga de mapas.
- `application/delivery`, `dispatch`, `tracking`, `presentation/api/logistics/`.
- Driver App mantém fila offline (`infrastructure/repositories/delivery_persistence_model.py`).

**Consequência:** o LLM não calculará rota; apenas explicará/recomendará sobre
o resultado do otimizador, na Fase 5.

## 8. Permissões e segurança existentes

- Papéis: `ADMIN`, `MANAGER`, `OPERATOR`, `DRIVER`, `SERVICE`, `SYSTEM`
  (`domain/security/models.py`).
- `get_tenant_context`, `require_permission`, `require_role`, `require_service`
  (`presentation/dependencies.py`).
- Escopo de plataforma separado (`is_platform_admin`), tenant por token.
- Auditoria genérica em `auth_audit` (usada por `/ai/test` e `/ai/settings`).
- `application/security/`, rate limit, security headers, métricas Prometheus.

**Regra aplicada na Fase 1:** a identidade usada para cota/auditoria é derivada
do token no servidor (`bind_request_context`), nunca do corpo da requisição.

## 9. Banco de dados e migrações

- PostgreSQL em produção; SQLite nos testes.
- 33 migrações Alembic em `backend/migrations/versions/`.
- **Atenção:** já existiam múltiplos heads (`d2_001`, `d2_003`,
  `b9c7d5e3f1a2`) antes desta entrega. A migração nova encadeia em
  `b9c7d5e3f1a2` e não reescreve a cadeia.
- `init_db()` importa os modelos de IA; `create_all` cobre SQLite/testes e o
  Alembic cobre produção (`GASFLOW_INIT_DB_ALEMBIC`).

## 10. Brechas identificadas (o que o plano pede e ainda não existe)

1. Nenhum provedor OpenRouter, allowlist, validação de preço ou cota.
2. Nenhuma barreira de privacidade antes do envio externo — o engine atual
   mandava resultados de ferramentas (dados de cliente) ao modelo sem filtro.
3. `AIAuditLogModel` existe no modelo, mas o engine grava auditoria apenas em
   memória; `/ai/audit` não serve como trilha persistente.
4. O perfil inteligente de CRM, inativos, recompra e próxima ação não existem
   como serviço.
5. Não há ferramenta de resumo de conversa/WhatsApp nem aprovação de ações.
6. Não há base de conhecimento interna.
7. Não há painel administrativo de consumo/limites (só toggle e modelo).
8. `applications/ai/engine.py` faz no máximo 2 chamadas por requisição e não
   implementa colaboração entre modelos; `AI_CROSS_MODEL_REVIEW` ainda é só
   configuração.

## 11. Matriz de dados e privacidade

| Dado | Onde vive | Enviar a modelo gratuito? | Tratamento na Fase 1 |
|---|---|---|---|
| CPF/CNPJ | cliente/financeiro | **não** | redigido para `[CPF]`/`[CNPJ]` |
| Telefone | cliente/WhatsApp | **não** | `[TELEFONE]` |
| E-mail | cliente | **não** | `[EMAIL]` |
| Endereço | pedido/entrega | **não** | `[ENDERECO]` |
| CEP | endereço | **não** | `[CEP]` |
| Cartão | pagamento | **não** | `[CARTAO]` |
| Nome de cliente | cliente | **não** | `[NOME]` em rótulos `cliente:`/`nome:` |
| Nome em texto livre sem rótulo | mensagens | **risco residual** | documentado; bloqueio se sobrar PII detectável |
| Pedidos, valores agregados | banco | permitido após sanitização | enviado |
| Mensagens privadas completas | WhatsApp | **não** | não são enviadas nesta fase |
| Credenciais/chaves | env/DB | **nunca** | nunca entram no prompt |
| Documentos internos | docs | não nesta fase | Fase 8 |

Limitação explícita: **a redação não é anonimização garantida**. Nomes fora de
rótulo e referências indiretas podem sobreviver. Por isso o Nemotron é tratado
como modelo de privacidade estrita e o guard bloqueia quando resta PII
detectável.

## 12. Riscos

| Risco | Mitigação |
|---|---|
| Custo inesperado | allowlist + preço zero obrigatório + recusa de `cost > 0` + sem fallback pago |
| Cota gratuita esgotada | limite interno 40/dia global e 10/dia por usuário; 429 sem retry |
| Chave no cliente | chave lida só de `OPENROUTER_API_KEY` no backend |
| Vazamento de PII | `AIPrivacyGuard` antes do envio; auditoria só de tipos |
| Modelo trocado silenciosamente | valida `model` retornado x solicitado |
| Reinício zera cota | consumo persistido em `ai_usage_events` |
| Provedor fora | circuit breaker + degradação para `NullProvider`/mensagem |
| Prompt injection | Fase 2 (ferramentas); nesta fase não há execução a partir de texto |
| Múltiplos heads Alembic | não alterados; revisão nova encadeada no head principal |

## 13. Decisões arquiteturais confirmadas

1. O AI é módulo do backend, não aplicativo/serviço separado.
2. Desktop e Mobile consomem a API existente; não falam com OpenRouter.
3. O modelo nunca recebe SQL nem acesso ao banco; ferramentas continuam no backend.
4. Roteamento é determinístico e não gasta chamada.
5. Custo zero é garantia técnica no código, não só configuração.
6. Nenhuma tabela de negócio é duplicada; só telemetria de IA é nova.

## 14. Conclusão da Fase 0

A arquitetura do plano é compatível com o repositório real, com uma correção
importante: **o orquestrador, o registry de ferramentas, as conversas e a
auditoria já existem** e devem ser evoluídos, não recriados. A Fase 1 pôde ser
implementada como um provedor novo + travas de custo/privacidade + telemetria,
sem alterar regras de negócio.

Fases 2–10 permanecem **não implementadas**.
