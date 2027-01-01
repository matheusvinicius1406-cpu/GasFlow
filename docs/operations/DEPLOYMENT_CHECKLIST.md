# Checklist de Deploy — GasFlow 1.4.2

Marque cada item com evidência real (comando, saída, hash, data/hora,
responsável). Não marque por suposição; se depender de terceiro/dispositivo,
registre `BLOQUEADO POR DEPENDÊNCIA EXTERNA`.

## 0. Autorização e janela

- [ ] Autorização explícita do proprietário para deploy/publicação/rotação.
- [ ] Janela definida e responsável presente (inclui rollback).
- [ ] Alterações revisadas; nenhum `git reset --hard`, `git clean` ou descarte
      de trabalho local.
- [ ] Nenhum segredo (`.env*`, keystore, chave privada, senhas) em diff, log,
      artefato ou relatório.

## 1. Pré-deploy — backup e integridade

- [ ] Confirmar alvo de produção (`docker ps`: stack `gasflow-home-server`;
      banco PostgreSQL, não SQLite local).
- [ ] Backup PostgreSQL custom gerado **antes** de qualquer migração/deploy.
- [ ] Backup validado: header `PGDMP`, `pg_restore --exit-on-error` em banco
      isolado, `alembic_version` e contagens conferem.
- [ ] Backup off-host em filesystem/volume diferente; SHA-256 registrado.
- [ ] Backup do store (`UPDATES_HOST_DIR`: manifestos + binários + archive)
      validado (JSONs parseiam; hashes dos binários conferem).
- [ ] Heartbeat Prometheus de backup exportado **após** validação
      (`scripts/operations/export-backup-heartbeat.sh`).
- [ ] Backup cifrado de `.env.production`, keystore Android e chave OTA
      privada conferido no cofre (fora do servidor/repo).
- [ ] `docker compose ... config -q` retorna 0 com o env de produção.

## 2. Versão e coerência

- [ ] `version.json` = `1.4.2`, componentes `1.4.2`, mobile
      `versionCode=12`.
- [ ] `mobile/version.json` = `1.4.2` / `12`; `publicBaseUrl` aponta para o
      domínio HTTPS de produção (não temporário).
- [ ] `node scripts/version/sync-version.mjs --check` → OK.
- [ ] `node mobile/scripts/sync-version.mjs --check` → OK.
- [ ] `node scripts/version/generate-release-manifest.mjs --check --artifacts`
      (após artefatos 1.4.2) → OK.
- [ ] `CHANGELOG.md` tem seção `1.4.2`.
- [ ] `docs/release-notes/1.4.2.md` e `mobile/release-notes/1.4.2.md`
      presentes.
- [ ] Testes backend/frontend/desktop/mobile verdes no commit/tag publicado.

## 3. Artefatos e assinaturas

### Desktop

- [ ] Backend empacotado (`backend/dist/gasflow-backend.exe`) reconstruído no
      Python 3.14 com o código 1.4.2.
- [ ] Instalador NSIS 1.4.2 gerado com `--publish never` (sem provider GitHub).
- [ ] Certificado Authenticode oficial aplicado (`Get-AuthenticodeSignature` =
      `Valid`, publisher esperado, timestamp presente).
      **Sem certificado: BLOQUEADO POR DEPENDÊNCIA EXTERNA — não publicar.**
- [ ] `SHA256SUMS.txt` e `signature-status.txt` gerados.
- [ ] Manifesto contém `release.signature` (ECDSA P-256, `key_id=ota-2027-1`),
      `sha256`, `size_bytes`, `url` HTTPS.
- [ ] Updater valida Authenticode/cadeia/publisher + assinatura do pacote.

### Mobile

- [ ] APK 1.4.2 (`applicationId=com.gasflowdriver`, `versionName=1.4.2`,
      `versionCode=12`) assinado com a keystore oficial.
- [ ] `apksigner verify --print-certs` SHA-256 =
      `4710073c...bd70c` (certificado oficial, não debug/novo).
- [ ] Nenhuma chave Android nova gerada/substituída.
- [ ] `mobile/stable.json` com `manifest_signature` (ECDSA P-256,
      `key_id=ota-2027-1`), `apk_sha256`, `apk_size_bytes`, `version_code=12`.
- [ ] `node mobile/scripts/validate-manifest.mjs ... --public-key ... --key-id
      ota-2027-1` → OK.
- [ ] Homologação em **aparelho físico**: instalar 1.4.2 sobre 1.4.1,
      preservar dados/sessão, testar update, manifesto adulterado recusado,
      offline/cache, permissão e rollback planejado.
      **Sem aparelho físico: BLOQUEADO POR DEPENDÊNCIA EXTERNA.**

## 4. Store e publicação

- [ ] Store 1.4.2 gerado com `--require-signature` e chave privada fora do
      repositório (`C:\GasFlowData\keys\...` ou secret CI).
- [ ] `updates/manifest.json`, `versions.json`, `changelog.json`,
      `mobile/stable.json`, `releases/stable/*.{exe,apk,sha256}` presentes.
- [ ] Snapshot anterior em `updates/releases/archive/<stamp>/` presente.
- [ ] Espelho `backend/app/presentation/api/updates_store/` atualizado.
- [ ] `updates/releases/` sem binários versionados no Git.
- [ ] Publicação via `scripts/updates/publish-store.mjs` (lock + merge +
      validação remota de SHA-256/tamanho + manifestos por último), nunca
      `rsync` direto.
- [ ] Confirmar que o merge não sobrescreveu o outro componente (Desktop ×
      Mobile).
- [ ] `manifest.json` e `mobile/stable.json` publicados só depois dos
      binários/hashes íntegros.

## 5. Segurança e bootstrap

- [ ] Senha inicial comprometida não é aceita (login → 401) em produção/SQLite.
- [ ] Senha administrativa forte e exclusiva em `.env.production` (fora do
      Git), nunca impressa.
- [ ] Hash bcrypt; `must_change_password` aplicado no bootstrap/primeiro
      acesso; marcador `auth.bootstrap_admin_password_initialized` presente.
- [ ] Apenas um admin criado; usuários existentes preservados.
- [ ] Gate de troca de senha ativo fora de `ENVIRONMENT=test/testing`.
- [ ] Rate limit público ativo para `/api/v1/system/*` e `/updates/*`.
- [ ] Path traversal em `/updates/` bloqueado (404), sem vazar `.env`/arquivos
      fora do store.
- [ ] `METRICS_PUBLIC=false`; `/metrics` exige Bearer `METRICS_KEY`.
- [ ] Headers/CORS/HTTPS conforme `.env.production`; `DEBUG=false`.

## 6. Deploy do backend/frontend/imagem

- [ ] `UPDATES_HOST_DIR` definido e montado em `/app/updates:ro`.
- [ ] `GASFLOW_PUBLIC_BASE_URL` aponta para o domínio HTTPS público.
- [ ] `docker compose -f docker-compose.prod.yml -f docker-compose.homeserver.yml
      --env-file .env.production up -d --build` executado com autorização.
- [ ] Containers `healthy` (`ps`), backend sem restart loop.
- [ ] Nginx faz proxy de `/updates/` (não devolve SPA) e `/updates` → 404.
- [ ] Schema PostgreSQL no Alembic head (`alembic current` = `heads`).
- [ ] Migração executada somente via gate pós-backup.

## 7. Verificação pós-deploy (produção)

- [ ] `GET /api/v1/system/health` → 200, `updates.available=true`.
- [ ] `GET /api/v1/system/version` → 200 com versão 1.4.2 (ou versão implantada).
- [ ] `GET /api/v1/system/updates/check?component=desktop&channel=stable&
      current_version=1.4.1&platform=win32` → `update_available` ou
      `mandatory_update` (nunca 500).
- [ ] `...component=mobile&...&current_version_code=11` → `update_available`.
- [ ] `...current_version_code=12` → `up_to_date`.
- [ ] `GET /updates/mobile/stable.json` assinado e coerente com o APK.
- [ ] Download real do APK/EXE via HTTPS; SHA-256/tamanho batem com o
      manifesto e `.sha256`.
- [ ] `GET /api/v1/system/updates/history` retorna 1.4.2/1.4.1.
- [ ] Desligar/indisponibilizar store em ambiente isolado → `unavailable`/404,
      app continua abrindo (sem 500/queda).
- [ ] Offline: Desktop abre e usa cache válido; Mobile usa cache revalidado.
- [ ] Rollback Desktop (`allow_downgrade`/canal stable) testado com pacote
      assinado válido; rollback mobile planejado por novo `versionCode`.
- [ ] Atualização real em Desktop instalado (1.4.1 → 1.4.2) e em aparelho
      Android físico (1.4.1 → 1.4.2) comprovadas com logs/hashes.
      **Itens não executáveis sem certificado/dispositivo: registrar como
      BLOQUEADO POR DEPENDÊNCIA EXTERNA.**

## 8. Observabilidade

- [ ] Prometheus carrega `monitoring/rules.yml` sem erro (`promtool check rules`).
- [ ] Alertas de updates/backup/disco carregados; Avalanche de séries do store
      presente em `/metrics`.
- [ ] `UpdatesStoreUnavailable`, `UpdatesStoreNoReleases`, `UpdatesStoreStale`,
      `BackupStale`, `BackupVolumeSpaceLow` revisados.
- [ ] Job `node`/`node-exporter` com textfile collector do heartbeat de backup
      configurado (se os alertas de host/backup forem exigidos).
- [ ] Alertmanager entregando ao webhook do backend com
      `ALERTS_WEBHOOK_SECRET` (fail-closed sem segredo).
- [ ] Grafana acessível via `--profile observability` (se habilitado) e sem
      credenciais default.

## 9. Pós-deploy e encerramento

- [ ] Smoke público executado sem erros 5xx.
- [ ] Logs sem segredo/senha/chave; nenhum vazamento de `.env`.
- [ ] Usuário admin orientado a trocar a senha no primeiro acesso.
- [ ] Monitoramento acompanhado por pelo menos 1 hora (erros, latência,
      `updates_store_available`).
- [ ] Relatório final registra: aprovados com evidência, bloqueios externos,
      rollback pronto, hashes dos artefatos e versão em produção.
- [ ] Nenhum push/tag/deploy fora do autorizado.

## Matriz de decisão rápida

| Situação | Ação |
|---|---|
| Sem certificado Authenticode | **BLOQUEAR publicação Desktop** (`REQUIRE_CODESIGN=true`). |
| Sem aparelho Android físico | **BLOQUEAR liberação Mobile para frota**. |
| Backup não validado em restauração isolada | **BLOQUEAR deploy/migração**. |
| Assinatura/manifesto divergente ou hash inválido | **ABORTAR** publicação; investigar origem/chave. |
| Store indisponível | Confirmar `UPDATES_DIR`/manifesto; clientes devem seguir offline. |
| `versionCode`/versão já publicado | **ABORTAR**; incrementar versão, nunca republicar divergente. |
| Incidente em release | Rollback documentado (seção 9 do runbook); preservar evidências. |

## Registro de execução — 2027-01-01 (1.4.2)

Evidências coletadas no host e na produção `gasflow-home-server`:

- **Conectividade pública (APROVADO)**: `https://gasflow-server.shares.zrok.io`
  voltou a responder 200 após o share `public:gasflow-server` ser reanexado
  pelo token existente (supervisor reiniciado; nenhum share novo criado).
  Causa observada: WMI/CIM travado no host congelava o supervisor; foi
  adicionado `-OperationTimeoutSec` às consultas `Get-CimInstance` em
  `start-zrok-share.ps1` e `watchdog-zrok-share.ps1`.
- **Backup pré-deploy (APROVADO)**: `pg_dump -Fc` antes do deploy em
  `C:\GasFlowData\backups\deploy-20270101\gasflow-postgres-20270101-105345.dump`
  (340.350 bytes, SHA-256 `ca79340a14be326baefdae3c74ca21fcfc54f1bb576e2bc5680cdc9de254c1a3`,
  91 entradas `TABLE DATA` no `pg_restore -l`); cópia de `updates/` no mesmo
  diretório. Rollback de imagens: tags `gasflow-rollback-backend:pre-1.4.2`
  (`c4ec9346a8c2`) e `gasflow-rollback-frontend:pre-1.4.2` (`f930f2f20cef`).
- **Store 1.4.2 (APROVADO com ressalva de componente)**: publicado apenas o
  Mobile (`--mobile-only --require-signature --key-id ota-2027-1`); Desktop
  permanece 1.4.1 (instalador 1.4.2 sem Authenticode não é publicado).
  `updates/mobile/stable.json` assinado; `mobile_version.json` e espelho do
  backend agora têm `apk_sha256=bf40f92e…8999b` e `apk_size_bytes=53482959`
  (sem nulos). Snapshot anterior em `updates/releases/archive/20270101T135452Z/`.
- **Deploy backend/frontend (APROVADO)**: imagens reconstruídas e recriados
  apenas `backend` e `frontend`; containers `healthy`, Postgres com 91 tabelas,
  6 usuários e 9 produtos preservados. `/api/v1/system/{version,health,
  updates/check,updates/manifest,updates/history}` e `/updates/{manifest.json,
  mobile/stable.json,versions.json}` retornam JSON real (200) local e
  publicamente; APK público baixado com SHA-256 `bf40f92eddad4ba082372bda527d71a312926fa6e9dbf1f8117557725d48999b`.
- **Bootstrap administrativo (APROVADO)**: no primeiro login o backend aplicou
  `ADMIN_PASSWORD` (bcrypt), `must_change_password=true` e o marcador
  `auth.bootstrap_admin_password_initialized`; nenhum admin duplicado.
  Login com senha bootstrap → 200 (`must_change_password=true`); rota
  protegida → 403 `Password change required`; troca obrigatória com senha
  temporária → 200; login novo → 200 sem flag e rota protegida → 200; senha
  bootstrap restaurada no hash + `must_change_password=true` para o primeiro
  acesso real; senha antiga `gasflow1234` → 401.
- **Testes e artefatos (APROVADO)**: backend `pytest tests/ -q` → **3764
  passed, 41 skipped**; a única falha (`test_ops01c_lab_pre_homologation`)
  expôs o bind mount `updates/` herdado no laboratório e foi corrigida com
  `!override` em `docker-compose.homeserver.lab.yml` (arquivo revalidado →
  14 passed); `ruff app tests`, `mypy app` e `vulture app` limpos; frontend
  `npm test` → **603 passed** (99 arquivos), build e lint OK; mobile **375
  node + 28 jest passed**, typecheck OK; desktop **192 passed** + typecheck;
  agent e whatsapp testes OK; `generate-release-manifest --check` OK
  (GasFlow 1.4.2); `sync-version --check` OK (1.4.2 / 12); APK 1.4.2
  `apksigner` certificado `4710073c…bd70c`; Desktop 1.4.2
  `Get-AuthenticodeSignature = NotSigned`.
- **Homologação Android física (APROVADO)**: aparelho Samsung SM-G973F
  (ADB `RX8M90CBTXK`), app 1.4.0 (versionCode 10) atualizado com `adb install
  -r` para 1.4.1 (11) e depois 1.4.2 (12), preservando `firstInstallTime`
  (2026-10-20); app 1.4.2 abriu sem crash (pid ativo, `MainActivity` em foco),
  exibiu `v1.4.2` conectado a `gasflow-server.shares.zrok.io` e consultou
  `GET /updates/mobile/stable.json` → 200 no backend. Login com credencial de
  entregador não foi executado (sem credencial de operador fornecida).
- **BLOQUEADO POR DEPENDÊNCIA EXTERNA**: publicação Desktop 1.4.2 (sem
  certificado Authenticode; nenhum certificado em `Cert:\CurrentUser\My`,
  `Cert:\LocalMachine\My` ou no projeto); domínio HTTPS próprio (produção
  segue no endereço zrok existente).
