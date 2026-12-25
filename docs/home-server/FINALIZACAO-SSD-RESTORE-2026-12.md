# GasFlow — Finalização operacional, SSD externo e restore (2026-12-25)

- **Data:** 2026-12-25 (America/Belém, UTC-3)
- **Escopo:** backup oficial, réplica no SSD, teste de restauração, ACL de segredos,
  TLS do GasFlow Server no Windows, tarefas de backup e bloqueios remanescentes.
- **Produção:** nenhum deploy, restart, migração de banco, remoção de tarefa ou
  alteração de Zrok/Caddy/rede foi executado. Apenas leitura e smoke.

## 1. SSD externo — identificação física (fonte: Windows)

| Campo | Valor observado |
|---|---|
| Disco | `Disk 1` — `Mass Storage Device`, `BusType=USB`, `PartitionStyle=GPT`, `Healthy`, `Online`, `IsSystem=False`, `IsBoot=False` |
| Serial físico | `116AC2101219` |
| Capacidade | `120.034.122.752` bytes (~111,8 GiB) |
| Volume | `Z:` — rótulo `GASFLOW-BACKUP`, `NTFS`, `Healthy` |
| GUID do volume (`UniqueId`) | `\\?\Volume{27b24345-6346-4af5-99c2-1a60916597ea}\` |
| Espaço livre (25/12 13:04 UTC-3) | `118.811.516.928` bytes |
| Disco do Windows (não tocado) | `Disk 0` — `TOSHIBA MQ04ABF100`, serial `6142P49HT`, `IsSystem=True`, `IsBoot=True` |

Observações de identidade:

- O serial `116AC2101219` é o mesmo já citado em `BACKUP_SSD.md`, mas o GUID do
  volume mudou em relação ao valor histórico `0a2a0bd7-a43f-4010-8908-4bfb0cafc5b5`.
  A documentação antiga registrava esse disco como reprovado/substituído; a
  identidade real obtida agora do Windows é a fonte da verdade para este volume.
- Foi gravada identidade host-only em
  `C:\ProgramData\GasFlow\backup-ssd.identity.json` (serial + GUID + rótulo +
  filesystem + raiz + `supersedes_volume_guid`). O marcador `.gasflow-ssd-id`
  na raiz do SSD confere com `C:\ProgramData\GasFlow\ssd-id`.
- Nenhum disco foi formatado, inicializado, particionado ou redimensionado.
  Nenhum arquivo preexistente do SSD foi alterado.

## 2. Backup oficial local (novo)

- Script corrigido: `deploy/home-server/backup-official.ps1`.
  - Descobre os containers por label do Compose (`gasflow-home-server`), sem nome fixo.
  - PostgreSQL: `pg_dump -Fc -Z 9` + `pg_restore --list`; confere container saudável,
    database/usuário do container, versão e `alembic_version`.
  - WhatsApp: `VACUUM INTO` via `node:sqlite` + `PRAGMA quick_check` (não copia
    `app.db`/`-wal`/`-shm` soltos); empacota `baileys_auth`/`uploads` somente se
    existirem; exclui `wwebjs_auth` e `export`.
  - Config não secreta (`docker-compose.prod.yml`, `docker-compose.homeserver.yml`,
    `docker-compose.home-server.yml`, `Caddyfile`) e certificado **público** da CA.
  - `manifest.json`, `SHA256SUMS`, `MANIFEST.sha256`, `STATUS` e histórico
    append-only `C:\ProgramData\GasFlow\backup-status.jsonl`.
  - Lock por PID com stale recovery e liberação em `try/finally`; timeouts;
    falha registra `STATUS=FALHOU` e preserva o diretório parcial.
  - Exclusões declaradas no manifesto: `.env*`/segredos, chaves privadas do Caddy,
    `wwebjs_auth`, `export`, `node_modules`/caches, Redis.
- Execução manual de 2026-12-25 13:02:11 UTC-3:
  - Bundle: `C:\GasFlowBackups\official\20261225-130211`
  - `STATUS=COMPLETO`, `LOCAL=OK`, exit 0.
  - `manifest.json` SHA-256 `e0a2c2790ac7110a7e1a26cd358b3eda12bcb8207031ac62837dd3c02970b05e`.
  - `postgres/postgres.dump` (314.524 B) SHA-256 `5222d5431cb47b6f32c142de1dac2ccf76bbd45c1adceaaa4d490c76ac67ca72`.
  - `whatsapp/app.db` (114.688 B) SHA-256 `72ad0a8960c1e04ddb22b486b5b423942b83b64736564e8356d783592b5ee025`;
    `PRAGMA quick_check=ok`; 13 tabelas; `baileys_auth` vazio (`baileys_empty=true`).
  - `SHA256SUMS` confere todos os arquivos (`sha256sum -c`: 11 OK).
  - `manifest.json` registra commit `40ad97bdcc5d3eee1b9fe35c9496ecd171893e01`,
    PostgreSQL 16.15, database `gasflow_lab`, `alembic=c4d5e6f7a8b9`, imagens dos
    containers e exclusões.
- Registro de execuções (`C:\ProgramData\GasFlow\backup-status.jsonl`):
  duas tentativas anteriores de 13:00/13:01 falharam por bugs corrigidos no próprio
  script (`Start-Process` sem handle/quoting); os diretórios parciais foram
  preservados com `STATUS=FALHOU`, e a terceira execução ficou `COMPLETO`.

## 3. Réplica no SSD — gate de cifragem

- `deploy/home-server/sync-official-ssd.ps1` foi reescrito: identifica o disco por
  serial + GUID + rótulo + filesystem + marcador, retorna exit não zero para SSD
  ausente/identidade divergente/espaço insuficiente, copia para diretório temporário,
  valida SHA-256 no destino e nunca apaga/sobrescreve bundles existentes.
- **Gate parou a cópia do bundle novo**:
  - `Get-BitLockerVolume`: `C:` e `Z:` — `VolumeStatus=FullyDecrypted`,
    `ProtectionStatus=Off`, `EncryptionMethod=None`.
  - Nenhuma chave pública GPG de backup existe no host (`gpg --list-keys` vazio);
    nenhum `GASFLOW_BACKUP_GPG_RECIPIENT` configurado.
  - O bundle novo tem `encryption.enabled=false`.
  - Resultado real do script: `SSD_IDENTITY=OK ... drive=Z:` →
    `SSD_STATE=ENCRYPTION_REQUIRED` (exit 6), sem gravar dados sensíveis em texto
    claro na mídia removível.
- O SSD já contém bundles históricos em texto claro (inclusive
  `20261224-132146`); nenhum foi apagado ou sobrescrito.
- **Pendência do proprietário `[!]`:** definir e guardar a credencial de cifragem
  (habilitar BitLocker no SSD com recovery key armazenada fora de arquivo
  desprotegido, ou chave pública GPG de backup). Sem isso, o bundle novo não pode
  ser replicado ao SSD conforme a política de segurança.

## 4. Teste de restauração a partir do SSD (executado)

Artefato testado: `Z:\GasFlowBackups\official\20261224-132146` (último bundle
presente no SSD, formato legado). Hashes conferidos diretamente no SSD:
`postgres.dump=38f64648f866a540b2d9d66ede35d0ed5e2beda4c30cc3727f5b35e75f9a0445`,
`postgres.restore-list.txt=53daf2cf7252a011311c27ddbc0c11552f040c8649d520a5c5cdbf0f5625da07`,
`whatsapp.tgz=8292793594d43560392116f1f00e407dec5f58ced7fcd182d710ec90e91b0d9a`.
Observação: o `SHA256SUMS` legado grava caminhos absolutos com CRLF e não é
portável via `sha256sum -c`; o verificador foi ajustado para basear pelo
`manifest.json`/linhas relativas.

- **PostgreSQL isolado:** `postgres:16-alpine`, container descartável
  `gasflow-restore-test-20261225`, `--network none`, `--tmpfs /var/lib/postgresql/data`,
  sem porta publicada e sem volumes de produção. `pg_restore --no-owner
  --no-privileges --exit-on-error` a partir do dump lido do SSD:
  - exit 0; `pg_restore` 2 s; ciclo total do ensaio 17 s.
  - 86 tabelas públicas, 381 índices, 671 constraints.
  - `alembic_version = c4d5e6f7a8b9` (igual à produção e ao head).
  - Contagens: `auth_tenants=4`, `auth_users=6`, `products=6`, `orders=5`,
    `order_items=5`, `inventory=4` — iguais às da produção consultadas em leitura.
  - Container temporário removido; nenhum volume/container de produção tocado.
- **WhatsApp:** `whatsapp.tgz` extraído em diretório temporário fora do repositório;
  `PRAGMA quick_check=ok`; 13 tabelas; `lists=10`. O arquivo legado contém
  `data/app.db` copiado de forma não consistente (`app.db-wal` vazio e `app.db-shm`
  presente); por isso o novo backup passou a usar `VACUUM INTO`.
- **Bundle novo local (formato v2) também testado:** restore isolado exit 0 em 1 s,
  86 tabelas, head `c4d5e6f7a8b9`, mesmas contagens; `whatsapp/app.db` do snapshot
  `VACUUM INTO` com `quick_check=ok` (13 tabelas); `docker compose config --quiet`
  com `--env-file .env.production` → exit 0.
- **RTO:** medido apenas o ensaio isolado (`pg_restore` 1–2 s; ciclo 17 s incluindo
  subida do Postgres e cópia). RTO de desastre completo continua não homologado.
- **Critério de aceite do SSD:** o bundle legado no SSD passou em hash + restore
  PostgreSQL + SQLite. O bundle novo **não** foi copiado ao SSD (gate de cifragem),
  portanto a cópia externa do backup atual permanece pendente.

## 5. Verificação, sincronização e testes de script

- `verify-official-backup.ps1` reescrito para o formato v2 (manifesto, `SHA256SUMS`,
  `MANIFEST.sha256`, `STATUS`, `quick_check`) com compatibilidade para bundles
  legados; reporta `INVALID`, `STALE`, `DEGRADED_NEWER_INCOMPLETE`, `NO_VALID_BUNDLE`.
  Execução real: `LATEST_VALID_BUNDLE=C:\GasFlowBackups\official\20261225-130211`,
  `SHA256_VERIFIED=OK`, `STATUS=OK`, exit 0.
- Testes automatizados `deploy/home-server/tests/test-official-backup-ps.ps1`:
  **12 passed / 0 failed** — bundle v2 válido, antigo (`STALE`), bundle mais novo
  incompleto, hash divergente, identidade ausente, volume ausente, serial divergente,
  `ENCRYPTION_REQUIRED`, `UP_TO_DATE`, lock ativo, lock órfão + `FALHOU`, histórico.
- `consolidate-backup-tasks.ps1` em dry-run: `DRY_RUN=NO_CHANGES tasks_to_disable=2`;
  **nenhuma tarefa foi alterada**. Como a réplica externa do backup novo não foi
  concluída (gate de cifragem), a desabilitação das tarefas legadas permanece
  aguardando essa comprovação/autorização.

## 6. Proteção do `.env.production` em `env-backups`

- Arquivo: `C:\GasFlowBackups\env-backups\.env.production.20261221-154449.bak`
  (6.074 B; nunca lido nem impresso). SHA-256 do arquivo:
  `F34D1BEC38E28B323DD374E393AFD9EC7F3268C9464233AD0853D48B88C2710A`.
- ACL anterior salva para rollback em
  `C:\ProgramData\GasFlow\acl-backups\env-backups-acl-20261225-131655.txt`
  (SDDL do diretório e do arquivo).
- ACL atual: somente `SYSTEM`, `Administradores` e `marcos-gas\marcos gas` com
  FullControl; `Usuários` e `Usuários autenticados` removidos. Leitura validada
  pelo usuário atual; hash conferido.
- O conteúdo continua em texto claro; não foi apagado. Requer a mesma decisão de
  cifragem/recovery key do proprietário para proteção em repouso.

## 7. TLS do GasFlow Server no Windows

- Caddy (container `gasflow-caddy`): CA raiz `CN=Caddy Local Authority - 2026 ECC Root`,
  válida de 2026-12-19 a 2036-10-27, SHA-256 do certificado público
  `de7c99ab65573ca3f602bc87a72fa609ec6fc610a8b732bb6a33b95a0245b9ae`,
  fingerprint `09:D2:E6:D1:41:4D:DE:0E:C4:91:EF:D5:88:C3:85:28:86:33:0D:2A:4D:71:49:F3:1D:B9:B0:58:6E:FF:A4:98`.
- Certificado do servidor para `gasflow.home`: `DNS:gasflow.home`, emitido por
  `CN=Caddy Local Authority - ECC Intermediate`; validade curta de 12 h
  (`notAfter=Dec 26 01:22:45 2026 GMT`), renovado pelo Caddy.
- CA pública exportada para `C:\Users\mathe\AppData\Local\GasFlow\caddy-root-ca.crt`;
  já estava presente em `Cert:\CurrentUser\Root` com thumbprint
  `FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C` (`STORE_ACTION=NONE`). Registro e
  rollback em `C:\ProgramData\GasFlow\tls-ca-install.json`
  (`Remove-Item -LiteralPath Cert:\CurrentUser\Root\FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C`).
- `GASFLOW_SERVER_CA_PATH` gravado em `HKCU:\Environment` apontando para a CA pública.
- Validação estrita (sem desligar verificação):
  - `Invoke-WebRequest https://gasflow.home/health` → 200
    `{"status":"healthy",...}`; `/ready` → 200
    `{"status":"ready","checks":{"database":"ok","redis":"ok","whatsapp":"ok"},...}`.
  - Node `https` com `ca` da CA e `rejectUnauthorized:true` → `/health` 200 e `/ready` 200.
  - `server-app/dist/main/probe.js` real: `probeStatus` `ok=true,status=200` e
    `probeReady` `ok=true,status=200`.
  - `curl.exe` schannel: 200 com `--ssl-no-revoke` (`VERIFY=0`); sem essa opção
    falha em `CRYPT_E_NO_REVOCATION_CHECK` porque a CA interna não publica CRL/OCSP.
    Não foi usado bypass de validação de certificado/hostname.
- `gasflow.home` resolve para `127.0.0.1` via entrada pré-existente em
  `C:\Windows\System32\drivers\etc\hosts`; nenhum DNS/firewall/roteador foi alterado.
- Zrok público preservado (HTTP 200); Caddyfile/compose não foram alterados.

## 8. Bloqueios remanescentes (dependem do proprietário)

| Item | Estado | O que falta |
|---|---|---|
| Cópia do bundle novo no SSD | `[!]` PENDENTE DO PROPRIETÁRIO | Credencial de cifragem (BitLocker com recovery key guardada fora do SSD, ou chave pública GPG de backup) para liberar o gate de `sync-official-ssd.ps1` |
| `.env.production` em repouso | `[!]` PENDENTE DO PROPRIETÁRIO | Mesma credencial de cifragem; ACL já restrita |
| Tarefas legadas de backup | `[!]` PENDENTE DO PROPRIETÁRIO | Só desabilitar após a réplica externa ficar `COMPLETO`+verificada; comando: `consolidate-backup-tasks.ps1 -Apply` (exporta XML e é reversível) |
| Watchdog do backup oficial | `[!]` NÃO EXECUTADO | Agendar verificação periódica de `verify-official-backup.ps1` (RPO 26 h) e alertar |
| Credencial WhatsApp `secondary` | `[!]` PENDENTE DO PROPRIETÁRIO | Credencial de serviço real da conta `secondary` + pareamento/QR presencial; `baileys_auth` vazio |
| Coordenada oficial do depósito | `[!]` PENDENTE DO PROPRIETÁRIO | Endereço/coordenada confirmada; `OSRM_BASE_URL` continua vazio (sem rota real) |
| Catálogo/dados comerciais | `[!]` PENDENTE DO PROPRIETÁRIO | Catálogo `default` permanece vazio; `ordering_enabled=false`; P45 bloqueado |
| Instalador NSIS assinado | `[!]` BLOQUEADO | Smart App Control ativo (`VerifiedAndReputablePolicyState=1`) e nenhum certificado Authenticode neste host; ZIP portátil gerado a partir de `win-unpacked` (não substitui instalador assinado) |
| E2E Playwright | ver resultado na seção 9 | Suíte no stack isolado `docker-compose.e2e.yml` (porta 8080, sem produção) |
| Deploy/restart/migração em produção | `[!]` BLOQUEADO | Gate formal: cópia externa cifrada + restore aprovado a partir dela + rollback + autorização |

## 9. E2E Playwright e portátil Desktop

- `e2e/node_modules` instalado com `npm ci --no-audit --no-fund` a partir do
  lockfile existente (3 pacotes, exit 0). O lockfile exigia o Chromium
  `chromium_headless_shell-1259`; instalado somente o browser necessário com
  `npx playwright install chromium` (cache anterior tinha 1243).
- Stack E2E isolado `docker-compose.e2e.yml` (`gasflow-e2e-postgres/redis/backend/frontend`)
  subiu em projeto separado `gasflow-e2e-verify` (volume novo, porta
  `127.0.0.1:8080`). A primeira tentativa falhou porque o volume antigo
  `e2e_postgres_data` não continha o banco `gasflow_e2e_core`; o projeto novo
  criou volume limpo, `alembic upgrade head` e backend `healthy`.
- Execução real: `cd e2e; BASE_URL=http://127.0.0.1:8080 npx playwright test` →
  **21 passed, 1 skipped, 0 failed**, exit 0, 3,2 min. O teste pulado é o de
  sessão WhatsApp pareada (`E2E_WHATSAPP_CONNECTED=1`) — não há sessão real.
  Cobriu login/logout, rota protegida, dashboard, Central Financeira, clientes,
  produtos, pedidos, motoristas, PIX, Central de Despacho e módulo WhatsApp
  (estado indisponível, sem enviar mensagens reais).
- Stack E2E desmontado com `down -v` do projeto `gasflow-e2e-verify` (containers,
  rede e volume criados por esta execução removidos). Produção intocada.
- Desktop portátil: `desktop/release/gasflow-desktop-1.2.1-portable.zip` foi
  gerado a partir de `win-unpacked` (237.724.702 B, SHA-256
  `82c90337a0243a2b09fc695590ba9b39667323e2e430d0a968a1c90180fcfcdb`) e depois
  **removido a pedido do proprietário** (ZIP desnecessário); não resta ZIP
  gerado nesta tarefa. O instalador NSIS novo continua bloqueado por Smart App
  Control/Authenticode.

## 10. Rollback dos pontos alterados

- ACL `env-backups`: restaurar SDDL salvo em
  `C:\ProgramData\GasFlow\acl-backups\env-backups-acl-20261225-131655.txt`
  (`icacls <caminho> /restore` requer formato `/save`; usar o SDDL registrado com
  `Set-Acl`/`icacls /setowner` conforme operação). ACL atual é a mais restritiva.
- CA TLS: `Remove-Item -LiteralPath Cert:\CurrentUser\Root\FED7EBC1EEA8F372665EFEFFC28A6BBBE22F9B0C`
  e remover `GASFLOW_SERVER_CA_PATH` de `HKCU:\Environment`; a CA já existia no
  store antes desta execução (`STORE_ACTION=NONE`).
- Backup: os scripts antigos estão versionados em `40ad97b`; bundles novos não
  sobrescrevem históricos. Nenhuma tarefa foi alterada. Nenhum container de produção
  foi reiniciado.
