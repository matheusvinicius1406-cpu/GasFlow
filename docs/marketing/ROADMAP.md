# Roadmap — GasFlow Marketing

Esforço expresso em **complexidade** (S/M/L/XL), não em prazo. Cada fase tem
critério de conclusão objetivo. Nenhuma fase começa sem a anterior aceita.

## M1 — Organização e documentação

**Objetivo:** base confiável para evoluir.

| Entrega | Estado |
|---|---|
| Auditoria global (Relatório A) | ✅ nesta missão |
| Organização segura (Relatório B) | ✅ nesta missão |
| Documentação técnica/funcional/comercial | ✅ nesta missão |
| Índice oficial | ✅ `docs/README.md` |

**Critério de conclusão:** documentação revisada pelo proprietário; nenhum
link quebrado; suítes rodadas no ambiente de desenvolvimento.

**Complexidade:** M (feito).

---

## M2 — Fundação do Marketing

**Objetivo:** contas conectadas com segurança, sem publicar nem gastar.

**Funcionalidades**
- Entidades `marketing_accounts`, `marketing_tokens`.
- Token vault (AES-GCM) + rotação/revogação.
- OAuth Meta (Instagram/Facebook) com callback.
- Permissões RBAC e telas de contas.
- Jobs e worker base.

**Arquivos:** `domain/marketing/accounts/*`, `application/marketing/accounts/*`,
`infrastructure/repositories/marketing_account_model.py`,
`presentation/api/marketing/accounts.py`, migration `mkt_001`,
`frontend/src/features/marketing/accounts/*`.

**Dependências:** app Meta criado, domínio com HTTPS, App Review em andamento.

**Riscos:** vazamento de token; callback aberto; escopo insuficiente.

**Testes:** unitários de criptografia; OAuth com provider mockado; 401/403;
isolamento por tenant; revogação cancela jobs.

**Conclusão:** conectar e desconectar uma conta real de teste, token cifrado no
banco, nenhuma exposição em log/resposta. **Complexidade: L.**

---

## M3 — Redes sociais (conteúdo e publicação)

**Objetivo:** criar, aprovar, agendar e publicar.

**Funcionalidades**
- Estúdio (legendas, títulos, CTA, hashtags, variantes por rede).
- Biblioteca de mídia e templates.
- Calendário diário/semanal/mensal.
- Fila, aprovação, reagendamento, retentativa e histórico.
- Publicação Instagram Feed/Reels/Stories e Facebook Pages.
- Alertas de token expirado e falha de publicação.

**Arquivos:** `domain/marketing/{content,calendar,publishing}`, worker,
`presentation/api/marketing/{media,drafts,calendar,posts}.py`,
migrations `mkt_002`, `mkt_003`, `frontend/src/features/marketing/{studio,calendar,publishing}`.

**Dependências:** M2; permissões aprovadas (`instagram_content_publish`,
`pages_manage_posts`); storage público de mídia.

**Riscos:** rate limit (100 posts/24h IG, 30 Reels/24h Page); PPA bloqueando
publicação; mídia indisponível.

**Testes:** container/publish mockado; idempotência; retry sem duplicar;
limite diário; calendário por timezone; erro de token.

**Conclusão:** publicar de verdade em conta de homologação, com histórico e
reconciliação de status. **Complexidade: XL.**

---

## M4 — Tráfego pago

**Objetivo:** gerir Meta Ads com proteção financeira.

**Funcionalidades**
- Conectar contas de anúncio.
- Ler campanhas/adsets/ads e métricas.
- Criar/editar/pausar campanha quando a API permitir.
- Orçamento com teto diário/mensal e aprovação.
- Kill switch, alertas e auditoria de quem autorizou.
- Relatórios e comparação de períodos.

**Arquivos:** `domain/marketing/{campaigns,ads,analytics}`,
`infrastructure/.../meta_ads_adapter.py`, migrations `mkt_004`,`mkt_005`,`mkt_007`,
`frontend/src/features/marketing/ads/*`.

**Dependências:** M2; Marketing API Full Access (App Review + Business
Verification).

**Riscos:** gasto indevido; rate limit 100 QPS; mudança de API.

**Testes:** validação de teto (nunca ultrapassa), aprovação expirada bloqueia,
kill switch pausa tudo, provider mockado, auditoria gravada.

**Conclusão:** criar campanha de teste com teto, pausar, e provar no banco/API
que nenhum gasto excedeu o autorizado. **Complexidade: XL.**

---

## M5 — GasFlow AI Marketing

**Objetivo:** IA que planeja, cria e analisa — sem executar gasto/publicação.

**Funcionalidades**
- Planejamento de campanha e calendário editorial.
- Geração/adaptação de conteúdo por rede.
- Análise de resultados, comparação de criativos, recomendações.
- Assistente conversacional com tools de marketing (read-only + proposta).

**Arquivos:** `domain/marketing/ai`, `application/marketing/ai/tools.py`,
`application/ai/prompts.py` (novos prompts), `presentation/api/marketing/ai.py`,
feature `marketing/assistant`.

**Dependências:** M3 (conteúdo) e M4 (métricas).

**Riscos:** alucinação de números; custo de tokens; sugestão que viola política.

**Testes:** tools com dados mockados; toda sugestão de gasto vira aprovação;
respostas não inventam métricas ausentes (teste de contrato).

**Conclusão:** gerar um calendário de 7 dias e um resumo de 30 dias usando dados
reais, com revisão humana. **Complexidade: L.**

---

## M6 — Marketing conectado a vendas

**Objetivo:** provar qual campanha gera pedido e receita.

**Funcionalidades**
- Captura de UTM e origem em formulários, WhatsApp e click-to-WhatsApp.
- Lead atribuído ao cliente do CRM.
- Eventos de conversão (pedido, entrega, receita).
- ROAS/CPA com rótulo de atribuição.
- Relatório de funil.

**Arquivos:** `domain/marketing/{leads,attribution}`,
`application/marketing/attribution/*`, migration `mkt_006`,
`frontend/src/features/marketing/analytics/attribution`.

**Dependências:** M3/M4; CRM e pedidos (existentes).

**Riscos:** atribuição enganosa; LGPD; dados incompletos.

**Testes:** UTM persistida; vínculo lead→pedido; exclusão LGPD; rótulo de
métrica; reconciliação de receita.

**Conclusão:** demonstrar um funil completo de uma campanha de teste até um
pedido real de homologação. **Complexidade: XL.**

---

## M7 — Expansão

**Objetivo:** ampliar canais e inteligência.

**Funcionalidades**
- Google Ads; TikTok Ads; novas redes.
- Inteligência de mercado e tendências.
- Automações adicionais (ex.: reaproveitar conteúdo campeão).

**Dependências:** M4/M6 estáveis; developer token Google aprovado.

**Riscos:** custo de manutenção de múltiplas APIs; escopo.

**Conclusão:** segunda plataforma operando com o mesmo modelo de dados e
proteções. **Complexidade: XL.**

---

## Ordem recomendada

```mermaid
flowchart LR
    M1 --> M2 --> M3 --> M4 --> M5 --> M6 --> M7
```

M3 e M4 podem correr em paralelo **somente** depois de M2, com times distintos,
em worktrees distintas (regra da missão: não rodar dois agentes na mesma
worktree).
