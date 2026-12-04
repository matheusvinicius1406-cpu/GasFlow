# GasFlow AI — Arquitetura Multi-Provedor (custo zero)

- **Worktree:** `GasFlow-f8`
- **Data:** 2026-12-03 (atualizado em 2026-12-04)
- **Orçamento permitido:** **US$ 0,00**
- **Modo de ativação:** `AI_PROVIDER=multi` (default)
- **Estado padrão:** todos os provedores novos **desabilitados e não verificados**
- **Ollama:** removido da operação (sem inferência local, health check ou pull)
- **Cloudflare:** fora da rota operacional nesta etapa (`ENABLED=false`,
  `FREE_VERIFIED=false`, modelo vazio; ausente da prioridade default)

> Conclusão e evidências desta etapa: `RELATORIO-FINAL-CONCLUSAO.md`.

---

## 1. Fluxo

```
Desktop / Mobile / Backend
        │
        ▼
  AI Orchestrator (MultiProviderOrchestrator)
        │  1. sanitiza PII/credenciais + marca prompt injection
        │  2. classifica a tarefa localmente
        ▼
  Provider Router (determinístico, prioridade + capacidade)
        │
        ▼
  Cost Guard (franquia, verificação, limite diário, circuit breaker)
        │  bloqueou? → não chama ninguém
        ▼
  Adaptador elegível (OpenRouter/Gemini/Cloudflare/SambaNova/Groq/Z.AI/Cohere)
        │
        ▼
  Resposta / fallback apenas para outro provedor elegível
```

Não existe caminho de código que use modelo pago. Se nenhum provedor for
elegível, a resposta é `AI_NO_FREE_PROVIDER`; o sistema não "tenta pagar".

## 2. Classificação das franquias

| Provedor | Classe | Base da classificação | Bloqueio padrão |
|---|---|---|---|
| OpenRouter | `recurring_free` | allowlist + preço 0 validado em runtime | sem chave / preço ≠ 0 |
| Google Gemini | `capped_free` | Free Tier sem faturamento vinculado | `GEMINI_FREE_VERIFIED=false` |
| Cloudflare Workers AI | `capped_free` | 10.000 Neurons/dia no plano Free | `CLOUDFLARE_FREE_VERIFIED=false` |
| SambaNova Cloud | `capped_free` | uso gratuito até vincular pagamento | `SAMBANOVA_FREE_VERIFIED=false` |
| GroqCloud | `capped_free` | Free Plan com limites por modelo | `GROQ_FREE_VERIFIED=false` |
| Z.AI | `capped_free` | modelos GLM listados como Free na página oficial | `ZAI_FREE_VERIFIED=false` |
| Cohere | `trial` | trial key com 1.000 chamadas/mês | sem `COHERE_TRIAL_EXPIRATION` válida |

Fontes consultadas em 2026-12-03: documentação de rate limits/preços de cada
provedor (Gemini rate limits e billing; Cloudflare Workers AI pricing; Groq
rate limits; SambaNova e Cohere free/trial; Z.AI pricing). Limites mudam sem
aviso: a classificação precisa ser reconferida antes de habilitar.

### Z.AI — allowlist própria de modelos gratuitos

A Z.AI não autoriza “todos os GLM”. O código só aceita os identificadores
abaixo, listados como **Free** na página oficial de preços
(`docs.z.ai/guides/overview/pricing`, consultada em 2026-12-03):

| Modelo | Modalidade | Visão |
|---|---|---|
| `glm-4.7-flash` | texto | não |
| `glm-4.6v-flash` | texto + imagem | sim |
| `glm-4.5-flash` | texto (em transição para o 4.7 Flash) | não |

Qualquer outro identificador GLM — `glm-5.x`, `glm-4.7`, `glm-4.6`,
`glm-4.5-air`, `*-flashx`, etc. — é **pago** e deixa o provedor sem modelo,
resultando em `PROVIDER_NO_MODEL`. A allowlist vive em
`domain/ai/model_policy.py` (`ZAI_FREE_MODELS`) e só muda com revisão de preço.

> **“Free tier” na página não é verificação.** O campo `*_FREE_VERIFIED` é uma
> decisão humana registrada. Enquanto for `false`, o provedor fica bloqueado
> mesmo com chave e modelo configurados.

## 3. Regras do Cost Guard

Uma chamada só ocorre se **todas** forem verdadeiras:

1. `enabled=true`;
2. classe diferente de `paid`;
3. `free_only=true` (não aceita faturamento);
4. `billing_verified=true`;
5. existe modelo configurado;
6. trial com validade conhecida e não expirada;
7. limite diário local não atingido;
8. circuit breaker do provedor fechado;
9. contador de uso do dia pôde ser lido (senão fail-closed).

Além disso:

- `AI_ZERO_COST_ONLY=true` e `AI_ALLOW_PAID_MODELS=false` são pré-requisitos
  para o orquestrador existir;
- resposta HTTP `402` (`AI_PAYMENT_REQUIRED`) bloqueia o provedor até o
  reinício do processo;
- `429` não é repetido: o fallback só acontece para **outro** provedor já
  elegível;
- a cota global (`AI_GLOBAL_DAILY_LIMIT`, `AI_USER_DAILY_LIMIT`,
  `AI_GLOBAL_RPM_LIMIT`) continua valendo para o conjunto.

### Correções de 2026-12-04

- **Escrita não executa mais no chat**: `AIEngine` só chama ferramenta quando
  `requires_confirmation=False`. Um intent de escrita devolve
  `requires_confirmation=True` e fica pendente de aprovação humana registrada
  (`AIToolExecutor`/`ai_actions`); antes, `create_order` era executado apesar
  do `requires_confirmation=True`.
- **Kill switch real**: `POST /ai/chat` e `POST /ai/test` conferem
  `ai.enabled` **antes** de tocar no provedor. Antes, `/ai/test` chamava a
  inferência mesmo com a IA desligada e o chat cacheado ignorava o toggle.
- **Variante paga recusada**: a resposta da OpenRouter só é aceita se for o
  mesmo modelo **e** a mesma variante gratuita. Antes, `modelo:paid` era aceito
  para uma requisição `modelo:free` (risco de cobrança silenciosa).
- **Mobile integrado**: `askAssistant` usa somente `/ai/chat` com o JWT da sessão
  principal; a tela Assistente é acessível pela Rota do Dia. Nenhum provedor é
  chamado pelo aplicativo.

## 4. Roteamento determinístico

| Tarefa | Ordem |
|---|---|
| conversa, classificação, resumo, rascunho | `priority` (rápido) |
| análise, revisão, documento | `advanced_priority` |
| visão (imagem) | apenas provedores com `supports_vision` |

Prioridade padrão: `openrouter,groq,zai,gemini,sambanova,cohere` — **Cloudflare
fora da rota** nesta entrega (`CLOUDFLARE_ENABLED=false`,
`CLOUDFLARE_FREE_VERIFIED=false`, modelo vazio). Configurável em
`AI_PROVIDER_PRIORITY`. A decisão inteira é local; nenhuma chamada é gasta
para descobrir qual provedor usar.

## 5. Adaptadores

| Arquivo | Provedor | Protocolo |
|---|---|---|
| `infrastructure/ai/openrouter_provider.py` | OpenRouter | já existente (Fase 1) |
| `infrastructure/ai/gemini_provider.py` | Gemini | `generateContent` REST |
| `infrastructure/ai/cloudflare_provider.py` | Workers AI | REST da conta **ou** Worker existente |
| `infrastructure/ai/openai_compatible_provider.py` | Groq, SambaNova, Z.AI, Cohere | Chat Completions / Cohere v2 |

Cloudflare: se `CLOUDFLARE_AI_WORKER_URL` estiver definido, o adaptador usa o
Worker já configurado; senão chama a API REST da conta. Nenhum Worker,
namespace ou plano é criado pelo backend.

Z.AI: API OpenAI-compatible em `https://api.z.ai/api/paas/v4/chat/completions`,
autenticação `Authorization: Bearer <ZAI_API_KEY>`. O adaptador é transporte
puro; preço, cota e fallback são decididos pelo Cost Guard e pelo roteador. A
chave nunca aparece na URL nem no painel.

## 6. Privacidade

Todos os provedores passam pelo mesmo tratamento, uma única vez:

1. CPF, CNPJ, telefone, e-mail, CEP, endereço, cartão, nome rotulado e
   credenciais são substituídos por placeholders;
2. resíduo detectável bloqueia o envio;
3. rótulos de prompt injection adicionam uma mensagem de sistema reafirmando
   que o conteúdo é dado não confiável;
4. permissões e ferramentas continuam validadas no backend — texto nunca
   concede poder.

O Gemini Free Tier usa conteúdo para melhorar produtos Google (e pode ter
revisão humana). Por isso ele só deve ser habilitado com dados já sanitizados
e **nunca** para informação confidencial. O mesmo vale para qualquer provedor
gratuito com termos equivalentes.

## 7. Variáveis de ambiente

Todas as variáveis estão documentadas em `.env.example`. Resumo:

```env
AI_PROVIDER=multi
AI_PROVIDER_PRIORITY=openrouter,groq,gemini,cloudflare,sambanova,zai,cohere

GEMINI_ENABLED=false
GEMINI_FREE_VERIFIED=false
GEMINI_API_KEY=
GEMINI_MODEL=
GEMINI_DAILY_LIMIT=20

CLOUDFLARE_ENABLED=false
CLOUDFLARE_FREE_VERIFIED=false
CLOUDFLARE_API_TOKEN=
CLOUDFLARE_ACCOUNT_ID=
CLOUDFLARE_AI_MODEL=
CLOUDFLARE_AI_WORKER_URL=
CLOUDFLARE_DAILY_LIMIT=20

SAMBANOVA_ENABLED=false
SAMBANOVA_FREE_VERIFIED=false
SAMBANOVA_API_KEY=
SAMBANOVA_MODEL=
SAMBANOVA_DAILY_LIMIT=20

GROQ_ENABLED=false
GROQ_FREE_VERIFIED=false
GROQ_API_KEY=
GROQ_MODEL=
GROQ_DAILY_LIMIT=20
GROQ_RPM_LIMIT=5

ZAI_ENABLED=false
ZAI_FREE_VERIFIED=false
ZAI_API_KEY=
ZAI_MODEL=            # glm-4.7-flash | glm-4.6v-flash | glm-4.5-flash
ZAI_BASE_URL=https://api.z.ai/api/paas/v4
ZAI_DAILY_LIMIT=20

COHERE_ENABLED=false
COHERE_FREE_VERIFIED=false
COHERE_API_KEY=
COHERE_MODEL=
COHERE_DAILY_LIMIT=10
COHERE_TRIAL_EXPIRATION=
```

Chaves ficam apenas no ambiente do Home Server. Não há chave no repositório,
no frontend, em logs ou em respostas HTTP.

## 8. Painel

`GET /ai/providers` (e `/api/v1/ai/providers`) devolve, sem segredos:

- provedor, classe de franquia, habilitado, `free_only`, `billing_verified`;
- modelos configurados, limites, suporte a visão;
- validade do trial, prioridade;
- último erro, quota restante, estado do circuit breaker;
- `eligible` e `block_reason` (motivo exato do bloqueio).

A rota é somente leitura. Habilitar um provedor exige alterar o ambiente do
servidor — a proteção de custo não é um toggle de interface.

## 9. Testes

`tests/test_ai_multi_provider.py` cobre: bloqueio por classe paga, não
verificado, sem modelo, trial ausente/expirado; prioridade e visão; limite
diário; fail-closed sem banco; circuit breaker; fallback só entre elegíveis;
nenhum provedor elegível; bloqueio definitivo após `402`; erro final; privacy
antes do envio; aviso de injection; ausência de segredos no painel; parsing e
mapeamento de erro dos adaptadores Gemini, Cloudflare (Worker e REST), Groq,
Z.AI e Cohere; allowlist GLM gratuita (modelo pago bloqueado), endpoint/Bearer
da Z.AI e roteamento de visão para `glm-4.6v-flash`.

## 10. Limitações desta entrega

- Nenhuma chamada real foi executada: as chaves não estão presentes no
  ambiente desta worktree. Implementação ≠ homologação. Isso vale também para
  a Z.AI: o adaptador e a allowlist foram testados com transporte falso.
- O Worker Cloudflare citado pelo usuário não está neste repositório; o
  adaptador aceita a URL do Worker, mas não foi possível inspecioná-lo.
- Modelos por provedor são configuração vazia de propósito; não foi inventada
  uma lista que a conta do usuário talvez não tenha acesso.
- Limites diários locais são conservadores e independentes dos limites
  oficiais; mudanças de franquia exigem nova verificação humana.
