# 06 — Tempo Real e Segurança

## Tempo real

- Novo `EventType.DELIVERY_UPDATED` em `backend/app/domain/events/event_bus.py`.
- `delivery_persistence_repository.update_trip` e endpoints publicam `DELIVERY_UPDATED`; atribuição publica `DELIVERY_ASSIGNED` + `DISPATCH_ASSIGNED` e, ao liberar motorista anterior, `DRIVER_AVAILABLE`.
- `backend/app/infrastructure/realtime/websocket.py`: bridge do websocket assina os prefixos `delivery.*`, `driver.*`, `order.*`, `whatsapp.*`, `payment.*`, `dispatch.*` e `route.*`; `COMMUNICATION_PROXIMITY` não é assinado.
- Teste de homologação confirma publicação/roteamento de `DELIVERY_ASSIGNED`, `DISPATCH_ASSIGNED`, `DRIVER_AVAILABLE`, `DELIVERY_UPDATED` e `ROUTE_OPTIMIZED` para os canais tenant/driver do websocket.
- `frontend/src/lib/realtime.ts`:
  - eventos `delivery.*` invalidam `deliveries`, `delivery-summary`, `delivery-drivers`, `dashboard`, `orders`, `dispatch-center`, `dispatch-trips`, `dispatch-performance`;
  - eventos `dispatch.*`/`route.*` invalidam `dispatch-center`, `dispatch-trips`, `dispatch-performance`, `deliveries`, `delivery-summary`;
  - disponibilidade de motorista (`driver.available`/`unavailable`/`paused`) invalida `delivery-drivers`, `delivery-summary`, `dashboard`, `dispatch-center`, `dispatch-trips`, `dispatch-performance`.
- `driver.location_updated` continua ignorado na invalidação de queries (alta frequência) — o mapa usa `useTrackingSocket` diretamente para posições ao vivo.
- Polling de segurança: board/viagens a cada 30s, desempenho a cada 60s; botão “Atualizar” invalida os três caches e refaz a consulta. Indicador no mapa informa “tempo real” ou “reconectando · consulta periódica ativa”.

## Permissões

| Papel | Leitura centro/viagens/summary | Desempenho | Escrita (atribuir, status, edição de viagem, estoque, sugestão/otimização) | Localização/status próprios |
|---|---|---|---|---|
| ADMIN / MANAGER / OPERATOR (ou permissão `admin.*`) | Sim | Sim | Sim | Sim (conforme escopo existente) |
| VIEWER | Sim | Sim (leitura) | Não (403) | Não |
| DRIVER | Escopo próprio | Não (403) | Não (403) | Sim, apenas o próprio `driver_id` via `/delivery/drivers/{id}/...` |

- O backend aplica `_dispatch_read_scope` e `_dispatch_mutation`/`_require_dispatch_mutation`; DRIVER lê apenas o próprio escopo em center/trips, recebe 403 em performance e em qualquer mutação (atribuir, editar viagem, estoque, status/localização de terceiros), podendo reportar apenas a própria localização/status; CUSTOMER/DRIVER não mutam; VIEWER só lê (mutações 403); sem token → 401. Coberto por testes de homologação.
- Atribuição valida entrega, versão otimista (`expected_version`), motorista ativo do tenant, veículo do tenant e restrições de estoque/capacidade; edição de viagem valida versão, estado não terminal, prioridade permitida e data ISO.
- Auditoria gravada na mesma transação; operações concorrentes sobre a mesma entrega resultam em 409, não em sobrescrita silenciosa (validação com threads/Barrier e rollback forçado).
- Acessibilidade das abas: `role="tablist"`, `role="tab"` com `aria-selected`, `aria-controls` apenas na aba ativa, `role="tabpanel"` com `aria-labelledby`, navegação ArrowLeft/ArrowRight/Home/End com foco e `tabIndex` roving.

## Estados de interface

- Carregamento com spinner; erro com `ErrorState` e retry; permissão negada; vazio real; offline detectado por `navigator.onLine`/eventos `online`/`offline`; aviso de dados desconfigurados/antigos (>2 min) via `generated_at`.
- Todos os botões de ação principais e seletores têm alvo mínimo `min-h-11` (44px); tabelas usam rolagem interna própria, sem overflow horizontal da página em 360/390px; animação de rotação só com `motion-safe:animate-spin` (respeita `prefers-reduced-motion`).
- Textos em pt-BR, tema escuro premium usando as cores do produto (Obsidian `#101114`, Grafite `#24262B`, Laranja `#FF6B00`, Dourado `#F5B52E`, Branco `#F4F4F4`) e fontes existentes; sem pílulas de papel no cabeçalho, sem seção de ações rápidas, sem gradientes decorativos/chips/sparklines.
