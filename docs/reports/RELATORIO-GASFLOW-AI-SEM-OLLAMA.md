# GasFlow AI — remoção do Ollama e orquestrador multi-provedor

**Data:** 2026-12-07
**Repositório:** `GasFlow` (branch `main`, HEAD `3a95444`)
**Escopo:** portar a camada de IA do branch `feat/ai-final-homolog` para o working tree da main, remover o Ollama da execução e validar o orquestrador.
**Commits/push/deploy:** nenhum. Tudo está no working tree.

> Este relatório registra apenas o que foi executado e medido nesta máquina.
> O critério de homologação com **chamadas reais** NÃO foi cumprido: não existe
> credencial utilizável de nenhum provedor externo neste ambiente (detalhado na §5).

---

## 1. Onde o Ollama era usado

| Camada | Onde estava | Situação agora |
|---|---|---|
| Provider | `backend/app/infrastructure/ai/ollama_provider.py` | **removido** |
| Factory | `provider_factory.py` montava `AI_PROVIDER=ollama` | valor legado degrada para `NullProvider`; nenhum provider local |
| Config | `ollama_base_url`, `ollama_model`, `ollama_think` | atributos não existem mais (`test_ai_operational_boundaries` garante) |
| API | endpoints de pull/download de modelo | removidos |
| Renomeador de contatos | `application/contacts/renamer_ai.py` caía em Ollama | apenas `hf` (opt-in) ou parser determinístico |
| Frontend | `AISettings.tsx` com textos "IA local"/`localhost:11434` | textos sem provedor/local; download de modelo removido de `client.ts` |
| Desktop | `desktop/src/main/ai-service.ts` + `ai-setup.ts` + cópias em `dist` | **removidos**; assistente fala com `POST /api/v1/ai/chat` |
| Deploy | `docker-compose*.yml`, `.env.example`, `.env.production.example`, `deploy/home-server/.env.lab.example` | sem `OLLAMA_*`; variáveis `AI_*` documentadas |

Auditoria final no backend: as únicas ocorrências de "ollama" são comentários e
testes que **afirmam a ausência** (`test_ai_operational_boundaries.py`,
`test_prod_stack_config.py`, `test_ops01b_homeserver_profile.py`).

### Ollama ainda em execução no host (fora do GasFlow)

`ollama.exe` (PID 12764) está rodando como serviço da máquina e há uma conexão
estabelecida com `opencode.exe` (PID 17188) — ferramenta de outra sessão, não o GasFlow.
**Nenhum processo Python/Node do GasFlow abriu conexão com a porta 11434.**
O serviço não foi parado porque é do sistema e não pertence a esta operação; o
GasFlow não depende dele e continua funcionando com o serviço desligado.

---

## 2. O que foi portado para a main

42 arquivos do branch `feat/ai-final-homolog`, sem merge nem commit:

- `application/ai/*`: `engine`, `multi_provider`, `provider_factory`, `provider_router`,
  `model_router`, `model_catalog`, `cost_guard`, `quota_service`, `provider_health`,
  `privacy_guard`, `request_context`, `context_builder`, `action_service`,
  `tool_executor/registry/runtime/handlers/impls`.
- `domain/ai/{model_policy,provider_policy,tool_policy}.py`.
- `infrastructure/ai/*`: `openrouter_provider`, `openrouter_client`, `gemini_provider`,
  `cloudflare_provider`, `openai_compatible_provider`, `http_transport`, `models`, `factory`.
- `presentation/api/ai.py`.
- Migrations `a1b2c3d4e5f7` (`ai_usage_events`) → `b2c3d4e5f6a8` (`ai_tools_and_actions`)
  → `c3d4e5f6a7b8` (merge com a linha de caixa `d2_003`). **Head único** confirmado:
  `c3d4e5f6a7b8`; banco novo criado do zero sobe com as tabelas `ai_usage_events`,
  `ai_tool_executions` e `ai_actions`.
- `core/config.py`: bloco multi-provedor; bloco HF da main preservado.
- `init_db.py`: importa `AIUsageEventModel`, `AIToolExecutionModel`, `AIActionModel`.
- `docker-compose.prod.yml` e `.env.example`: `AI_*` + chaves dos provedores (vazias).
- `frontend/nginx.conf`: `location /api/ai/` com `proxy_read_timeout 210s`.
- Desktop: `AI_PROVIDER: "multi"`, `client.aiChat` via `/api/v1/ai/chat`, `dist` recompilado.
- Mobile: `AssistantScreen.tsx`, `askAssistant` em `logic/api.ts`,
  `AssistantScreenWired`, rota `Assistant` e botão "Assistente" na tela Início.
- Frontend: `AISettings.tsx/test`, `CopilotPage.tsx/test`, `client.ts`
  (`AI_REQUEST_TIMEOUT_MS = 240_000`).

---

## 3. Provedores encontrados no código

Sete provedores na política (`domain/ai/provider_policy.py`), prioridade padrão
`openrouter,groq,zai,gemini,sambanova,cohere` (cloudflare fora da prioridade):

| Provedor | Classe de cobrança | `billing_verified` | Estado em `/ai/providers` |
|---|---|---|---|
| OpenRouter | `recurring_free` | **true** | `enabled=false` — `PROVIDER_DISABLED` |
| Groq | `capped_free` | false | `enabled=false` — `PROVIDER_DISABLED` |
| Z.AI | `capped_free` | false | `enabled=false` — `PROVIDER_DISABLED` |
| Gemini | `capped_free` | false | `enabled=false` — `PROVIDER_DISABLED` |
| SambaNova | `capped_free` | false | `enabled=false` — `PROVIDER_DISABLED` |
| Cohere | `trial` | false | `enabled=false` — `PROVIDER_DISABLED` |
| Cloudflare Workers AI | `capped_free` | false | `enabled=false` — `PROVIDER_DISABLED` |

`zero_cost_only=true`, `allow_paid_models=false`, `active_provider_mode=multi`.
Regra aplicada: `capped_free`/`recurring_free` só entram com `*_FREE_VERIFIED=true`;
`trial` e `paid` são bloqueados; dúvida bloqueia.

---

## 4. Credenciais realmente presentes

Varredura de todos os `.env*` do workspace (sem imprimir valores):

| Chave | `.env` | exemplos |
|---|---|---|
| `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `ZAI_API_KEY`, `SAMBANOVA_API_KEY`, `COHERE_API_KEY`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | **vazias** | vazias |
| `HF_TOKEN` | preenchido | — |

O `HF_TOKEN` já se mostrou **HTTP 402 (sem créditos)** e o Hugging Face não é um
dos provedores gratuitos do orquestrador.

**Cofre do Windows:** a entrada `gemini-cli-api-key/default-api-key` foi lida por
`CredRead` sem ser impressa. O blob é um JSON pequeno
(`{serverName, token, updatedAt}`) e o campo `token` tem **2 caracteres** — não é uma
chave de API utilizável. Teste de autenticação: `Bearer` → **401**. Portanto **não
existe chave Gemini utilizável** nesta máquina; a conclusão anterior de que havia
uma credencial real estava incorreta.

Consequência: **nenhuma chamada real de inferência foi possível** e nenhum provedor
foi marcado como funcional.

---

## 5. Comportamento validado (sem provedor)

Backend local em SQLite novo, `AI_PROVIDER=multi`, `AI_ENABLED=true`, `zero_cost_only=true`:

| Verificação | Resultado |
|---|---|
| `/ai/status` | `200` — `state=unavailable`, "IA temporariamente indisponível.", `provider=none` |
| `/ai/providers` | `200` — 7 provedores, todos `enabled=false` com `PROVIDER_DISABLED` |
| `/ai/chat` (sem módulo) | `200` em **273 ms** — mensagem amigável + `error=AI_PROVIDER_UNAVAILABLE` |
| `/ai/chat` (módulo `dashboard`) | `200` em **319 ms** — mesma resposta fail-closed |
| `/ai/chat` (módulo inválido) | `403` com "módulo não suportado" (não é 500) |
| `/ai/test` | `200` — `error=AI_NO_FREE_PROVIDER` |
| `/ai/settings` | `200` — `provider=multi`, `enabled=true`, limites 40/dia global e 10/usuário |
| Migrations de banco novo | cadeia completa até `c3d4e5f6a7b8`; tabelas de IA criadas |
| Porta `11434` | nenhuma conexão de processo GasFlow |
| Latência por provedor | **não medida** — nenhum provedor elegível |

Nenhum fallback local, nenhum fallback pago. Sem provedor elegível a resposta é
explícita e o restante do sistema continua.

---

## 6. Roteamento híbrido (como ficou)

1. `provider_router`/`model_catalog` montam candidatos por classe de tarefa
   (simples → modelo rápido; complexa → avançado; imagem/documento → multimodal
   quando o provedor suporta `supports_vision`).
2. Respeitam prioridade, `enabled`, `*_FREE_VERIFIED`, classe de cobrança,
   cota diária/RPM e circuit breaker (3 falhas → 120 s de cooldown).
3. `cost_guard` bloqueia `paid`/`trial`; `multi_provider` só tenta o próximo
   provedor **externo** elegível; 402 derruba o provedor, 429 não induz retry agressivo.
4. Cada tentativa registra provedor, resultado e latência (`ai_usage_events` /
   log `ai.multi.*`), o que dá auditoria administrativa sem expor credenciais.
5. `privacy_guard` + `context_builder` restringem o que entra no prompt; módulos de
   tela desconhecidos são rejeitados com 403.

Como todos os provedores estão desabilitados/sem chave, esse caminho não pôde ser
exercitado além do ramo "nenhum elegível".

---

## 7. Defeitos encontrados e corrigidos nesta sessão

1. **`POST /ai/chat` convertia 403 em 500** — o `except Exception` genérico do handler
   engolia o `HTTPException` do contexto de tela. Corrigido com `except HTTPException: raise`.
2. **Mobile enviava `module: "mobile.assistant"`** — módulo inexistente no
   `AIContextBuilder`, o que faria o assistente do entregador falhar sempre.
   Removido do corpo da requisição (o chat do app não tem contexto de tela).
3. **Build do frontend quebrado** — o mock de `CopilotPage.test.tsx` não satisfazia o
   tipo de `AxiosResponse`; ajustado com cast pelo contrato de `api.ai.chat`.
   `npm run build` voltou a passar (`FE_BUILD_EXIT=0`).
4. **`desktop/dist` desatualizado** — ainda fazia `require("./ai-service")` de arquivos
   removidos; recompilado com `npm run build`.

---

## 8. Verificações executadas

| Verificação | Resultado |
|---|---|
| Import do backend (`import app.main`) | OK |
| `pytest` — 9 arquivos de IA | **207 passed** |
| `pytest` — após correção do 403 | **109 passed** (`test_ai`, `test_ai_multi_provider`, `test_ai_operational_boundaries`) |
| Mobile `tsc --noEmit` | **0 erros** |
| Mobile `node --test tests/aiAssistant.test.ts` | **4/4** |
| Desktop `npm run build` (typecheck + tsc) | **0** |
| Desktop `npm test` | **168/168** |
| Frontend `npm run build` (tsc + vite) | **0** |
| Frontend `vitest` (Copilot + AISettings) | **9/9** (com `--no-file-parallelism`) |
| Bundle do frontend | sem `11434`/`ollama`/`IA local` |
| Desktop `dist` | sem `ai-service`/`ai-setup`/`ollama` |

Observação: o Vitest só inicia worker nesta máquina com `--no-file-parallelism`;
o timeout anterior era do worker, não dos testes.

---

## 9. Critério de aceitação — estado real

| Critério | Estado |
|---|---|
| Ollama não participa da execução | **CUMPRIDO** (código, config, compose, UI, desktop, mobile) |
| Provedores externos configurados funcionando | **NÃO CUMPRIDO** — nenhuma chave válida |
| Orquestrador selecionando modelos | **IMPLEMENTADO, NÃO EXERCITADO** (nenhum elegível) |
| Fallback externo testado | **NÃO** — sem provedores com chave |
| Copilot pela interface real | **PARCIAL** — build e caminho HTTP validados; UI não reaberta visualmente |
| Segredos protegidos | **CUMPRIDO** — nada impresso/gravado; só `HF_TOKEN` existente |
| Orçamento não pode gerar cobrança | **CUMPRIDO** — `zero_cost_only`, `paid`/`trial` bloqueados |

---

## 10. Pendências e bloqueios

1. **Sem credenciais.** Para homologar de verdade é preciso, por provedor:
   `*_API_KEY`, `*_ENABLED=true` e `*_FREE_VERIFIED=true` (somente após conferir a
   cota gratuita na conta). Sem isso, `/ai/chat` responde "IA temporariamente indisponível".
2. **Revalidar a credencial do Gemini CLI** ou criar uma chave de API própria
   (Google AI Studio). A entrada atual do Cofre não serve como chave.
3. **Chamadas reais + tabela de latência/erro/cota** por provedor — bloqueado pelo item 1.
4. **UI real do Copilot** (desktop/web) com um provedor ativo — o caminho HTTP já
   responde fail-closed corretamente; falta o teste visual com provedor.
5. **Compose/containers**: `docker-compose.prod.yml` foi atualizado, mas o Docker
   daemon está parado nesta máquina, então o stack não foi subido.
6. **Mobile**: typecheck e testes de unidade passam; não há `gradlew.bat`/`local.properties`
   para gerar APK nem dispositivo ADB conectado.
7. O `ollama.exe` do host pode ser desligado sem afetar o GasFlow (pertence a outra ferramenta).

---

## 11. Arquivos alterados nesta sessão (além do port anterior)

- `backend/app/presentation/api/ai.py` (403 preservado)
- `frontend/src/features/ai/CopilotPage.test.tsx` (tipagem do mock)
- `desktop/dist/**` (recompilado)
- `mobile/src/screens/AssistantScreen.tsx` (novo)
- `mobile/src/logic/api.ts` (`askAssistant`, sem `module`)
- `mobile/src/containers/wired.tsx` (`AssistantScreenWired`, `aiFetch` 240 s)
- `mobile/src/navigation/RootNavigator.tsx` (rota `Assistant`)
- `mobile/src/screens/RouteTodayScreen.tsx` (botão "Assistente")
- `mobile/tests/aiAssistant.test.ts` (novo)
