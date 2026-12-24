# GasFlow — Pendências de decisão comercial / externas

Data: 2026-12-24. Nenhum valor abaixo foi inventado. O sistema mantém os
campos explicitamente pendentes e não habilita combinações ambíguas.

| # | Decisão | Estado no sistema | Efeito enquanto pendente |
|---|---|---|---|
| 1 | Funcionários autorizados | Nenhum concedido. Permissão é individual via override (`user_permissions_override`) | Todo funcionário recebe 403 em estoque/conferência/devolução até autorização |
| 2 | Coordenadas oficiais do depósito | `commerce.depot_latitude/longitude` e env `COMMERCIAL_DEPOT_LAT/LNG` vazios. Campo configurável pelo administrador em `/app/settings/commercial` | Cálculo de frete/distância por rota real fica bloqueado; nenhuma coordenada presumida |
| 3 | Grafia definitiva de Maracuera | Lista mantém `Maracuera` (grafia do enunciado), editável pelo administrador | Não corrigida automaticamente |
| 4 | Pedido mínimo | `commerce.minimum_order = null` | `block_reason` do site informa pendência; pedidos públicos bloqueados |
| 5 | Distância máxima do P13 | Não definida | Acima de 4 km cobra R$ 5,00 fixos; sem teto máximo |
| 6 | Preço diferenciado débito × crédito | Não definido | Débito e crédito 1x usam `preco_cartao_1x` do produto; exposto como pendente na tela |
| 7 | Parcelamento em compra mista | Não definido | 2x em crédito calculado sobre o total com preço de cartão do produto; exposto como pendente |
| 8 | Destinação física de produto reprovado | Texto livre (`destination`) + motivo obrigatório | Produto rejeitado não volta ao vendável; sem fluxo automático de descarte/avariados |

## Decisões já confirmadas (não perguntar de novo)

- P13: normal R$ 120,00; cartão 1x R$ 125,00; cartão 2x R$ 130,00 (2× R$ 65,00).
- Água: normal R$ 10,00; cartão 1x R$ 12,00; sem parcelamento.
- Entrega: até 4 km R$ 0; acima de 4 km R$ 5 fixos por pedido; água até 2,8 km; misto acima de 2,8 km remove só a água.
- Horários: segunda a sábado 07h–20h; domingo 07h–13h; fuso `America/Belem`.
- Pagamento: antecipado só PIX; na entrega PIX, dinheiro, débito, crédito.
- 10 bairros iniciais; P45 bloqueado para novas vendas.
- Roteamento OSRM estrito, sem fallback Haversine.

## Outras ressalvas externas

- Homologação visual do Electron real (abrir a janela e operar rotinas) não foi
  executada nesta rodada — ver `GASFLOW_DESKTOP_AUDIT.md`.
- Homologação de produção continua fora de escopo (push/deploy não autorizados).
