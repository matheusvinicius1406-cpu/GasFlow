# Arquitetura do Desktop

**Stack:** Electron 44, electron-builder 26 (NSIS), electron-updater,
TypeScript 6. O Desktop é o "modo central" para operação em uma máquina
Windows: ele embarca o backend FastAPI (PyInstaller), o agente de impressão e
o serviço WhatsApp como subprocessos.

## Estrutura

```
desktop/
├── src/main/        # processo principal (janela, subprocessos, updater, secrets-store)
├── src/preload/     # bridge segura para o renderer
├── dist/            # main process compilado (VERSIONADO — ver nota)
├── build/           # ícones e recursos de empacotamento
├── scripts/         # rebuild, kill_and_rebuild
├── tests/           # node:test
├── electron-builder.yml
└── README.md
```

## Processos

```mermaid
flowchart LR
    MAIN["main (Electron)"] --> WIN["BrowserWindow"]
    MAIN --> BE["gasflow-backend.exe<br/>(FastAPI embutido)"]
    MAIN --> AG["agente Node<br/>(impressão/etiquetas)"]
    MAIN --> WA["serviço WhatsApp<br/>(Baileys)"]
    MAIN --> UP["electron-updater"]
    WIN -->|preload IPC| MAIN
```

| Responsabilidade | Onde |
|---|---|
| Janela e ciclo de vida | `src/main` |
| Subprocessos e health checks | `src/main` |
| Segredos locais | `src/main/secrets-store.ts` |
| Auto-update | `electron-updater` + `latest.yml` |
| Build do instalador | `electron-builder.yml`, `npm run dist` |
| Impressão RAW | `agent/` |

## Empacotamento e distribuição

- `npm run dist` builda agente, WhatsApp, frontend e empacota com
  electron-builder.
- Tag `vX.Y.Z` dispara `.github/workflows/release.yml`, que publica
  `GasFlow Desktop Setup <versão>.exe`, `latest.yml` e `*.blockmap`.
- Versão em lockstep com frontend/mobile (`1.2.1`).

## Auto-update

1. 15 s após abrir e a cada 6 h, `electron-updater` consulta o canal `latest`.
2. Download em background; instalação ao clicar "Reiniciar e instalar" ou ao
   fechar.
3. Falha de rede é silenciosa e re-tentada no próximo ciclo.

Ver [AUTO_UPDATES.md](AUTO_UPDATES.md).

## `desktop/dist/` (resolvido em 2026-12-30)

Os fontes do processo principal ficam em `desktop/src/main/*.ts` e
`desktop/src/preload/index.ts`. O `desktop/dist/` é artefato gerado por
`npm run build` e não é mais versionado; `npm start` e `npm test` fazem o build
antes de executar. O risco P2 registrado no
[Relatório A](../reports/A_AUDITORIA_GLOBAL.md) foi resolvido na limpeza
técnica do repositório (30/12/2026).

## Modo central

Detalhes de operação (backend embutido, portas, dados locais) em
[desktop/CENTRAL_MODE.md](../desktop/CENTRAL_MODE.md).

## Verificação

`desktop/tests` cobre secrets-store e contratos do main process com `node:test`.
Não foi possível executar o app Electron neste ambiente (sem display Windows);
o que foi verificado aqui é apenas a estrutura e a configuração.
