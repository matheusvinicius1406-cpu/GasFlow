# GASFLOW — Arquitetura e Auditoria da Camada de IA (Custo Zero)

**Data:** 23/12/2026
**Escopo:** estado real da integração de IA no backend/Home Server, política de
custo zero, provedores, proteções e testes.
**Regra:** nenhuma credencial foi criada, alterada, habilitada ou exposta.
Nenhum provedor pago foi ativado.

---

## 1. Política financeira (confirmada em produção, 23/12/2026)

Verificado nas variáveis do container `gasflow-backend` (somente flags, sem
valores de chave):

| Variável | Valor em produção | Efeito |
|---|---|---|
| `AI_PROVIDER` | `multi` | Orquestrador multi-provedor (não é provedor único) |
| `AI_ENABLED` | `true` | IA ligada no backend |
| `AI_ZERO_COST_ONLY` | `true` | Somente classe gratuita |
| `AI_ALLOW_PAID_MODELS` | `false` | Modelo pago proibido |
| `AI_PROVIDER_PRIORITY` | `openrouter,groq,zai,gemini,sambanova,cohere` | Ordem de preferência |
| `OPENROUTER_PRIMARY_MODEL` | `nvidia/nemotron-3.5-lightning:free` | Modelo gratuito da allowlist |
| `OPENROUTER_ADVANCED_MODEL` | `nvidia/nemotron-3.5-super-vl:free` | Modelo gratuito/visão da allowlist |

- **Sem fallback pago**: se nenhum provedor elegível existir, a resposta é
  `AI_NO_FREE_PROVIDER`; o sistema não tenta pagar.
- **Sem retry que gere cobrança**: HTTP 429 não é repetido no mesmo provedor;
  HTTP 402 bloqueia o provedor até restart; fallback só entre provedores já
  elegíveis.
- **Sem ativação automática**: provedores novos nascem `*_ENABLED=false` e
  `*_FREE_VERIFIED=false`; a flag de verificação é decisão humana.
- **Sem Ollama**: não há serviço, dependência ou variável Ollama no stack de
  produção (testes estáticos garantem ausência no compose).

Código relacionado: `backend/app/application/ai/cost_guard.py`,
`provider_router.py`, `multi_provider.py`, `domain/ai/model_policy.py`,
`domain/ai/provider_policy.py`, `core/config.py`.

---

## 2. Auditoria dos provedores

### 2.1 Estado de credenciais e flags em produção (nomes/estado, sem valores)

| Provedor | Credencial no container | `*_ENABLED` | `*_FREE_VERIFIED` | Modelo configurado | Estado |
|---|---|---|---|---|---|
| OpenRouter | **PRESENTE** (`OPENROUTER_API_KEY`) | n/a (habilitado pela chave + allowlist/preço) | n/a | `nvidia/nemotron-3.5-lightning:free` | **Elegível; homologado em vivo em 23/12/2026** |
| Google Gemini | AUSENTE | `false` | `false` | vazio | **Bloqueado** (sem chave e não verificado) |
| Groq | AUSENTE | `false` | `false` | vazio | **Bloqueado** |
| Z.AI | AUSENTE | `false` | `false` | vazio | **Bloqueado** |
| SambaNova | AUSENTE | `false` | `false` | vazio | **Bloqueado** |
| Cohere | AUSENTE | `false` | `false` | vazio | **Bloqueado** |
| Cloudflare Workers AI | AUSENTE | `false` | `false` | vazio | **Bloqueado** (fora da prioridade default) |
| OpenAI / Hugging Face | Implementados, **não** ligados no ambiente | — | — | — | Bloqueados pelo guard de provedor pago (`AI_ALLOW_PAID_MODELS=false`) |
| Ollama | Removido | — | — | — | Não existe no produto |

### 2.2 Resultado do teste real (OpenRouter, 23/12/2026)

Executado dentro do container `gasflow-backend`, usando a credencial existente
sem imprimi-la e sem gravar no banco do GasFlow:

| Critério | Resultado observado |
|---|---|
| Credencial válida | `GET /api/v1/key` → HTTP 200; `is_free_tier: true`; `usage: 0`; sem limite definido na conta (`limit: null`) |
| Modelo disponível | `nvidia/nemotron-3.5-lightning:free` (mesmo identificador configurado) |
| Geração real | `POST /chat/completions` → HTTP 200; `finish_reason: stop`; conteúdo `ok` (2 caracteres) |
| Consistência | 1ª chamada com 16 tokens gastou 16 em raciocínio e devolveu vazio; 2ª com 256 tokens devolveu `ok`. **Requisito mínimo de tokens para modelos de raciocínio** |
| Política de custo zero | `usage.cost: 0`; `upstream_inference_cost: 0`; 158 tokens totais |
| Limites conhecidos | Franquia gratuita da OpenRouter (rotativa); limite local do GasFlow: `AI_GLOBAL_DAILY_LIMIT=40`, `AI_USER_DAILY_LIMIT=10`, `AI_GLOBAL_RPM_LIMIT=5`, `AI_MAX_CONCURRENT_REQUESTS=2` |
| Indisponibilidade | Circuit breaker por provedor; 429 não repetido; 402 bloqueia |
| Fallback pago | Não existe no código |

> Observação registrada: com `max_tokens` muito baixo (16), um modelo de
> raciocínio pode consumir tudo em `reasoning_tokens` e devolver conteúdo vazio.
> O valor padrão de produção (`AI_MAX_OUTPUT_TOKENS=800`) evita isso, mas é
> ponto de atenção para ajustes futuros.

### 2.3 Provedores bloqueados por credencial/verificação

Gemini, Groq, Z.AI, SambaNova, Cohere e Cloudflare **não** foram testados em
vivo porque a credencial está ausente **e** `*_ENABLED`/`*_FREE_VERIFIED` estão
`false`. Ligar qualquer um exige: (1) chave válida definida no ambiente do
deploy, (2) conferir limites gratuitos e marcar `*_FREE_VERIFIED=true`,
(3) `*_ENABLED=true`, (4) executar teste real de geração, (5) confirmar custo
zero na resposta. O resultado desta auditoria não presume funcionamento por
"HTTP 200" de documentação.

### 2.4 Allowlist de modelos gratuitos

- O sufixo `:free` não é prova de gratuidade; o preço é revalidado nos
  metadados do provedor e o modelo precisa estar na allowlist do domínio
  (`backend/app/domain/ai/model_policy.py`).
- Z.AI aceita apenas `glm-4.7-flash`, `glm-4.6v-flash`, `glm-4.5-flash`;
  qualquer outro GLM é tratado como pago e bloqueado.
- Para a OpenRouter, apenas modelos listados na allowlist com validação de
  preço zero em runtime são chamados; a resposta só é aceita se o
  modelo/variante devolvido for o mesmo gratuito solicitado.

---

## 3. Arquitetura (código existente)

```
Desktop / Mobile / Backend
        │
        ▼
  AI Orchestrator (application/ai/multi_provider.py)
   1. sanitiza PII/credenciais e marca prompt injection (privacy_guard.py)
   2. classifica a tarefa localmente
        │
        ▼
  Provider Router (determinístico por prioridade + capacidade)
        │
        ▼
  Cost Guard (classe, *_FREE_VERIFIED, daily limit, circuit breaker, quota)
        │ bloqueou? → não chama ninguém (AI_NO_FREE_PROVIDER)
        ▼
  Adaptador elegível (OpenRouter / Gemini / Groq / Z.AI / SambaNova /
                      Cohere / Cloudflare)
        │
        ▼
  Resposta ou fallback apenas para outro provedor gratuito já elegível
```

Componentes relevantes:

| Arquivo | Papel |
|---|---|
| `application/ai/model_catalog.py` | Catálogo e validação de preço/allowlist dos modelos gratuitos |
| `application/ai/provider_router.py` | Seleção determinística do provedor |
| `application/ai/cost_guard.py` | Barreira central de custo zero (fail-closed) |
| `application/ai/multi_provider.py` | Orquestração e fallback entre gratuitos |
| `application/ai/provider_health.py` | Circuit breaker por provedor |
| `application/ai/quota_service.py` | Cotas global/usuário/RPM |
| `application/ai/privacy_guard.py` | Redação de PII, allowlist de modelo, bloqueio de segredo |
| `application/ai/tool_registry.py` / `tool_executor.py` | Ferramentas em allowlist; escrita exige aprovação humana |
| `infrastructure/ai/*_provider.py` | Adaptadores dos provedores |
| `presentation/api/ai.py` | Endpoints `/ai/chat`, `/ai/status`, `/ai/providers`, `/ai/test`, `/ai/usage`, ação/aprovação |

Nenhuma dependência grande foi adicionada nesta etapa.

---

## 4. Funcionalidades de IA e limites determinísticos

| Aplicação | Estado no código | Limite de segurança |
|---|---|---|
| Atendimento assistido / chat | Implementado (`/ai/chat`) | Kill switch `ai.enabled` conferido antes do provedor |
| Interpretação de mensagens / classificação de intenção | Implementado (`engine.py`, prompts) | Sem envio de PII; redação prévia |
| Apoio ao operador (sugestões de endereço/cliente) | Implementado (tools) | Leitura; escrita exige confirmação humana |
| Criação de pedido/ferramentas de escrita | Existe tool com `requires_confirmation=True` | **Não executa no chat**; fica pendente em aprovação (`ai_actions`) |
| Resumo de operações / alertas / desempenho | Suportado por contexto e ferramentas de leitura | Contexto por allowlist de telas/módulos |
| Apoio à importação/conciliação | Suporte via tools/leitura | Sem confirmação de pagamento, estorno ou alteração de valor |
| Estoque | Apenas leitura/consulta | IA não inventa estoque nem altera saldo |
| Entrega | Apenas consulta/sugestão | IA não conclui entrega sem regra determinística |

Regras de negócio proibidas para a IA (garantidas por arquitetura/testes):
confirmar pagamento, realizar estorno, alterar valores, inventar estoque ou
concluir entregas sem regra e confirmação determinística.

---

## 5. Privacidade (LGPD) e segurança

- Redação de PII/credenciais antes de qualquer prompt (`privacy_guard.py`);
  bloqueio de modelo fora da allowlist.
- Contexto montado por allowlist fechada de módulos/telas (`context_builder.py`).
- Chaves somente no ambiente do backend/Home Server; nunca em código, frontend,
  APK, logs ou Git. O `.env` é ignorado e a suíte de testes apaga chaves de IA
  do ambiente para evitar chamadas reais.
- Histórico de IA com retenção `AI_HISTORY_RETENTION_DAYS=30`.
- Ferramentas em allowlist explícita; escrita passa por aprovação registrada.
- Observabilidade: uso/eventos de IA persistidos, status de provedores e
  circuit breaker.

---

## 6. Testes e evidências

| Verificação (23/12/2026) | Resultado |
|---|---|
| `pytest tests/test_ai.py tests/test_ai_multi_provider.py tests/test_ai_paid_provider_guard.py tests/test_ai_operational_boundaries.py tests/test_ai_provider.py tests/test_ai_providers.py tests/test_ai_security_fixes.py tests/test_provider_live_harness.py -q` | **179 passed, 12 skipped** |
| Suíte completa do backend | **3391 passed, 41 skipped** |
| Teste real OpenRouter (credencial + geração) | HTTP 200, `finish=stop`, conteúdo `ok`, custo 0 |
| Provedores com crédito ausente | Bloqueados por `*_ENABLED=false`/`*_FREE_VERIFIED=false` e ausência de chave |
| Configuração de produção (flags) | `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`, prioridade sem provedor pago |

---

## 7. Pendências e bloqueios

| Item | Estado |
|---|---|
| Política de custo zero | **IMPLEMENTADO / TESTADO** |
| OpenRouter (credencial + geração real) | **HOMOLOGADO em vivo em 23/12/2026** (custo 0) |
| Gemini/Groq/Z.AI/SambaNova/Cohere/Cloudflare | **BLOQUEADO por credencial + verificação humana** (não habilitar sem teste real) |
| Validação de modelo em uso nos fluxos reais do painel/WhatsApp | Depende de operação real e dados no tenant `default` |
| Ações de IA com efeito financeiro/estoque | **Proibidas** por regra (não implementar) |
| Custo zero mantido | Sim |

> Próximo passo seguro: manter somente OpenRouter elegível. Para habilitar
> outro provedor, seguir o checklist da seção 2.3 e registrar a evidência do
> teste real (geração + custo 0) antes de ativar em produção.
