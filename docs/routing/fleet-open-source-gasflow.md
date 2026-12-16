# Fleet open source para o GasFlow — pesquisa e plano de uso

Data da pesquisa: 15/12/2026
Objetivo: encontrar projetos open source melhores ou equiparados ao template
pago **Fleet** da BuildIndex (US$ 9, HTML/CSS/JS offline, 4 telas:
Dispatch, Trips, Drivers, Performance, dados fictícios, sem GPS nem backend)
e montar o caminho para fazer uma Central de Despacho superior no App GasFlow,
com código próprio e licenças seguras.

**Requisito do dono: tudo de graça.** Nenhuma peça paga entra nesta solução:
nada de template pago, API paga, mapa pago, solver pago, licença comercial
ou assinatura por veículo/usuário. Só software open source de licença
permissiva, rodando na nossa própria infraestrutura, com dados abertos.
O único custo possível no futuro é o servidor onde o sistema roda, e mesmo
esse deve começar no menor tamanho viável, com opção gratuita ou barata
avaliada antes de qualquer gasto, sempre com aprovação do dono.

## Resumo executivo

Não existe um único projeto open source que seja, ao mesmo tempo, bonito como
um template premium, completo como um sistema de despacho real e simples de
colar no GasFlow. O caminho vencedor é **compor peças**:

- **Interface e produto:** construir a nossa Central de Despacho (já feita no
  protótipo), aprendendo com Fleetbase/Fleet-Ops e courier-dispatch.
- **Otimização de rotas:** Google OR-Tools ou VROOM no servidor Python.
- **Distâncias e tempos reais de rua:** OSRM com dados OpenStreetMap.
- **Mapa bonito e rápido:** MapLibre GL JS com estilo próprio GasFlow.
- **GPS real dos entregadores:** celular do entregador reportando posição
  para o nosso backend; Traccar só se um dia houver rastreador veicular.

Isso supera o Fleet pago em tudo: o template é uma simulação offline sem
backend, sem GPS, sem otimização de verdade e sem operação real. A nossa
composição tem despacho real, capacidade por produto, recomendação de
entregador, otimização matemática, mapa real e histórico.

## 1. Plataformas completas de logística e frota

### 1.1 Fleetbase + Fleet-Ops — o mais completo
- Repositórios: https://github.com/fleetbase/fleetbase e
  https://github.com/fleetbase/fleetops
- O que é: sistema operacional open source e modular de logística: despacho,
  gestão de frota, rastreamento ao vivo, comércio, armazém e financeiro,
  com API REST, webhooks e extensões. O Fleet-Ops é a extensão de frota:
  console de despacho com pedidos, motoristas, veículos, áreas de serviço,
  mapas ao vivo, execução de rota, analytics, manutenção e telemetria.
- App do motorista: Navigator, open source em React Native, iOS/Android/web,
  com despacho em tempo real, navegação, prova de entrega por foto, assinatura
  ou leitura, fila offline e localização transmitida ao console.
- Licença: **AGPL-3.0** na versão open source, com licença comercial dual.
  Atenção: AGPL exige abrir o código do serviço oferecido em rede. Serve como
  referência de produto e arquitetura; não copiar código para dentro do
  GasFlow sem decidir a licença antes.
- O que aprender para o GasFlow: modelo de pedidos, fluxos configuráveis por
  pedido, áreas de serviço e geofences, prova de entrega, app do motorista
  com fila offline, analytics de operação e manutenção.
- Veredito: **melhor referência de produto completo**. Não adotar inteiro
  agora (é grande, PHP/Laravel + Ember, e a nossa stack é Python/FastAPI).

### 1.2 Traccar — o padrão de GPS
- Repositório: https://github.com/traccar/traccar
- O que é: plataforma open source de rastreamento GPS, servidor Java,
  mais de 200 protocolos e 2.000 modelos de rastreadores, API REST,
  geofences, alarmes, relatórios, comportamento do motorista e manutenção.
- Licença: **Apache-2.0**, permissiva, uso comercial livre.
- O que aprender/usar: se um dia os veículos tiverem rastreador dedicado,
  o Traccar recebe o sinal e o GasFlow consome pela API. Para moto de
  entrega com celular, não precisa: o próprio app reporta a posição.
- Veredito: **guardar para a fase de rastreador veicular**. Hoje seria peso
  morto na operação de 1 depósito.

### 1.3 Routly — frota moderna, mas AGPL e novo
- Repositório: https://github.com/assettrackhq/routly
- O que é: gestão de frota e GPS self-hosted, mapa ao vivo com agrupamento
  e trânsito, detecção de viagens, playback de trajeto, geofences com
  eventos, combustível, nota de comportamento do motorista e alertas.
  TypeScript, Fastify, React, Postgres, ClickHouse. Recebe telemetria via
  Flespi, Traccar ou webhook genérico.
- Licença: **AGPL-3.0**. Projeto muito novo na data da pesquisa.
- O que aprender: playback de trajeto, logbook por veículo, eventos de
  geofence e desenho de telemetria por webhook.
- Veredito: **referência de ideias**, não base de código.

### 1.4 LogisticsX — bonito, mas não é open source comercial
- Repositório: https://github.com/suxrobGM/logistics-app
- O que é: plataforma de frota para transportadoras com despachante de IA
  que casa cargas com caminhões, confere horas do motorista e espera
  aprovação humana, mapa ao vivo e portais.
- Licença: **PolyForm Noncommercial** no código público, e os portais web e
  o app do motorista são fechados. Uso comercial exige licença paga.
- Veredito: **não usar código**. Só a ideia do despachante que sugere e
  espera aprovação, que já aplicamos na recomendação dos 3 melhores.

## 2. Apps de despacho prontos para estudar

### 2.1 courier-dispatch — o mais próximo do nosso caso
- Repositório: https://github.com/tonycmoney/courier-dispatch
- O que é: plataforma de despacho e otimização para entregas com várias
  paradas: atribuição de motorista, rotas otimizadas e mapa ao vivo.
  Respeita capacidade da van, duração do turno, prioridade e janelas de
  horário. Dois solvers atrás da mesma interface, incluindo OR-Tools VRP
  com janelas, limites de turno e penalidade por parada não atendida.
- Ciclo de vida da parada com máquina de estados no servidor:
  pendente, atribuída, em trânsito, entregue ou falhou, com transição
  inválida recusada. Dashboard React + TypeScript com mapa Leaflet, rotas
  por cor, medidor de carga por veículo, sequência de paradas, clicar no
  mapa para adicionar parada e ligar/desligar motorista do turno.
  Backend FastAPI, Postgres em produção e SQLite local, Docker.
- Licença: **MIT**, permissiva.
- Por que importa: é quase a nossa stack (FastAPI + React) e resolve o
  mesmo problema em escala de courier. Melhor referência técnica direta.
- O que trazer: máquina de estados da parada, medidor de carga, plano com
  uma rota por veículo, solver atrás de interface trocável e dashboard que
  o despachante entende de manhã cedo.

### 2.2 last-mile-route-optimization — despacho com matemática
- Repositório: https://github.com/manuelbomi/last-mile-route-optimization
- O que é: otimização de última milha de dois jeitos, OR-Tools (VRP com
  capacidade e janelas) e modelo exato MILP com Pyomo/HiGHS, com dashboard
  React + Leaflet que desenha as rotas otimizadas em GeoJSON para o
  despachante conferir antes de sair.
- Licença: **MIT**.
- O que trazer: fluxo "otimizar, exportar GeoJSON, conferir no mapa,
  aprovar", e a separação entre solver e tela.

### 2.3 TransitOps — ideias de transação atômica
- Repositório: https://github.com/Vishwashah1010/TransitOps
- O que é: plataforma de operações de transporte em tempo real, mapa
  Leaflet, despacho automatizado com transações ACID para evitar dupla
  atribuição e estouro de capacidade, cockpit escuro.
- Cuidado: projeto jovem, visual chamativo demais para o GasFlow e licença
  a conferir no repositório antes de qualquer reuso.
- O que trazer: a garantia transacional na atribuição. Dois gestores não
  podem atribuir o mesmo pedido, nem estourar a capacidade do veículo,
  mesmo clicando ao mesmo tempo. Isso é regra de servidor, não de tela.

### 2.4 Dispatchly — só vitrine, código privado
- Repositório: https://github.com/mutindarisper/dispatchly-showcase
- É apenas showcase; frontend e backend são privados. Stack parecida com a
  nossa (React, FastAPI, Postgres) e foco em motoboys próprios, endereço com
  autocomplete, distância e ETA antes do despacho.
- Veredito: **referência visual e de fluxo**, nenhum código para reusar.

## 3. Motores de otimização de rotas (o cérebro)

### 3.1 Google OR-Tools — recomendado para começar
- Repositório: https://github.com/google/or-tools
- Licença: **Apache-2.0**. Python, C++, Java e .NET.
- Resolve VRP com capacidade, janelas de horário, vários depósitos, coleta
  e entrega, com busca local guiada. Instalação simples em Python.
- Uso no GasFlow: serviço no backend FastAPI que recebe pedidos do dia,
  entregadores, capacidade em P13/P45/galões e peso, janelas e prioridades,
  e devolve rotas ordenadas com horários previstos. Começar por ele.

### 3.2 VROOM — o mais rápido para reotimizar ao vivo
- Repositório: https://github.com/VROOM-Project/vroom
- Licença: **BSD-2-Clause**. Motor em C++20, resolve CVRP, VRPTW, coleta e
  entrega e vários depósitos em milissegundos, com imagem Docker e API
  vroom-express. Precisa de um motor de ruas ao lado: OSRM, Valhalla ou
  OpenRouteService.
- Uso no GasFlow: fase 2, quando o pedido urgente precisar reotimizar a
  rota inteira em tempo real. OR-Tools primeiro, VROOM quando a velocidade
  de replanejamento virar o gargalo.

### 3.3 PyVRP e jsprit — alternativas
- PyVRP: solver Python moderno, capacidade, janelas, frota heterogênea e
  coleta/entrega. Bom plano B se o OR-Tools ficar difícil de modelar.
- jsprit (https://github.com/graphhopper/jsprit, Apache-2.0, Java): rico em
  restrições, mas Java não combina com a nossa stack Python. Só referência
  de modelagem: habilidades, intervalos, frota heterogênea.

## 4. Ruas, distâncias e mapa (os olhos)

### 4.1 OSRM — distância e tempo reais de rua
- Repositório: https://github.com/Project-OSRM/osrm-backend
- Licença: **BSD-2-Clause**. Motor em C++ sobre dados OpenStreetMap.
- Serviços: rota mais rápida entre pontos, tabela de distâncias/tempos
  entre todos os pares, encaixar GPS ruidoso na rua (map matching),
  ponto mais próximo e TSP simples.
- Uso no GasFlow: matriz de tempos entre depósito, clientes e entregadores
  para alimentar OR-Tools/VROOM, geometria da rota desenhada no mapa e
  ETA honesto. Self-hosted com recorte do mapa da região, sem custo por
  requisição. Não depender do servidor público de demonstração em produção.

### 4.2 MapLibre GL JS — o mapa bonito
- Repositório: https://github.com/maplibre/maplibre-gl-js
- Licença: **BSD-3-Clause**. Mapas vetoriais interativos em WebGL, estilo
  totalmente nosso: obsidian, ruas discretas, rotas laranja/dourado,
  paradas numeradas, agrupamento e câmera suave seguindo o entregador.
- Uso no GasFlow: substituir o mapa simulado do protótipo na versão real,
  mantendo reserva estática e pausa fora da tela. Leaflet continua válido
  para telas simples, MapLibre para a Central de Despacho.

## 5. Comparativo direto com o Fleet pago

| Capacidade | Fleet (BuildIndex, US$ 9) | GasFlow com open source |
|---|---|---|
| Mapa | ruas locais simuladas, offline | MapLibre real + OSRM |
| Posição do entregador | simulada | GPS do celular, ao vivo |
| Capacidade | kg por veículo | P13, P45, galões, peso e volume |
| Reatribuir | trocar motorista conferindo kg | recomendação dos 3 melhores com motivo |
| Otimização de rota | nenhuma | OR-Tools, depois VROOM |
| Paradas | 4 por rota, editar carga/atraso | rota inteira, reordenar, transferir, vasilhame, fiado |
| Performance | 2 semanas, mesmo dia da semana | 2 semanas + produto, bairro, horário, atrasos |
| Backend | nenhum | FastAPI, Postgres/PostGIS, WebSocket |
| Licença | paga, sem revenda do código | peças MIT/Apache/BSD, código nosso |

## 6. Arquitetura recomendada para o GasFlow real

1. **App entregador** reporta posição a cada poucos segundos em rota,
   com fila offline e sincronização ao voltar o sinal.
2. **Backend FastAPI** guarda pedidos, rotas, paradas, estoque do veículo,
   vasilhame e fiado em Postgres com PostGIS. Atribuição é transação
   atômica com conferência de capacidade e máquina de estados da parada.
3. **OSRM** próprio, com recorte OpenStreetMap da área atendida, gera a
   matriz de tempos e a geometria das rotas.
4. **OR-Tools** monta o plano do dia e replaneja o urgente; VROOM entra
   depois se a reotimização ao vivo precisar ser instantânea.
5. **Central de Despacho** em MapLibre, recebendo posições e eventos por
   WebSocket, com replay do dia a partir do histórico de posições.
6. **Alertas** por regra no servidor: pedido sem entregador, entregador
   parado, atraso previsto, estoque acabando, vasilhame não recolhido.

## 7. Ordem de implementação sugerida

- **Onda A, protótipo:** Central de Despacho simulada, já entregue, com
  capacidade por produto, recomendação, replay e alertas.
- **Onda B, dados reais:** backend com pedidos, rotas e paradas, máquina de
  estados, atribuição transacional e posição do celular do entregador.
- **Onda C, ruas reais:** OSRM self-hosted, matriz de tempos, ETA e
  geometria de rota no MapLibre com estilo GasFlow.
- **Onda D, otimização:** OR-Tools para o plano do dia e para o urgente,
  com aprovação humana antes de aplicar, como no despachante que sugere.
- **Onda E, escala:** VROOM para reotimizar ao vivo, geofences de bairro,
  mapa de calor histórico e, só então, pensar em multi-depósito/SaaS.

## 8. Cuidados de licença, em uma frase cada

- MIT, Apache-2.0 e BSD: usar, modificar e vender, mantendo os avisos.
- AGPL-3.0 (Fleetbase, Routly): usar como referência; copiar código obriga
  abrir o serviço em rede, decidir antes.
- PolyForm Noncommercial (LogisticsX): proibido no uso comercial.
- Template pago (Fleet): não copiar código, asset, texto nem dado.
- Dados OpenStreetMap: creditar a fonte no mapa, como a licença dos dados pede.

## 9. Tudo de graça: o que entra e o que fica fora

### Entra, custo zero de licença
- **OR-Tools** (Apache-2.0) e **VROOM** (BSD-2): otimização gratuita.
- **OSRM** (BSD-2) com dados **OpenStreetMap**: ruas, distâncias e tempos
  gratuitos, self-hosted, sem custo por requisição.
- **MapLibre GL JS** (BSD-3): mapa gratuito, sem conta e sem chave paga.
  Os blocos do mapa devem vir de fonte gratuita ou self-hosted, creditando
  o OpenStreetMap.
- **courier-dispatch** e **last-mile-route-optimization** (MIT): referência
  e reuso gratuitos, mantendo os avisos de licença.
- **Traccar** (Apache-2.0): gratuito se um dia houver rastreador veicular.
- **FastAPI, Postgres/PostGIS, React, Expo/React Native**: gratuitos.
- **GPS do celular do entregador**: gratuito, sem rastreador e sem mensalidade
  por veículo.

### Fica fora, porque custa ou pode custar
- Template **Fleet** da BuildIndex e qualquer template pago.
- **Google Maps, Mapbox** e qualquer mapa/API de distância paga por uso.
- Licença comercial do **Fleetbase** e qualquer assinatura por usuário,
  veículo ou pedido.
- **LogisticsX**: código público só para uso não comercial, fora.
- Solver, telemetria ou despachante de IA pagos por requisição.
- API oficial paga de mensagens como dependência obrigatória: o WhatsApp
  entra como canal do cliente sem travar o despacho; qualquer custo futuro
  de mensageria precisa de aprovação explícita do dono antes.

### Regra de bolso
Se uma peça pede cartão, chave paga, limite gratuito que vira cobrança sem
aviso ou licença comercial, ela não entra. Antes de adotar qualquer serviço,
confirmar por escrito neste documento: licença, custo em produção, o que
acontece ao passar do limite gratuito e qual é a alternativa self-hosted.
Servidor e domínio, se um dia forem pagos, são decisão separada do dono,
nunca pré-requisito escondido de uma biblioteca.

## 10. Prompt pronto para usar este documento

Use este documento como base para evoluir a Central de Despacho do App
GasFlow acima do template Fleet da BuildIndex, com código próprio e peças
open source de licença permissiva: courier-dispatch como referência de
despacho e máquina de estados, OR-Tools para otimização, OSRM para tempos
reais de rua e MapLibre para o mapa. Fleetbase, Traccar e Routly são
referência de produto, sem copiar código AGPL. **Tudo deve ser de graça:**
nenhum template, API, mapa, solver, licença ou assinatura paga, nenhuma
cobrança por veículo, usuário, pedido ou requisição, e nenhuma dependência
que peça cartão ou vire cobrança ao passar de um limite gratuito. Se uma
peça não for gratuita em produção, troque por alternativa open source
self-hosted e avise. Mantenha 1 depósito, três papéis completos, diária de
R$ 65 configurável, visual profissional sem cara de IA, identidade oficial
GasFlow, pt-BR, dados ilustrativos rotulados no protótipo e nada inventado.
Primeiro o plano, código depois da aprovação.
