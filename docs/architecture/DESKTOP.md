# Arquitetura do Desktop

**Stack:** Electron 44, electron-builder 26 (NSIS), updater próprio
(store `/updates/` do GasFlow), TypeScript 6. O Desktop é o "modo central"
para operação em uma máquina Windows: ele embarca o backend FastAPI
(PyInstaller), o agente de impressão e o serviço WhatsApp como subprocessos.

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
    MAIN --> UP["updater próprio<br/>(/api/v1/system/updates/check)"]
    WIN -->|preload IPC| MAIN
```

| Responsabilidade | Onde |
|---|---|
| Janela e ciclo de vida | `src/main` |
| Subprocessos e health checks | `src/main` |
| Segredos locais | `src/main/secrets-store.ts` |
| Auto-update | updater próprio + store `updates/` servido em `/updates/` |
| Build do instalador | `electron-builder.yml`, `npm run dist` |
| Impressão RAW | `agent/` |

## Empacotamento e distribuição

- `npm run dist` builda agente, WhatsApp, frontend e empacota com
  electron-builder.
- Tag `vX.Y.Z` dispara `.github/workflows/release.yml`, que compila o
  instalador (`--publish never`), gera o store próprio em `updates/`
  (`manifest.json`, `versions.json`, `changelog.json`, `.sha256`) e publica o
  artefato/volume no servidor GasFlow.
- Versão em lockstep com frontend/mobile (`version.json`).

## Auto-update

1. 15 s após abrir e a cada 6 h, o updater próprio consulta
   `GET /api/v1/system/updates/check?component=desktop&channel=stable`.
2. A consulta é não bloqueante: timeout, retry/backoff e cache local; sem
   internet/servidor o app abre normalmente.
3. Com atualização disponível, baixa o pacote por streaming, valida tamanho,
   SHA-256 e assinatura quando aplicável e prepara o instalador.
4. Instalação ao clicar "Reiniciar e instalar"; rollback explícito disponível.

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
