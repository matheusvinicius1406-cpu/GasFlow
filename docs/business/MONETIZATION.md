# Monetização — Hipóteses

> **Nada aqui é preço definido.** São hipóteses de modelo para discussão
> comercial. O repositório não contém tabela de preços nem contrato.

## Modelos possíveis

| Modelo | Como funciona | Prós | Contras |
|---|---|---|---|
| Licença por instalação | Valor único + suporte anual | Simples, alinhado ao Home Server | Escala limitada |
| Assinatura mensal | Por empresa/usuário | Receita recorrente | Exige cobrança e suporte contínuo |
| Por volume | Faixas de pedidos/entregas | Cresce com o cliente | Precisa medir uso |
| Módulos add-on | Marketing, IA avançada | Upsell natural | Complexidade de empacotamento |
| Serviços | Implantação, treinamento, integração | Receita imediata | Não escala sozinho |

## Módulos com potencial de add-on

1. **GasFlow Marketing** — redes sociais, calendário, tráfego pago.
2. **IA avançada** — planejamento, análise, assistente.
3. **Relatórios e BI** — painéis personalizados.
4. **Integrações** — e-commerce, ERP, fiscal.

## Custos que o produto já implica

| Item | Natureza |
|---|---|
| Home Server (hardware/energia) | Cliente ou operação gerenciada |
| API de IA | Variável por uso (provider) |
| Cloudflare Tunnel | Plano gratuito/pago conforme uso |
| Certificado/assinatura do instalador | Custo de engenharia |
| Aprovação de apps Meta/Google | Processo, não taxa direta documentada |

## Marketing: custos externos a considerar

- **Meta:** API sem custo de licença; o gasto é a mídia do cliente.
- **Google Ads API:** sem taxa de API; requer developer token e acesso aprovado.
- **TikTok:** acesso por aplicação; condições comerciais conforme programa.
- **Armazenamento de mídia:** cresce com biblioteca de conteúdo.

Os valores e condições devem ser confirmados na documentação oficial no momento
da contratação — ver
[marketing/INTEGRATIONS_MATRIX.md](../marketing/INTEGRATIONS_MATRIX.md).

## Recomendação

Começar com **licença + suporte** (menor atrito para o cliente atual) e evoluir
para **assinatura com módulos** quando Marketing e IA estiverem operacionais.
A decisão exige validação comercial, não pode ser inferida do código.
