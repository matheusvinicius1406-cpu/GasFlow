# GASFLOW — FASE E: IA multi-provider

Data: 2026-12-13

## E.1 Camada existente (verificada no código)

- `app/application/ai/provider_factory.py` — escolhe o provedor:
  `AI_PROVIDER=multi` → orquestrador; `openrouter` → núcleo OpenRouter;
  `openai`/`hf`/`mock`; qualquer outro → `NullProvider` (degradação graciosa).
- `app/application/ai/multi_provider.py` — orquestrador único:
  privacidade/injection → classificação → Cost Guard → provedor → validação →
  cota/auditoria. Fallback só entre provedores aprovados pelo Cost Guard; não
  existe caminho de código para provedor pago.
- Guards: `cost_guard.py`, `privacy_guard.py`, `quota_service.py`,
  `provider_health.py`, `model_router.py`.
- Provedores: OpenRouter, Gemini, Groq, SambaNova, z.ai, Cohere, Cloudflare,
  HuggingFace (cliente compatível), mock e null.

## E.2 Configuração encontrada

`.env` da raiz:

```
AI_PROVIDER=multi
AI_ENABLED=true
AI_ZERO_COST_ONLY=true
GEMINI_ENABLED=false
GROQ_ENABLED=false
SAMBANOVA_ENABLED=false
ZAI_ENABLED=false
COHERE_ENABLED=false
CLOUDFLARE_ENABLED=false
```

Chaves: **todas vazias** (`OPENROUTER_API_KEY`, `GEMINI_API_KEY`,
`GROQ_API_KEY`, `SAMBANOVA_API_KEY`, `ZAI_API_KEY`, `COHERE_API_KEY`,
`CLOUDFLARE_API_TOKEN`). Só `HF_TOKEN` tem valor (37 caracteres).

## E.3 Testes executados

```
pytest -m "not slow and not live" tests/test_ai*.py
→ 173 passed
```

Cobre: contrato de provedor, orquestrador multi-provider, núcleo OpenRouter,
limites operacionais, segurança e degradação sem credencial.

## E.4 O que NÃO foi possível testar

Chamada real a cada provedor (autenticação, modelo, latência, consumo,
401/402/429, fallback real). Sem chave, qualquer resultado seria artificial.

**Isto é BLOQUEADO por credencial, não por código.**

## E.5 Como destravar (passos do usuário)

1. Criar chaves gratuitas nos provedores desejados.
2. Gravar no `.env` da raiz e no `.env` do Home Server:
   `OPENROUTER_API_KEY=...`, `GEMINI_API_KEY=...`, `GROQ_API_KEY=...`,
   `SAMBANOVA_API_KEY=...`, `ZAI_API_KEY=...`, `COHERE_API_KEY=...`.
3. Ligar os que forem usados (`GEMINI_ENABLED=true` etc.) e manter
   `AI_ZERO_COST_ONLY=true`.
4. Rodar `pytest tests/test_provider_live_real.py -m live` no backend e
   `POST /ai/test` autenticado.

Nenhuma chave deve ir para o APK, o frontend, o Git ou relatório.

## Estado da fase

| Item | Estado |
|---|---|
| Camada multi-provider | IMPLEMENTADA (código existente, 173 testes) |
| Configuração central | IMPLEMENTADA |
| Chamada real por provedor | BLOQUEADA (sem chaves) |
| Fallback real entre provedores | BLOQUEADA |
| Integração no painel/desktop | NÃO EXECUTADA nesta janela |
