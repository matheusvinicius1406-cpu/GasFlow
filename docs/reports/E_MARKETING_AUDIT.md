# Relatório E — Auditoria do GasFlow Marketing

## Estado no repositório

**Não existe módulo de marketing.** Nenhuma entidade, rota, tela ou integração
de rede social/anúncio. O que existe e pode ser reaproveitado:

- Captura de leads (`site_leads`) — sem UTM/origem de campanha.
- Consentimento (`marketing_status`) — base LGPD.
- Cloud API oficial da Meta — cobre WhatsApp, não publicação.
- IA com tools — motor para `marketing.ai`.
- Cupons/indicação — atribuição simples.
- Financeiro e pedidos — fonte de receita para ROAS.
- RBAC e auditoria — base de permissões.

## Benchmark — Muse (Meta)

Identificado como o **agente de IA pessoal da Meta** (set/2026), com variante
"Muse for Small Business" que conecta Instagram profissional, Facebook Pages e
contas de anúncio Meta, analisa desempenho e **rascunha** campanhas com
aprovação humana. A documentação oficial **não** descreve publicação ou
agendamento de posts; portanto não é um scheduler integrável nem concorrente
direto de publicação. É referência de experiência (conectar em um passo,
aprovação obrigatória, assistente central).

## Integrações — viabilidade

| Integração | Publicar | Anúncios | Aprovação | Complexidade |
|---|---|---|---|---|
| Instagram | Feed/Reels/Stories | — | App Review + Business Verification | Alta |
| Facebook Pages | Posts/Reels | — | Page token + permissões | Média |
| Meta Marketing API | — | Sim | Full Access + verificação | Alta |
| Google Ads | — | Sim | Developer token + Standard | Alta |
| TikTok | Vídeo | Sim | Programa de parceiros | Alta (futuro) |

Limites relevantes: **100 posts IG/24h**, **30 Reels/Página/24h**, ~**100 QPS**
em mutações de anúncio, tokens de ~60 dias (ou system user), mídia em **URL
pública**, `pages_manage_posts`/`instagram_content_publish`/`ads_management`.

Detalhe e fontes em
[marketing/INTEGRATIONS_MATRIX.md](../marketing/INTEGRATIONS_MATRIX.md).

## Custos

- APIs: sem taxa de licença de plataforma (o gasto é a mídia do cliente).
- Aprovações: processo, não taxa direta documentada.
- Storage de mídia e tokens de IA: custo operacional.
- Nenhum serviço pago deve ser introduzido sem aprovação (regra da missão).

## Riscos

| Nível | Risco | Mitigação |
|---|---|---|
| P0 | Vazamento de token de anúncio | vault cifrado, nunca no cliente, redaction em log |
| P1 | Gasto sem teto | aprovação + teto + kill switch + auditoria |
| P1 | Aprovação Meta demorada | iniciar processo no M2 |
| P1 | Rate limit / mudança de API | fila + backoff + versionamento |
| P2 | LGPD em leads | base legal, finalidade, retenção |
| P2 | Atribuição enganosa | rótulos explícitos de métrica |

## Recomendação

1. Iniciar M2 (contas + tokens) imediatamente após aprovação desta auditoria.
2. Abrir o processo de App Review/Business Verification em paralelo.
3. Publicar primeiro em conta de homologação.
4. Só abrir tráfego pago depois das proteções financeiras testadas.
5. IA entra depois que houver dados reais (M5).
6. Fechar atribuição (M6) antes de prometer ROAS.

## Critérios de aceitação do módulo (globais)

- Nenhum token exposto em resposta, log ou frontend.
- Publicação idempotente e com histórico.
- Nenhum gasto acima do teto autorizado (teste automatizado).
- Kill switch funcional.
- Métricas rotuladas por fonte.
- LGPD implementada em lead e atribuição.
