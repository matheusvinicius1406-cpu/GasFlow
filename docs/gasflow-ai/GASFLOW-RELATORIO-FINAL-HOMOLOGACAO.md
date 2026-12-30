# GasFlow AI — Relatório Final de Homologação

- **Data:** 2026-12-04
- **Worktree:** `GasFlow-f8`
- **Branch:** `feat/f8-home-server-ui`
- **HEAD inicial:** `0c69834775ad942e0f820f74a31c339481e7e840`
- **Orçamento de IA:** **US$ 0,00**
- **Chamadas reais de inferência nesta missão:** **0**
- **Credenciais lidas/exibidas/copiadas:** **nenhuma**
- **Deploy/restart/recriação de containers de produção:** **não executado**

## 1. Preservação do trabalho local

Registro da Fase Zero (antes de qualquer alteração):

| Item | Valor |
|---|---|
| Branch efetiva | `feat/f8-home-server-ui` |
| HEAD | `0c69834 docs(ops): valida Home Server ao vivo e propõe central de administração` |
| Upstream | sem upstream configurado; `origin/main` no mesmo commit |
| Arquivos rastreados modificados | 48 |
| Arquivos não rastreados | 167 |
| Staged | nenhum |
| Diferença com `origin/main` | 0 à frente / 0 atrás |
| Tags existentes | até `v1.2.1` |
| Worktree | `GasFlow-f8` em `feat/f8-home-server-ui` |

Nenhum `reset --hard`, `clean`, force push, stash, checkout/restore ou rebase foi
executado. As 48 modificações e 167 arquivos não rastreados preexistentes foram
preservados; esta missão adicionou apenas os arquivos do escopo GasFlow AI.

## 2. O que foi corrigido nesta missão

| Arquivo | Correção | Estado |
|---|---|---|
| `backend/app/application/ai/engine.py` | escrita não executa no chat: `requires_confirmation=True` retorna proposta e nunca chama o handler; a checagem passou para antes da resposta direta | IMPLEMENTADO + TESTADO |
| `backend/app/presentation/api/ai.py` | `POST /ai/chat` e `POST /ai/test` conferem `ai.enabled` antes do provedor; erro de chat não devolve `str(e)`; rótulo do provider distingue `none/local/online` | IMPLEMENTADO + TESTADO |
| `backend/app/infrastructure/ai/openrouter_provider.py` | variante devolvida só é aceita quando é o mesmo modelo e a mesma variante `:free` | IMPLEMENTADO + TESTADO |
| `backend/migrations/versions/c3d4e5f6a7b8_merge_ai_and_cash_heads.py` | merge vazio dos heads `b2c3d4e5f6a8` (IA) e `d2_003` (caixa) | IMPLEMENTADO + TESTADO |
| `desktop/dist/main/{index,gasflow,assistant}.js` | sem Ollama; assistente chama apenas `/api/v1/ai/chat` | VERIFICADO (`node --check`) |
| `mobile/src/logic/api.ts` | `askAssistant` chama apenas `POST /ai/chat` com o JWT principal; sem token não há chamada | IMPLEMENTADO + TESTADO |
| `mobile/src/screens/AssistantScreen.tsx` | tela de conversa; sem fila offline de chat; envio bloqueado offline | IMPLEMENTADO (UI não executada) |
| `mobile/src/containers/wired.tsx` | `AssistantScreenWired` injeta sessão/conexão e mensagens | IMPLEMENTADO (typecheck bloqueado) |
| `mobile/src/navigation/RootNavigator.tsx` | rota `Assistant` no grupo autenticado | IMPLEMENTADO |
| `mobile/src/screens/RouteTodayScreen.tsx` | botão “Assistente” na Rota do Dia | IMPLEMENTADO |
| `backend/tests/test_ai_security_fixes.py` | 4 testes de regressão das correções acima | TESTADO |

## 3. Testes executados (evidência real)

| Comando | Resultado |
|---|---|
| `pytest tests/test_ai_security_fixes.py -q` | **4 passed** |
| `pytest tests/test_ai.py tests/test_ai_provider.py tests/test_ai_providers.py tests/test_ai_multi_provider.py tests/test_ai_openrouter_core.py tests/test_ai_operational_boundaries.py tests/test_ai_tools_phase2.py tests/test_desktop_migrations.py -q` | **199 passed** (120,91 s) |
| `pytest tests/test_desktop_migrations.py -q` | **7 passed** (145,41 s) |
| `pytest tests/test_ai.py -q` | **68 passed** |
| `pytest tests/test_ai_multi_provider.py tests/test_ai_openrouter_core.py tests/test_ai_provider.py tests/test_ai_providers.py -q` | **89 passed** |
| `pytest tests/test_ai_tools_phase2.py tests/test_ai_operational_boundaries.py -q` | **35 passed** |
| Ruff nos módulos de IA, teste novo e migration de merge | **All checks passed** |
| `node --check desktop/dist/main/{index,gasflow,assistant}.js` | **OK** |
| `node --test tests/aiAssistant.test.ts` (mobile) | **4 passed** |
| `pytest -q` (suíte completa) | **2928 passed, 2 failed, 41 skipped** (25m57s) |
| `pytest tests/test_delivery_readiness_mobile_contracts.py -q` (após corrigir o inventário) | **10 passed** |
| `pytest tests/test_routing_optimizer.py::TestOptimizerPure::test_reordena_com_ganho_real -q` (rerun isolado) | **1 passed** |

A suíte completa teve 2 falhas. A primeira era consequência direta desta
missão: o inventário congelado de chamadas do Mobile não conhecia
`POST /ai/chat`; o contrato foi atualizado e o arquivo passa **10/10**. A segunda
(`test_routing_optimizer`) falhou no run completo por fallback do OR-Tools, mas
passou no rerun isolado (**1 passed**) com `ortools 9.15.6755` importado — é
flaky de ambiente, não regressão do código alterado. Nenhuma das duas falhas foi
encoberta ou teve asserção enfraquecida.

### Testes bloqueados pelo ambiente (preexistentes, não causados por esta missão)

| Comando | Motivo |
|---|---|
| `node --test tests/**/*.test.ts` (mobile) | `ERR_MODULE_NOT_FOUND: zustand` — `mobile/node_modules` ausente; `auth.test.ts` e `session.test.ts` falham no import, não na lógica |
| Typecheck/testes/build do Desktop | `desktop/node_modules` ausente; não há `tsc`/Electron instalado |
| `npm`/`vitest` do frontend | `frontend/node_modules` ausente |
| `docker compose -f deploy/home-server/docker-compose.yml config` | arquivo citado não existe neste worktree (só overlays); `docker-compose.prod.yml` não valida neste host |
| Import de `app.main` sem `ADMIN_PASSWORD` | bloqueio intencional de configuração do servidor, não regressão |

## 4. Provedores e modelos — validação

Fontes consultadas em 2026-12-04: página do modelo e coleção de free models da
OpenRouter; página oficial de preços da Z.AI; páginas de free tier de Gemini,
Groq, SambaNova e Cohere.

| Provedor | Classe | Estado | Evidência |
|---|---|---|---|
| OpenRouter | `recurring_free` | **HABILITÁVEL com chave** | `baidu/ernie-5.5-flash-preview:free` e `nvidia/nemotron-3.5-super-vl:free` listados a US$ 0; preço revalidado em runtime |
| Z.AI | `capped_free` | **HABILITÁVEL com chave** | `glm-4.7-flash`, `glm-4.6v-flash` e `glm-4.5-flash` listados como Free; demais GLM são pagos e bloqueados |
| Gemini | `capped_free` | **BLOQUEADO** | Free Tier usa conteúdo para melhorar produtos Google; só habilitar com dados sanitizados e revisão de privacidade |
| Groq | `capped_free` | **BLOQUEADO por falta de verificação** | Free Plan existe; `GROQ_FREE_VERIFIED=false` |
| SambaNova | `capped_free` | **BLOQUEADO por falta de verificação** | uso gratuito até vincular pagamento; `SAMBANOVA_FREE_VERIFIED=false` |
| Cohere | `trial` | **BLOQUEADO** | trial de 1.000 chamadas/mês; não é gratuito recorrente e não tem validade configurada |
| Cloudflare Workers AI | `capped_free` | **FORA DA ROTA** | `CLOUDFLARE_ENABLED=false`, `CLOUDFLARE_FREE_VERIFIED=false`, modelo vazio |

Identificadores verificados:

- `baidu/ernie-5.5-flash-preview:free` — US$ 0 entrada/saída, 20 RPM e 50
  requisições/dia no plano gratuito (1.000/dia exige 10 créditos comprados);
  os limites locais de 5 RPM e 40/dia ficam **abaixo** do limite oficial.
- `nvidia/nemotron-3.5-super-vl:free` — listado como Free, multimodal; sessões
  registradas para segurança/melhoria, por isso é `strict_privacy`.
- Z.AI `glm-4.7-flash`, `glm-4.6v-flash`, `glm-4.5-flash` — Free; `glm-4.7-flash`
  e `glm-4.5-flash` texto; `glm-4.6v-flash` visão.

## 5. Política de custo zero aplicada

- `AI_ZERO_COST_ONLY=true` e `AI_ALLOW_PAID_MODELS=false` obrigatórios.
- Limites locais: 40/dia global, 10/dia por usuário, 5 RPM, 2 concorrentes.
- Preço 0 da OpenRouter validado antes da chamada; catálogo fail-closed.
- HTTP 402 bloqueia o provedor até reiniciar o processo; 429 faz fallback apenas
  para outro provedor já elegível; 5xx abre circuit breaker por provedor.
- Nenhum fallback pago e nenhuma compra/alteração automática de plano.

## 6. Segurança e operações

| Item | Estado | Evidência |
|---|---|---|
| Ferramentas tipadas e allowlisted | IMPLEMENTADO | `AIToolRegistry` + JSON-Schema |
| Autorização server-side por papel | IMPLEMENTADO | `ToolIdentity` derivada do token |
| Ações sensíveis com aprovação humana | IMPLEMENTADO (Fase 2) / **chat legado bloqueado** | executor exige aprovação; chat não executa escrita |
| SQL/arquivo/comando arbitrário | NÃO EXISTE | handlers fechados, sem SQL livre |
| Envio automático de WhatsApp | NÃO por padrão | `waAutoReply` é opt-in do operador |
| Auditoria | IMPLEMENTADO | eventos de uso/ferramenta sem conteúdo |
| Redaction de segredos/PII | IMPLEMENTADO | `AIPrivacyGuard` + logs sem chave |
| Isolamento por tenant/usuário | IMPLEMENTADO | consultas escopadas e RLS lógica |
| Limites de abuso/prompt injection | IMPLEMENTADO | cotas, circuit breaker e rótulo de dado não confiável |
| Chaves somente no servidor | CONFIGURADO | `.env` não versionado; nenhuma chave exposta |

## 7. Integração Desktop / Mobile / Backend

- **Desktop:** o assistente usa `GasFlowClient.aiChat` → `POST /api/v1/ai/chat`;
  sem Ollama e sem chamada direta de provedor. `node --check` OK.
- **Mobile:** `askAssistant` → `POST /ai/chat` com o JWT da sessão principal;
  tela `Assistant` acessível pela Rota do Dia. Nenhuma chave no app. Testes do
  cliente aprovados; UI não executada em emulador.
- **Backend:** orquestrador central é o único caminho até provedores.

## 8. Pendências objetivas

1. **Aprovação de escrita no chat legado:** o intent de escrita agora **não
   executa**, mas o fluxo completo de aprovar e então executar ainda depende de
   ligar o `AIEngine` ao `AIToolExecutor`/`ai_actions`. Estado seguro atual:
   proposta pendente, sem execução.
2. **Mobile em runtime:** sem `mobile/node_modules`, não foi possível rodar
   typecheck completo nem abrir a tela no emulador. A lógica do cliente passou.
3. **Desktop build/empacotamento:** sem `node_modules`/`tsc`, não houve build real.
4. **Frontend:** testes/build não executados (dependências ausentes).
5. **Suíte backend completa:** 2928 passed, 2 failed. O contrato Mobile foi
   corrigido (10/10); a falha do otimizador não se reproduziu no rerun isolado.
   Não houve um segundo run completo após a correção.
6. **Gemini/Cohere:** seguem bloqueados até decisão de privacidade e validade.
7. **Cloudflare:** fora da rota operacional, conforme decisão do proprietário.
8. **Produção:** `alembic_version=d2_004` não existe neste worktree; o merge
   cobre `b2c3d4e5f6a8` + `d2_003`. Não houve deploy nem migration em produção.
9. **WhatsApp → backend:** 401 de credencial permanece, sem rotação autorizada.
10. **Zrok:** share público validado; persistência após reboot não testada.

## 9. Conclusão

O GasFlow AI está integrado ao produto por um orquestrador central de custo zero,
com escrita bloqueada no chat até aprovação humana, kill switch efetivo, validação
de variante gratuita e integração Mobile via API. Os testes focados de IA e de
migrations passaram (203 focados + 10 do contrato Mobile). A suíte completa
registrou 2928 passed / 2 failed antes da correção do inventário; o contrato foi
corrigido e o teste de rota passou no rerun isolado. **Não há evidência para
declarar build do Desktop, typecheck Mobile ou homologação em produção.**
Nenhum deploy, nenhuma chamada real de IA e nenhuma credencial foram usados.
