# Atualizações Automáticas do GasFlow

O GasFlow usa um **store próprio de atualizações**, servido pelo próprio
backend/infraestrutura do GasFlow. GitHub continua sendo apenas o repositório
de código: **não é fonte de atualização** (nem Releases, nem Pages). Nenhum
cliente depende de `electron-updater`, GitHub Releases ou GitHub Pages.

## Visão geral

```
updates/
  manifest.json                 # última release publicada por componente/canal
  versions.json                 # histórico de versões publicadas
  changelog.json                # notas de release por versão
  mobile/
    stable.json                 # manifesto consumido pelo app do entregador
    beta.json                   # (opcional) canal beta
  releases/
    stable/                     # instalador desktop + APK + .sha256 (não versionados)
    beta/
    archive/
```

Os manifestos, checksums e histórico são versionados no Git. Os binários
(`*.exe`, `*.apk`) ficam no servidor/volume e são ignorados pelo Git
(`updates/releases/*/*`).

O backend lê o store do primeiro diretório existente nesta ordem:

1. `UPDATES_DIR` (override explícito em runtime/volume Docker);
2. `backend/app/presentation/api/updates_store/` (espelho embutido na imagem,
   gerado pelo script de publicação);
3. `<repo>/updates/` (dev/testes a partir do checkout).

A consulta é sempre **não bloqueante**: manifesto ausente ou corrompido vira
estado `unavailable`/`404`, nunca um `500` e nunca uma chamada de rede externa.

## Metadados de versão

Cada entrada em `updates/manifest.json` (componente `desktop` ou `mobile`,
canal `stable` ou `beta`) carrega:

| Campo | Significado |
|---|---|
| `version` / `version_code` | número da versão (semver no desktop; `versionCode` é autoridade no mobile) |
| `release_date` / `published_at` | data de publicação e instante do build |
| `build_id` | identificador do build (ex.: `1.4.1+11`) |
| `channel` | `stable` ou `beta` |
| `status` | `published` / `draft` (rascunho nunca é oferecido) |
| `mandatory` | atualização obrigatória |
| `minimum_supported_version` / `minimum_supported_version_code` | piso de compatibilidade |
| `minimum_supported_android` / `runtime_version` / `platforms` | compatibilidade |
| `notes` | notas de release |
| `sha256` / `size_bytes` | integridade e tamanho do pacote |
| `url` | URL HTTPS do pacote no próprio servidor |
| `rollout.percentage` | rollout gradual (0–100) |
| `signature` | assinatura opcional do pacote (quando aplicável) |

## API pública

Todas as rotas são públicas, sem autenticação, e incluídas no rate limit:

| Endpoint | Função |
|---|---|
| `GET /api/v1/system/version` | versão do servidor e disponibilidade do store |
| `GET /api/v1/system/health` | health check público (serviço + store) |
| `GET /api/v1/system/updates/check` | decisão de atualização para o cliente |
| `GET /api/v1/system/updates/manifest` | manifesto público por componente/canal |
| `GET /api/v1/system/updates/history` | histórico de versões publicadas |
| `GET /updates/{...}` | arquivos estáticos do store (manifestos, `.sha256`, APK, EXE) |

`updates/check` aceita `component`, `channel`, `current_version`,
`current_version_code`, `platform`, `runtime_version`, `android_sdk`,
`client_id`, `allow_downgrade` e sempre responde `200` com um dos estados:

- `up_to_date` — já está na versão mais recente;
- `update_available` — atualização opcional disponível;
- `mandatory_update` — atualização obrigatória (flag ou piso mínimo);
- `unavailable` — manifesto ausente/corrompido ou canal/componente sem release;
- `incompatible` — runtime, Android, plataforma ou versão mínima incompatível;
- `invalid_package` — SHA-256, tamanho ou URL do pacote inválidos.

`allow_downgrade=true` habilita rollback deliberado para uma versão anterior
publicada (motivo `rollback`), usando apenas o canal `stable`.

### Rollout gradual

`rollout.percentage` define a coorte. Com `client_id` estável, o cliente entra
na coorte determinística `sha256("component:channel:version:client_id") % 100 <
percentage`. Sem `client_id`, uma versão com rollout parcial não é oferecida.
Atualizações obrigatórias ignoram rollout (100% da frota).

## Desktop (Electron)

Implementação própria em `desktop/src/main/updater.ts` (sem
`electron-updater` e sem provider GitHub):

1. Consulta `GET {backendUrl}/api/v1/system/updates/check?component=desktop...`
   15 s após abrir e a cada 6 h.
2. Fetch nativo com **timeout**, retry/backoff exponencial e cache local da
   última resposta válida. Sem internet ou servidor indisponível, o app abre
   normalmente e usa o cache quando existir; erro técnico nunca aparece ao
   usuário final.
3. Quando há atualização, baixa o instalador por streaming para o diretório de
   updates, com timeout de inatividade e retry.
4. Valida tamanho, SHA-256, URL HTTPS/loopback e assinatura quando aplicável.
   Pacote inválido/corrompido/hash divergente vira estado de erro seguro.
5. Prepara e dispara o instalador (NSIS silencioso) em spawn separado; falha de
   instalação é tratada sem corromper a instalação atual.
6. Rollback explícito (`allow_downgrade=true`, canal `stable`) quando o
   instalador ou o usuário solicita retorno a uma versão estável anterior.

IPC exposto pelo preload (`window.gasflowUpdater`): `check`, `install`,
`rollback`, `state`, `info`. Estados: `idle`, `checking`, `available`,
`downloading`, `verifying`, `preparing`, `ready`, `installing`, `installed`,
`up-to-date`, `incompatible`, `error`. O frontend
(`UpdateNotifier`/`UpdateScreen`) traduz esses estados em mensagens amigáveis
(verificando, baixando, verificando integridade, preparando instalação,
concluído, não foi possível verificar, atualizado, disponível, obrigatória).

Dev (app não empacotado): auto-update fica desligado de propósito.

## App do Entregador (Android)

- Manifesto: `{publicBaseUrl}/updates/mobile/{channel}.json` (o
  `publicBaseUrl` vem de `mobile/version.json` e é embutido no build; fallback
  de desenvolvimento `https://gasflow-server.shares.zrok.io`).
- APK: `{publicBaseUrl}/updates/releases/{channel}/GasFlowDriver-{versão}.apk`.
- Hosts permitidos: somente o host do `publicBaseUrl` configurado (e o
  `lanFallbackBaseUrl`, quando definido). GitHub e hosts genéricos são
  recusados.
- Consulta com timeout por tentativa, retry/backoff exponencial (3 tentativas
  por padrão) e cache do último manifesto válido; cache é revalidado por schema,
  assinatura (quando configurada) e anti-replay.
- Validações no download/instalação: HTTPS + host permitido, tamanho, SHA-256,
  `applicationId`, `versionCode`/`versionName`, assinatura do APK e
  compatibilidade Android.
- `GET /api/v1/mobile/version` continua disponível como contrato legado,
  agora apontando para a mesma URL própria e integridade do store.

Estados na UI mobile: verificando, atualização disponível, baixando,
verificando integridade, preparando instalação, permissão do Android, instalando,
concluído e "não foi possível verificar" (checagem manual). Atualização
opcional pode ser adiada; obrigatória não.

## Geração e publicação do store

O gerador oficial é `scripts/updates/generate-updates-store.mjs`:

```bash
node scripts/updates/generate-updates-store.mjs \
  --desktop "dist-release/1.4.1-artifacts/GasFlow-Desktop-Setup-1.4.1.exe" \
  --mobile "dist-release/1.4.1-artifacts/GasFlowDriver-1.4.1.apk" \
  --channel stable \
  --public-base-url "https://gasflow.exemplo.com"
```

O script:

- calcula SHA-256 e tamanho reais dos artefatos;
- publica cópias em `updates/releases/{channel}/` e gera `.sha256`;
- atualiza `updates/manifest.json`, `versions.json`, `changelog.json` e
  `updates/mobile/{channel}.json`;
- atualiza os espelhos `mobile_version.json` e
  `backend/app/presentation/api/mobile_version.json`;
- espelha manifestos em `backend/app/presentation/api/updates_store/` para a
  imagem Docker (contexto `./backend`).

Opções úteis: `--channel`, `--release-date`, `--notes-file`, `--mandatory`,
`--rollout 0..100`, `--status draft|published`, `--public-base-url`,
`--out-dir`.

### Workflows

- `.github/workflows/mobile-release.yml` (tag `mobile-vX.Y.Z`): valida APK,
  gera o store próprio e publica o artefato `gasflow-mobile-updates-store`.
  Se os secrets de deploy existirem, envia o store por rsync/SSH.
- `.github/workflows/release.yml` (tag `vX.Y.Z`): compila o instalador NSIS
  (`--publish never`), gera o store próprio, confere SHA-256/assinatura
  Authenticode e publica o artefato `gasflow-desktop-updates-store`. Também
  envia por rsync/SSH quando configurado.

Nenhum workflow cria GitHub Release, envia `latest.yml` ou publica GitHub
Pages.

### Variáveis e secrets

| Nome | Tipo | Uso |
|---|---|---|
| `GASFLOW_PUBLIC_BASE_URL` | Variable | URL HTTPS pública do GasFlow (fallback: `https://gasflow-server.shares.zrok.io`) |
| `UPDATES_DIR` | Env do backend | diretório/volume do store em produção |
| `REQUIRE_CODESIGN` | Variable | `true` falha o release desktop sem Authenticode válido |
| `ANDROID_KEYSTORE_*` | Secrets | assinatura do APK (ver `mobile/docs/RELEASE.md`) |
| `UPDATES_DEPLOY_HOST` | Secret | host SSH do servidor de updates (deploy opcional) |
| `UPDATES_DEPLOY_USER` | Secret | usuário SSH |
| `UPDATES_DEPLOY_SSH_KEY` | Secret | chave privada SSH (nunca no repositório) |
| `UPDATES_DEPLOY_PATH` | Secret | caminho remoto do diretório `updates/` |
| `UPDATES_DEPLOY_PORT` | Secret | porta SSH (default `22`) |

### Deploy no servidor

1. Baixe o artefato da run (`gasflow-*-updates-store`) ou deixe o job
   `publish` enviar via rsync.
2. Coloque o conteúdo em um volume montado no backend e aponte
   `UPDATES_DIR=/var/lib/gasflow/updates` (ou equivalente).
3. Garanta que `https://<host>/updates/...` sirva o volume (o backend expõe
   `/updates/*`; um nginx/Traefik na frente pode servir o mesmo diretório
   diretamente com HTTPS).
4. Se a imagem for reconstruída sem volume, rode o gerador novamente para
   atualizar o espelho `backend/app/presentation/api/updates_store/`.
5. Verifique:
   - `GET https://<host>/api/v1/system/version`
   - `GET https://<host>/api/v1/system/health`
   - `GET https://<host>/api/v1/system/updates/check?component=desktop&channel=stable&current_version=<versão>`
   - `GET https://<host>/updates/mobile/stable.json`
   - SHA-256 do arquivo baixado contra o manifesto.

## Checklist de release

1. Bump em todos os pontos (`version.json`, `mobile/version.json`,
   `package.json`/locks, `CHANGELOG.md`, `mobile/release-notes/<versão>.md`).
2. `npm run version:sync` e `npm run version:check` (mobile).
3. Testes e build de cada componente.
4. Tag `vX.Y.Z` (desktop/backend) ou `mobile-vX.Y.Z` (mobile).
5. Conferir o artefato do store e publicar no servidor/volume.
6. Conferir manifestos e endpoints públicos antes de liberar para a frota.

## Rollback e emergências

- **Rollback de release**: publique novamente a versão estável anterior com
  `rollout` controlado ou use `allow_downgrade=true` no cliente desktop.
  O mobile nunca instala `versionCode` menor automaticamente.
- **Novo hotfix**: sempre incremente a versão; nunca republique o mesmo
  `versionCode`/versão.
- **Servidor indisponível**: clientes continuam funcionando offline; o desktop
  usa o último estado válido em cache e o mobile usa o último manifesto válido
  revalidado.
