# GasFlow Marketing

Módulo de **gestão de publicidade e crescimento** integrado ao GasFlow. Não é
um aplicativo separado nem apenas um agendador de posts: é o centro de comando
de conteúdo, campanhas, anúncios, automações e resultados, conectado ao CRM e
às vendas.

## O ciclo que o módulo fecha

```
Planejar → Criar → Publicar → Anunciar → Atrair → Atender → Converter → Vender → Medir → Otimizar
```

## Escopo por área

| Área | O que entrega | Doc |
|---|---|---|
| Contas conectadas | OAuth oficial Instagram/Facebook/Meta; estado, renovação, revogação | [ARCHITECTURE](ARCHITECTURE.md) |
| Estúdio de conteúdo | legendas, títulos, CTA, hashtags, ideias; texto por rede; biblioteca de mídia; templates | [DATA_MODEL](DATA_MODEL_AND_APIS.md) |
| Calendário editorial | diário/semanal/mensal, agendamento, fila, aprovação, reagendamento, histórico | [ROADMAP](ROADMAP.md) |
| Publicação | Instagram Feed/Reels/Stories, Facebook Pages; retentativa e erros | [INTEGRATIONS_MATRIX](INTEGRATIONS_MATRIX.md) |
| Tráfego pago | Meta Ads; campanhas, orçamento, pausa, desempenho, criativos | [INTEGRATIONS_MATRIX](INTEGRATIONS_MATRIX.md) |
| Analytics | investimento, alcance, CTR, CPL, conversões, CPA, ROAS | [ROADMAP](ROADMAP.md) |
| GasFlow AI | planejamento, geração, análise, assistente | [ARCHITECTURE](ARCHITECTURE.md#módulos-de-domínio) |
| Vendas | UTM, origem de lead, pedido, receita, atribuição | [ARCHITECTURE](ARCHITECTURE.md#integração-com-vendas-o-diferencial) |
| Interface | dashboard, calendário, estúdio, biblioteca, relatórios, assistente, configurações | [ARCHITECTURE](ARCHITECTURE.md) |

## Regras invioláveis

1. **Sem senha de rede social.** Somente OAuth oficial.
2. **Nada publica sem aprovação** (fluxo com aprovação configurável).
3. **Nada gasta sem autorização e teto.** A IA nunca aumenta orçamento sozinha.
4. **Kill switch** sempre disponível.
5. **Métricas honestas:** plataforma, interno e estimativa são rotulados.
6. **LGPD** em toda captura de lead e atribuição.
7. **Termos das plataformas** acima de conveniência: nada de automação que viole
   políticas.

## Estado

**Planejamento.** Nenhuma linha de código de marketing foi escrita nesta missão,
conforme a FASE 8 (não implementar antes de apresentar auditoria, arquitetura,
riscos e critérios de aceitação).

## Documentos

- [Auditoria e benchmark (inclui Muse)](AUDIT.md)
- [Matriz de integrações](INTEGRATIONS_MATRIX.md)
- [Arquitetura](ARCHITECTURE.md)
- [Dados e APIs](DATA_MODEL_AND_APIS.md)
- [Roadmap](ROADMAP.md)
