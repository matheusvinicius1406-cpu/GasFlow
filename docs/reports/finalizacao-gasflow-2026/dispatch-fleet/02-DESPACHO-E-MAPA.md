# 02 — Despacho e Mapa

## Aba Despacho (`DispatchBoardTab`)

- Cabeçalho com quatro indicadores derivados do backend: entregas aguardando despacho, em rota (com contagem de atrasadas), entregues hoje (com falhas) e equipe disponível/total com contagem de GPS e GPS desatualizado.
- Alertas operacionais com severidade (crítica/atenção/info), clicáveis para selecionar o entregador relacionado.
- Filtros: entregador, prioridade (Todas/Baixa/Normal/Alta/Urgente) e tipo de lista (Aguardando e em rota / Somente aguardando / Somente em rota).
- Listas de **Aguardando despacho** e **Entregas em rota** com cliente, endereço, prioridade, status, produtos reais (ou “Sem itens de produto registrados”), previsão/atraso, coordenadas (`sem coordenadas` quando ausentes), observação e ação de atribuir/reatribuir.
- Seleção do entregador exibe status, idade do GPS (“recente”/“desatualizado” + tempo relativo) e próxima parada com horário.

## Mapa 2D ao vivo

`frontend/src/components/map/DriverMap.tsx` foi estendido de forma retrocompatível:

- `points`: mesma estrutura já usada; marcadores de entregadores com popup e distinção de GPS desatualizado.
- `stopMarkers?: MapStopMarker[]` (novo): marcadores numerados por sequência da parada ativa filtrada, com popup “Parada N” + cliente/entregador.
- `focus?: { latitude; longitude; zoom? } | null` (novo): centraliza/seguir o entregador selecionado ou a próxima parada, sobrepondo o `fitBounds` geral.
- Estado vazio quando não há nenhuma posição nem coordenada de parada; o componente só inicializa o mapa quando há algo renderizável (corrige também o caso de container criado após estado vazio).
- `fitBounds` só é reexecutado quando muda o conjunto de IDs/sequência de pontos e paradas; `setView` de foco só quando alvo/zoom mudam — novos eventos de GPS não sobrescrevem pan/zoom manual do operador. Refs são reinicializadas ao recriar o mapa.
- Atribuição `&copy; OpenStreetMap contributors` preservada e reforçada na UI.

### Consistência de coordenadas

- Os marcadores de parada usam exatamente `delivery.latitude`/`delivery.longitude` vindos do backend; a lista mostra os mesmos valores com 5 casas. Nenhuma coordenada é gerada ou arredondada de forma diferente.
- Posições de entregadores: o mapa usa primeiro a posição recebida via WebSocket (`useTrackingSocket`) e, na ausência dela, a posição persistida no board (`driver.location`). Sem GPS, o entregador não aparece no mapa e a UI informa “sem posição GPS”.

### Seguir entregador e centralizar próxima parada

- “Seguir entregador” (botão com `aria-pressed`) só habilita com entregador selecionado que possua posição; atualiza o foco a cada novo ponto ao vivo.
- “Centralizar próxima parada” busca a primeira parada ativa com coordenadas do entregador selecionado (ordenada por sequência) e foca o mapa nela.
- Selecionar filtro de entregador ou limpar a seleção limpa o foco manual; alertas com entregador selecionam o entregador.

## Filtro refletido no mapa

O filtro de entregador restringe simultaneamente lista ativa, pontos de entregadores e paradas no mapa. O filtro de prioridade restringe as listas e os marcadores de parada. Os pontos de entregadores continuam visíveis para orientação do filtro atual (somente entregadores filtrados quando há seleção; todos quando “Todos”).

## Justificativa de mapa

Mantido Leaflet + tiles OpenStreetMap já existentes no projeto, com atribuição obrigatória. MapLibre (BSD-3) foi avaliado como referência, mas trocar a biblioteca adicionaria dependência pesada e regressão visual sem benefício funcional para o escopo; a decisão está registrada em `07-LICENCAS-OPEN-SOURCE.md`.
