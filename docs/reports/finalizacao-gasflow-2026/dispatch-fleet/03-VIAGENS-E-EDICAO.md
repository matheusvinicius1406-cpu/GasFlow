# 03 — Viagens e Edição de Paradas

## Aba Viagens (`TripsTab`)

- Consome `GET /delivery/dispatch/trips` (padrão diário no fuso `America/Sao_Paulo`).
- Lista viagens do dia por entregador, com contador entregues/total, indicação “Em rota”/“Encerrada hoje” e atrasos; a seleção do entregador no mapa filtra as viagens e oferece “Ver todos os entregadores”.
- Painel da viagem selecionada exibe motorista, estado (Ativa/Encerrada), início, última atualização, total de paradas, entregues, falhas e atrasos.
- Paradas ordenadas conforme o backend (concluídas primeiro; ativas por plano de rota/prioridade/agenda), com número de sequência, cliente, endereço, produtos reais, previsão e atraso, prioridade, coordenadas reais, observação e linha do tempo disponível.
- Ações de status no cartão da parada (reutilizando `useUpdateDeliveryStatus`): Iniciar rota (`EN_ROUTE`), Chegou ao cliente (`ARRIVED`), Confirmar entrega (`DELIVERED`) e Cancelar (`CANCELLED`, com confirmação). Paradas terminais não exibem edição/avanço.

## Edição de viagem

Formulário inline “Editar viagem” por parada ativa:

- **Atraso/agenda**: campo `datetime-local` (convertido de/para ISO em hora local) e atalhos **+15 / +30 / +60 min** que deslocam a previsão a partir do valor atual (ou de agora, se vazia).
- **Prioridade**: seletor LOW/NORMAL/HIGH/URGENT exibido em pt-BR (Baixa/Normal/Alta/Urgente).
- **Observação**: textarea; vazio limpa a observação.
- Envia `PATCH /delivery/deliveries/{id}/trip` com `expected_version` da parada e **apenas os campos alterados** em relação ao valor inicial (`priority`, `notes`, `scheduled_at`), evitando bump de versão por ruído de precisão do `datetime-local` (segundos) ou reenvio de prioridade inalterada.
- Botão “Salvar alterações” só habilita quando há alteração real; backend retorna o registro sem bump de versão/linha do tempo/auditoria/evento quando nada mudou.
- Conflito de versão/estado terminal retorna 409; erro é exibido inline e em toast, sem fechar o formulário nem perder os campos digitados. 403 exibe `PermissionDenied` em vez de erro genérico.
- Sucesso invalida caches de entregas, resumo, despacho, viagens e desempenho, refletindo imediatamente no mapa/agenda.

## Semântica de atualização (backend)

- `update_trip` altera somente campos enviados (edição parcial) e usa `UPDATE ... WHERE version = :version` condicional; versão divergente → 409 sem sobrescrita silenciosa.
- `notes=""` limpa a observação; `scheduled_at=null` limpa a agenda; campo ausente não altera.
- Prioridade normalizada em maiúsculas; valor inválido → 422.
- Data/hora inválida → 422.
- Entrega em estado terminal não aceita edição → 409.
- Alteração registra linha do tempo `trip_updated` com dicionário `changed`, auditoria na mesma transação e publica `DELIVERY_UPDATED`; edição idempotente sem mudança não produz nenhum desses efeitos.
