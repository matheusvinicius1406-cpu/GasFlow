# Localização em segundo plano — módulo nativo (INTEGRADO NA FASE 4)

Status: **integrado ao build e compilado**. Fonte canônica:
`mobile/android/app/src/main/java/br/com/gasflow/driver/background/`; esta pasta
é a cópia de referência (mantida idêntica). Evidência de compilação:
`:app:assembleRelease` verde com o serviço e o bridge no APK (ver
`docs/driver-pro/RELATORIO-APRIMORAMENTO-DRIVER.md` §36).

O que **não** existe: execução em aparelho. Esta VM não tem device nem KVM, e
não há Galaxy S10 conectado — os testes de GPS com tela bloqueada, bateria e
recuperação de conexão continuam pendentes de homologação física.

## Por que nativo próprio

| Opção | Licença | Custo release | Situação RN 0.76 old arch |
|---|---|---|---|
| Transistorsoft `react-native-background-geolocation` | wrapper MIT + binário proprietário | US$ 399+ | funciona, mas pago |
| `@mauron85/react-native-background-geolocation` | Apache-2.0 | R$ 0 | parado desde 2019, sem `foregroundServiceType` |
| `react-native-location` / `geolocation-service` | MIT | R$ 0 | sem FGS / inativas |
| `expo-location` | MIT | R$ 0 | exige runtime `expo` no bare |
| **LocationManager + FGS próprio** | código do projeto | R$ 0 | **escolhido** |

`com.google.android.gms:play-services-location` é royalty-free e não exige API
key/cobrança, mas adiciona Play Services. O serviço usa `LocationManager`
(framework, API 1+) e permite trocar para Fused depois sem mudar o contrato JS.

## Arquivos

- `android/TrackingService.kt` — `ForegroundService` tipo `location`,
  notificação persistente, `LocationManager`, tick de segurança, parada limpa.
- `android/BackgroundLocationModule.kt` — bridge: `start/stop/getStatus`,
  evento `GasFlowLocation` com `latitude/longitude/accuracy/speedKmh/heading/
  timestamp/provider/background`.
- `android/BackgroundLocationPackage.kt` — registro no `MainApplication`.
- `android/AndroidManifest.additions.xml` — permissões/serviço.
- `../src/logic/nativeBackgroundLocation.ts` — adaptador JS que degrada para
  indisponível (já testado em `mobile/tests/historyAndProofs.test.ts`).

## Integração (executada na Fase 4)

1. Copiar `android/*.kt` para `mobile/android/app/src/main/java/br/com/gasflow/driver/background/`
   e ajustar o `package` se o applicationId for outro.
2. Mesclar `AndroidManifest.additions.xml` no manifesto do app.
3. Em `MainApplication.kt`, adicionar `add(BackgroundLocationPackage())` na
   lista de packages (old architecture) — **uma linha**, reversível.
4. No JS, passar o adaptador ao rastreamento:
   ```ts
   import { NativeModules } from "react-native";
   import { resolveBackgroundLocation } from "./logic/nativeBackgroundLocation";
   const nativeBg = resolveBackgroundLocation(NativeModules as unknown as Record<string, unknown>);
   ```
   `start()` só com rota ativa + janela autorizada (o gate já existe em
   `logic/tracking.ts`); `stop()` ao encerrar a rota/atividade.
5. Build: `cd mobile/android && ./gradlew :app:assembleDebug` (precisa de JDK 17
   + SDK 34). Release exige `keystore.properties`.

## Requisitos de plataforma (verificados)

- `FOREGROUND_SERVICE` + `FOREGROUND_SERVICE_LOCATION` (targetSdk 34).
- Serviço **iniciado com o app visível**; iniciar do background pode lançar
  `ForegroundServiceStartNotAllowedException` (tratado: devolve `false`).
- `POST_NOTIFICATIONS` (Android 13+): sem ela o módulo recusa iniciar, porque
  rastrear sem notificação visível seria rastreamento oculto.
- `ACCESS_BACKGROUND_LOCATION` **não** é necessária para um FGS iniciado em
  primeiro plano; evitá-la reduz a exigência de declaração na Play Store.
- Play Console: apps target 14+ declaram o tipo de FGS (descrição, impacto e
  vídeo demonstrando o início pelo usuário). Aprovação **não é garantida** pelo
  código.
- Samsung: apps em "Sleeping apps" podem ter GPS restrito; orientar o usuário,
  sem prometer contorno de política de bateria.

## Testes obrigatórios antes de ativar

1. Build debug + release assinado.
2. Galaxy S10 / Android 12: iniciar rota → notificação → bloquear tela 10 min →
   posições chegam ao backend; encerrar rota → serviço para.
3. Android 13/14: negar `POST_NOTIFICATIONS` → `start` devolve `false`.
4. Revogar permissão de localização com serviço ativo → para sem crash.
5. Bateria: comparar 30/60/120 s de intervalo em 1 h de rota.
6. Reinício do aparelho: o serviço **não** volta sozinho (proposital).
