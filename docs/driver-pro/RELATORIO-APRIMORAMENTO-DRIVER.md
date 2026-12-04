# GasFlow Driver PRO — Relatório de Aprimoramento

**Data:** 04/12/2026
**Repositório:** `GasFlow` (raiz do git)
**Branch de trabalho:** `freebuff/483bdd0ea500a2970c634e83`
**HEAD auditado:** `0c69834` — `docs(ops): valida Home Server ao vivo e propõe central de administração`
**App:** `mobile/` — pacote `gasflow-mobile@1.2.2` (`versionName 1.2.2`, `versionCode 5`)
**Escopo desta rodada:** auditoria (M1), redesign do dashboard e do detalhe da entrega (M2), camada de localização (M4) e navegação externa (M6). M3/M5/M7/M8/M9 foram auditados e parcialmente tratados, conforme a tabela final.

---

## 1. Método e limites da verificação

O que foi feito de fato:

- leitura do código do app (`App.tsx`, `src/screens`, `src/containers`, `src/logic`, `src/components`, `android/`);
- leitura da configuração do shell Android (`build.gradle`, `gradle.properties`, `AndroidManifest.xml`);
- leitura dos contratos reais do backend em `backend/app/presentation/api/logistics/driver_self.py`;
- `npm ci` no `mobile/` e execução das verificações do projeto:

```bash
cd mobile
npm test          # node --test "tests/**/*.test.ts"
npm run typecheck # tsc -p tsconfig.json --noEmit
```

Resultado **antes** das alterações: `203` testes, `203` passando, `0` falhando; `tsc` sem erros.
Resultado **depois** das alterações: `231` testes, `231` passando; `tsc` sem erros.

O que **não** foi possível verificar e por quê:

- **build do APK**: esta VM não tem JDK 17, Android SDK/NDK nem a keystore de release (`android/keystore.properties`, gitignored). O build falha por definição sem ela — ver `mobile/README.md`;
- **execução em aparelho/emulador** (Samsung Galaxy S10, Android 12): não há device nem ADB neste ambiente;
- **inspeção visual renderizada**: as telas foram alteradas no código, mas não foram abertas em emulador nem capturadas em tela. Portanto, **layout e legibilidade não estão homologados** — apenas compilam e passam no typecheck;
- **integração real com backend**: nenhum servidor GasFlow foi iniciado nesta rodada; os contratos foram lidos no código, não exercitados por HTTP.

Todas as afirmações abaixo são rastreadas a arquivos deste repositório ou a fontes externas citadas.

---

## 2. Estado original do aplicativo (auditoria M1)

### 2.1 Arquitetura

React Native **0.76 bare** (sem Expo), TypeScript, `newArchEnabled=false`, `minSdk 24`, `targetSdk 34`.

Três camadas claras:

| Camada | Onde | Papel |
|---|---|---|
| Apresentação | `src/screens/*` | Componentes com callbacks, sem regra de negócio |
| Contêiner | `src/containers/wired.tsx` | zustand, API, fila offline, navegação, rastreio |
| Lógica pura | `src/logic/*` | Regras testáveis em `node --test`, sem RN |

Estado global: **zustand** (`session`, `connection`, `availability` local). Navegação: `@react-navigation/native-stack`.

### 2.2 Telas existentes

| Tela | Arquivo | Estado na auditoria |
|---|---|---|
| Splash animado | `screens/AnimatedSplash.tsx` | Implementada |
| Login (+ servidor configurável) | `screens/LoginScreen.tsx` | Implementada, boa qualidade visual |
| Vinculação por QR | `screens/PairingScreen.tsx` | Implementada (D2) |
| Troca de senha obrigatória | `screens/ChangePasswordScreen.tsx` | Implementada |
| Consentimento LGPD | `screens/ConsentScreen.tsx` | Implementada, versionada |
| Rota do dia | `screens/RouteTodayScreen.tsx` | Implementada — era lista + hero simples |
| Detalhe da entrega | `screens/DeliveryDetailScreen.tsx` | Implementada — sem linha do tempo |
| Atualização do APK | `screens/UpdateScreen.tsx` | Implementada (1.2.2) |

**Não existiam**: mapa, histórico de entregas, tela de comprovante, indicador de GPS, escolha de app de navegação.

### 2.3 Autenticação, sessão e armazenamento

- Login na auth principal: `POST /auth/login` com `platform=mobile`.
- Gate de senha temporária: `403` + header `X-GasFlow-Password-Change-Required: 1` e fechamento WS `4003` → tela bloqueante.
- Token de acesso no **Keystore** via `react-native-keychain` (`EncryptedSharedPreferences`) — **nunca** em AsyncStorage.
- URL do servidor também no Keychain.
- Consentimento LGPD (`CONSENT_VERSION = "1.0"`) e `app_installation_id` em AsyncStorage (dados não sensíveis).
- Fila offline em AsyncStorage, com proprietário (`driverId`+`tenantId`), idempotência (`client_action_id`) e retenção de 7 dias para posições.

### 2.4 Endpoints realmente consumidos

De `src/logic/api.ts` (todos no namespace `/driver/*` + `/auth/*`):

```
POST /auth/login
GET  /auth/me
POST /auth/change-password
GET  /driver/deliveries
GET  /driver/me
POST /driver/availability
POST /driver/deliveries/{id}/accept|start|arrive|complete|fail
POST /driver/location                      (LAN, JWT)
POST {relay}/driver/location               (nuvem, X-Relay-Token)
WS   /ws?token=…                           (canal driver:{driver_id})
```

Confirmado no backend (`driver_self.py`): existem ainda `POST /driver/locations` (lote), `GET /driver/locations/history` e `POST /driver/availability`. **Não existe** endpoint de histórico de entregas nem de upload de comprovante no namespace do app.

### 2.5 Funcionalidades — situação real

| Funcionalidade | Situação encontrada |
|---|---|
| Login / logout / troca de senha | Completa |
| Disponibilidade (`AVAILABLE/PAUSED/UNAVAILABLE`) | Completa, estado vindo do servidor |
| Lista/filtro da rota do dia | Completa |
| Fluxo start → arrive → complete → fail | Completo e espelhando `can_*` do backend |
| Fila offline persistente + backoff + replay por dono | Completa e bem testada |
| Rastreio com gate por rota + janela LGPD + cadência | Completo em **primeiro plano** |
| GPS em segundo plano | **Bloqueado** (`@ikolvi/tracelet` não compila; ver §3) |
| Realtime + reordenação `route.optimized` | Completo |
| Auto-update do APK | Completo |
| Mapa / rota visual | Inexistente |
| Comprovante com foto/assinatura/QR | Inexistente (só `MANUAL_CONFIRMATION`) |
| Histórico de entregas | Inexistente |
| Renovação de sessão (`refresh_token`) | **Não usada** |
| Geocodificação / endereço → coordenada | Inexistente |
| Navegação | Só link fixo do Waze por endereço, sem fallback |

### 2.6 Testes existentes

23 arquivos em `mobile/tests/`, cobrindo: gate de rastreio, cadência, fila offline (dedupe, retenção, dono), fluxo de entrega, manifesto/atualização de APK, sessão, QR, horário de trabalho, versão. **Nenhum teste de UI** (não há renderer configurado) e nenhum teste de dispositivo.

---

## 3. Problemas encontrados (com evidência)

| # | Sev. | Problema | Evidência | Situação nesta rodada |
|---|---|---|---|---|
| P0-1 | P0 | O contrato `/driver/deliveries` **não devolve coordenadas** do endereço; o app só recebe `address` textual | `api.ts` → `toDeliveryDTO` mapeia `id/customer_name/address/phone/status`; `driver_self.py` devolve `r.to_dict()` + telefone | **BLOQUEADO no backend**. Sem lat/lng não há mapa de destino, distância de rota nem geofence por entrega |
| P0-2 | P0 | Geocodificação pública do OSM **não pode** ser usada por app de rastreamento de encomendas | Política do Nominatim (OSMF), consultada em 04/12/2026: “Reselling of geocoding results… package/vehicle tracking applications… must run their own service” | Camada criada **desligada por padrão**, exigindo instância própria (`baseUrl`) |
| P1-1 | P1 | MapLibre RN atual **não é compatível** com o shell do app | Doc oficial: v11 exige RN ≥ 0.80 e **somente nova arquitetura**; o app é RN 0.76 com `newArchEnabled=false` | **PENDENTE**: adicionar mapa exige atualizar RN + nova arquitetura (projeto à parte) |
| P1-2 | P1 | GPS em segundo plano inexistente | `mobile/README.md` §“Bloqueio conhecido”: lib publicada sem submódulo `core`, `<service>` fora de `<application>`, `minSdk 26` | **BLOQUEADO**: rastreio só em primeiro plano (tela ativa) |
| P1-3 | P1 | `refresh_token` é recebido e descartado | `session.ts`: persiste apenas `accessToken`; nenhuma chamada de refresh em `api.ts` | **PENDENTE**: sessão morre no vencimento do access token |
| P1-4 | P1 | Comprovante limitado a confirmação manual | `wired.tsx`: `onComplete` envia `{ proof_type: "MANUAL_CONFIRMATION" }` fixo | **PENDENTE (backend + app)** |
| P2-1 | P2 | Permissão de GPS solicitada **antes** do consentimento LGPD | `App.tsx`: `requestLocationPermission()` roda antes de `loadPersistedConsent()` | **PENDENTE**: mover para depois do consentimento, com texto contextual |
| P2-2 | P2 | Navegação presa ao Waze, sem fallback | `DeliveryDetailScreen.tsx` antigo: `https://waze.com/ul?q=<endereço>` | **CORRIGIDO**: Waze → Google Maps → `geo:` com fallback |
| P2-3 | P2 | Dashboard sem identificação, conexão, contadores ou GPS | `RouteTodayScreen.tsx` antigo: hero com progresso e lista | **CORRIGIDO** nesta rodada |
| P2-4 | P2 | Sem histórico de entregas (nem endpoint, nem tela) | `driver_self.py`: não há rota de histórico de entregas | **PENDENTE (backend)** |

---

## 4. Alterações realizadas nesta rodada

### 4.1 Nova camada de localização (`mobile/src/logic/location/`)

| Arquivo | Conteúdo |
|---|---|
| `geo.ts` | Validação de coordenadas, haversine, formatação pt-BR, avaliação de idade/precisão (`valid`/`imprecise`/`stale`/`unavailable`) |
| `provider.ts` | Contrato `LocationProvider` + máquina de estados de produto (`valid`, `imprecise`, `stale`, `permission_denied`, `gps_disabled`, `unavailable`) + rótulos e tons |
| `geocoding.ts` | Cliente Nominatim **self-hosted**, opt-in, limite de 1 req/s, cache com TTL, atribuição ODbL, falha silenciosa segura |
| `navigation.ts` | Construção e abertura de deep links (Waze, Google Maps, `geo:`) com fallback e sem inventar destino |
| `nativeProvider.ts` | Único arquivo que toca RN: `PermissionsAndroid` + `@react-native-community/geolocation`, `maximumAge: 0` |

`mobile/src/hooks/useLocationStatus.ts`: leitura pontual ao montar e a cada 60 s. Não é rastreamento — o GPS contínuo continua no `TrackingController` com gate LGPD.

**Regra implementada e testada:** leitura acima de 2 min vira `stale` e a UI mostra “Desatualizada há X” — nunca “sua localização atual”.

### 4.2 Dashboard (`RouteTodayScreen.tsx`)

- saudação com o primeiro nome do entregador (vindo de `/driver/me`);
- chip de conexão real (`Depósito (LAN)` / `Nuvem` / `Offline` / `Conectando…`);
- 4 contadores: a sair, em rota, concluídas, falhas;
- barra de progresso e km do dia (somente quando o servidor envia `today_distance_km`);
- chip de GPS com estado real e idade da leitura;
- alerta quando existe entrega com falha;
- card “Próxima entrega” com **Abrir** e **Navegar**;
- disponibilidade confirmada pelo servidor preservada (sem inventar “pausado” na queda de rede).

### 4.3 Detalhe da entrega (`DeliveryDetailScreen.tsx`)

- linha do tempo somente-leitura derivada do status do backend (`ASSIGNED → EN_ROUTE → ARRIVED → DELIVERED`), com `FAILED` como estado final próprio;
- navegação com três botões (Waze / Google Maps / Ligar) e aviso explícito quando nenhum app abre ou quando falta endereço;
- nenhuma distância/ETA exibida — não há fonte confiável (ver P0-1);
- todas as ações continuam passando pela fila offline, com aviso visível de falha de gravação durável.

### 4.4 Integração (`containers/wired.tsx`)

`/driver/me` agora também alimenta o nome exibido; o dashboard recebe modo de conexão, estado de GPS e callback de navegação.

---

## 5. Arquitetura proposta

```
┌────────────────────────────── UI (screens) ──────────────────────────────┐
│ Dashboard · Detalhe · Login · Consentimento · (futuro) Mapa/Histórico    │
└───────────────▲───────────────────────────────▲──────────────────────────┘
                │ LocationState                 │ ações/fila
┌───────────────┴──────────────┐   ┌────────────┴─────────────────────────┐
│ logic/location (contrato)    │   │ logic/offlineQueue + deliveryFlow    │
│ geo · provider · geocoding   │   │ idempotência, backoff, dono, retenção│
│ navigation                   │   └────────────┬─────────────────────────┘
└───────────────▲──────────────┘                │
                │ implementação                 │ LAN / relay / fila
┌───────────────┴──────────────┐   ┌────────────▼─────────────────────────┐
│ nativeProvider (RN/Android)  │   │ logic/tracking (gate LGPD + cadência)│
│ geolocation · permissions    │   │ + backgroundTracking (bloqueado)     │
└──────────────────────────────┘   └────────────┬─────────────────────────┘
                                                │
                       FastAPI /driver/*  ·  relay  ·  WS driver:{id}
```

Trocar a lib de GPS ou adicionar mapa exige mudar **somente** `nativeProvider.ts` (ou criar `map/` atrás de um contrato), não as telas.

### 5.1 Fluxo de rastreamento individual (preparado, não implementado)

1. Entregador autentica (`/auth/login`) e aceita o termo LGPD.
2. `TrackingController` avalia o gate: rota ativa + dentro da janela `driver.work_hours` do servidor.
3. Captura em primeiro plano; posições fora de canal vão para a fila (`kind="location"`, dedupe por `recorded_at`, retenção 7 dias).
4. Envio LAN (`POST /driver/location`, JWT) ou nuvem (relay com `X-Relay-Token`).
5. Backend valida identidade/permissão/janela (`require_driver` + ingest) e associa ao `ctx.driver_id` — o app **não escolhe** de quem é a posição.
6. Desktop recebe via relay/WS e mostra o entregador com “última atualização”.

O passo 6 e a homologação ponta a ponta **não foram executados** nesta rodada.

---

## 6. Bibliotecas avaliadas

Licenças verificadas em 04/12/2026 nas fontes indicadas. Nenhuma biblioteca nova foi adicionada ao `package.json` nesta rodada (a camada atual usa o que já estava instalado).

### 6.1 Mapas

- **`@maplibre/maplibre-react-native` 11.5.1** — MIT (npm/GitHub). **Incompatível hoje**: exige RN ≥ 0.80 e somente a nova arquitetura; o app é RN 0.76 com `newArchEnabled=false`.
- **MapLibre Native (Android/iOS)** — BSD-2-Clause. Gratuito; os **tiles** não são: o estilo de demonstração é só para desenvolvimento.
- **OpenStreetMap** — dados sob **ODbL** (atribuição obrigatória e share-alike para bases derivadas).
- Provedores de tiles (MapTiler, Stadia Maps) têm plano gratuito **com conta e limites**; não foram integrados para não criar dependência paga/atrelada a chave.

### 6.2 GPS

- **`@react-native-community/geolocation` 3.4.0** (já instalada) — MIT, em uso.
- **`react-native-geolocation-service`** — alternativa conhecida para Fused Location Provider; **não avaliada em build** nesta rodada (sem toolchain Android), portanto não adotada.
- **`react-native-permissions` 5.6.2** (instalada, **não usada**) — MIT; hoje o app usa `PermissionsAndroid` nativo. A dependência pode ser removida ou passar a ser usada para o estado `blocked` com precisão.
- **`@ikolvi/tracelet`** — Apache-2.0 (declarada); **bloqueada** (§3 P1-2).

### 6.3 Geocodificação

- **Nominatim (software)** — servidor self-hosted; a licença do software deve ser confirmada na instalação escolhida e os **dados** são ODbL. Instância pública: **proibida** para este caso de uso.
- **Nominatim público** — máximo de 1 req/s, User-Agent/Referer identificável, sem autocomplete, sem consultas sistemáticas, cache obrigatório. Usado apenas como referência de contrato; **não é dependência**.

### 6.4 Rotas

- **OSRM** — BSD-2-Clause; `docker-compose.osrm.yml` já existe no repositório (perfil opt-in, limite de 16 GB de RAM).
- **Valhalla** — MIT.
- **GraphHopper Community Edition** — Apache-2.0.
- **`MockRoutingProvider`** já existe no backend (`app/domain/delivery/routing.py`); a integração real de rotas no app continua **pendente**.

### 6.5 Tabela de dependências (exigida pela missão)

| Biblioteca | Finalidade | Licença | Custo operacional | Status |
|---|---|---|---|---|
| `@react-native-community/geolocation` 3.4.0 | GPS em primeiro plano | MIT (verificada no pacote instalado) | Gratuito | **Validado** (em uso) |
| `react-native-keychain` 9.2.3 | Token no Keystore/EncryptedSharedPreferences | MIT (verificada no pacote instalado) | Gratuito | **Validado** (em uso) |
| `react-native-permissions` 5.6.2 | Permissões runtime | MIT (verificada no pacote instalado) | Gratuito | Instalado, **não utilizado** |
| `@react-native-async-storage/async-storage` 2.1.0 | Consentimento, instalação, fila | MIT (verificada no pacote instalado) | Gratuito | **Validado** (nunca para token) |
| `zustand` 5.0.15 | Estado global | MIT (verificada no pacote instalado) | Gratuito | **Validado** |
| `@maplibre/maplibre-react-native` 11.5.1 | Mapa vetorial | MIT (npm/GitHub) | Gratuito (lib); tiles exigem provedor ou self-host | **Pendente** — exige RN ≥ 0.80 + nova arquitetura |
| MapLibre Native Android 13.6.1 | Renderização do mapa | BSD-2-Clause (GitHub) | Gratuito | **Pendente** (mesmo bloqueio) |
| Dados OpenStreetMap | Base geográfica | ODbL | Gratuito com atribuição | **Pendente** de importação |
| Nominatim (self-hosted) | Coordenada → endereço | Software: confirmar na instalação; dados ODbL | Servidor próprio (RAM/disco); API sem cobrança | **Implementado, desligado por padrão** |
| Waze (deep link https) | Navegação | Termos do Waze | Gratuito para o usuário; sem API key | **Implementado** (não homologado em device) |
| Google Maps (universal link) | Navegação | Termos do Google Maps | Gratuito para o usuário; sem API key | **Implementado** (não homologado em device) |
| OSRM | Rotas/ETA | BSD-2-Clause (verificada) | Self-host; compose já existe (limite 16 GB) | **Pendente** (não integrado ao app) |
| Valhalla | Alternativa de rotas | MIT (verificada) | Self-host | **Alternativa avaliada** |
| GraphHopper CE | Alternativa de rotas | Apache-2.0 (verificada) | Self-host | **Alternativa avaliada** |
| `@ikolvi/tracelet` | GPS em segundo plano | Apache-2.0 (declarada no projeto) | Gratuito | **Bloqueado** (não compila no shell atual) |

> “Custo zero” foi tratado como **zero de licença + custo de infraestrutura conhecido**, não como “ilimitado”. Nenhum serviço com cobrança automática foi introduzido.

---

## 7. Segurança e privacidade (LGPD)

### Já existente e preservado

- token e URL do servidor no Keystore (nunca em AsyncStorage em texto puro);
- consentimento versionado, bloqueante, persistido e com revalidação ao mudar a versão do termo;
- nenhum token/dado pessoal em logs de aplicação;
- servidor como autoridade: o app só habilita ações que o backend aceita (`can_*`), e o backend valida identidade, tenant, entregador responsável e transição de estado;
- fila offline com dono (`driverId`/`tenantId`) — a fila de um entregador não é reproduzida sob outra sessão;
- janela `driver.work_hours` aplicada no cliente **e** no servidor (fora dela, o ingest recusa).

### Implementado nesta rodada

- estados de localização explícitos, incluindo **permissão negada/bloqueada** e **GPS desativado**, sem prometer posição que não existe;
- `maximumAge: 0`: o app não reaproveita posição em cache do sistema como se fosse atual;
- leitura pontual a cada 60 s apenas com o app aberto (o rastreio contínuo continua no gate LGPD);
- geocodificação **desligada por padrão**, com limite de 1 req/s, cache e atribuição — desenhada para instância própria;
- nenhuma coordenada é enviada a serviço de terceiro: hoje o app não geocodifica nada em produção.

### Pendências de segurança (não implementadas)

| Item | Motivo |
|---|---|
| Renovação de sessão com `refresh_token` | Exige decisão de backend (endpoint/rotação) e persistência segura do refresh token |
| Refresh token no Keychain | Hoje só o access token é persistido |
| Permissão de GPS depois do consentimento | Ordem atual em `App.tsx` pede GPS antes do termo |
| Retenção de coordenadas no dispositivo | Fila já limita a 7 dias; falta política formal documentada e verificação no backend |
| Comprovante assinado (foto/QR/assinatura) | Requer endpoint e validação no servidor (não inventar) |

---

## 8. Offline e sincronização (auditado)

O que já estava correto e foi mantido:

- ação enfileirada **antes** do envio, com `client_action_id` (idempotência no backend);
- status `pending` até confirmação; UI só afirma “salvo” depois da gravação durável (`persist()`);
- backoff exponencial (2 s → 5 min) e retry controlado;
- reidratação no boot e replay somente para o dono da sessão;
- posições: dedupe por `recorded_at`, retenção local de 7 dias;
- logout preserva a fila (não perde ação pendente).

Lacunas conhecidas:

- sem tela dedicada de “pendências” (o contador existe em `offlineQueuePersistenceState()`, mas não é exibido);
- conflito de status (servidor à frente do otimista) não é reconciliado explicitamente após replay — hoje o `reload()` corrige a lista, mas não avisa o entregador.

Nenhuma dessas lacunas foi alterada nesta rodada.

---

## 9. Navegação (M6)

Implementado:

- `buildNavigationCandidates`: Waze → Google Maps → `geo:`, com lat/lng quando houver e endereço textual quando não houver;
- `openNavigation`: tenta em ordem, aceita preferência (botões separados por app), cai para o próximo quando um handler falha, devolve resultado explicativo sem lançar;
- tela de entrega com botões Waze / Google Maps / Ligar e aviso quando nada abre;
- dashboard com atalho “Navegar” na próxima entrega.

Limites explícitos:

- como o backend não envia coordenadas do cliente (P0-1), a navegação usa **endereço textual** — precisão depende do app externo;
- **nenhuma** distância, tempo estimado ou polyline é exibido no app;
- abrir/voltar do app externo não recarrega nem descarta o estado da entrega (a tela é remontada a partir do servidor).

Não homologado: abertura real de Waze/Google Maps em aparelho.

---

## 10. Comprovante de entrega (M8 do enunciado / Fase 8)

Situação real: `POST /driver/deliveries/{id}/complete` aceita `proof_type`, e o app envia sempre `MANUAL_CONFIRMATION`. Não há captura de foto, assinatura, QR, coordenada nem timestamp do comprovante no namespace `/driver/*`.

O backend legado tem `POST /api/v1/proofs`, mas usa outra autenticação (sessão de driver/JWT `mobile`), que o app migrado não possui — reutilizá-lo exigiria trabalho de backend e **não foi presumido**.

Classificação: **PENDENTE** (backend + app). Não foi implementado nada fictício.

---

## 11. Testes executados

```bash
cd mobile
npm test        # 231 testes, 231 passando
npm run typecheck  # sem erros
```

Novos testes desta rodada (28 casos):

- `tests/location.test.ts` — validação de coordenadas, haversine (Aracaju→Maceió ≈ 205 km), formatação pt-BR, limites de idade/precisão, precedência permissão → GPS → leitura, idade nunca negativa, rótulos de estado;
- `tests/navigation.test.ts` — candidatos com/sem coordenadas, ordem de preferência, fallback quando um app falha, bloqueio de `geo:` por `canOpenUrl`, ausência de destino;
- `tests/geocoding.test.ts` — desligado sem base/User-Agent, URL de reverse, normalização + atribuição, cache, intervalo de 1 req/s, falhas → `null`.

**Não testado**: renderização das telas, abertura de apps externos, GPS real, permissão real, Android 12, build/instalação do APK, integração HTTP com o backend.

---

## 12. Build

**Não executado.** Bloqueios concretos neste ambiente:

1. sem JDK 17 e Android SDK/NDK;
2. sem `mobile/android/keystore.properties` + `gasflow-release.keystore` (gitignored) — o build de release **falha de propósito** sem elas;
3. o caminho do repositório do usuário contém acentos/espaços, o que quebra NDK/CMake; a receita oficial usa uma cópia ASCII (`C:\gflow`) — ver `mobile/android/BUILD.md`.

Nenhuma afirmação de APK gerado é feita neste relatório.

---

## 13. Pendências priorizadas

| Prioridade | Item | Dono | Dependência |
|---|---|---|---|
| P0 | Expor lat/lng do endereço em `/driver/deliveries` (e/ou geocodificar no backend) | Backend | Contrato + migration/repositório |
| P0 | Geocodificação própria (Nominatim self-hosted atrás de proxy do backend) | Infra + Backend | Import da base, política de uso, cache |
| P1 | Refresh de sessão com rotação segura | Backend + App | Endpoint `/auth/refresh` e storage do refresh token |
| P1 | GPS em segundo plano (avaliar lib substituta mantida) | App | Build Android validado + `minSdk 26` |
| P1 | Comprovante real (foto/assinatura/QR + coordenada) | Backend + App | Endpoint de upload e validação |
| P1 | Atualizar RN para ≥ 0.80 + nova arquitetura (pré-requisito do mapa) | App | Projeto de upgrade isolado |
| P2 | Tela de mapa (MapLibre) e polyline de rota (OSRM/Valhalla) | App + Infra | P0-1 + upgrade RN |
| P2 | Histórico de entregas | Backend + App | Endpoint `/driver/history` |
| P2 | Mover pedido de permissão para depois do consentimento | App | — |
| P2 | Tela de pendências de sincronização | App | — |
| P2 | Homologação em Galaxy S10/Android 12 e Android 14 | QA | Device + APK assinado |

---

## 14. Classificação final por item (somente o que há evidência)

| Item | Classificação |
|---|---|
| Auditoria M1 (telas, deps, auth, endpoints, testes) | **CONCLUÍDO E COMPROVADO** |
| Dashboard (saudação, conexão, contadores, próxima entrega, GPS) | **IMPLEMENTADO, NÃO HOMOLOGADO** (compila; não visto em device) |
| Linha do tempo da entrega | **IMPLEMENTADO, NÃO HOMOLOGADO** |
| Camada de localização + estados de qualidade | **CONCLUÍDO E COMPROVADO** na lógica (testes); **NÃO HOMOLOGADO** no aparelho |
| Navegação Waze/Google/geo com fallback | **IMPLEMENTADO, NÃO HOMOLOGADO** |
| Geocodificação self-hosted | **IMPLEMENTADO, DESLIGADO** (aguarda instância própria) |
| Mapa / rota visual | **PENDENTE** (bloqueado por RN 0.76 + P0-1) |
| GPS em segundo plano | **BLOQUEADO** (lib incompatível) |
| Comprovante com foto/assinatura | **NÃO IMPLEMENTADO** (depende de backend) |
| Renovação de sessão | **PENDENTE** |
| Histórico de entregas | **BLOQUEADO** (sem endpoint) |
| Rastreamento individual ponta a ponta (App → backend → Desktop) | **IMPLEMENTADO EM PARTE** (cliente e gate prontos; desktop/homologação não verificados) |
| Testes unitários/lógica | **CONCLUÍDO E COMPROVADO** (231 passando) |
| Testes em aparelho real / build APK | **NÃO EXECUTADO** |

### Percentual de conclusão (baseado exclusivamente em evidências)

| Frente | % | Base do cálculo |
|---|---|---|
| Auditoria | 100% | Inventário completo + testes executados |
| Redesign visual | 70% | Código novo + typecheck; sem inspeção renderizada |
| Segurança/LGPD | 70% | Keystore, consentimento, gate e estados; faltam refresh e ordem da permissão |
| Geolocalização | 60% | Abstração + estados + 28 testes; sem device, sem mapa, sem coords do cliente |
| Offline/sincronização | 80% | Já maduro e testado; faltam reconciliação visível e tela de pendências |
| Navegação | 65% | Deep links + fallback + testes; sem homologação e sem coordenadas |
| Comprovante | 10% | Apenas `MANUAL_CONFIRMATION` |
| Rastreamento | 40% | Gate/cadência/fila prontos; segundo plano bloqueado; ponta a ponta não validado |
| Build/APK/homologação | 0% | Não executado neste ambiente |

**Média ponderada conservadora: ≈ 54% do escopo declarado**, com **0% de homologação em aparelho**. O aplicativo continua funcional no que já existia: nenhuma funcionalidade anterior foi removida e as 203 verificações originais continuam passando.

---

## 15. Como validar o que foi feito (próximo passo objetivo)

```bash
cd mobile
npm ci
npm test            # deve mostrar 231 passando
npm run typecheck   # deve sair com código 0

# com device Android conectado (fora desta VM):
adb uninstall com.gasflowdriver
adb install -r android/app/build/outputs/apk/release/app-release.apk
```

Roteiro manual mínimo (Galaxy S10, Android 12):

1. login → troca de senha (se temporária) → consentimento → dashboard;
2. dashboard: conferir nome, chip de conexão, contadores e chip de GPS;
3. negar permissão de localização nas configurações → o chip deve dizer “Permissão bloqueada nos ajustes” (e **não** mostrar posição);
4. abrir uma entrega: conferir a linha do tempo no status atual;
5. “Navegar” → conferir abertura do Waze/Google Maps e retorno sem perder a entrega;
6. modo avião → “Cheguei ao destino” → reabrir o app → reconectar → conferir sincronização;
7. concluir entrega e conferir no backend o status `DELIVERED`.

---

# FASE 2 — Bloqueios, integração com backend e decisões técnicas

**Data:** 04/12/2026
**HEAD preservado:** `0c69834` (nenhum commit, push ou deploy executado)
**Branch:** `freebuff/483bdd0ea500a2970c634e83`

## 16. Retomada e correção do diagnóstico anterior

O estado informado na Fase 1 foi conferido antes de qualquer alteração:

- `git status`: apenas as alterações da Fase 1 (3 telas + `wired.tsx` + camada de localização) e os documentos não versionados;
- `mobile`: **250 testes passando** e `tsc --noEmit` sem erros (eram 231; +19 nesta fase);
- backend: `requirements.txt` instalado em venv isolada (`/tmp/gfvenv`) para rodar a suíte real.

**Correção importante do relatório anterior:** o backend **já persistia e já expunha** as coordenadas do cliente. `DeliveryRecord` tem `address_lat`/`address_lng` desde antes desta frente, e `to_dict()` já as devolve em `address.lat/lng`. O bloqueio real (P0-1) era **no cliente**: `api.ts` montava o endereço textual e **descartava** lat/lng. Portanto não foi necessária migration nem mudança de modelo — apenas contrato defensivo no backend e consumo correto no app.

## 17. P0 — Coordenadas de entrega (RESOLVIDO no app + endurecido no backend)

### 17.1 Contrato de `GET /driver/deliveries`

```json
{
  "deliveries": [
    {
      "id": "dlv-...",
      "customer_name": "Maria",
      "phone": "11988887777",
      "status": "ASSIGNED",
      "address": {
        "street": "Rua Itabaiana",
        "number": "120",
        "complement": "",
        "neighborhood": "Centro",
        "city": "Aracaju",
        "state": "SE",
        "zip_code": "49000-000",
        "reference": "",
        "lat": -10.9472,
        "lng": -37.0731,
        "coordinate_source": "DELIVERY_ADDRESS"
      }
    }
  ]
}
```

- **Origem**: `delivery_records` do próprio tenant, filtrada por `ctx.driver_id` (`require_driver`). O entregador só recebe pedidos atribuídos a ele; o isolamento entre entregadores já era testado e continua coberto.
- **Ausência explícita**: sem par válido, `lat`, `lng` e `coordinate_source` vêm `null`. Nunca `0,0`, nunca aproximação.
- **Sanitização**: `_safe_coordinate_pair` (novo em `driver_self.py`) converte texto inválido, `NaN`, infinito e valores fora de `[-90, 90]`/`[-180, 180]` em `null`. Um dado corrompido no banco não chega ao celular como posição real.
- **Precisão**: o modelo não guarda precisão da coordenada do endereço; o campo **não foi inventado**. `coordinate_source` só é preenchido quando há coordenada.

### 17.2 App

- `api.ts`: `parseCoordinate`, `toCoordinatePair` (par só vale com latitude **e** longitude válidas) e `DeliveryDTO.latitude/longitude`.
- `RouteDelivery`/`DeliveryDetail` carregam as coordenadas; o dashboard mostra **distância em linha reta** apenas quando tem posição utilizável + coordenada da entrega, com rótulo explícito (“em linha reta”), nunca ETA.
- Navegação (`Waze`/`Google Maps`/`geo:`) passa a usar lat/lng quando existem; sem isso, cai no endereço textual; sem nenhum dos dois, informa indisponibilidade.
- **Comprovante georreferenciado**: `complete` envia `latitude`, `longitude`, `accuracy_m` e `client_timestamp` **somente** quando o estado do GPS é `valid` (≤100 m e ≤2 min). Leitura imprecisa/velha não é usada como prova.

### 17.3 Backend — comprovante

`ActionRequest` ganhou `latitude`/`longitude`/`accuracy_m` opcionais com validação Pydantic (`ge`/`le`). `handle_complete_delivery` grava em `proof_data.coordinates` apenas quando há par válido; fora da faixa responde `422` e nada é gravado. Sem coordenada, `proof_data.coordinates` não existe.

## 18. P0 — Ciclo de vida da autenticação (RESOLVIDO)

### 18.1 O que existia no backend

`POST /auth/refresh` já implementava **rotação** com detecção de reuso: reapresentar um refresh rotacionado revoga a família inteira. `POST /auth/logout` revoga a sessão. Nada foi inventado.

### 18.2 Bug encontrado e corrigido no backend

`AuthService.refresh_session` reemitia o access token com `platform=desktop` **fixo**. Como o app entra com `platform=mobile`, a primeira renovação “rebaixava” a sessão para desktop, quebrando a distinção B5.

- `auth_sessions.platform` passou a ser gravada no login (`SQLAlchemySessionRepository.create(..., platform=...)` e `_persist_session`).
- o refresh reemite `session_model.platform` quando válido; sessões antigas sem o campo continuam em `desktop`.

### 18.3 App — fluxo implementado

| Arquivo | Papel |
|---|---|
| `logic/refreshStorage.ts` | Refresh token no **Keystore**, em serviço próprio (`gasflow.driver.refresh`), separado do access (`gasflow.driver.session`) |
| `logic/jwt.ts` | Leitura não verificada de `exp` (base64url próprio, sem `atob`) para renovar antes de vencer |
| `logic/sessionRefresh.ts` | `fetch` autenticado: renovação proativa (margem 2 min), retry único no 401, **single-flight**, e `onExpired` só no 401 do refresh |
| `logic/session.ts` | Persiste/restaura os dois tokens; `applyRefreshedTokens`; `clearSession` limpa ambos |
| `containers/wired.tsx` | Todas as chamadas ao backend passam pelo `authorizedFetch`; logout revoga no servidor (best-effort) |

Garantias testadas:

- **offline não desloga**: erro de rede/timeout na renovação preserva a sessão e a fila;
- refresh recusado (401) encerra a sessão **uma vez**, preservando a fila offline (`onSessionClosed`);
- N chamadas concorrentes fazem **uma** renovação;
- **o JWT nunca vai para o relay**: `shouldAttachAuth` restringe o token ao Home Server; o relay continua com `X-Relay-Token`;
- login/refresh não recebem `Authorization` antigo;
- nenhum token é registrado em log (código não loga tokens; teste de redação do backend segue passando).

## 19. Decisão sobre mapas (P1)

Comparação verificada em 04/12/2026:

| Critério | A — MapLibre RN v10 | B — RN ≥0.80 + MapLibre v11 | C — deep link + mapa depois |
|---|---|---|---|
| Compatibilidade | **Sim**: v10.4.2 declara peer `react-native >=0.59.9`, develop em RN 0.76.9 e suporta old architecture | Exige RN ≥0.80, React ≥19.1 e **somente nova arquitetura** | Já implementado |
| Licença | MIT (wrapper) + BSD-2 (MapLibre Native 11.12.1) | Idem | Apps externos |
| Custo | Lib gratuita; **tiles não são ilimitados** (self-host ou provedor) | Idem | Zero |
| Risco | Módulo nativo novo → exige build experimental isolado | Atualização ampla (RN, libs, updater, keystore) | Nenhum |
| Manutenção | Linha v10 ainda recebe patches; v11 é o futuro | Alinhado ao futuro | Fallback permanente |

**Decisão: caminho A**, com `@maplibre/maplibre-react-native@10.4.2` fixado, **após** build experimental isolado e definição da origem dos tiles (estilo próprio/`tileserver-gl` ou provedor com plano gratuito explícito). **Não instalado nesta rodada**: sem JDK/Android SDK não é possível validar o build, e um módulo nativo não verificado quebraria o release. O caminho C permanece como fallback funcional (já em produção no app).

**Política de tiles:** `tile.openstreetmap.org` **não** será usado como serviço ilimitado de produção. Atribuição “© OpenStreetMap contributors” (ODbL) é obrigatória quando houver mapa.

## 20. Decisão sobre GPS em segundo plano (P1)

| Opção | Licença | Situação em RN 0.76 old arch | Custo | Veredito |
|---|---|---|---|---|
| `react-native-background-geolocation` (Transistorsoft) | Wrapper MIT, **binários proprietários** | Linha antiga (4.19.4) ainda serve; v5 é TurboModule | **US$ 399+** para release comercial | Rejeitada (custo zero) |
| `@mauron85/react-native-background-geolocation` | Apache-2.0 | Old arch, mas **parado desde 2019**; sem `foregroundServiceType` do Android 14 | Gratuito | Rejeitada (risco) |
| `react-native-location` | MIT | Sem foreground service | Gratuito | Rejeitada |
| `react-native-geolocation-service` | MIT | Inativa; sem FGS type Android 14 | Gratuito | Rejeitada |
| `expo-location` (SDK 52) | MIT | Funciona em bare se instalar o runtime `expo` | Gratuito | Viável, mas adiciona runtime grande |
| **Módulo nativo próprio (Kotlin)** | Código do projeto | `FusedLocationProvider`/`LocationManager` + `ForegroundService` tipo `location` | Gratuito | **Escolhida** |

**Decisão: módulo nativo próprio**, atrás da costura que já existe (`backgroundTracking.ts` recebe a captura por injeção; hoje `tracelet: null` → primeiro plano). Requisitos já mapeados: `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_LOCATION`, `foregroundServiceType="location"`, notificação persistente, `startForeground` só com atividade visível (Android 12+), `POST_NOTIFICATIONS` no Android 13+, e **nunca** rastreamento oculto ou fora da janela autorizada.

**Status: BLOQUEADO nesta rodada.** Sem JDK 17/Android SDK/NDK e sem keystore, qualquer Kotlin novo seria entregue **não compilado** — o que pode quebrar o release inteiro. O código nativo não foi escrito “no escuro”. Nenhuma dependência de background foi adicionada; o comportamento atual (primeiro plano + fila) continua íntegro.

## 21. Estado do rastreamento individual (P1)

Contrato já existente e reutilizado (nada paralelo foi criado):

- `POST /driver/location` (JWT) e `POST /driver/locations` (lote) — `ctx.driver_id` vem do token; o app **não escolhe** de quem é a posição;
- `GET /driver/locations/history` — histórico por entregador/tenant;
- relay: `POST {relay}/driver/location` com `X-Relay-Token` + `driver_id`/`tenant_id`, validado no backend;
- app: gate por rota + janela `driver.work_hours` (fail-closed), cadência do `/driver/me`, dedupe por `recorded_at`, retenção local de 7 dias, replay por dono da fila.

Preparado e ainda não validado ponta a ponta: Desktop consumindo a última posição com “atualização há X”, expiração de posição antiga e política de retenção no servidor. **Sem homologação** (sem device e sem stack completa nesta VM).

## 22. P2 — Comprovantes e histórico

| Item | Estado |
|---|---|
| Coordenada do comprovante (quando GPS válido) | **CONCLUÍDO E COMPROVADO** (teste de API + app) |
| Timestamp/identidade do comprovante | Já existiam no backend (`proof_data.driver_id`); timestamp do registro agora é gravado junto da coordenada |
| Fotografia / assinatura / QR | **PENDENTE** — exige endpoint de upload no namespace do app (o legado `/v1/proofs` usa outra autenticação e não foi misturado) |
| Recuperação offline do comprovante | **PENDENTE** — hoje a ação `complete` (com coordenadas) entra na fila; mídia exigiria armazenamento local + upload idempotente |
| Histórico de entregas | **PENDENTE/BLOQUEADO** — não existe endpoint de histórico de entregas; `/driver/locations/history` é de posições, não de entregas |

## 23. Testes executados (resultados reais)

```bash
# mobile
cd mobile
npm run typecheck        # 0 erros
npm test                 # 250 testes, 250 passando, 0 falhando
npm run version:check    # 1.2.2 (5) sincronizado

# backend (venv /tmp/gfvenv)
python -m pytest \
  tests/test_operator_jwt.py tests/test_driver_mobile.py \
  tests/test_driver_delivery_phone.py tests/test_driver_credentials.py \
  tests/test_delivery_readiness_arrive_flow.py \
  tests/test_delivery_readiness_mobile_contracts.py \
  tests/test_auth_refresh_platform.py tests/test_driver_delivery_coordinates.py \
  tests/test_qr_challenge.py tests/test_driver_crud.py tests/test_log_redaction.py -q
# 118 passed
```

Novos testes desta fase:

- `mobile/tests/deliveryCoordinates.test.ts` (5): mapeamento, ausência explícita, sanitização, navegação com/sem ponto;
- `mobile/tests/sessionRefresh.test.ts` (14): JWT, proativo, single-flight, retry 401, refresh recusado, falha de rede, relay sem JWT, persistência no Keychain;
- `backend/tests/test_driver_delivery_coordinates.py` (7): coordenada válida/ausente/inválida, isolamento, comprovante com e sem ponto, 422 fora da faixa;
- `backend/tests/test_auth_refresh_platform.py` (4): plataforma preservada, desktop default, reuso revoga família, token inválido;
- inventário congelado do app atualizado com `/auth/refresh` e `/auth/logout` (era o objetivo do próprio teste).

**Não executado:** build Android, instalação, GPS real, abertura de Waze/Google Maps, fluxo de login/refresh contra um servidor real. Nada disso é declarado homologado.

## 24. Build

**Não executado — bloqueio objetivo deste ambiente:** `java: command not found`, sem Android SDK/NDK e sem `mobile/android/keystore.properties` (o build de release falha de propósito sem keystore). O código TypeScript e o backend foram validados; **o APK não**.

## 25. Classificação final da Fase 2

| Item | Classificação |
|---|---|
| Coordenadas no contrato do app (lat/lng + ausência + sanitização) | **CONCLUÍDO E COMPROVADO** (testes de app e API) |
| Navegação usando coordenada real | **IMPLEMENTADO, NÃO HOMOLOGADO** (sem device) |
| Distância em linha reta no dashboard | **IMPLEMENTADO, NÃO HOMOLOGADO** |
| Comprovante com coordenada válida | **CONCLUÍDO E COMPROVADO** (API + app) |
| Refresh rotativo no backend preservando plataforma | **CONCLUÍDO E COMPROVADO** (pytest) |
| Refresh no app (Keystore, proativo, single-flight, retry, logout) | **CONCLUÍDO E COMPROVADO** na lógica; **NÃO HOMOLOGADO** no aparelho |
| Revogação de sessão no logout | **IMPLEMENTADO, NÃO HOMOLOGADO** |
| GPS em segundo plano | **BLOQUEADO** (sem toolchain Android; nenhuma lib gratuita mantida para old arch) |
| Mapa interno | **PENDENTE** (decisão tomada: MapLibre RN 10.4.2, aguarda build isolado) |
| Fotografia/assinatura/QR no comprovante | **NÃO IMPLEMENTADO** |
| Histórico de entregas | **BLOQUEADO** (sem endpoint) |
| Homologação visual/device | **NÃO EXECUTADA** |

### Percentual de conclusão por evidência (revisado, sem inflar)

| Frente | Fase 1 | Fase 2 | Base |
|---|---|---|---|
| Coordenadas da entrega | 0% | **85%** | Contrato + app + testes; falta confirmar dados reais no device |
| Autenticação/sessão | 25% | **80%** | Rotação + persistência + testes; falta E2E em aparelho |
| Geolocalização (camada) | 60% | **65%** | Estados e testes; sem device |
| Navegação | 65% | **75%** | Coordenada real + fallback; sem homologação |
| Comprovante | 10% | **30%** | Coordenada ok; mídia pendente |
| Rastreamento | 40% | **45%** | Contrato documentado; background bloqueado; ponta a ponta não validado |
| Mapa | 0% | **10%** | Decisão e matriz; nada instalado |
| Homologação/build | 0% | **0%** | Sem JDK/Android SDK/device |

**Média ponderada conservadora: ≈ 56%**, com **0% de homologação em dispositivo**. Nenhuma funcionalidade anterior foi removida; os 231 testes da Fase 1 continuam passando (agora 250 com os novos).

## 26. Próximos passos objetivos

1. **Backend**: confirmar que entregas reais têm `address_lat/lng` preenchidos (origem: snapshot do pedido). Se a maioria vier nula, decidir entre geocodificar no backend (Nominatim self-hosted) ou exigir coordenada no cadastro — **sem inventar ponto**.
2. **Build isolado** em máquina com JDK 17 + Android SDK: APK release assinado e teste no Galaxy S10/Android 12 (login → refresh após expiração → coordenadas → navegação → offline → comprovante).
3. **Mapa**: experimento isolado com MapLibre RN 10.4.2 + estilo próprio; só entra se o build e o aparelho aprovarem.
4. **GPS em segundo plano**: módulo Kotlin próprio com FGS `location`, iniciado apenas com rota ativa e dentro da janela; testes de serviço + bateria.
5. **Comprovante**: endpoint de upload idempotente (foto/assinatura) e histórico de entregas no backend.

---

# FASE 3 — ECOSSISTEMA ANDROID E HOMOLOGAÇÃO

**Data:** 04/12/2026
**Branch/HEAD preservados:** `freebuff/483bdd0ea500a2970c634e83` / `0c69834`
**Nenhum commit, push, reset, clean ou deploy executado. Fases 1 e 2 intactas.**

## 27. Auditoria do ambiente (M1)

| Item | Resultado |
|---|---|
| Java/JDK | **ausente** (`java: command not found`) |
| Android SDK / NDK | **ausente** (`ANDROID_HOME` vazio; nenhum SDK em `~/Android/Sdk` ou `/opt/android-sdk`) |
| Keystore de release | **ausente** (`keystore.properties` não existe; o Gradle falha de propósito) |
| Node / npm | v24.22.1 / 11.19.1 |
| Disco | 17 GB livres (suficiente para SDK, insuficiente para *declarar* build feito) |
| Python do backend | venv `/tmp/gfvenv` com `requirements.txt` + `requirements-dev.txt` |
| Pillow / python-multipart | **já presentes** no `requirements.txt` (usados no novo upload) |

**Conclusão honesta:** sem JDK/SDK não existe build experimental possível nesta
VM. Nenhum APK foi gerado; nenhum teste em aparelho foi feito. O que foi
implementado abaixo é verificável por testes de backend e de lógica do app.

## 28. Repositórios e bibliotecas pesquisados (fontes verificadas)

Referências de arquitetura (código **não** copiado):

- **Fleetbase API** — AGPL-3.0-or-later (Laravel/PHP).
- **Fleetbase Navigator** — AGPL-3.0-or-later; RN 0.77 (manifest 0.77.0-rc.6),
  Tamagui/Redux/React Navigation; GPS via **Transistorsoft pago**; POD por
  scan/assinatura/foto/SMS; **Google Maps API key obrigatória** na configuração
  documentada; OSRM como rota padrão no Fleet-Ops. Não existe outbox durável de
  mutações verificável no código inspecionado (só cache de pedidos + persistência
  de localização do SDK).
- **OwnFleet** — MIT; app courier RN/Expo com GPS, WebSocket e POD georreferenciado.
- **Witylogix** — AGPL-3.0-or-later; app RN com background GPS e POD.
- **Logistico** — Apache-2.0; Flutter, evidências de entrega.

Android/background:

- `LocationManager` (framework), `play-services-location:21.4.0`,
  `FOREGROUND_SERVICE_LOCATION`, `WorkManager`, `net.kibotu:geofencer:3.0.0` (MIT),
  políticas de FGS/background location da Play, restrições Samsung.

Comprovantes:

- `react-native-vision-camera` 4.7.3 (MIT, legacy arquivada) e 5.2.4 (Nitro),
  `react-native-camera-kit` 18.0.1 (MIT), `@react-native-ml-kit/barcode-scanning`
  2.0.0, `react-native-signature-canvas` 5.1.2 (MIT), `react-native-signature-pad`
  0.1.2, `@wwimmo/react-native-sketch-canvas` 0.8.6,
  `@bam.tech/react-native-image-resizer` 3.0.11 (MIT), `react-native-compressor`
  2.0.6, **Pillow** (MIT-CMU).

Mapas/rotas/geocodificação:

- MapLibre RN 10.4.2 (MIT; RN 0.76.9 em devDependencies; old arch),
  MapLibre Native 11.12.1 (BSD-2), Ferrostar 0.56+ (BSD-3; RN beta/pré-alpha),
  OSRM (BSD-2), Valhalla (MIT), GraphHopper CE (Apache-2), TileServer GL
  (BSD-2), OpenMapTiles (BSD + CC-BY), PMTiles/Protomaps (BSD-3),
  Nominatim (GPL-3; política proíbe uso público para tracking), Photon (Apache-2).

Inventário completo com custo, key/cartão e decisão: **`docs/driver-pro/LICENSE-INVENTORY.md`**.

## 29. Matriz comparativa (resumo das candidatas relevantes)

| Candidata | Licença | Custo | Compatibilidade | Veredito |
|---|---|---|---|---|
| Transistorsoft background geolocation | proprietária (wrapper MIT) | US$ 399+ | RN 0.76 ok | **rejeitada** (custo) |
| @mauron85 background geolocation | Apache-2.0 | R$ 0 | parada 2019, sem FGS type 34 | rejeitada |
| expo-location | MIT | R$ 0 | exige runtime `expo` | rejeitada (peso) |
| **LocationManager + FGS próprio** | projeto | R$ 0 | API 24+ | **escolhida** |
| play-services-location (FLP) | termos SDK (royalty-free) | R$ 0 | exige Play Services | opcional futuro |
| Fleetbase Navigator (código) | **AGPL-3.0** | R$ 0 | RN 0.77 + pago | **não incorporar** |
| VisionCamera 4.7.3 | MIT | R$ 0 | legacy, sem manutenção | alternativa |
| **Camera Kit 18.0.1** | MIT | R$ 0 | minSdk 24, foto+QR | **preferida** (não instalada) |
| signature-canvas 5.1.2 | MIT | R$ 0 | WebView | **preferida** (não instalada) |
| image-resizer 3.0.11 | MIT | R$ 0 | old arch | **preferida** (não instalada) |
| **Pillow** | MIT-CMU | R$ 0 | backend | **em uso** |
| **MapLibre RN 10.4.2** | MIT | R$ 0 | RN 0.76 old arch | **selecionada** (não instalada) |
| Ferrostar | BSD-3 | R$ 0 | RN pré-alpha | rejeitada agora |
| **OSRM** | BSD-2 | R$ 0 | self-host | **rotas** |
| **Photon** | Apache-2.0 | R$ 0 | self-host | **geocode** |
| Nominatim | GPL-3 | R$ 0 | política proíbe tracking público | evitar |
| Google Maps / Mapbox | proprietária | cobrança | — | rejeitadas |

## 30. Decisões e justificativas

1. **GPS em segundo plano = módulo Kotlin próprio** (`LocationManager` + FGS
   `location`), porque é a única opção gratuita, sem binário proprietário e sem
   runtime extra. Código entregue em **`mobile/native/background-location/`**,
   fora do build, com README de integração, manifesto e requisitos Android
   12–15. **Não compilado, não ativado** — ver §33.
2. **Nenhuma biblioteca de câmera/assinatura instalada.** A escolha está feita
   (Camera Kit 18.0.1 + signature-canvas 5.1.2 + image-resizer), mas instalar
   dependência nativa sem build validado violaria a própria regra da missão e
   arriscaria o release. A captura no aparelho segue **PENDENTE**.
3. **Comprovantes no backend foram implementados de verdade** (Pillow, hash,
   limites, escopo, download) — é a parte que não depende de Android.
4. **Histórico implementado** no backend e no app (lista, paginação, resumo).
5. **Mapa**: decisão mantida (MapLibre RN 10.4.2), sem instalação. Tiles
   próprios (TileServer GL) e **nunca** `tile.openstreetmap.org` em produção.
6. **Rotas/geocodificação**: OSRM (BSD-2) e Photon (Apache-2) no Home Server;
   Nominatim público proibido e Nominatim próprio evitado por GPL.
7. **Fleetbase**: apenas padrões arquiteturais (workflow por atividade, POD como
   evidência estruturada, tracking como ciclo online/offline). Sem código AGPL.

## 31. Implementações desta fase

### 31.1 Backend

| Arquivo | Mudança |
|---|---|
| `app/application/delivery/proof_storage.py` | **novo**: decodifica com Pillow, re-codifica (remove EXIF), limita bytes/pixels, grava com nome aleatório, calcula SHA-256, resolve caminho sem traversal |
| `app/presentation/api/logistics/driver_self.py` | `GET /driver/history` (só DELIVERED/FAILED, escopo duplo, `limit/offset`, `has_more`); `POST /driver/deliveries/{id}/proof` (multipart, 3 fotos/1 assinatura, bloqueio após conclusão); `GET .../proof/{proof_id}` (só o entregador atribuído) |
| `app/presentation/api/logistics/delivery_ops.py` | `GET /delivery/locations` agora inclui `delivery_id`/`delivery_status` derivados no servidor + `is_stale`/`age_seconds` já existentes |
| `app/infrastructure/repositories/delivery_persistence_repository.py` | `list_deliveries(statuses=[...])` para o histórico sem N queries |

Contrato do comprovante:

```
POST /driver/deliveries/{id}/proof   (multipart/form-data)
  kind=PHOTO|SIGNATURE  file=<imagem>  notes=<opcional>
→ 200 {"success":true,"proof":{"proof_id","kind","media_type","sha256","size_bytes","width","height"}}
→ 400 PROOF_INVALID | 404 DELIVERY_NOT_FOUND | 409 PROOF_LOCKED/PROOF_MEDIA_LIMIT | 413 PROOF_TOO_LARGE
```

### 31.2 App

| Arquivo | Mudança |
|---|---|
| `src/logic/api.ts` | `fetchDeliveryHistory`, `uploadDeliveryProof` (multipart), `ProofRejectedError`, tipos do histórico |
| `src/logic/history.ts` | **novo**: mapeamento, dedupe de páginas, rótulos, data honesta (`null` quando inválida), resumo |
| `src/logic/proofs.ts` | **novo**: limites iguais aos do backend, formatos aceitos, estados que aceitam prova |
| `src/logic/nativeBackgroundLocation.ts` | **novo**: adaptador opcional que degrada sem o módulo nativo (nunca lança) |
| `src/screens/HistoryScreen.tsx` | **novo**: lista com pull-to-refresh, “carregar mais”, estado vazio e erro |
| `src/containers/wired.tsx` | `HistoryScreenWired` + navegação |
| `src/navigation/RootNavigator.tsx` | rota `History` |
| `src/screens/RouteTodayScreen.tsx` | atalho “Histórico” no cabeçalho |
| `native/background-location/**` | serviço Kotlin + bridge + pacote + manifesto + README (estágio isolado) |

## 32. Testes executados (resultados reais)

```bash
# mobile
npm run typecheck        # 0 erros
npm test                 # 257 testes, 257 passando
npm run version:check    # 1.2.2 (5) sincronizado

# backend
python -m pytest <12 arquivos de auth/driver/contratos/histórico> -q
# 125 passed
```

Novos testes:

- `backend/tests/test_driver_history_proofs.py` (**7**): histórico só de
  estados finais + isolamento entre entregadores + paginação/`has_more`; upload
  válido com hash e arquivo no diretório configurado; download autenticado;
  rejeição de não-imagem e de excesso de bytes; 404 para entrega de outro
  entregador; 409 após conclusão e nos limites 3 fotos/1 assinatura; 401 sem
  token.
- `mobile/tests/historyAndProofs.test.ts` (**7**): mapeamento/descarte de status
  não final, dedupe de páginas, datas inválidas, limites de comprovante,
  degradação do adaptador nativo, chamada HTTP do histórico e multipart do
  comprovante (erro 409 preservado).
- Inventário de chamadas do app revisado (histórico/proof usam URL com
  `encodeURIComponent`/querystring e por isso ficam fora do extrator de
  template; a cobertura de auth deles está no teste dedicado).

## 33. Build e homologação (BLOQUEADOS)

| Etapa | Resultado |
|---|---|
| Build experimental Android | **não executado** — sem JDK/SDK/NDK |
| APK release assinado | **não gerado** — sem keystore e sem toolchain |
| Instalação no Galaxy S10 (Android 12) | **não feita** — sem aparelho |
| GPS em segundo plano real | **não testado** — módulo nem compilado |
| Câmera/QR/assinatura no aparelho | **não testados** — libs não instaladas |
| Mapa | **não renderizado** — lib não instalada |
| Play Store (FGS/background declaration) | **não submetido** |

O módulo nativo está pronto para revisão e build, mas **não está ativo**. Não há
como declarar “GPS funcional” sem compilar e rodar em aparelho.

## 34. Classificação da Fase 3

| Item | Classificação |
|---|---|
| Pesquisa de ecossistema + licenças | **CONCLUÍDO E COMPROVADO** (fontes citadas; inventário) |
| Histórico de entregas (backend + app) | **CONCLUÍDO E COMPROVADO** em testes; **NÃO HOMOLOGADO** |
| Upload de comprovante com integridade (backend) | **CONCLUÍDO E COMPROVADO** em testes |
| Captura de foto/QR/assinatura no app | **PENDENTE** (libs escolhidas, não instaladas) |
| Associação de entrega à posição (Desktop) | **CONCLUÍDO E COMPROVADO** em código/teste de contrato |
| GPS em segundo plano | **IMPLEMENTADO, NÃO COMPILADO / NÃO ATIVADO** |
| Mapa e navegação interna | **PENDENTE** (MapLibre 10.4.2 selecionado) |
| Rotas/geocodificação próprias | **PENDENTE** (OSRM/Photon definidos) |
| Build/APK | **BLOQUEADO** (sem JDK/SDK/keystore) |
| Homologação física | **NÃO EXECUTADA** |

### Percentual por evidência (revisado)

| Frente | Fase 2 | Fase 3 | Base |
|---|---|---|---|
| Coordenadas da entrega | 85% | **85%** | falta validar dados reais no aparelho |
| Autenticação/sessão | 80% | **80%** | falta E2E em aparelho |
| Histórico | 0% | **70%** | backend+app+testes; sem device |
| Comprovante | 30% | **55%** | upload/hash/limites prontos; captura pendente |
| Rastreamento | 45% | **55%** | entrega associada; background staged |
| GPS em segundo plano | 0% | **35%** | código completo, não compilado |
| Mapa | 10% | **15%** | decisão+licença; nada instalado |
| Rotas/geocodificação | 0% | **10%** | escolha definida |
| Build/homologação | 0% | **0%** | sem toolchain/aparelho |

**Média ponderada conservadora: ≈ 61%**, com **0% de homologação física**.
Nenhuma funcionalidade das fases anteriores foi removida; 257 testes de app e
125 testes de backend passam.

## 35. Pendências objetivas (ordem de execução)

1. **Toolchain**: instalar JDK 17 + Android SDK 34/NDK, gerar keystore, rodar
   `:app:assembleDebug`. Sem isso nada avança para “homologado”.
2. **Ativar background**: copiar Kotlin, mesclar manifesto, registrar pacote e
   ligar o adaptador ao gate de rastreamento; testar S10/Android 12 e Android 14.
3. **Comprovantes no app**: instalar Camera Kit 18.0.1 + signature-canvas 5.1.2
   + image-resizer 3.0.11, criar tela de captura e enviar via
   `uploadDeliveryProof` (já pronto).
4. **Mapa**: build isolado com MapLibre 10.4.2 + TileServer GL/estilo próprio.
5. **Rotas/geocode**: subir OSRM (extrato Brasil) e Photon no Home Server.
6. **Desktop**: exibir `delivery_id`, `is_stale` e `age_seconds` de
   `/delivery/locations` sem mostrar posição velha como atual.
7. **Play Console**: declarar FGS `location` e, se um dia houver background
   real, a permissão `ACCESS_BACKGROUND_LOCATION` com vídeo.

---

# FASE 4 — HOMOLOGAÇÃO ANDROID REAL

**Data:** 04/12/2026
**Branch / HEAD preservados:** `freebuff/483bdd0ea500a2970c634e83` / `0c69834`
**Nenhum** commit, push, tag, deploy, reset, clean, checkout destrutivo, restore
ou stash. Nenhuma alteração no Home Server. Fases 1, 2 e 3 preservadas (36
caminhos alterados no início da fase; nenhum deles revertido).

## 36. O que esta fase mudou de fato

A Fase 3 terminou com o GPS em segundo plano escrito mas **fora do build**, e
com build/APK bloqueados por ausência de JDK/SDK. Esta fase montou a toolchain
nesta VM e fechou o ciclo até um **APK assinado, verificado e íntegro**.

| Entrega | Evidência |
|---|---|
| Toolchain Android instalada e funcional | JDK 17.0.21.1 (Temurin), cmdline-tools 11076708, platform 35, build-tools 35.0.0, platform-tools 37.0.3, Gradle 8.10.2 |
| Build debug do app como estava | `BUILD SUCCESSFUL in 7m 8s` — 181 tasks, `app-debug.apk` 109 MB |
| Foreground service compilado e empacotado | `BUILD SUCCESSFUL in 2m 4s`; serviço e permissões confirmados no manifesto do APK |
| Comprovante (foto + assinatura) compilado e empacotado | `BUILD SUCCESSFUL`; `FileProvider` e módulo nativo no APK |
| APK de homologação assinado | `app-release.apk` 51 MB, assinatura conferida com `apksigner`, `unzip -t` sem erros |
| TypeScript | `tsc --noEmit` → **0 erros** |
| Testes do app | **261 passando / 0 falhando** |
| Testes do backend | **2795 passando, 76 pulados, 0 falhando** (469 s) |
| Instalação em aparelho / GPS real / câmera real | **NÃO EXECUTADO** — sem device e sem KVM nesta VM |

## 37. Auditoria Android (antes de mexer)

| Item | Estado encontrado | Ação |
|---|---|---|
| React Native | 0.76.0, `newArchEnabled=false`, Hermes ligado | mantido |
| Gradle / AGP | 8.10.2 (wrapper) / AGP via RN plugin | mantido |
| Kotlin | 1.9.24 | mantido |
| `compileSdk` / `targetSdk` / `minSdk` | 35 / 34 / 24 | mantido |
| Manifesto | localização fina/coarse, `INTERNET`, `REQUEST_INSTALL_PACKAGES`; **sem** permissões de FGS | ampliado (§38) |
| `MainApplication` | registrava apenas `ApkUpdaterPackage` | +2 pacotes locais |
| `GasFlowBackgroundLocation` | **arquivos existiam só em `mobile/native/…`, fora do build** | copiado para `android/app/src/main/java/…` e registrado |
| Android 12 (API 31) | FGS iniciado em primeiro plano é permitido; `POST_NOTIFICATIONS` não existe | OK |
| Android 13/14 (33/34) | `POST_NOTIFICATIONS` obrigatória; tipo `location` obrigatório na API 34 | tratado (§38.3) |
| Licenças | nenhuma dependência nova de terceiros | §41 |

A suposição do enunciado ("não presuma integrado só porque o arquivo existe")
estava correta: **o módulo não estava integrado** — não havia registro em
`MainApplication`, não havia `<service>` no manifesto e o JS nunca o resolvia.

## 38. GPS em segundo plano — integração real

### 38.1 Arquivos

| Arquivo | Papel |
|---|---|
| `android/app/src/main/java/br/com/gasflow/driver/background/TrackingService.kt` | `Service` + `startForeground(TYPE_LOCATION)`, `LocationManager`, tick de segurança (Samsung/sleep), dedupe de 5 s, `START_NOT_STICKY`, parada limpa |
| `…/background/BackgroundLocationModule.kt` | bridge `GasFlowBackgroundLocation`: `start/stop/getStatus/isAvailable`, evento `GasFlowLocation` |
| `…/background/BackgroundLocationPackage.kt` | registro no `MainApplication` |
| `mobile/src/logic/nativeTracelet.ts` | **novo**: expõe o módulo nativo no contrato `TraceletLike` que `backgroundTracking.ts` já consumia (`null` ⇒ primeiro plano) |
| `src/containers/wired.tsx` | `tracelet: resolveNativeBackgroundTracking()` |
| `src/logic/permissions.ts` | **novo**: `requestNotificationPermission()` (API 33+) |

O gate, a cadência, a fila offline e o envio (LAN/relay/offline) **não mudaram**:
continuam em `logic/tracking.ts`, cobertos pelos testes existentes.

### 38.2 Manifesto (verificado no APK, não só no fonte)

`aapt2 dump xmltree` do APK assinado mostra:

- `android.permission.FOREGROUND_SERVICE`
- `android.permission.FOREGROUND_SERVICE_LOCATION`
- `android.permission.POST_NOTIFICATIONS`
- `<service android:name="br.com.gasflow.driver.background.TrackingService" android:exported="false" android:foregroundServiceType="0x00000008">` (`0x8` = `location`)

**Não** há `ACCESS_BACKGROUND_LOCATION` e **não** há `RECEIVE_BOOT_COMPLETED`: o
serviço só começa com o app visível e não volta sozinho após reinício.

### 38.3 Correção encontrada na auditoria

O módulo recusava iniciar sem `POST_NOTIFICATIONS`, mas **o app nunca pedia essa
permissão** — no Android 13+ o rastreamento em segundo plano simplesmente não
começaria, sem explicação ao entregador. Corrigido em
`logic/permissions.ts` + chamada no efeito de sessão em `wired.tsx`, antes de
`controller.start()`.

Também foram endurecidos no Kotlin: `startForeground` em `try/catch` (encerra em
vez de capturar sem notificação), e `stop()` com fallback para `stopService`
quando `startService` é recusado com o app em segundo plano.

### 38.4 O que continua NÃO verificado

Sem aparelho (e sem `/dev/kvm` para emulador), **não foram executados**: início
pelo entregador, notificação persistente na prática, atualizações com tela
bloqueada, pausa/retomada, encerramento de rota, logout, perda/recuperação de
conexão, fila offline em rede real, consumo de bateria e encerramento seguro.
Compilar e empacotar **não** é o mesmo que funcionar — ver §42.

## 39. Comprovantes — interface real ligada ao backend

Sem instalar biblioteca de câmera/assinatura de terceiros (decisão mantida da
Fase 3), a captura foi implementada com o que o Android já oferece:

| Arquivo | Papel |
|---|---|
| `android/app/src/main/java/br/com/gasflow/driver/proof/ProofCaptureModule.kt` | **novo**: `capturePhoto()` via `ACTION_IMAGE_CAPTURE` + `FileProvider` (reduz a 1600 px, JPEG 80, remove EXIF ao recomprimir); `renderSignature()` rasteriza os traços em PNG; `clearCache()` |
| `…/proof/ProofCapturePackage.kt` | registro no `MainApplication` |
| `android/app/src/main/res/xml/proof_file_paths.xml` | expõe só `cache/proofs/` ao app de câmera |
| `src/logic/proofCapture.ts` | **novo**: ponte opcional (`null` quando o módulo não existe) + mensagens de erro |
| `src/screens/ProofScreen.tsx` | **novo**: foto, área de assinatura (PanResponder), preview, enviar, limpar, estados de erro/sucesso |
| `src/containers/wired.tsx` | `ProofScreenWired`: multipart via `uploadDeliveryProof` (Fase 3), `ProofRejectedError` exibido ao usuário |
| `src/navigation/RootNavigator.tsx` | rota `Proof` |
| `src/screens/DeliveryDetailScreen.tsx` | botão "Anexar comprovante" quando `canAttachProof(status)` |
| `src/logic/proofs.ts` | + `toProofPick`, `capturedProofError`, `CapturedProofFile` |
| `mobile/tests/proofCaptureContract.test.ts` | **novo**: 4 testes dos helpers puros |

Decisões de honestidade do fluxo:

- o app **nunca** diz "enviado" sem resposta 2xx — o retry reusa o arquivo que
  continua no cache do aparelho;
- offline **não** finge envio nem descarta a captura; o texto da tela explica
  que é preciso tentar de novo;
- o servidor segue sendo a autoridade (Pillow, hash, 3 fotos / 1 assinatura,
  409 após conclusão) — nada foi afrouxado no backend nesta fase.

Não verificado: abertura da câmera real, orientação/rotação da foto, qualidade da
assinatura no dedo e o `multipart` chegando ao servidor por HTTP real. Sem
aparelho, isso não pode ser afirmado.

## 40. Histórico, mapa e navegação

| Item | Situação | Base |
|---|---|---|
| Paginação `/driver/history` (`limit/offset`, `has_more`) | implementado + testado | `test_driver_history_proofs.py`, `historyAndProofs.test.ts` |
| Isolamento por entregador | testado (outro entregador ⇒ 404) | idem |
| Somente DELIVERED/FAILED | testado | idem |
| Coordenadas reais / endereço sem coordenada | `navigation.ts` nunca inventa coordenada; testes cobrem | `navigation.test.ts` |
| Waze / Google Maps / `geo:` | candidatos com fallback, testados | `navigation.test.ts` |
| Posição antiga não vira "atual" | `assessFix` (`stale`/`imprecise`), `is_stale`/`age_seconds` no backend | `location.test.ts`, `geo.ts` |
| Geocodificação e rotas R$ 0 | **já existem no backend**: `PhotonProvider` self-host e `OSRM_BASE_URL` com circuit breaker; app tem `GeocodingService` opt-in (desligado por padrão) | `infrastructure/geocoding/*`, `core/config.py` |
| Mapa renderizado no app | **PENDENTE**: exige build com MapLibre + tiles próprios (TileServer) provisionados no Home Server, o que não foi autorizado nesta fase |

Recomendação objetiva para produção: `GEOCODING_PROVIDER=photon` com
`GEOCODING_BASE_URL` do servidor próprio. O default do código é o Nominatim
público — correto para desenvolvimento, **inadequado** para rastreamento em
produção (política do OSM), então deve ser trocado explicitamente no ambiente.

## 41. Dependências e licenças (novas nesta fase)

| Item | Licença | Custo | Observação |
|---|---|---|---|
| `androidx.core:core-ktx:1.13.1` | Apache-2.0 | R$ 0 | já transitivo do RN; declarado por causa do `NotificationCompat`/`ContextCompat`/`FileProvider` |
| `ACTION_IMAGE_CAPTURE` + `FileProvider` | framework/AndroidX | R$ 0 | sem permissão `CAMERA`, sem SDK pago |
| Módulo Kotlin próprio (FGS + captura) | código do projeto | R$ 0 | sem binário proprietário |
| JDK/Android SDK/Gradle (toolchain de build) | GPLv2+CE / Apache-2.0 / Apache-2.0 | R$ 0 | ferramenta de build, não vai no APK |

Nenhuma biblioteca paga, nenhum trial, nenhum cartão. O inventário completo
continua em `docs/driver-pro/LICENSE-INVENTORY.md`.

## 42. Segurança e privacidade (verificado no código/APK)

| Verificação | Resultado |
|---|---|
| JWT em storage seguro | `react-native-keychain` (Keystore); `AsyncStorage` não guarda token |
| Logs sem segredo | varredura por `console.log/warn` com `token/password/authorization` → nenhum resultado |
| Comprovante restrito | download só pelo entregador atribuído (`GET …/proof/{proof_id}`), 404 caso contrário |
| Coordenadas | só vão para prova quando a leitura é válida (≤100 m / ≤2 min) |
| Consentimento/transparência | notificação persistente obrigatória; sem `ACCESS_BACKGROUND_LOCATION`; sem início automático após boot |
| Fila offline | proprietário (driver+tenant) e replay fail-closed — inalterado |
| Retenção | comprovantes em disco do servidor com hash; política de retenção segue pendente de definição de produto |
| APK | assinado, `unzip -t` sem erro, `applicationId com.gasflowdriver`, versão 1.2.2 (5) |

## 43. Build, APK e artefatos

| Item | Valor |
|---|---|
| Comando | `bash gradlew :app:assembleRelease --no-daemon` (JDK 17, SDK 35, build-tools 35.0.0) |
| Resultado | `BUILD SUCCESSFUL in 1m 14s` (build incremental final; 5m 31s no primeiro release) |
| Caminho no repo | `mobile/android/app/build/outputs/apk/release/app-release.apk` |
| Cópia para entrega | `artifacts/gasflow-driver-1.2.2-homolog-arm64.apk` |
| Tamanho | 51 MB (universal: arm64-v8a, armeabi-v7a, x86, x86_64) |
| SHA-256 do APK | `85035a4bbe770851d5d5680a43d48bc41e7c61afe369dfab862a51b95a47c4dd` |
| Assinatura | `CN=GasFlow Driver Homolog, OU=Homologacao, O=GasFlow, L=Fortaleza, ST=CE, C=BR` |
| SHA-256 do certificado | `23751f9efb89326d505b121a7680b9b3ca381da2ecd382f886f21ccb08beeff9` |
| JS embarcado | `assets/index.android.bundle` (1,27 MB) — abre sem Metro |
| Keystore | `mobile/android/app/gasflow-homolog.keystore` + `keystore.properties` (**gitignored**, senha gerada localmente, nunca impressa) |

O APK de homologação usa **chave própria**: não atualiza uma instalação assinada
com a chave de produção (assinatura diferente). A receita reproduzível ficou em
`mobile/android/BUILD.md`.

## 44. Instalação e testes em aparelho — NÃO EXECUTADOS

| Teste exigido | Resultado |
|---|---|
| `adb devices` | **vazio** (nenhum aparelho conectado; Galaxy S10 não está nesta VM) |
| Emulador | **impossível**: `/dev/kvm` inexistente (kernel gVisor), pacote `emulator` não instalado |
| Instalação do APK | não executada |
| Login / refresh de sessão no aparelho | não executado |
| Entregas ponta a ponta | não executado |
| GPS em segundo plano (tela bloqueada, bateria) | não executado |
| Foto/assinatura reais | não executado |
| Histórico no aparelho | não executado |
| Offline e sincronização | não executado |

Isso é limitação de ambiente, não do código: o app compila, empacota e assina. A
homologação física continua **0%**.

## 45. Riscos de publicação na Play Store

| Risco | Situação |
|---|---|
| Declaração de foreground service `location` | obrigatória no Console para target 34+ (descrição + vídeo do início pelo usuário). Aprovação **não é garantida** pelo código |
| `ACCESS_BACKGROUND_LOCATION` | **não** usada — reduz exigência, mas o serviço precisa ser iniciado com o app visível |
| `POST_NOTIFICATIONS` | solicitada em runtime; negada ⇒ o rastreamento em segundo plano não inicia (por design) |
| `REQUEST_INSTALL_PACKAGES` (atualizador de APK) | já existia; a Play restringe esse fluxo — avaliar remover da variante de loja |
| `usesCleartextTraffic=true` | necessário para LAN HTTP; a Play não bloqueia, mas é um achado de auditoria |
| Assinatura | APK de homologação não substitui a chave de produção/Play App Signing |
| Retenção de comprovantes | definir política antes de produção (LGPD) |

## 46. Percentual por evidência

| Frente | Fase 3 | Fase 4 | Base da evidência |
|---|---|---|---|
| Coordenadas da entrega | 85% | **85%** | código + testes; falta ver no aparelho |
| Autenticação/sessão | 80% | **80%** | idem |
| Histórico | 70% | **75%** | backend+app+testes; sem device |
| Comprovante | 55% | **70%** | captura + upload + telas compiladas e empacotadas; sem device |
| Rastreamento | 55% | **65%** | serviço integrado ao build, não executado |
| GPS em segundo plano | 35% | **70%** | compila, entra no APK, manifesto verificado; sem execução |
| Mapa | 15% | **15%** | decisão e licença; nada renderizado |
| Rotas/geocodificação | 10% | **40%** | provedores self-host já existem no backend; falta provisionar |
| Build/APK | 0% | **100%** | build, assinatura e integridade verificadas |
| Homologação física | 0% | **0%** | sem aparelho |

**Média ponderada: ≈ 70%**, com **0% de homologação física**. Nada das fases
anteriores foi removido: 261 testes de app e 2795 de backend passam, `tsc` sem
erros.

## 47. Pendências reais (ordem de execução)

1. **Instalar o APK** em Galaxy S10 / Android 12 (`adb install -r`) e repetir em
   Android 13/14; validar login, refresh, entregas, histórico.
2. **GPS em segundo plano**: iniciar rota → notificação → tela bloqueada 10 min →
   conferir posições no Desktop; encerrar rota → serviço para; logout; revogar
   permissão com serviço ativo; medir bateria em 30/60/120 s.
3. **Comprovantes no aparelho**: foto real, assinatura no dedo, envio, 409 de
   limite, reenvio após falha de rede, visualização no Desktop (endpoint de
   operação para listar comprovantes ainda não existe).
4. **Mapa**: build isolado com MapLibre 10.4.2 + TileServer GL e estilo próprio;
   nunca `tile.openstreetmap.org` em produção.
5. **Produção**: `GEOCODING_PROVIDER=photon` + OSRM no Home Server (exige
   autorização específica — não executado).
6. **Play Console**: declarar o FGS `location` com vídeo.
