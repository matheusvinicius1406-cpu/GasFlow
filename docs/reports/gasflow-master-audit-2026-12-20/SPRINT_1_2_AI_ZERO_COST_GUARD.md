# Sprint 1.2 — Guarda de custo zero nos providers diretos de IA

Data: 2026-12-20
Escopo: `backend/app/application/ai/provider_factory.py`, testes de IA e correções de tipagem que bloqueavam a CI.
Política preservada: orçamento US$ 0,00; `AI_ZERO_COST_ONLY=true`; `AI_ALLOW_PAID_MODELS=false`; `AI_PROVIDER=multi`.

## 1. Problema original

A auditoria encontrou caminhos diretos de construção de providers que não aplicavam a política de custo zero:

- `get_llm_provider()` com `AI_PROVIDER=openai`;
- `get_llm_provider()` com `AI_PROVIDER=hf`;
- `get_renamer_provider()` com `RENOMEADOR_IA_PROVIDER=hf`.

Nesses caminhos, uma credencial presente (ou apenas `HF_TOKEN`) era suficiente para instanciar `OpenAIProvider` ou `HuggingFaceProvider`, mesmo com os flags de custo zero ativos.

O arquivo de patch `gasflow-ai-zero-cost-direct-provider-guard.patch` não foi encontrado no repositório nem nos arquivos disponibilizados. A correção foi reconstruída a partir das instruções da missão, sem aplicar nenhum patch externo.

## 2. Caminhos vulneráveis encontrados

| Caminho | Comportamento anterior | Comportamento novo |
|---|---|---|
| `AI_PROVIDER=openai` | Instanciava `OpenAIProvider` direto | Bloqueado sem opt-in duplo; retorna `NullProvider` |
| `AI_PROVIDER=hf` | Instanciava `HuggingFaceProvider` direto | Bloqueado sem opt-in duplo; retorna `NullProvider` |
| `RENOMEADOR_IA_PROVIDER=hf` | Instanciava `HuggingFaceProvider` só checando token | Bloqueado sem opt-in duplo; retorna `None` e o parser determinístico segue |

## 3. Arquivos alterados

- `backend/app/application/ai/provider_factory.py` — helper central e guardas nas três rotas.
- `backend/tests/test_ai_paid_provider_guard.py` — novo teste hermético (matriz de flags + caminhos + regressões).
- `backend/tests/test_ai_providers.py` — `test_factory_openai` agora usa opt-in explícito.
- `backend/app/infrastructure/ai/openrouter_client.py` — renomeia variável local que sombreava `messages` (correção de mypy preexistente).
- `backend/app/infrastructure/ai/openrouter_provider.py` — normaliza `configured` para `int` (correção de mypy preexistente).

## 4. Regra central de autorização

```python
def paid_providers_explicitly_authorized() -> bool:
    return settings.ai_zero_cost_only is False and settings.ai_allow_paid_models is True
```

Ambos os flags precisam estar explicitamente configurados. `AI_ALLOW_PAID_MODELS=true` isolado não autoriza nada.

## 5. Matriz das quatro combinações

| AI_ZERO_COST_ONLY | AI_ALLOW_PAID_MODELS | Resultado |
|---|---|---|
| `true` | `false` | Bloquear |
| `true` | `true` | Bloquear |
| `false` | `false` | Bloquear |
| `false` | `true` | Permitir somente o caminho explicitamente autorizado |

Coberta por `test_paid_authorization_requires_both_flags` e pelos testes de `openai`, `hf` e renomeador.

## 6. Testes criados e resultados

Comandos executados em `backend/` com `.venv-ci/Scripts/python.exe`:

- Testes específicos (`test_ai_paid_provider_guard.py`, `test_ai_providers.py`, `test_ai_provider.py`, `test_ai_operational_boundaries.py`, `test_ai_openrouter_core.py`): **102 passed**.
- Suíte completa (`pytest tests/ -q`): **3270 passed, 41 skipped**, 4 warnings, 1266.01s.
- `ruff check app tests`: **All checks passed**.
- `vulture app --min-confidence 80`: **sem achados**.
- `mypy app`: inicialmente **3 erros preexistentes** em `openrouter_client.py:125,134` e `openrouter_provider.py:318` (mesmo resultado do baseline local e da CI anterior em `82b348f`). Corrigidos em `527aa8e`; após a correção: **Success: no issues found in 396 source files**.

Cobertura dos testes novos:

- matriz das quatro combinações de flags;
- `openai` com flags seguras → `NullProvider`, com asserção de que `OpenAIProvider` não é instanciado;
- `openai` com opt-in explícito → `OpenAIProvider`, sem inferência;
- `hf` com flags seguras e com apenas um flag → `NullProvider`, sem instanciar `HuggingFaceProvider`;
- `hf` com opt-in explícito → `HuggingFaceProvider`, sem inferência;
- renomeador `hf` com flags seguras e com apenas um flag → `None`;
- renomeador `hf` com opt-in explícito → `HuggingFaceProvider`;
- provider desconhecido → `NullProvider`;
- `AI_PROVIDER=ollama` → `NullProvider` (Ollama continua ausente).

Regressões de `multi`, OpenRouter, catálogo gratuito, preço ausente, taxa adicional e modelo pago seguem cobertas por `test_ai_openrouter_core.py` e `test_ai_multi_provider.py` (executados na suíte completa).

## 7. Auditoria de instâncias diretas de providers

Busca global em `backend/` por `OpenAIProvider(`, `HuggingFaceProvider(`, `get_llm_provider(`, `get_renamer_provider(`, `build_openrouter_provider(`, `build_multi_provider(`:

| Ocorrência | Classificação | Resultado |
|---|---|---|
| `app/application/ai/provider_factory.py` (`OpenAIProvider(` / `HuggingFaceProvider(`) | factory operacional | protegido por `paid_providers_explicitly_authorized()` |
| `app/infrastructure/ai/factory.py` | módulo legado | apenas reexporta `get_llm_provider()`; herda a guarda |
| `app/infrastructure/ai/openai_provider.py`, `huggingface_provider.py` | implementação de provider | classes apenas; sem instanciação direta de produção |
| `app/presentation/api/ai.py`, `whatsapp/gateway.py`, `whatsapp/cloud_webhook.py`, `application/contacts/service.py` | chamadores operacionais | usam `get_llm_provider()` / `get_renamer_provider()`; protegidos |
| `scripts/renomear_agenda_local.py` | script operacional | usa `get_renamer_provider()`; protegido |
| `tests/test_renamer_ai.py` | teste | instancia provider com token fictício, sem rede (hermético) |
| `build_openrouter_provider()` / `build_multi_provider()` | factory operacional | mantêm as proteções próprias de custo zero; não foram enfraquecidas |

Não foi encontrado caminho de produção que instancie `OpenAIProvider` ou `HuggingFaceProvider` fora de `provider_factory.py`. Nenhuma classe de provider foi alterada para esconder o problema.

## 8. Confirmação de ausência de API real nos testes

Todos os testes usam `monkeypatch`, providers falsos ou credenciais fictícias (`sk-fake-test-key`, `hf_fake_test_token`). Nenhuma inferência foi executada e nenhuma chave do `.env` foi lida para chamadas.

## 9. Configuração operacional preservada

Conferido nos arquivos locais (não versionados):

- `.env`: `AI_PROVIDER=multi`, `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`;
- `.env.production`: `AI_PROVIDER=multi`, `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`;
- `backend/.env`: sem essas chaves (herda os defaults seguros).

Nenhum arquivo `.env` foi alterado. Nenhum segredo foi adicionado ao Git. Nenhuma dependência foi introduzida. Desktop, Mobile, WhatsApp, banco e Home Server não foram alterados.

## 10. Commit, push e CI

- `0eec88e` — `fix(ai): enforce explicit opt-in for paid-capable providers` (guarda + testes). Push normal para `origin/main` confirmado (`82b348f..0eec88e`).
- `527aa8e` — `fix(ai): resolve preexisting mypy errors in OpenRouter adapters`. Push normal confirmado (`0eec88e..527aa8e`).

CI do commit `0eec88e` (`CI` run 50649355497): **failure** apenas no job Backend, no passo `mypy app`, pelos 3 erros preexistentes; Frontend, WhatsApp, Driver Mobile, Agent, Desktop, Migrations e E2E passaram; Trivy ficou skipped por depender do Backend.

CI do commit `527aa8e` (`CI` run 50650129443): **success** em todos os jobs — Backend (ruff + vulture + mypy + pytest), Frontend, WhatsApp, Driver Mobile, Agent, Desktop, Migrations e Trivy. E2E (run 50650129658): **success**. Build & Push Images (run 50650129508): **success**.

## 11. Critérios de conclusão

- [x] Três caminhos vulneráveis protegidos.
- [x] Guarda centralizada em uma única função.
- [x] Quatro combinações de flags testadas.
- [x] OpenAI e HF bloqueados no modo de custo zero.
- [x] Renomeador HF bloqueado no modo de custo zero.
- [x] Opt-in explícito funciona nos testes sem inferência.
- [x] Multi e OpenRouter preservados.
- [x] Sem fallback pago e sem Ollama.
- [x] Ruff, mypy e Vulture passando.
- [x] Suíte completa do backend passando.
- [x] Diff revisado, sem segredos nem mudança operacional.
- [x] Relatório da sprint criado.
- [x] Commit e push normais comprovados.
- [x] CI consultada e verde em `527aa8e` (todos os jobs, incluindo Backend e Trivy).
