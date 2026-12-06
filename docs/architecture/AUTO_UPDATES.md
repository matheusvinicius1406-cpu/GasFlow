# Atualizações Automáticas

## Desktop (electron-updater)

| Item | Detalhe |
|---|---|
| Biblioteca | `electron-updater` 6.8.x |
| Canal | `latest` no GitHub Releases |
| Verificação | 15 s após abrir e a cada 6 h |
| Artefatos | `GasFlow Desktop Setup <versão>.exe`, `latest.yml`, `*.blockmap` |
| Instalação | botão "Reiniciar e instalar" ou ao fechar |
| Geração local | `cd desktop && npm run dist` |
| Workflow | `.github/workflows/release.yml` (tag `vX.Y.Z`) |

O frontend mostra a versão instalada ao lado da nova versão
(`components/UpdateNotifier`, `UpdateScreen`) e o desktop expõe a versão e o
canal do updater (commit `cd04990`).

## Driver PRO (APK)

| Item | Detalhe |
|---|---|
| Manifesto | `GET /mobile/version` lê `mobile_version.json` |
| Fallback | `backend/app/presentation/api/mobile_version.py` |
| Download | `releases/latest/download/app-release.apk` |
| Validação | `mobile/src/logic/apkVerification.ts` |
| Versão | `mobile/android/app/build.gradle` (`versionName`/`versionCode`), `mobile/src/logic/config.ts`, `mobile_version.json` |
| Workflow | `.github/workflows/mobile-release.yml` |

Commit `3a95444` unifica a fonte de versão e serve integridade no endpoint;
`73e086b` alinha `app_version` do backend ao release 1.2.1.

## Regra de lockstep

`frontend`, `desktop` e `mobile` compartilham a mesma tag `vX.Y.Z`. O bump
envolve: três `package.json` + locks, `build.gradle`, `config.ts`,
`mobile_version.json`, fallback do backend e `CHANGELOG.md`.

## Riscos

| Nível | Risco |
|---|---|
| P1 | Instalador sem assinatura de código em releases anteriores (D3 no status) |
| P2 | Divergência entre `mobile_version.json` e gradle se o bump for parcial — há teste/verificação, mas o processo é manual |
| P2 | Auto-update do desktop depende de release no GitHub; indisponibilidade do GitHub atrasa atualização (sem espelho) |

## Checklist de release

1. Bump em todos os pontos acima.
2. `CHANGELOG.md` no padrão Keep a Changelog.
3. Tag `vX.Y.Z`.
4. Anexar `app-release.apk` à Release.
5. Verificar `latest.yml` e `download_url`.
6. Confirmar `/mobile/version` no servidor.
