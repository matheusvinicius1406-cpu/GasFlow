# GasFlow Marketing — Auditoria e Benchmark

Data da auditoria: **2026-12-06**. Base: branch
`freebuff/dd4a138224e50a52f4453eaf`.

## 1. O que existe hoje no repositório (fato)

| Capacidade | Evidência | Serve ao Marketing? |
|---|---|---|
| Captura de leads do site | `presentation/api/leads.py`, tabela `site_leads` | Base inicial de lead, sem origem de campanha |
| Consentimento de marketing | `marketing_status` no CRM/WhatsApp | Fundamental para LGPD |
| Cloud API oficial (Meta) | `infrastructure/whatsapp_provider/cloud_api_adapter.py` | Reaproveita HTTP/OAuth pattern, mas só mensagens |
| Grafo de conversas e campanhas WhatsApp | `application/whatsapp/gateway.py`, `whatsapp/src/broadcast.ts` | Canal de conversão, não de mídia paga |
| IA com tools | `domain/ai`, `application/ai` | Motor reutilizável para `marketing.ai` |
| Cupons/indicação | `coupons.py`, `coupon_model` | Atribuição simples de conversão |
| Rastreio de entrega | `tracking`, `public_tracking.py` | Evento pós-venda |
| Financeiro | `finance/*` | Fonte de receita para ROAS |
| RBAC/auditoria | `domain/security` | Base para permissões de marketing |

## 2. O que **não** existe

- Nenhuma entidade de rede social, conta conectada, post, calendário, mídia,
  campanha de anúncio, público ou métrica de anúncio.
- Nenhuma integração Instagram/Facebook publishing, Meta Marketing API,
  Google Ads API ou TikTok Business API.
- Nenhum worker/fila de publicação.
- Nenhuma tela `/marketing`.

**Conclusão:** o módulo é greenfield, mas deve nascer **dentro** do backend e
do SPA existentes, reutilizando auth, RBAC, IA, fila e observabilidade.

## 3. Benchmark — Muse (Meta)

O proprietário citou "Muse". A identificação foi feita em fontes oficiais:

| Fato | Fonte |
|---|---|
| Muse é o agente de IA pessoal da Meta, lançado em set/2026 | about.fb.com/news/2026/09/introducing-muse-small-business |
| "Muse for Small Business" conecta Instagram profissional, Facebook Pages e contas de anúncio Meta; analisa e **rascunha** campanhas | about.fb.com (29/09/2026), muse.ai/business |
| Nada é publicado, enviado ou gasto sem aprovação do usuário | about.fb.com |
| Não há documentação oficial descrevendo **agendamento/publicação** de posts em Instagram/Facebook/Threads | developers.facebook.com, help.instagram.com, análise de cobertura 2026 |
| Disponibilidade: EUA, Canadá e Japão; sem anúncio para UE/Reino Unido | about.fb.com, cobertura de imprensa |
| Planos Free/Power/Max citados pela imprensa; Meta não publica tabela oficial de preços | cobertura de imprensa (multilogin, 04/12/2026) |

### O que o Muse ensina (hipótese de produto)

1. **Aprovação humana é o centro** — nada publica/gasta sem confirmação.
2. **Conectar Meta em um passo** e já entender o negócio é diferencial.
3. **Assistente + execução** vale mais que um calendário isolado.
4. **Não copiar**: Muse é um agente geral da Meta; o GasFlow é vertical
   (gás/água) e deve conectar marketing **à venda real** no CRM.

### Limitação importante

Muse **não é** uma API nem um scheduler que possamos integrar. É um produto
concorrente/referência de experiência. O GasFlow precisa das APIs oficiais da
Meta para publicar e anunciar.

## 4. Benchmark de ferramentas de scheduling (contexto)

Ferramentas de mercado (Buffer, Later, Metricool, mLabs, Hootsuite) provam que
o fluxo **conectar conta → calendário → aprovar → publicar → medir** é viável
com APIs oficiais. O diferencial do GasFlow é fechar o ciclo até o pedido.

> Não foi feita auditoria funcional dessas ferramentas; a afirmação é de
> mercado, não uma verificação de produto.

## 5. Riscos identificados

| Nível | Risco |
|---|---|
| P0 | Tokens de rede social são credenciais de alto valor; vazamento permite publicar/gastar |
| P1 | Aprovação de app Meta (App Review + Business Verification) pode levar semanas |
| P1 | Publicação automática depende de mídia em URL pública |
| P1 | Gasto em anúncio sem teto pode gerar prejuízo financeiro real |
| P2 | Rate limits e mudanças de API quebram agendamentos |
| P2 | LGPD: dados de lead e atribuição exigem base legal |
| P3 | Custo de armazenamento de mídia |

## 6. Recomendação

Implementar em fases (M2→M7), começando por **contas + conteúdo + calendário +
publicação Instagram/Facebook**, com aprovação obrigatória, e só depois abrir
tráfego pago com proteções financeiras. Detalhe em
[ROADMAP.md](ROADMAP.md) e [ARCHITECTURE.md](ARCHITECTURE.md).
