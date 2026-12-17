# 04 — Capacidade, Estoque e Reatribuição

## Leitura real de capacidade

O board (`GET /delivery/dispatch/center`) expõe por entregador:

- **Carga do entregador** (`stock`): por produto, tanques cheios carregados, vazios retornados, comprometido (entregas ativas), bloqueio e motivo; `stock_tracked=false` quando não há controle cadastrado.
- **Disponível para prometer** (`available_to_promise`): unidades livres por produto considerando o comprometido pelas entregas ativas; lista vazia quando não há controle.
- **Veículo** (`vehicle`): placa, modelo, tipo, status e capacidades por produto (`max_capacity`, `loaded`, `reserved`, `committed`, `available`). Sem veículo, `vehicle=null`; sem capacidade por produto, lista vazia.
- **Peso**: `weight_tracking=false`; o schema não guarda kg. A UI informa explicitamente “Unidades por produto. O sistema não registra peso (kg) na capacidade.” Nenhuma estimativa de peso é calculada.

## Regras de atribuição/reatribuição

`validate_assignment_constraints` bloqueia com 409 quando os dados existem:

- carga do entregador bloqueada;
- estoque carregado insuficiente para a demanda real do pedido (itens de produto), descontando o comprometido de outras entregas ativas do mesmo entregador;
- veículo inexistente, de outro tenant, não vinculado ao entregador ou sem capacidade cadastrada para o produto;
- capacidade do veículo insuficiente (`loaded + reserved + committed + nova demanda > max_capacity`).

Entregas sem itens de produto/linhas de estoque/capacidade continuam atribuíveis (compatibilidade com dados legados e testes existentes). A checagem só é aplicada onde há dado real.

## Fluxo transacional

`PATCH /delivery/deliveries/{id}/assign`:

1. Exige papel operacional e valida tenant.
2. Valida existência da entrega, `expected_version` (409 se mudou) e status atribuível (PENDING/RESCHEDULED/ASSIGNED/DISPATCHED; terminais → 409).
3. Valida motorista existente, ativo e com status compatível; veículo do mesmo tenant.
4. Executa validação de estoque/capacidade.
5. Em uma única transação: atualiza entrega com `UPDATE ... WHERE version = :version` condicional (rowcount 0 → 409, sem lost update/dupla atribuição), motorista/veículo/status/versão/linha do tempo `assigned`/`reassigned`, marca novo motorista como BUSY, libera o motorista anterior apenas se não tiver mais entregas ativas (`driver_released`), grava auditoria antes/depois.
6. Após commit publica eventos `DELIVERY_ASSIGNED`/`DISPATCH_ASSIGNED` e `DRIVER_AVAILABLE` quando libera o anterior.
7. Dispara otimização de rota se aplicável (comportamento existente preservado).

Resposta inclui `success`, `action` (`assigned`/`reassigned`), `previous_driver_id`, `driver_released` e `delivery`.

## Concorrência e atomicidade homologadas

- Duas atribuições concorrentes na mesma entrega (threads com `Barrier`) produzem `[200, 409]`, uma única linha `ASSIGNED` na timeline, uma auditoria e o motorista perdedor permanece AVAILABLE.
- Retry com versão antiga retorna 409 sem duplicar timeline, auditoria ou eventos.
- Motorista BUSY aceita múltiplas paradas; PAUSED/OFFLINE/DISABLED retornam 409; ao concluir/cancelar a última parada ele volta a AVAILABLE.
- Falha forçada no meio da transação (ex.: erro ao gravar auditoria) reverte entrega, versão, timeline, motorista e eventos — sem estado parcial.

## Reatribuição na interface

- **Despacho**: cada entrega (aguardando ou ativa) tem seletor de entregador com status, quantidade de entregas ativas e prévia de capacidade real (carga e veículo) ao escolher o destino; botões “Atribuir”/“Reatribuir” com alvo mínimo de 44px; erro 409/estoque exibido inline e em toast sem remover a entrega da lista.
- **Entregadores**: cada cartão mostra carga, veículo/capacidades em tabelas roláveis e lista de entregas ativas com seletor “Reatribuir para…” que exclui o próprio motorista e prévia a capacidade do destino. O botão “Abrir no mapa” leva ao filtro do entregador na aba Despacho.
- Motoristas offline/pausados/desativados/inativos aparecem desabilitados nas opções.
- Após sucesso, caches de despacho/viagens/desempenho/entregas são invalidados; o mapa e a agenda refletem imediatamente a nova atribuição.

## Regra de liberação do motorista anterior

Ao concluir/cancelar/falhar uma entrega, o motorista só volta a AVAILABLE se não restar nenhuma outra entrega ativa atribuída a ele; a mesma regra vale na reatribuição. A transação garante consistência entre status do motorista e entregas.
