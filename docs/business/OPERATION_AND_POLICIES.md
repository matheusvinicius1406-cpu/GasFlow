# Operação, Processos e Políticas

## Implantação (processo)

1. **Diagnóstico:** produtos, preços, equipe, rotina de entrega, volume.
2. **Infra:** Home Server, domínio/TLS ou túnel, backup em SSD.
3. **Configuração:** `.env`, usuários e roles, produtos, estoque inicial.
4. **Integração:** WhatsApp (QR ou Cloud API), impressora (agente), app do entregador.
5. **Treinamento:** pedido, entrega, caixa, contatos, campanhas.
6. **Go-live assistido:** acompanhar os primeiros dias.
7. **Aceite:** checklist de [delivery/CHECKLIST_ACEITE.md](../delivery/CHECKLIST_ACEITE.md).

## Cadastro de clientes

- Código permanente gerado uma vez.
- Telefones múltiplos; endereço estruturado (rua, número, complemento, bairro).
- Origem do contato registrada (WhatsApp, site, indicação).
- Consentimento de marketing obrigatório para campanhas.

## Pedidos

- Criado no painel, pelo bot do WhatsApp ou importado de integração.
- Baixa de estoque na criação.
- Status controlados; cancelamento exige motivo e reversão.

## Atendimento

- Conversas centralizadas; operador pode assumir (`takeover`).
- Bot responde e cria pedido; IA auxilia endereço.
- Cliente sem consentimento não recebe campanha.

## Entregas

- Atribuição manual ou despacho sugerido.
- Entregador executa no app; comprovante e localização.
- Rastreio público por link.

## Gestão financeira

- Sessão de caixa por turno; abertura, movimentos, fechamento.
- Recebimentos conciliados; estornos com permissão `finance.refund`.
- Relatório diário em PDF.

## Estoque

- Entrada por compra, saída por pedido, ajuste manual com auditoria.
- Mínimo por produto gera alerta.

## Indicadores (o que o sistema calcula)

Pedidos por status, faturamento, ticket médio, entregas concluídas, tempo de
entrega, estoque abaixo do mínimo, clientes inativos, resultados de campanha.
Marketing (investimento, CPL, ROAS) **não** existe hoje.

## Relatórios gerenciais

Financeiro (fluxo, caixa, contas), operacional (entregas, heatmap), clientes e
segmentos. Relatórios de marketing estão no roadmap.

## Suporte e operação

| Nível | Responsável | Escopo |
|---|---|---|
| N1 | Operador | dúvida de uso, cadastro |
| N2 | Suporte técnico | configuração, integração, backup/restore |
| N3 | Engenharia | bug, migração, segurança |

Runbooks: [operations/RUNBOOK.md](../operations/RUNBOOK.md),
[manual do operador](../manual/OPERATOR_MANUAL.md).

## Políticas comerciais (modelo, sem preços)

- **Escopo:** licença de uso por instalação/empresa, com suporte.
- **Dados:** pertencem ao cliente; backup e exportação garantidos.
- **Privacidade:** LGPD, consentimento e finalidade.
- **Limites de uso:** volume de campanhas respeita anti-ban e termos das
  plataformas.
- **Marketing:** qualquer gasto em anúncio exige autorização explícita do
  cliente e teto configurado.

> Preços, prazos, SLA e contratos **não** são definidos aqui: dependem de
> decisão comercial e não constam no repositório.
