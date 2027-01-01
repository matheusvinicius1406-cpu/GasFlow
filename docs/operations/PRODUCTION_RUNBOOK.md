# Runbook de Produção — GasFlow 1.4.2

Este runbook cobre a operação do **store próprio de atualizações**, a
publicação atômica, a segurança do bootstrap administrativo, backup/restauração,
rollback e monitoramento. Ele complementa `docs/operations/RUNBOOK.md`
(operação do Home Server e procedimentos de laboratório) e o checklist
executável `docs/operations/DEPLOYMENT_CHECKLIST.md`.

> **Regra de ouro:** nada neste documento deve ser executado em produção sem
> autorização explícita, backup verificado e janela definida. Onde a evidência
> dependia de credencial, dispositivo físico ou certificado externo, o estado é
> registrado como dependência externa — nunca como aprovado por simulação.

## 1. Arquitetura do store próprio

GitHub é usado apenas para código-fonte e CI. **Não há dependência de GitHub
Releases nem GitHub Pages** para atualizações do Desktop ou do app do
entregador.

```
updates/
  manifest.json                  # ponteiro publicado por componente/canal
  versions.json                  # histórico de versões publicadas
  changelog.json                 # notas por versão
  mobile/
    stable.json                  # manifesto do app (assinado)
    beta.json                    # opcional
  releases/
    stable/                      # EXE/APK + .sha256 + metadados (fora do Git)
    beta/
    archive/<stamp>/             # snapshots dos manifestos anteriores
```

- Domínio público: HTTPS terminado na borda; o backend expõe `/updates/*` e
  `/api/v1/system/{version,health,updates/check,updates/manifest,updates/history}`.
- O backend resolve o store nesta ordem:
  1. `UPDATES_DIR` (volume/bind mount em produção, recomendado);
  2. `backend/app/presentation/api/updates_store/` (espelho embutido na imagem);
  3. `<repo>/updates/` (desenvolvimento/testes).
- Manifesto ausente/corrompido é um estado tratado (`unavailable`/404) e nunca
  deve derrubar o backend. O frontend faz proxy de `/updates/` para o backend.
- Binários (`*.exe`, `*.apk`) não entram no Git. Manifestos, checksums e
  histórico podem ser versionados; o espelho embutido é atualizado pelo
  gerador do store.

### 1.1 Chaves de assinatura (fora do repositório)

| Material | Local esperado | Observação |
|---|---|---|
| Chave privada OTA/Desktop (ECDSA P-256) | `C:\GasFlowData\keys\ota-signing-private.pem` (host do operador) ou secret `GASFLOW_MANIFEST_SIGNING_KEY` | **Nunca** copiar para o repositório, imagem, log ou relatório. |
| Chave pública correspondente | `scripts/updates/trusted-keys.json`, `mobile/src/logic/manifestSignature.ts` e `desktop/src/main/updater.ts` | `key_id` atual: `ota-2027-1`. |
| Certificado de code signing Windows | Cofre/servidor de build; secrets `WINDOWS_CODESIGN_CERTIFICATE_BASE64` e `WINDOWS_CODESIGN_CERTIFICATE_PASSWORD` | Obrigatório para assinatura Authenticode válida. |
| Keystore Android de release | Coife/secret `ANDROID_KEYSTORE_BASE64` e senhas | Certificado oficial esperado `47:10:07:3C:B7:B4:...:D7:0C`; nunca gerar uma nova keystore para substituir a oficial. |

O gerador do store só aceita assinar com a chave privada cuja pública confere
com `trusted-keys.json`; a validação é fail-closed. O `build-windows` do
workflow falha antes de gerar se o secret `GASFLOW_MANIFEST_SIGNING_KEY` não
estiver configurado.

### 1.2 `key_id` e política de assinatura

- `key_id` atual: `ota-2027-1`.
- Desktop: o manifesto carrega `release.signature` (ECDSA P-256/SHA-256 sobre
  os bytes do instalador). O updater verifica com `DEFAULT_TRUSTED_KEYS`,
  valida tamanho, SHA-256, URL HTTPS e — antes de executar — valida
  **Authenticode** (`Get-AuthenticodeSignature` com `Status=Valid`) e
  publisher esperado.
- Mobile: manifesto `mobile/{stable,beta}.json` carrega `manifest_signature`.
  O app valida a assinatura com a chave pública embutida e é fail-closed para
  manifesto assinado com chave desconhecida/adulterado. `REQUIRE_MANIFEST_SIGNATURE`
  permanece `false` até o ciclo de teste em aparelho físico comprovar a chave;
  ainda assim, todo manifesto publicado pelo store 1.4.2 é assinado
  (`--require-signature` no gerador).

## 2. Segurança do bootstrap administrativo

- A senha inicial exposta (`gasflow1234`) está **comprometida** e foi
  rotacionada; ela não é mais aceita no SQLite local nem deve existir em
  nenhum ambiente. Nenhum segredo real é reproduzido neste documento.
- O bootstrap aplica a senha inicial **uma única vez** (marcador
  `SystemSettingModel` id `auth.bootstrap_admin_password_initialized`). Depois
  disso, trocas de senha são preservadas em reinícios/deploys e um segundo
  admin não é criado.
- O hash é bcrypt; o usuário nasce com `must_change_password=true`. O gate de
  troca obrigatória só é desligado em `ENVIRONMENT=test/testing`.
- Produção usa PostgreSQL com senha própria de 64 caracteres em
  `.env.production` (arquivo fora do Git). Nunca imprima `.env`,
  `.env.production`, `keystore.properties`, tokens ou chaves privadas.
- Rotação de senha administrativa: autenticar com a senha atual, trocar a
  senha pelo endpoint autenticado de alteração de senha (que zera
  `must_change_password`) e confirmar que login com a senha anterior retorna
  401. Não editar o banco manualmente salvo procedimento de recuperação
  aprovado. Não criar admin paralelo.
- Verificação mínima após subir o backend:
  - `GET /api/v1/system/health` → 200;
  - login com senha comprometida → 401;
  - login com senha atual → 200 com `must_change_password` conforme estado;
  - rota protegida antes da troca obrigatória → 403.

## 3. Pré-requisitos de produção

1. Domínio HTTPS próprio com certificado válido; o compartilhamento zrok
   (`*.shares.zrok.io`) é temporário e não deve ser tratado como domínio
   definitivo. Defina `GASFLOW_PUBLIC_BASE_URL` e atualize o `publicBaseUrl`
   do app antes de gerar novos manifestos.
2. `UPDATES_HOST_DIR` apontando para volume persistente e **backupado** do
   host; o container monta em `/app/updates:ro`.
3. Secrets/variáveis no GitHub Actions:
   - `GASFLOW_MANIFEST_SIGNING_KEY` (privada ECDSA P-256, sem `\n` perdido);
   - `GASFLOW_MANIFEST_KEY_ID` (`ota-2027-1` ou variável equivalente);
   - `WINDOWS_CODESIGN_CERTIFICATE_BASE64` / `..._PASSWORD` e
     `vars.REQUIRE_CODESIGN=true`;
   - `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`,
     `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`;
   - `UPDATES_DEPLOY_HOST`, `UPDATES_DEPLOY_USER`, `UPDATES_DEPLOY_SSH_KEY`,
     `UPDATES_DEPLOY_PATH`, `UPDATES_DEPLOY_PORT` (opcionais; sem eles o store
     fica como artefato da run para publicação manual).
4. Certificado Authenticode válido instalado no runner/servidor de build e
   subject/CN do publisher configurado. O valor padrão aceito pelo updater é
   `GasFlow` (ou `GASFLOW_WINDOWS_PUBLISHER`, lista separada por `;`). Ajuste
   `DEFAULT_EXPECTED_PUBLISHERS` em `desktop/src/main/updater.ts` se o
   certificado oficial usar outro subject/CN.
5. `ENVIRONMENT=production`, `METRICS_PUBLIC=false`, `METRICS_KEY` e
   `ALERTS_WEBHOOK_SECRET` definidos em `.env.production`.
6. Backup off-host verificado antes de qualquer deploy/migração
   (`scripts/home-server/data/pg_deploy_gate.py` / backups do Home Server).

## 4. Publicação de atualizações (atômica)

### 4.1 Gerar o store localmente

```powershell
# Desktop + Mobile 1.4.2 (ou versão corrente), com assinatura obrigatória
node scripts/updates/generate-updates-store.mjs `
  --desktop "dist-release/1.4.2-artifacts/GasFlow-Desktop-Setup-1.4.2.exe" `
  --mobile  "dist-release/1.4.2-artifacts/GasFlowDriver-1.4.2.apk" `
  --channel stable `
  --public-base-url "https://gasflow.exemplo.com" `
  --sign-key "C:\GasFlowData\keys\ota-signing-private.pem" `
  --key-id ota-2027-1 `
  --require-signature
```

Opções úteis: `--status draft` (não altera manifesto ativo), `--mandatory`,
`--rollout 0..100`, `--notes-file`, `--no-mirrors` (mobile não sobrescreve
espelho legado), `--mobile-only`/`--desktop-only` (release independente por
componente; o componente omitido mantém a versão já publicada),
`--allow-downgrade`/`--allow-republish` (somente rollback deliberado).
O gerador:

1. copia o artefato para arquivo temporário + rename e valida o SHA-256/tamanho;
2. assina o pacote Desktop e assina o manifesto mobile, validando a assinatura
   antes de publicar;
3. bloqueia downgrade e republicação divergente (mesma versão/versionCode com
   bytes diferentes);
4. arquiva manifestos anteriores em `releases/archive/<stamp>/`;
5. grava `versions.json`/`changelog.json`, depois `mobile/*.json` e, por
   último, `manifest.json` (temp+rename);
6. atualiza o espelho `backend/app/presentation/api/updates_store/`.

### 4.2 Validar antes de publicar no servidor

```bash
# Manifesto mobile: assinatura + coerência com version.json/anti-downgrade
node mobile/scripts/validate-manifest.mjs updates/mobile/stable.json \
  --current-version-code 0 \
  --public-key "C:\GasFlowData\keys\ota-signing-public.spki.b64" \
  --key-id ota-2027-1

# Conferir hashes reais
Get-FileHash updates/releases/stable/GasFlow-Desktop-Setup-1.4.2.exe -Algorithm SHA256
Get-FileHash updates/releases/stable/GasFlowDriver-1.4.2.apk -Algorithm SHA256
```

O `validate-manifest` do mobile deve ser executado também pelo CI (já está no
`mobile-release.yml`).

### 4.3 Publicar no servidor (lock + merge atômico)

Os workflows `release.yml` e `mobile-release.yml` usam
`scripts/updates/publish-store.mjs` no job `publish`. O script também pode ser
usado manualmente:

```bash
# Cópia local/volume montado
node scripts/updates/publish-store.mjs \
  --source updates \
  --target-dir /srv/gasflow/updates

# Servidor remoto via SSH/rsync
node scripts/updates/publish-store.mjs \
  --source updates \
  --ssh-target gasflow@host \
  --remote-dir /srv/gasflow/updates \
  --port 22 --identity ~/.ssh/id_ed25519
```

Garantias do publicador (importante quando Desktop e Mobile publicam em
paralelo):

- lock exclusivo no destino (`mkdir .publish.lock`, timeout e stale de 15 min);
- valida assinatura/chave de origem (fail-closed) e hashes antes de qualquer
  escrita;
- faz **merge por componente/canal** com o manifesto já publicado, sem
  sobrescrever o release mais novo do outro componente;
- bloqueia downgrade/republicação divergente;
- envia cada binário para nome temporário, confere `sha256sum`/tamanho no
  destino e só então renomeia;
- arquiva os manifestos anteriores em `releases/archive/<stamp>/`;
- grava `versions.json`/`changelog.json`, depois `mobile/*.json` e, por
  último, `manifest.json`, sempre temp+rename atômico.

> Nunca use `rsync` direto da pasta `updates/` em produção: isso quebra o
> merge entre componentes e pode trocar o manifesto antes do binário íntegro.

### 4.4 Publicar a imagem/backend

O store em produção é um volume; publicar um pacote não exige rebuild da
imagem (o backend lê `UPDATES_DIR`). Um novo build do backend/frontend só é
necessário quando o código mudou. Nesse caso:

```bash
# Sempre com backup verificado antes; ver checklist
docker compose -f docker-compose.prod.yml -f docker-compose.homeserver.yml \
  --env-file .env.production up -d --build
```

A imagem inclui o espelho embutido como fallback, mas o volume
`UPDATES_HOST_DIR` continua sendo a fonte operacional. O frontend/nginx expõe
`/updates/` via proxy para o backend.

### 4.5 Verificação pós-publicação

```bash
BASE="https://gasflow.exemplo.com"

curl -fsS "$BASE/api/v1/system/health"
curl -fsS "$BASE/api/v1/system/version"
curl -fsS "$BASE/api/v1/system/updates/check?component=desktop&channel=stable&current_version=1.4.1&platform=win32"
curl -fsS "$BASE/api/v1/system/updates/check?component=mobile&channel=stable&current_version=1.4.1&current_version_code=11"
curl -fsS "$BASE/updates/mobile/stable.json"
curl -fsS "$BASE/updates/releases/stable/GasFlowDriver-1.4.2.apk.sha256"
```

Compare o SHA-256 baixado do EXE/APK com o manifesto e o `.sha256`. Para o
mobile, o `validate-manifest` deve passar contra o arquivo servido. Confirme
que `/updates/` não retorna a SPA e que o path traversal
(`/updates/../.env`) responde 404.

## 5. Desktop — assinatura e bloqueios

- Em produção o instalador **precisa** de assinatura Authenticode válida
  (cadeia confiável reconhecida pelo Windows) e publisher compatível.
- O updater também valida a assinatura ECDSA do pacote no manifesto
  (`release.signature`). Sem a chave em `DEFAULT_TRUSTED_KEYS`, o estado é
  `signature_key_unknown` e a instalação é recusada.
- Sem certificado Authenticode, um build local/CI sai `NotSigned`. Nesse
  estado o release **não está aprovado para produção**: o instalador pode até
  ser baixado manualmente, mas o updater correto recusará executá-lo
  (`authenticode_invalid`). O workflow usa `vars.REQUIRE_CODESIGN=true` para
  falhar antes de publicar um EXE sem assinatura.
- Publisher esperado: `DEFAULT_EXPECTED_PUBLISHERS = ["GasFlow"]` (Subject ou
  CN do certificado; pode ser sobrescrito por `GASFLOW_WINDOWS_PUBLISHER`
  separado por `;`). Ajuste antes de emitir o certificado definitivo.
- Rollback: `rollbackToStable()` consulta `channel=stable&allow_downgrade=true`
  e só instala pacote com hash, assinatura ECDSA e Authenticode válidos. Não
  há rollback cego para binário não verificado.

## 6. Mobile — assinatura, versão e dispositivo físico

- `versionCode` é a autoridade e **sempre aumenta**; nunca republicar o mesmo
  `versionCode` com APK diferente. Downgrade automático é bloqueado.
- O APK de release deve ser assinado com a keystore oficial; o CI valida:
  `applicationId=com.gasflowdriver`, `versionName`, `versionCode` e SHA-256 do
  certificado (`4710073c...bd70c`). Não gere/substitua a chave Android.
- O manifesto mobile precisa de `manifest_signature` válido (ECDSA P-256) e
  coerência de URL/SHA-256/tamanho/versão com `manifest.json`.
- **Homologação física é obrigatória antes de liberar para a frota:** instalar
  a 1.4.2 sobre a 1.4.1 em aparelho Android real via ADB/instalador, conferir
  preservação de dados/sessão, atualização pelo app, recusa de manifesto
  adulterado, offline/cache, permissão de instalação e rollback planejado.
  Emulador/simulação não substitui aparelho físico. Sem aparelho conectado, o
  critério permanece `BLOQUEADO POR DEPENDÊNCIA EXTERNA`.
- `REQUIRE_MANIFEST_SIGNATURE` só deve virar `true` após um ciclo comprovado em
  aparelho real com a chave embutida; até lá permanece `false` (manifestos
  publicados pelo store já são assinados). Passo a passo em
  `mobile/docs/OTA-ASSINATURA-E-RELAY.md`.

## 7. Backup e recuperação

### 7.1 O que deve ser backupado

| Ativo | Onde | Frequência | Retenção sugerida |
|---|---|---|---|
| PostgreSQL de produção | volume `postgres_data` / dump `pg_dump -Fc` | diário + antes de deploy/migração | 7 diários, 4 semanais, 3 mensais off-host |
| Store de atualizações | `UPDATES_HOST_DIR` (manifestos + binários + archive) | após cada publicação + diário | manter todas as versões publicadas e snapshots |
| `.env.production` e segredos | cofre/gerenciador de senhas | a cada rotação | cópia offline cifrada |
| Keystore Android e chave OTA privada | cofre offline + backup cifrado | a cada geração/rotação | nunca em texto claro no servidor |
| Backups WhatsApp/SQLite | volumes `whatsapp_data`, `whatsapp_auth`, `backups_data` | diário | conforme política existente |

### 7.2 Procedimento de backup verificado

1. Confirmar o alvo e que o destino é off-host/filesystem diferente
   (`verify_backup_restore.sh`, `pg_deploy_gate.py`, `backup-official.ps1`).
2. Gerar dump PostgreSQL custom (`pg_dump --format=custom --no-owner --no-acl`)
   sem senha em argv; copiar para o host e registrar tamanho + SHA-256.
3. Validar header `PGDMP`, restaurar em banco isolado (`pg_restore
   --exit-on-error`), conferir `alembic_version`, número de tabelas e
   contagens principais.
4. Copiar o store (`updates/`) preservando permissões; validar JSONs e
   SHA-256 dos binários listados no manifesto; copiar para destino
   independente.
5. Exportar heartbeat Prometheus **somente após** a validação:
   `scripts/operations/export-backup-heartbeat.sh <dir-textfile> success`.
   Em falha, exportar `failure` (preserva o último sucesso) e abrir incidente.

### 7.3 Restauração

- **PostgreSQL:** restaurar o dump validado em banco isolado primeiro; só
  promover após conferir schema/versão/contagens. Com o stack parado, restaurar
  no volume de produção conforme `docs/operations/RUNBOOK.md` e subir o backend
  com `alembic current` igual ao head esperado. Nunca rodar `down`/`upgrade`
  destrutivo sem backup verificado.
- **Store:** restaurar o snapshot de `releases/archive/<stamp>/` (manifestos,
  `versions.json`, `changelog.json`, `mobile/*.json`) mantendo os binários
  correspondentes. Como o público pode ter baixado um release, não apague os
  binários antigos; para retirar uma versão problemática do ar, publique um
  rollout 0%/novo release ou use rollback deliberado documentado.
- **Configuração:** restaurar `.env.production` do cofre; nunca versionar.

RPO/RTO alvo (a validar com o proprietário): RPO ≤ 24 h para banco, RPO 0
para chaves/keystore (cofre); RTO ≤ 4 h para banco e ≤ 1 h para store.

## 8. Monitoramento e alertas

Métricas do backend em `/metrics` (Bearer `METRICS_KEY` em produção):

- `gasflow_http_requests_total`, `gasflow_http_request_duration_seconds`;
- `gasflow_updates_store_available` (1 = manifesto legível);
- `gasflow_updates_store_releases` (quantidade de releases publicadas);
- `gasflow_updates_store_last_modified_timestamp_seconds` (mtime do
  `manifest.json`).

Alertas em `monitoring/rules.yml` (avaliados pelo Prometheus e enviados ao
Alertmanager → webhook do backend):

| Alerta | Condição | Severidade |
|---|---|---|
| `BackendDown` | `up{job="gasflow-backend"} == 0` por 1 min | critical |
| `UpdatesStoreUnavailable` | `gasflow_updates_store_available == 0` por 5 min | warning |
| `UpdatesStoreNoReleases` | store disponível e `releases == 0` por 15 min | warning |
| `UpdatesStoreStale` | manifesto sem alteração há > 45 dias | warning |
| `BackupStale` | `time() - gasflow_backup_last_success_timestamp_seconds > 2 dias` | critical |
| `BackupVolumeSpaceLow` | volume com < 10% livre por 15 min | critical |

`BackupStale` e `BackupVolumeSpaceLow` dependem de métricas do host
(`node_exporter` com `--collector.textfile.directory`) e do heartbeat exportado
pelo script da seção 7.2. O `prometheus.yml` de produção atual não inclui job
`node`; para ativar esses dois alertas, inclua o `node-exporter` no scrape
(como em `monitoring/prometheus.lab.yml`) e monte o diretório de textfile.
Enquanto isso, eles ficam preparados e sem série (não geram falso positivo).

Verificação manual:

```bash
curl -fsS -H "Authorization: Bearer $METRICS_KEY" http://127.0.0.1:8000/metrics \
  | grep -E "gasflow_updates_store_|gasflow_http_requests_total"
```

Para validar a sintaxe das regras localmente sem subir a stack:
`docker run --rm --entrypoint promtool -v "$PWD/monitoring:/etc/prometheus:ro" \
  prom/prometheus:v2.54.1 check rules /etc/prometheus/rules.yml`.

## 9. Rollback de release

- **Desktop:** pacotes publicados são imutáveis. Rollback = publicar a versão
  anterior com `--allow-downgrade` (ou novo número de versão com o código
  anterior) e/ou solicitar `rollbackToStable` no cliente (canal stable,
  `allow_downgrade=true`). O updater continua exigindo SHA-256, assinatura
  ECDSA e Authenticode válidos.
- **Mobile:** não há downgrade automático; rollback = novo release com
  `versionCode` maior contendo o código anterior, assinado com a mesma
  keystore oficial e manifesto assinado.
- **Store:** restaurar snapshot de `releases/archive/<stamp>/` é possível,
  mas clientes que já baixaram o manifesto novo podem ter cache; para reverter
  de forma limpa publique um novo manifesto/versão. O publicador bloqueia
  downgrade/republicação divergente salvo flags explícitas.
- **Imagem/backend:** `git`/tag anterior + rebuild da imagem + compose; banco só
  volta por restauração de dump verificado (migrations são aditivas, mas não
  assuma downgrade automático).

## 10. Dependências externas e limites conhecidos

- **Certificado Authenticode:** ausente neste host e nos secrets atuais; sem
  ele o Desktop 1.4.2 não pode ser assinado nem a atualização automática
  aprovada. Estado: `BLOQUEADO POR DEPENDÊNCIA EXTERNA`.
- **Aparelho Android físico:** homologação de instalação/atualização real exige
  dispositivo conectado; sem ele, `BLOQUEADO POR DEPENDÊNCIA EXTERNA`.
- **Domínio HTTPS próprio:** o ambiente atual usa compartilhamento zrok
  temporário; DNS/certificado próprios exigem decisão/infra externa.
- **Secrets de CI e deploy:** `GASFLOW_MANIFEST_SIGNING_KEY`, certificado
  Windows, `UPDATES_DEPLOY_*` e secrets Android precisam ser cadastrados no
  GitHub antes de tags de release; sem eles o pipeline falha de forma
  explícita (fail-closed).
- **Deploy em produção:** subir imagens/alterar credenciais do stack
  `gasflow-home-server` exige autorização explícita; este runbook não executa
  nada por conta própria.
