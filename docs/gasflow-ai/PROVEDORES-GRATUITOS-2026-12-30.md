# GasFlow AI — Auditoria de Provedores Gratuitos (30/12/2026)

> **Nota de revalidação (30/12/2026):** a tentativa de consultar as páginas oficiais
> nesta data falhou porque as ferramentas de busca/leitura web estavam indisponíveis. Os limites,
> preços e termos abaixo são a classificação conservadora da rodada anterior; **nenhum deles foi
> revalidado online agora**. Provedores condicionais continuam bloqueados por padrão.

## 1. Escopo e fontes

- Repositório obrigatório analisado: `https://github.com/RitOnchain/awesome-free-ai-apis`
  (README, `providers/README.md`, `providers/permanent-free.md`, `providers/no-card.md`).
  - Conteúdo declara 89 provedores, 82 sem cartão, verificado pelo próprio repositório em 2026-12-10.
  - **A lista é fonte de terceiros, não prova de gratuidade atual.** Cada candidato abaixo foi
    classificado considerando: existência do serviço, possibilidade de cobrança/cartão, estabilidade
    e aderência ao GasFlow. Páginas oficiais de alguns provedores foram apenas verificadas quanto à
    disponibilidade nesta rodada (conteúdo dinâmico); limites e termos completos **não** foram
    revalidados integralmente aqui.
- Política do GasFlow mantida: somente free-only, sem cartão, sem faturamento automático, sem
  fallback pago, sem Ollama. Nenhum provedor novo foi integrado nesta rodada.

## 2. Provedores já presentes no código (com guarda de custo zero)

| Provedor | Classe no código | Classificação nesta auditoria | Observação |
|---|---|---|---|
| OpenRouter | `recurring_free` | **Aprovado** (com a guarda existente) | Modelo só é usado se preço 0 validado em runtime no catálogo; allowlist de modelos. Requer chave. |
| Google Gemini | `capped_free` | **Condicional** | Free tier existe, mas exige `*_FREE_VERIFIED=true` e limites oficiais mudam; revalidar preços/limites antes de habilitar. |
| Groq | `capped_free` | **Condicional** | Free Plan com RPM/TPM; exige verificação explícita e limite local; sem fallback pago. |
| Z.AI (GLM) | `capped_free` | **Condicional** | Allowlist própria de modelos `glm-*-flash`; qualquer modelo fora da allowlist é pago e bloqueado. |
| Cohere | `trial` | **Condicional** | Trial com validade; exige `COHERE_TRIAL_EXPIRATION` válida. Não é gratuito permanente. |
| SambaNova Cloud | `capped_free` | **Condicional** | Gratuito até vincular pagamento; exige verificação humana registrada. |
| Cloudflare Workers AI | removido do código | **Reprovado** | Proibido reintroduzir Cloudflare conforme diretriz operacional. |

## 3. Candidatos do repositório (não integrados)

Classificação conservadora. Sem integração sem antes resolver a pendência.

| Provedor | O que a lista informa | Cartão | Classificação | Pendência para aprovação |
|---|---|---|---|---|
| OVH AI Endpoints | 26 modelos, free tier sem cartão; 2 RPM anônimo / 400 RPM com chave paga | Não | **Condicional** | Confirmar oficialmente que a chave gratuita não gera cobrança e limites para o Brasil. |
| Kilo AI Gateway | 11 modelos free, 200 req/h por IP | Não | **Não comprovado** | Verificar termos oficiais, retenção de dados e política comercial. |
| BlockRun | 9 modelos abertos sem chave/conta | Não exige conta | **Não comprovado** | Origem/privacidade dos modelos e limites não publicados; risco alto para dados de clientes. |
| Pollinations.ai | 5 modelos; exige chave; uso pago por "Quest Pollen" | Não | **Não comprovado** | Modelo de créditos pode acabar/gerar cobrança; validar termos. |
| AI Horde | Filas comunitárias, kudos para prioridade | Não | **Não comprovado** | Raised privacy risk: inferência em nós de terceiros/voluntários. |
| SEA-LION API | 4 modelos, 10 req/min | Não | **Não comprovado** | Foco regional Ásia; validar idioma pt-BR e privacidade. |
| FreeInference | 3 modelos, sem limite publicado | Não | **Não comprovado** | Sem documentação oficial suficiente sobre retenção/uso comercial. |
| Logfare | 3 modelos, fair-use | Não | **Não comprovado** | Limites e termos não publicados. |
| Z.AI (GLM) | 3 modelos free, ~1.000 req/dia | Não | **Condicional** | Já integrado com allowlist; revalidar preços oficiais. |
| Google AI Studio / Gemini | 8 modelos free | Não | **Condicional** | Já integrado; revalidar limites oficiais. |
| Groq | 6 modelos free, 30 RPM | Não | **Condicional** | Já integrado; revalidar limites oficiais. |
| OpenRouter | modelos free com limites | Não | **Aprovado** | Guarda de preço 0 em runtime já implementada. |
| Cohere | 10 modelos, trial 1.000 chamadas/mês | Não | **Condicional** | Trial, não permanente. |
| Mistral/outros provedores da lista | créditos renováveis ou trial único | Varia | **Reprovado / Não comprovado** | Trials com cartão, créditos únicos ou sem documentação oficial não atendem à política free-only permanente sem análise caso a caso. |

A lista completa do repositório contém ainda provedores de trial único (ex.: Cerebras, Tencent
TokenHub, Hyperbolic, Qwen, Friendli, Inception, Mixedbread, Replicate, Upstage, etc.) e gateways
com créditos iniciais. Para o GasFlow, **créditos de trial e cartão em arquivo são reprovados por
padrão**, pois podem converter em cobrança automática ou expirar sem aviso.

## 4. Política aplicada ao GasFlow

- Não integrar provedor classificado como Condicional, Reprovado ou Não comprovado sem resolver a
  pendência e obter autorização.
- Não usar fallback para provedor pago; `PolicyGate` exige `AI_ZERO_COST_ONLY=true` e
  `AI_ALLOW_PAID_MODELS=false`.
- Chaves somente em variáveis de ambiente/cofre; nunca em código, Git, logs ou frontend.
- Dados pessoais de clientes: continuar usando redação de PII antes de qualquer chamada externa e
  priorizar processamento mínimo/local (sem Ollama).
- Antes de habilitar qualquer provedor novo, registrar a revalidação de termos, privacidade,
  retenção de dados, uso comercial, limites e ausência de cartão/cobrança automática.
