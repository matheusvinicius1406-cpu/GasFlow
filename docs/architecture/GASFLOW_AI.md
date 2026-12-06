# Arquitetura do GasFlow AI

A IA é um serviço **interno** do backend, com camada de domínio própria e
providers plugáveis — não é um aplicativo separado.

## Estrutura

```
backend/app/
├── domain/ai/            # conversation, intent, provider (interface), tools, repository
├── application/ai/       # engine, context, prompts, provider_factory, tools_impl
├── infrastructure/ai/    # openai, ollama, huggingface, mock, null, models, repositories
└── presentation/api/ai.py  # endpoints (chat, sugestões, ferramentas)
```

## Providers

| Provider | Uso |
|---|---|
| `openai_provider.py` | API compatível OpenAI |
| `ollama_provider.py` | modelo local |
| `huggingface_provider.py` | inferência HF |
| `mock_provider.py` | testes determinísticos |
| `null_provider.py` | IA desligada (degrada com segurança) |

`provider_factory` escolhe o provider por configuração. Credenciais ficam em
variáveis de ambiente (ver `.env.example` / `backend/app/core/config.py`); o
`null_provider` garante que a ausência de chave **não derruba** o sistema.

## Tools (function calling)

`domain/ai/tools.py` e `application/ai/tools_impl.py` expõem ações de negócio à
IA (consulta de cliente, atualização de endereço com confirmação, etc.). Testes:
`tests/test_ai_referral_tools.py`, `tests/test_address_tool_and_reactivation.py`.

Regra de segurança já presente no produto: a IA **propõe**, o operador
**confirma** ações que alteram dados sensíveis.

## Contexto e prompts

`application/ai/context.py` monta o contexto (cliente, pedido, histórico) e
`prompts.py` centraliza os templates em português. Áudio é transcrito por
`audio/` e entra no mesmo fluxo.

## Endpoints

`presentation/api/ai.py` (~757 linhas) expõe chat, sugestões de endereço e
ferramentas. Endpoint de configuração em `settings/ai` no painel.

## Observações para o módulo Marketing

- A arquitetura de **tools + provider factory** é reutilizável para
  `marketing.ai` (planejar campanha, analisar resultados) sem criar outro
  motor de IA.
- Recomenda-se um novo conjunto de tools com escopo de marketing, todas
  **read-only** por padrão; ações que geram gasto exigem aprovação explícita
  (ver [marketing/ARCHITECTURE.md](../marketing/ARCHITECTURE.md)).

## Limitações atuais

- Não há orquestração de jobs longos (a IA responde síncrono no request).
- Não há avaliação/telemetria de qualidade de resposta.
- Não há limite de custo por tenant implementado no módulo de IA (verificar em
  `core/config.py` antes de assumir).
