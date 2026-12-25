# ADR-0003 — Mapa canônico da Central de Despacho

- **Data:** 2026-12-25 (America/Belém, UTC-3)
- **Status:** Aceito
- **Onda:** 6

## Contexto

Havia mapas distintos em telas de entregas/motoristas e na Central de Despacho,
com enquadramento inicial em Porto Alegre e sem estado explícito de roteamento.
O proprietário opera em Belém/Icoaraci, não forneceu coordenada oficial do
depósito e o OSRM não está configurado em produção.

## Decisão

1. **Central de Despacho é o mapa canônico** (`DispatchBoardTab` + `DriverMap`).
   O componente continua reutilizável, mas recebe `viewport`, `depot` e o estado
   de roteamento da fonte única do backend: `GET /dispatch/routing-status`.
2. **Camadas explícitas**: Entregadores, Paradas e Depósito podem ser ligados e
   desligados; cada camada só desenha dados reais. Posição de entregador vem do
   GPS (WebSocket ou último ponto persistido); paradas vêm das entregas com
   coordenadas; o depósito só aparece quando `commerce.depot_latitude/longitude`
   ou variáveis de ambiente estiverem definidas.
3. **Nunca fabricar rota ou coordenada**: rota viária real só é declarada quando
   `ROUTING_PROVIDER=osrm` **e** `OSRM_BASE_URL` estão definidos. Caso contrário
   a UI exibe "Estimativa em linha reta (Haversine) — sem rota viária real" e o
   motivo. O viewport inicial de Belém/Icoaraci é apenas enquadramento, não
   marcador.
4. **Proveniência do depósito**: coordenadas aceitam metadados opcionais (nome,
   endereço, origem da confirmação, responsável, confirmado em ISO 8601 e
   precisão em metros), exibidos na Central de Despacho.
5. **Privacidade**: coordenadas não são gravadas em logs/telemetria e o mapa
   continua sem marcadores quando não há GPS ou coordenada real.

## Consequências

- A coordenada oficial do depósito permanece `[!]` pendente até o proprietário
  informar; o mapa segue funcional sem ela.
- Para ativar rota real, basta configurar OSRM no compose/ambiente; a mudança de
  estado aparece automaticamente no painel, sem deploy de frontend.
- Distâncias/ETAs exibidos enquanto o roteamento real não estiver ativo são
  estimativas em linha reta e a UI precisa dizer isso.
