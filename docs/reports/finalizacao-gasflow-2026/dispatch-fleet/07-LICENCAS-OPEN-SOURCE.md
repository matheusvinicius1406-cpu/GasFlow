# 07 — Licenças Open Source

## Política aplicada

- Código próprio escrito para o GasFlow; nenhum código AGPL/PolyForm copiado ou adaptado.
- Referências consultadas apenas conceitualmente (documentos do branch Fleet, não mergeado):
  - OR-Tools — Apache-2.0 (roteirização opcional já existente);
  - OSRM — BSD-2 (roteirização já existente);
  - VROOM — BSD-2 (referência);
  - MapLibre — BSD-3 (referência; não adotado);
  - `courier-dispatch` / projetos last-mile MIT — referências conceituais.
- Evitados: Fleetbase/Routly (AGPL), LogisticsX (PolyForm), template/APIs pagas de Fleet.
- Nenhuma dependência nova paga ou de licença incompatível foi adicionada.

## Componentes efetivamente usados/reusados

| Componente | Licença | Uso |
|---|---|---|
| Leaflet (já no projeto) | BSD-2-Clause | Mapa 2D da Central de Despacho |
| Tiles OpenStreetMap | ODbL (dados) + política de uso OSMF | Fundo do mapa; atribuição `© OpenStreetMap contributors` exibida no mapa e na UI |
| React / Vite / TanStack Query / Recharts / lucide-react (já no projeto) | MIT / Apache-2.0 / ISC conforme pacote | Frontend e gráfico |
| FastAPI / SQLAlchemy / Pydantic (já no projeto) | MIT / BSD | Backend |
| OR-Tools / OSRM (já no projeto, opcionais) | Apache-2.0 / BSD-2 | Mantidos sem alteração de licença |
| Playwright / `@playwright/test` (já em `e2e/package.json`) | Apache-2.0 | Teste E2E em navegador Chromium contra stack Docker descartável; nenhuma dependência nova adicionada |

Nenhuma dependência de runtime ou lockfile foi adicionada/alterada nesta entrega; o teste E2E usa o Playwright já presente no projeto.

## Decisão sobre MapLibre

A referência sugeria mapa 2D ao vivo; o produto já possui `DriverMap` em Leaflet com pontos, trilhas, destino e rota otimizada, testes e tiles OSM. A extensão retrocompatível (foco e marcadores numerados de parada) atende ao requisito sem aumentar bundle nem risco de regressão. A troca para MapLibre fica registrada como opção futura de licença permissiva (BSD-3), condicionada a necessidade real de recursos vetoriais/3D.

## Dados e marcas

- Atribuição OSM mantida em todos os mapas.
- Nenhum dado de demonstração, posição sintética ou ETA inventado é exibido.
