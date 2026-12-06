# Relatório D — Auditoria Comercial

> Fatos vêm do código. Mercado, segmento e receita são **hipóteses** e estão
> marcados. Nenhum preço, margem ou resultado foi inventado.

## Produto

Sistema operacional para depósitos de gás e água: pedidos, entregas,
rastreamento, WhatsApp/CRM, financeiro, estoque, app do entregador, painel web e
desktop. Ver [functional/MODULES.md](../functional/MODULES.md).

## Módulos e valor comercial

| Módulo | Valor percebido | Estado |
|---|---|---|
| Pedidos + estoque | Controle operacional diário | Operacional |
| Entregas + rastreio | Confiança e redução de ligações | Operacional |
| Driver PRO | Autonomia do entregador | Operacional |
| WhatsApp + CRM | Atendimento e recompra | Operacional |
| Financeiro | Caixa e gestão | Operacional |
| IA | Produtividade | Operacional |
| Marketing | Aquisição e crescimento | **Não existe** |

## Segmentos (hipótese)

Depósitos de bairro, redes pequenas, distribuidores regionais e revendas com
forte operação em WhatsApp. O cenário de homologação é a **Marcos Gás**; suas
regras não são universais.

## Jornada e implantação

Diagnóstico → Home Server → configuração → integração (WhatsApp/impressora/app)
→ treinamento → go-live assistido → aceite. Detalhe em
[business/OPERATION_AND_POLICIES.md](../business/OPERATION_AND_POLICIES.md).

## Oportunidades

1. **Marketing integrado** — maior diferencial competitivo; fecha o ciclo até
   a receita.
2. **Cloud API oficial** — reduz risco do canal não oficial.
3. **Relatórios gerenciais** — valor para o dono do negócio.
4. **Assinatura com módulos** — monetização recorrente (hipótese).
5. **BI e integrações** — e-commerce, fiscal, ERP.

## Riscos comerciais

- Dependência de WhatsApp não oficial.
- Aprovação de apps Meta/Google para marketing.
- Suporte a hardware no cliente.
- Concorrência de ERPs genéricos (mitigada pelo foco vertical).

## Políticas

Dados do cliente pertencem ao cliente; LGPD; nenhum gasto em anúncio sem
autorização; limites de plataforma respeitados. Preços, SLA e contratos **não**
estão definidos no repositório.

## Conclusão

O produto já entrega valor operacional comprovado por código e testes. O salto
de categoria depende do módulo Marketing, que deve ser vendido como evolução do
mesmo sistema — não como outro produto.
