# Produto e Proposta de Valor

> **Fatos vs. hipóteses.** O que está descrito como capacidade existe no
> repositório. O que é mercado/segmento é **hipótese comercial** e está marcado.
> Nenhum preço, margem ou resultado é inventado.

## O que é o GasFlow (fato)

Sistema operacional para depósitos de gás e água: pedidos, entregas,
rastreamento em tempo real, automação de WhatsApp, CRM, financeiro, estoque,
app próprio do entregador e painel web/desktop.

## Problema que resolve

| Dor (hipótese de mercado) | Resposta do produto (fato) |
|---|---|
| Pedidos espalhados em WhatsApp e papel | Pedido único com status e histórico |
| Não saber onde está a entrega | Rastreio em tempo real + app do entregador |
| Estoque furado | Baixa automática + snapshot + mínimo |
| Caixa sem controle | Sessões de caixa, ledger, relatórios |
| Cliente não recompra | Segmentação, reativação e campanhas |
| Atendimento sobrecarregado | Bot/automação e base de consentimento |
| Falta de visão gerencial | Dashboard, heatmap, relatórios |
| Marketing desconectado da venda | **Lacuna atual** → módulo Marketing planejado |

## Público e segmentos (hipótese)

| Segmento | Necessidade principal | Benefício |
|---|---|---|
| Depósito de gás/água de bairro | Operação e entrega | Controle de pedido e rota |
| Rede pequena de depósitos | Padronização | Multiempresa com isolamento |
| Distribuidor regional | Escala e dados | Indicadores e automação |
| Revenda com WhatsApp forte | Atendimento | CRM + campanhas com LGPD |

**Cenário de homologação:** operação **Marcos Gás**. Regras específicas dessa
empresa (nomes, preços, rotinas) **não** são regras universais do produto.

## Proposta de valor

1. **Um só lugar para operar** — do pedido à entrega e ao caixa.
2. **Entrega visível** — cliente e gestor acompanham.
3. **Atendimento que escala** — WhatsApp automatizado com consentimento.
4. **Dados para decidir** — estoque, financeiro e desempenho.
5. **Crescimento** — o módulo Marketing fecha o ciclo
   planejar → publicar → anunciar → atrair → atender → vender → medir.

## Jornada do cliente

```mermaid
journey
    title Implantação e uso
    section Implantação
      Diagnóstico da operação: 3: Cliente
      Instalação do Home Server: 4: Suporte
      Cadastro de produtos e equipe: 4: Cliente
      Treinamento: 4: Suporte
    section Operação
      Pedido e entrega: 5: Cliente
      Fechamento de caixa: 4: Cliente
      Campanha de recompra: 5: Cliente
    section Crescimento
      Conectar redes e anúncios: 2: Cliente
      Medir vendas atribuídas: 3: Cliente
```

## Diferenciais defensáveis (fato)

- Operação + entrega + financeiro no mesmo domínio (não é só CRM).
- App do entregador próprio com offline.
- Auto-update em desktop e mobile.
- Base de código com testes e migrações versionadas.
- Adaptação ao contexto brasileiro (PIX, IBGE, WhatsApp, LGPD).

## Riscos comerciais (hipótese)

| Risco | Mitigação proposta |
|---|---|
| Dependência do canal não oficial WhatsApp | Cloud API oficial já suportada |
| Concorrência de ERPs genéricos | Foco vertical em gás/água e entrega |
| Marketing exigir aprovação de app Meta | Planejar fases e escopos (ver Marketing) |
| Suporte a hardware no cliente | Home Server padronizado + runbooks |

## O que o produto **não** é hoje

- Não é SaaS multi-tenant com autoatendimento.
- Não é marketplace.
- Não é emissor fiscal.
- Não publica em redes sociais nem gere anúncios (ainda).
