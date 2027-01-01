# GasFlow Desktop

App desktop **Electron** que é um **container do GasFlow original**: a mesma
interface React do navegador, servida pelo próprio backend FastAPI, com todos
os serviços rodando localmente na máquina.

```
┌──────────────────────────── Electron ─────────────────────────────┐
│  Janela = frontend React original    │  Main process              │
│  (mesmo design do navegador)         │  ─ BackendBridge → uvicorn │
│  carregado de                        │    (FastAPI + SQLite local)│
│  http://127.0.0.1:8000               │  ─ WhatsAppBridge → Baileys│
│                                      │  ─ AgentBridge → agente    │
│                                      │  ─ (IA local removida)     │
└───────────────────────────────────────────────────────────────────┘
         │                      │                        │
         ▼                      ▼                        ▼
   Backend FastAPI        WhatsApp (Baileys)      Agente de integração
   + frontend + APIs      porta 3101 (local)      sync site → GasFlow
         │
         ▼
   IA: backend multi-provedor (custo zero, sem Ollama local)
```

## Como funciona

- O main process sobe **3 subprocessos** na ordem: backend → WhatsApp → agente
  (falha de um não derruba a janela).
- O **backend FastAPI** serve o frontend React original na raiz e as APIs sob
  `/api` (env `FRONTEND_DIST` — o mesmo contrato do proxy do vite). Banco
  **SQLite** local em `%APPDATA%/gasflow-desktop/gasflow.db` — sem PostgreSQL.
- A janela carrega `http://127.0.0.1:8000`: login `admin`, senha em
  `settings.json → backendAdminPassword` (gerada na primeira execução).
- O **assistente IA local** (que dependia do Ollama) está **desativado**: não
  é iniciado no boot. O WhatsApp e o backend sobem normalmente; a migração do
  assistente para o backend multi-provedor está pendente.
- Notificações nativas do Windows para sync e status do WhatsApp quando a
  janela está em segundo plano.

## Requisitos

- **Node.js 20+** (para desenvolver) — o usuário final não precisa (Electron
  embute o Node 22 para os subprocessos).
- **Python 3.11+** com as deps do backend para desenvolvimento. O workflow de
  release gera `gasflow-backend.exe` com PyInstaller e o Electron usa esse
  binário quando empacotado; builds locais sem esse artefato usam Python do
  sistema como fallback.
- **Nenhum Ollama**: a IA roda no backend (`AI_PROVIDER=multi`, custo zero).
  Não há instalação, download de modelo nem inferência local pelo Desktop.

## Desenvolvimento

```bash
# 1. builds prévios (uma vez, e a cada mudança)
cd agent && npm install && npm run build && cd ..
cd whatsapp && npm install && npm run build && cd ..
cd frontend && npm install && npm run build && cd ..
cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt && cd ..
cd desktop && npm install

# 2. rodar
npm start
```

Scripts:

| Script | O que faz |
| --- | --- |
| `npm run typecheck` | tsc do main process |
| `npm test` | testes unitários (ai-service, agent-bridge, wa, assistant) |
| `npm run build` | typecheck + tsc (gera `desktop/dist/`) |
| `npm start` | build + abre a janela |
| `npm run dist` | build de tudo (agent, whatsapp, frontend, desktop) + NSIS |

## Configuração (`%APPDATA%/gasflow-desktop/settings.json`)

| Chave | Default | Descrição |
| --- | --- | --- |
| `gasflowApiUrl` | `http://localhost:8000` | Porta do backend local (a janela usa essa) |
| `gasflowToken` | — | Token de serviço (agente → backend, permissão `integration.write`) |
| `backendAdminPassword` | gerada | Login admin do frontend (`admin` / senha) |
| `ollamaBaseUrl` | `http://localhost:11434` | **Não usado** (Ollama removido; chave legada) |
| `ollamaTextModel` / `ollamaVisionModel` | `llama3.2` / `llama3.2-vision` | **Não usados** (legado) |
| `waPort` | `3101` | Porta do serviço WhatsApp local |
| `waApiKey` | gerada | Chave local que protege a API do WhatsApp |
| `waEnabled` | `true` | Se `false`, o serviço WhatsApp **não sobe** no boot (log `wa.bridge.skipped`) |
| `waAutoReply` | `false` | **Inerte**: assistente local desativado (Ollama removido) |

### Segurança e anti-ban do serviço WhatsApp (efeitos recentes)

- **Auth timing-safe + produção travada**: com `ENVIRONMENT=production` e
  `MARCOS_GAS_API_KEY` vazia, o serviço WhatsApp **não sobe** (fail no boot).
  No desktop a chave é gerada automaticamente (`waApiKey`), então o cenário
  afeta apenas deployments manuais/docker.
- **`mediaPath` restrito a allowlist**: envios de mídia por caminho só
  funcionam dentro de `WA_UPLOADS_DIR` (default `<cwd do serviço>/uploads`).
  Fora disso → `400 MEDIA_PATH_INVALID`.
- **Anti-ban em toda a API de envio**: `/messages`, `/send` e automações
  respeitam caps por minuto/hora e cooldown por destinatário — bloqueio
  retorna `429` com `Retry-After`. O assistente IA do desktop não duplica
  resposta: só fala quando o backend ainda não respondeu àquela mensagem.

## Auto-update (updater próprio + store do GasFlow)

Fluxo completo de atualização do app instalado, sem `electron-updater` e sem
GitHub Releases:

1. **Bump de versão** (`version.json`, `desktop/package.json` e
   `package-lock.json`) + commit.
2. **Push de tag** `v<versão>` → o workflow `release.yml` builda o instalador
   (`--publish never`) e gera o store próprio em `updates/` com
   SHA-256/tamanho reais (`scripts/updates/generate-updates-store.mjs`).
3. **Publicação**: o store é enviado ao servidor/volume do GasFlow
   (`UPDATES_DIR` ou rsync/SSH opcional do workflow).
4. **Apps instalados detectam**: 15s após abrir (e a cada 6h) o updater próprio
   consulta `GET {backendUrl}/api/v1/system/updates/check?component=desktop`.
   A consulta tem timeout, retry/backoff exponencial e cache local; falha de
   rede/servidor não bloqueia o app.
5. **Download e validação**: streaming para o diretório de updates com timeout
   de inatividade; valida tamanho, SHA-256, URL HTTPS/loopback e assinatura
   quando aplicável.
6. **Instalação**: botão **"Reiniciar e instalar"** dispara o instalador NSIS;
   falha de instalação é tratada sem corromper a instalação atual.

Logs para diagnosticar: `updater.checking` / `updater.available` /
`updater.ready` / `updater.installed` / `updater.error` (arquivo de log em
`%APPDATA%/gasflow-desktop/logs/`).

- `allowDowngrade=false` por padrão: versão anterior nunca é instalada sozinha.
- **Rollback**: o updater expõe `rollback` (`allow_downgrade=true`), que
  retorna para a versão estável anterior publicada no store.
- Dev (app não empacotado): auto-update desligado de propósito (log
  `app não empacotado — auto-update desligado (dev)`).

Ver [`docs/architecture/AUTO_UPDATES.md`](../docs/architecture/AUTO_UPDATES.md)
para o formato do store, endpoints e procedimento de publicação.

## Migration de schema (SQLite local)

O exe aplica **`alembic upgrade head` no boot**
(`backend/desktop_entry.py::run_migrations()`), a partir do `migrations_bundle`
que o spec empacota (`alembic.ini` + `migrations/`):

- banco vazio → a cadeia completa cria tudo + `alembic_version`;
- banco legado de `create_all` (tem tabelas mas não tem `alembic_version`) →
  recebe `stamp head` e passa a receber só as revisões pendentes;
- se a migração falhar, o boot **não** cai: loga
  `migrations falharam no boot — seguindo com init_db/create_all` e o
  `init_db` cobre o que faltar.

Rede de compat para bancos antigos: `init_db._ensure_sqlite_columns()` compara o
schema real (`PRAGMA table_info`) com os models e adiciona as colunas faltantes
via `ALTER TABLE ... ADD COLUMN` (idempotente, não perde dados); a versão
 aplicada fica em `_schema_version`. Se um dia divergirem, **o Alembic é a
fonte de verdade** — o `init_db` é o plano B.

## Sobre `desktop/dist/`

Os **fontes do main process vivem em `desktop/src/main/*.ts`** (e o preload em
`desktop/src/preload/index.ts`). O `dist/` é **artefato de build não
versionado**: o Electron carrega `dist/main/index.js`, e `npm run build`
gera o `dist/` a partir dos fontes. `npm start` e `npm test` fazem o build
antes de executar.

Alterações no main process são feitas **nos `.ts` de `src/`**, nunca no `dist/`.
Testes de fumaça em `desktop/tests/` cobrem updater, config e preload;
`npm run typecheck` roda sobre `src/`.

## Arquitetura / decisões

- **Sem interface própria**: o Electron só orquestra processos e exibe o
  frontend original — qualquer melhoria no `frontend/` aparece no desktop.
- **Backend como subprocesso**: `BackendBridge` espera `/health` (até 90s) e
  injeta o ambiente (`DATABASE_URL` sqlite, `FRONTEND_DIST`,
  `WHATSAPP_SERVICE_URL`, `ADMIN_PASSWORD`, `AI_PROVIDER=ollama`).
- **WhatsApp como subprocesso HTTP** (Baileys, sem Chromium): o desktop fala
  REST com ele e conecta o loop de mensagens recebidas → backend → IA.
- **Agente como subprocesso IPC** (`agent/dist/index.js --ipc`, JSON-lines).
- **Modo embutido do backend é aditivo**: sem `FRONTEND_DIST`, docker/nginx
  funcionam exatamente como antes.

## Empacotamento (Windows)

`npm run dist` gera `release/GasFlow Desktop Setup <versão>.exe` (NSIS).
Embutidos: `resources/frontend` (React), `resources/agent`, `resources/whatsapp`.

> ⚠️ **Windows sem privilégio de symlink**: se o build falhar em
> `winCodeSign` (`Cannot create symbolic link`), habilite o **Modo
> Desenvolvedor** ou popule o cache manualmente:
>
> ```bash
> CACHE="$LOCALAPPDATA/electron-builder/Cache/winCodeSign"
> # use qualquer pasta temp <n> já extraída (fica no cache após uma tentativa)
> cp -r "$CACHE"/<n> "$CACHE/winCodeSign-2.6.0"
> cd "$CACHE/winCodeSign-2.6.0/darwin/10.12/lib"
> cp -f libcrypto.1.0.0.dylib libcrypto.dylib   # symlinks viram cópias —
> cp -f libssl.1.0.0.dylib libssl.dylib         # só são usados no macOS
> ```

## Limitações conhecidas

- **Backend empacotado**: o instalador embute o backend PyInstaller
  (`backend/dist/gasflow-backend.exe`, onefile); o Electron o prefere quando
  empacotado e cai para o Python da máquina no dev.
- WhatsApp: use um número dedicado — automação não-oficial tem risco de
  banimento; use com moderação.
- WhatsApp Web audio: depende do whisper instalado na máquina (usado pelo
  backend para transcrição).
