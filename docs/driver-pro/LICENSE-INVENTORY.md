# Inventário de licenças — GasFlow Driver PRO (Fase 3)

Verificado em **04/12/2026** nas fontes oficiais (repositório, package.json,
Maven Central/npm, docs do fornecedor). “Custo” é o custo de **licença/serviço**
para distribuir o GasFlow; hospedagem própria continua sendo infraestrutura já
existente.

## Decisão rápida

- **Nenhuma dependência paga** foi adicionada.
- **Nenhum código AGPL** foi copiado ou adaptado.
- Background: **Kotlin próprio** (framework), sem biblioteca.
- Comprovantes: backend com Pillow (MIT-CMU); captura no app ainda sem lib.
- Mapas: MapLibre RN 10.4.2 (MIT) **selecionado, não instalado**.
- Rotas/geocodificação: OSRM (BSD-2) e Photon (Apache-2) **self-host**.

## Bibliotecas e serviços

| Solução | Licença | Versão avaliada | Custo | API key / cartão | Situação | Decisão |
|---|---|---|---|---|---|---|
| Android `LocationManager` | framework Android | API 1+ | R$ 0 | não | estável | **usar** (base do FGS) |
| `play-services-location` (FLP) | termos do Android SDK (royalty-free) | 21.4.0 | R$ 0 | não exige key/billing | depende de Play Services | opcional futuro |
| `androidx.core` (NotificationCompat, ContextCompat) | Apache-2.0 | atual do RN | R$ 0 | não | estável | **usar** no módulo |
| Transistorsoft `react-native-background-geolocation` | wrapper MIT, **binário proprietário** | 5.x | **US$ 399+** release | licença | pago | **rejeitado** |
| `@mauron85/react-native-background-geolocation` | Apache-2.0 | 0.8.x | R$ 0 | não | parado 2019; sem FGS type 34 | rejeitado |
| `react-native-location` | MIT | — | R$ 0 | não | sem FGS | rejeitado |
| `react-native-geolocation-service` | MIT | — | R$ 0 | não | inativo | rejeitado |
| `expo-location` (SDK 52) | MIT | 18.x | R$ 0 | não | exige runtime `expo` | rejeitado (peso) |
| `net.kibotu:geofencer` | MIT | 3.0.0 | R$ 0 | não | usa FLP + background permission | rejeitado (escopo) |
| `react-native-vision-camera` | MIT | 4.7.3 (legacy) | R$ 0 | não | V4 arquivada; V5 é Nitro | alternativa |
| `react-native-camera-kit` | MIT | 18.0.1 | R$ 0 | não | minSdk 24, foto + QR, mantida | **preferida** (não instalada) |
| `@react-native-ml-kit/barcode-scanning` | MIT (wrapper) + termos ML Kit | 2.0.0 | R$ 0 | não | escaneia imagem, não preview | apoio |
| `react-native-signature-canvas` | MIT | 5.1.2 | R$ 0 | não | precisa `react-native-webview` | **preferida** (não instalada) |
| `react-native-webview` | MIT | 13.x | R$ 0 | não | madura | dependência da assinatura |
| `react-native-signature-pad` | MIT | 0.1.2 | R$ 0 | não | peers RN 0.58 | rejeitado |
| `@wwimmo/react-native-sketch-canvas` | MIT | 0.8.6 | R$ 0 | não | parada 2023 | rejeitado |
| `@bam.tech/react-native-image-resizer` | MIT | 3.0.11 | R$ 0 | não | old arch suportada | **preferida** (não instalada) |
| `react-native-compressor` | MIT + Nitro | 2.0.6 | R$ 0 | não | RN ≥0.75 | alternativa |
| **Pillow** | MIT-CMU | requirements | R$ 0 | não | estável | **em uso** (backend) |
| **python-multipart** | Apache-2.0 | requirements | R$ 0 | não | estável | **em uso** |
| Fleetbase API | **AGPL-3.0-or-later** | main | R$ 0 | não | maduro | **só referência** |
| Fleetbase Navigator | **AGPL-3.0-or-later** | 3.0.1 / manifest 2.0.9 | R$ 0 + Transistorsoft + Google Maps | Google key | RN 0.77 | **não incorporar** |
| OwnFleet | MIT | — | R$ 0 | não | app courier RN/Expo | referência |
| Witylogix | AGPL-3.0-or-later | — | R$ 0 | não | app RN | referência (AGPL) |
| Logistico | Apache-2.0 | — | R$ 0 | não | Flutter | referência |
| MapLibre RN | MIT | 10.4.2 | R$ 0 | não | old arch, RN 0.76.9 dev | **selecionado** |
| MapLibre Native (Android) | BSD-2-Clause | 11.12.1 | R$ 0 | não | estável | via MapLibre RN |
| Ferrostar | BSD-3-Clause | 0.56+ | R$ 0 | não | RN beta/pré-alpha | rejeitado p/ agora |
| OSRM | BSD-2-Clause | 26.x | R$ 0 | não | estável | **self-host p/ rotas** |
| Valhalla | MIT | atual | R$ 0 | não | estável | alternativa ao OSRM |
| GraphHopper CE | Apache-2.0 | atual | R$ 0 | não | sem Matrix/Optimize | alternativa |
| TileServer GL | BSD-2-Clause | atual | R$ 0 | não | precisa tileset | **self-host p/ tiles** |
| OpenMapTiles | BSD (código) + CC-BY 4.0 (estilo) | — | R$ 0 | não | atribuição obrigatória | opção de tileset |
| PMTiles/Protomaps | BSD-3 (implementação); dados OSM ODbL | — | R$ 0 | não | formato, não licença de dados | alternativa |
| Nominatim | **GPL-3.0+** | atual | R$ 0 | não | self-host; política proíbe uso público p/ tracking | evitar no produto |
| Photon | Apache-2.0 | atual | R$ 0 | não | Java 21+, 95 GB planeta | **self-host p/ geocode** |
| `tile.openstreetmap.org` | ODbL (dados) + política de tiles | — | R$ 0 | não | **sem SLA**, uso comercial em massa proibido | **proibido em produção** |
| Google Maps SDK | proprietário | — | cobrança conforme uso | **cartão + key** | — | rejeitado |
| Mapbox | proprietário | — | franquia e depois cobrança | cartão p/ produção | — | rejeitado |

## Regras de licença aplicadas

1. **AGPL** (Fleetbase/Navigator/Witylogix): estudados como arquitetura. Nenhuma
   linha copiada. Se algum trecho for reutilizado no futuro, exige análise
   jurídica e provavelmente abrir o código do serviço — incompatível com o
   produto proprietário.
2. **GPL** (Nominatim): executar como serviço separado não distribui o binário,
   mas a política pública do projeto já proíbe uso para rastreamento de
   encomendas; por isso Photon (Apache-2.0) é a escolha.
3. **Proprietário com binário** (Transistorsoft, Google Maps, Mapbox): rejeitado
   por custo obrigatório ou cobrança automática.
4. **ODbL** (dados OSM): atribuição “© OpenStreetMap contributors” obrigatória
   em qualquer mapa/tiles derivados.
5. Toda dependência nova de app precisa de build Android validado antes do
   merge — nenhuma foi instalada nesta fase por falta de toolchain.
