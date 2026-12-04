# GasFlow AI — Relatório de Fechamento da Fase 2 e Expansão Multi-Provedor

- **Data:** 2026-12-03
- **Worktree:** `GasFlow-f8` (`feat/f8-home-server-ui`)
- **Commits:** nenhum (a pedido das regras; nada foi enviado a remoto)
- **Deploy:** não realizado
- **Orçamento de API:** US$ 0,00

---

## 1. Estado encontrado ao iniciar

- Fase 0 auditada em `docs/gasflow-ai/FASE-0-AUDITORIA.md`.
- Fase 1 e Fase 2 já implementadas na worktree (20 arquivos modificados,
  28 não rastreados de outros módulos, nenhuma alteração staged).
- `docs/gasflow-ai/FASE-1-RELATORIO.md` e `FASE-2-RELATORIO.md` existiam ao
  final da verificação.
- Suíte de IA: 166 testes aprovados antes da expansão.
- Chaves de provedores: **ausentes** no ambiente desta máquina (verificado sem
  imprimir valores).

Nenhuma alteração preexistente foi descartada, sobrescrita ou movida.

## 2. Tarefa anterior — concluída

| Item | Evidência |
|---|---|
| Fase 2 documentada | `FASE-2-RELATORIO.md` |
| Fase 1 documentada | `FASE-1-RELATORIO.md` |
| Testes da Fase 2 | 28 unitários + 5 de endpoint |
| Regressão de IA antes da expansão | `166 passed in 49.43s` |
| Ruff | limpo nos arquivos alterados |
| Rotas | 32 rotas de IA verificadas no OpenAPI |

A Fase 2 permanece **implementada e testada localmente**, não homologada em
produção. A homologação real da OpenRouter continua pendente por ausência de
chave no ambiente.

## 3. Provedores implementados

| Provedor | Arquivo | Chamada real? |
|---|---|---|
| OpenRouter | `openrouter_provider.py` (reutilizado) | não |
| Gemini | `gemini_provider.py` | não |
| Cloudflare Workers AI | `cloudflare_provider.py` | não |
| SambaNova | `openai_compatible_provider.py` | não |
| Groq | `openai_compatible_provider.py` | não |
| Z.AI | `openai_compatible_provider.py` + allowlist GLM | não |
| Cohere | `openai_compatible_provider.py` (parser v2) | não |

Componentes novos:

- `domain/ai/provider_policy.py` — classificação, trial, elegibilidade.
- `application/ai/cost_guard.py` — barreira central de custo.
- `application/ai/provider_health.py` — circuit breaker por provedor.
- `application/ai/provider_router.py` — roteamento determinístico.
- `application/ai/multi_provider.py` — orquestrador e fallback.
- `infrastructure/ai/http_transport.py` — transporte testável.
- `presentation/api/ai.py` — `GET /ai/providers`.

## 4. Provedores efetivamente habilitados

**Nenhum.** Todos os novos provedores nascem com `*_ENABLED=false` e
`*_FREE_VERIFIED=false`. A OpenRouter permanece como na Fase 1, dependente de
`OPENROUTER_API_KEY` — ausente neste ambiente. Portanto:

- não houve inferência real;
- não houve consumo de franquia;
- não houve cobrança;
- não há homologação real declarada.

## 5. Bloqueios e justificativas

| Provedor | Motivo padrão |
|---|---|
| Gemini | gratuidade não verificada pelo operador; Free Tier usa dados para melhorar produtos |
| Cloudflare | gratuidade não verificada; Worker citado não está no repositório |
| SambaNova | gratuidade não verificada; condição muda ao vincular pagamento |
| Groq | gratuidade não verificada; limites mudam em 14/12/2026 |
| Z.AI | gratuidade não verificada; só modelos GLM Free da allowlist são aceitos |
| Cohere | trial sem validade ISO-8601 configurada ⇒ indisponível |
| OpenRouter | sem chave; preço zero continua validado em runtime |

## 6. Modelos validados

- **OpenRouter:** `baidu/ernie-5.5-flash-preview:free` e
  `nvidia/nemotron-3.5-super-vl:free` — preço 0 conferido nos metadados
  públicos em 2026-12-03 (Fase 1). A validação autenticada em runtime segue
  pendente.
- **Z.AI:** allowlist derivada da página oficial de preços em 2026-12-03 —
  `glm-4.7-flash` (texto), `glm-4.5-flash` (texto) e `glm-4.6v-flash` (visão).
  Modelos GLM pagos (`glm-5.x`, `glm-4.7`, `glm-4.6`, `Air`, `X`, `FlashX`)
  são recusados em código e deixam o provedor com `PROVIDER_NO_MODEL`.
- **Demais provedores:** nenhum modelo foi declarado validado. `GEMINI_MODEL`,
  `CLOUDFLARE_AI_MODEL`, `SAMBANOVA_MODEL`, `GROQ_MODEL` e `COHERE_MODEL` são
  obrigatórios e vazios por padrão; não foi inventada uma lista que a conta do
  usuário talvez não tenha.

## 7. Proteções de custo zero

1. Allowlist OpenRouter + preço de entrada/saída exatamente 0.
2. Classes `paid` sempre bloqueadas.
3. `free_only` obrigatório.
4. `billing_verified` explícito por provedor.
5. Trial exige validade conhecida e não expirada.
6. Limite diário local por provedor (20/dia; Cohere 10/dia) e RPM da Groq.
7. Z.AI com allowlist fechada de modelos GLM declarados Free; qualquer GLM
   pago é recusado antes de existir chamada.
8. Cota global/usuário/RPM/concorrência preservadas.
9. Circuit breaker por provedor + circuit global da cota.
10. HTTP 402 bloqueia o provedor até reinício.
11. Nenhum retry em 429 e nenhum fallback pago.
12. Contador ilegível ⇒ fail-closed.
13. `AI_ZERO_COST_ONLY=false` ou `AI_ALLOW_PAID_MODELS=true` ⇒ orquestrador
    nem é construído (devolve `NullProvider`).
14. Chaves somente no ambiente do servidor; painel não expõe segredo.

## 8. Testes executados

```
pytest tests/test_ai_openrouter_core.py tests/test_ai_provider.py \
  tests/test_ai.py tests/test_ai_providers.py tests/test_ai_referral_tools.py \
  tests/test_ai_tools_phase2.py tests/test_ai_multi_provider.py -q
```

```
201 passed in 17.48s
```

Composição: 166 anteriores + 34 em `test_ai_multi_provider.py` + 1 endpoint
`/ai/providers`. Os 6 testes novos cobrem a Z.AI: allowlist GLM gratuita,
endpoint/Bearer oficiais, modelo pago bloqueado, perfil `capped_free` elegível,
não verificado bloqueado e roteamento de visão.

Cobertura multi-provedor: franquia paga/não verificada/trial inválido, limite
diário, banco indisponível, circuit breaker, prioridade, visão, fallback,
nenhum elegível, bloqueio após 402, privacidade antes do envio, injection,
ausência de segredos, parsing Gemini/Cloudflare/Groq/Z.AI/Cohere.

Verificações adicionais:

- `ruff check` em todos os arquivos novos/alterados: **All checks passed**.
- App importado: **17 caminhos / 18 operações em `/ai`** no OpenAPI, incluindo
  `/ai/providers`.
- Nenhuma migração nova foi necessária (as cotas usam `ai_usage_events`, da
  Fase 1; o campo `provider` já existia).

### Falhas

- Nenhuma falha na execução final.
- Durante o desenvolvimento, 6 testes do orquestrador falharam porque a
  sanitização usava a política de um modelo da allowlist OpenRouter; a
  correção foi sanitizar por mensagem, independente de provedor. Depois disso,
  28/28 passaram.

## 9. Arquivos alterados nesta expansão

Criados:

- `backend/app/domain/ai/provider_policy.py` (inclui `ProviderKind.ZAI`)
- `backend/app/domain/ai/model_policy.py` — allowlist `ZAI_FREE_MODELS`
- `backend/app/application/ai/cost_guard.py`
- `backend/app/application/ai/provider_health.py`
- `backend/app/application/ai/provider_router.py`
- `backend/app/application/ai/multi_provider.py`
- `backend/app/infrastructure/ai/http_transport.py`
- `backend/app/infrastructure/ai/openai_compatible_provider.py`
- `backend/app/infrastructure/ai/gemini_provider.py`
- `backend/app/infrastructure/ai/cloudflare_provider.py`
- `backend/tests/test_ai_multi_provider.py`
- `docs/gasflow-ai/MULTI-PROVIDER.md`
- `docs/gasflow-ai/RELATORIO-MULTI-PROVIDER.md`

Modificados:

- `backend/app/core/config.py` — configuração dos sete provedores.
- `backend/app/application/ai/provider_factory.py` — modo `multi` + ficha/adaptador Z.AI.
- `backend/app/application/ai/quota_service.py` — provedor por evento.
- `backend/app/presentation/api/ai.py` — `/ai/providers` e status multi.
- `.env.example` — variáveis dos provedores.
- `backend/tests/test_ai_provider.py` — teste do painel.

## 10. Pendências

1. Configurar as chaves/modelos no Home Server e marcar `*_FREE_VERIFIED=true`
   **somente após** conferir a conta e o plano de cada provedor.
2. Confirmar no painel `/ai/providers` que cada bloqueio esperado sumiu.
3. Executar uma única chamada mínima por provedor habilitado e conferir o
   consumo na conta do fornecedor. Sem essa evidência, não há homologação.
4. Definir `COHERE_TRIAL_EXPIRATION` com a data real do trial.
5. Configurar `ZAI_MODEL` apenas com um identificador da allowlist Free
   (`glm-4.7-flash`, `glm-4.6v-flash` ou `glm-4.5-flash`) e marcar
   `ZAI_FREE_VERIFIED=true` somente após conferir a conta no Z.AI.
6. Informar a URL do Worker Cloudflare existente, se ele for usado como proxy;
   caso contrário, o modo REST exige `CLOUDFLARE_ACCOUNT_ID`.
7. Revisar os termos de privacidade de cada provedor antes de enviar qualquer
   conteúdo de cliente (o Free Tier do Gemini treina com dados).
8. Unificar os heads Alembic pré-existentes (`d2_003` e a linha principal)
   antes de um deploy que dependa de `alembic upgrade head`.

## 11. Estado do Git no encerramento

- Nenhum commit, push ou deploy.
- Todas as alterações permanecem na worktree, incluindo as 28 preexistentes.
- `git status` contém os arquivos das Fases 1 e 2 e desta expansão; nenhuma
  remoção foi feita.
