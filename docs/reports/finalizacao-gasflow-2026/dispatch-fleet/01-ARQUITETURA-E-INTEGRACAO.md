# 01 — Arquitetura e Integração

## Reuso em vez de reconstrução

A Central de Despacho foi acoplada ao módulo de logística existente (`delivery_ops`, repositório de entregas, eventos, websocket bridge, `DriverMap`, `useTrackingSocket`, React Query e componentes de UI). Nenhum framework novo, banco novo, fila nova ou serviço externo pago foi adicionado.

## Backend

### Serviço de aplicação

`backend/app/application/dispatch/center_service.py` (novo) concentra as leituras derivadas apenas de linhas persistidas:

- `validate_assignment_constraints(db, tenant_id, delivery, driver_id, vehicle_id)`: bloqueia carga bloqueada; valida estoque livre do entregador por produto; valida veículo (existência, vínculo ao entregador, capacidade por produto e soma carregado + reservado + comprometido). Só é aplicado quando existem itens de pedido/linhas reais de estoque/capacidade — preservando entregas legadas e testes existentes.
- `build_dispatch_board(db, tenant_id, driver_scope=None)`: resumo, fila não atribuída ordenada por prioridade, entregas ativas com sequência por entregador, entregadores com veículo/capacidade/estoque/GPS, alertas (atraso, GPS desatualizado >300s, carga bloqueada, tempo sem atribuição etc.), ordenação por severidade.
- `build_trips(db, tenant_id, driver_scope=None)`: viagens do dia por entregador, com paradas ordenadas (concluídas e depois ativas por plano de rota/prioridade/agenda), demanda real por produto, linha do tempo, contadores.
- `build_performance(db, tenant_id, driver_scope=None, days=14)`: janela limitada a 1..90 dias (padrão 14), entregas/falhas/atrasos/volume diário, comparação com o mesmo dia da semana anterior, totais, hoje vs. mesma data da semana anterior, desempenho por entregador e retrato atual da disponibilidade da equipe.

Nenhum campo é fabricado: GPS ausente → `location: null`; coordenada ausente → `has_coordinates: false`; tempo não observável → `null`; produto sem controle → `stock_tracked: false`; peso não existe no schema → `weight_tracking: false`.

### Endpoints

| Método | Rota | Função | Leitura/Escrita |
|---|---|---|---|
| GET | `/delivery/dispatch/summary` | Resumo real do painel (substitui o antigo resumo vazio) | Leitura com escopo |
| GET | `/delivery/dispatch/center` | Painel completo (resumo, fila, ativas, entregadores, alertas) | Leitura com escopo |
| GET | `/delivery/dispatch/trips` | Viagens do dia com paradas ordenadas | Leitura com escopo |
| GET | `/delivery/dispatch/performance?days=14` | Desempenho e disponibilidade | Leitura com escopo |
| PATCH | `/delivery/deliveries/{id}/assign` | Atribuir/reatribuir com `expected_version` | Escrita (ADMIN/MANAGER/OPERATOR) |
| PATCH | `/delivery/deliveries/{id}/trip` | Editar atraso/agenda, prioridade e observação | Escrita (ADMIN/MANAGER/OPERATOR) |

Rotas existentes de status, criação de entrega, sugestão/otimização de rota, estoque de entregador e localização/status de entregador receberam guardas de papel e, quando aplicável, liberação automática do entregador ocioso.

### Persistência e migração

- `DeliveryRecord` e `to_dict()` passaram a expor `priority`.
- `delivery_persistence_repository.py`:
  - `create_delivery` aceita prioridade e `scheduled_at`;
  - `assign_delivery` é transacional com lock de versão (`UPDATE delivery_records ... WHERE version = :version`, rowcount 0 → conflito 409, sem lost update ou dupla atribuição), aceita estados PENDING/RESCHEDULED/ASSIGNED/DISPATCHED, registra linha do tempo `assigned`/`reassigned` com motorista/veículo de origem e destino;
  - `update_trip` usa o mesmo update condicional por versão, altera apenas campos enviados; `notes=""` limpa observação e `scheduled_at=None` limpa agenda; edição sem mudança não incrementa versão, não gera linha do tempo, auditoria nem evento; prioridade normalizada em maiúsculas e validada em LOW/NORMAL/HIGH/URGENT.
- Migração idempotente `backend/migrations/versions/a9d4e2f7c1b0_delivery_priority.py` (revisão `a9d4e2f7c1b0`, `down_revision="d2_006"`) adiciona `delivery_records.priority` com default `NORMAL`; downgrade é no-op seguro. Homologada em banco SQLite isolado (38/38 verificações: base nova, base legada em `d2_006`, reexecução, integridade, rollback e recriação) e aplicada por `alembic upgrade head` no PostgreSQL 16 do ambiente E2E descartável.
- Auditoria (`AuditModel`) é gravada na mesma transação da atribuição/edição de viagem; falha no meio da transação reverte entrega, motorista, linha do tempo, versão, auditoria e eventos (coberto por teste de homologação).
- Testes de homologação em `backend/tests/test_dispatch_homolog.py` cobrem concorrência real com threads/Barrier (`[200, 409]`), retry com versão antiga sem efeitos duplicados, motorista BUSY com múltiplas paradas, PAUSED/OFFLINE 409, rollback transacional, eventos/websocket e escopo/permissões DRIVER.

## Frontend

- `frontend/src/lib/api/client.ts`: métodos `dispatchCenter`, `dispatchTrips`, `dispatchPerformance`, `updateTrip`, extensão de `assignDelivery` (`expected_version`) e `createDelivery` (`priority`).
- `frontend/src/lib/api/hooks.ts`: `useDispatchCenter`, `useDispatchTrips`, `useDispatchPerformance`, `useUpdateDeliveryTrip`; invalidação cruzada de caches `dispatch-center`, `dispatch-trips`, `dispatch-performance`, `deliveries`, `delivery-summary` e `delivery-drivers`.
- `frontend/src/features/dispatch/`: `DispatchPage` com abas **Despacho**, **Viagens**, **Entregadores** e **Desempenho** (navegação por teclado ArrowLeft/ArrowRight/Home/End com `tabIndex` roving e `aria-controls` apenas na aba ativa); `TripsTab` envia somente os campos alterados no `PATCH .../trip` e mostra `PermissionDenied` em 403; tipos e helpers de formatação pt-BR sem valores falsos.
- `frontend/src/App.tsx`: rota `/dispatch`.
- `frontend/src/components/layout/nav.tsx`: item “Central de Despacho” no grupo Pedidos & Entregas.

## Fora do escopo / decisões registradas

- Peso (kg) não é armazenado no schema; nenhuma conversão/estimativa foi criada.
- Disponibilidade histórica da equipe (turnos) não existe; o painel expõe o retrato atual com aviso explícito.
- Mapa mantém Leaflet/OSM existente em vez de introduzir MapLibre; ver `02-DESPACHO-E-MAPA.md` e `07-LICENCAS-OPEN-SOURCE.md`.
- Nada foi commitado, enviado ou mergeado; branches Fleet e mobile permanecem intactas.
