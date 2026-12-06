# Arquitetura do Mobile — Driver PRO

**Stack:** React Native 0.76 (Android), React Navigation, TypeScript. App do
entregador com foco em **offline-first**, rastreamento e atualização de APK.

## Estrutura

```
mobile/
├── src/
│   ├── logic/        # 40+ módulos puros (testáveis em node:test)
│   ├── screens/      # telas
│   ├── navigation/   # rotas
│   ├── components/   # UI, QR scanner, layout
│   ├── hooks/        # localização, responsividade
│   ├── containers/   # wired components
│   ├── theme/        # tokens espelhados do frontend
│   └── updater/      # verificação de APK
├── android/          # Gradle, build.gradle (versionName/versionCode)
├── tests/            # node:test da lógica pura
├── release-notes/
└── scripts/
```

## Módulos de lógica relevantes

| Módulo | Função |
|---|---|
| `api.ts`, `endpoints.ts` | cliente HTTP do app |
| `session.ts`, `sessionRefresh.ts`, `jwt.ts`, `tokenStorage.ts` | sessão e refresh |
| `connection.ts`, `connectionManager.ts`, `connectionStore.ts` | descoberta/conexão ao Home Server |
| `serverConfig.ts`, `qrPairing.ts` | configuração e pareamento por QR |
| `offlineQueue.ts`, `queuePersistence.ts` | fila offline persistida |
| `realtime.ts` | eventos em tempo real |
| `location/`, `backgroundTracking.ts`, `nativeTracelet.ts` | telemetria |
| `deliveryFlow.ts`, `deliveryList.ts`, `proofCapture.ts`, `proofs.ts` | execução da entrega |
| `updateService.ts`, `updateManifest.ts`, `apkVerification.ts` | auto-update |
| `workHours.ts`, `availability.ts`, `history.ts` | jornada e histórico |

## Fluxo de entrega

```mermaid
sequenceDiagram
    participant D as Driver PRO
    participant B as Backend
    D->>B: login (JWT + refresh)
    D->>B: GET rota do dia
    D->>D: fila offline se sem rede
    D->>B: iniciar / chegar / concluir
    D->>B: comprovante (foto) + localização
    D->>B: sync da fila ao reconectar
```

## Autenticação

- Login com credenciais do entregador (`driver_credentials`).
- Pareamento por QR (`qr_challenges`) para vincular dispositivo.
- Refresh token; expiração tratada em `sessionRefresh.ts`.
- Retry de `/health` com cap de requisições paradas (commit `7d9a524`).

## Auto-update de APK

`GET /mobile/version` devolve versão e `download_url`; o app baixa o APK da
Release (`releases/latest/download/app-release.apk`) e valida integridade
(`apkVerification.ts`). Versão em `mobile/android/app/build.gradle`
(`versionName` + `versionCode`), `mobile/src/logic/config.ts` e
`mobile_version.json`.

## Build

Receita oficial em [mobile/android/BUILD.md](../../mobile/android/BUILD.md)
(caminho ASCII, JDK 17, `newArchEnabled=false`). Ver também
[mobile/MOBILE-DEPLOY.md](../mobile/MOBILE-DEPLOY.md).

## Qualidade

- Testes de lógica pura com `node:test` (`mobile/tests`).
- CI dedicada em `.github/workflows/mobile-ci.yml` e release em
  `mobile-release.yml`.
- **Não executado neste ambiente**: build Android e testes instrumentados
  exigem SDK/JDK e dispositivo; aqui foi verificado apenas estrutura/config.
