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

## 11. Segundo ciclo — atualização 2026-12-26 (09:04–09:56 UTC-3)

- **Host:** `MARCOS-GAS`, Windows 11, usuário `marcos gas`.
- **Git inicial:** `HEAD = origin/main = 23ab2a4112560f8de6eb62b5dd825ba88269183c`,
  árvore limpa, sem stash. Commit de código deste ciclo: `6a8c1b2`.
- **Produção:** nenhum deploy, restart, recriação, migração de banco ou mudança
  de Caddy/Zrok/rede foi executado por esta missão. Os 6 containers
  `gasflow-home-server` já estavam `healthy` (iniciados às 07:56 UTC-3 pelo
  auto-start do host) e permaneceram assim.

### 11.1 Falha de backup agendado na manhã de 26/12 e correção

- Às 07:50/07:59 UTC-3 a tarefa `GasFlow Official Backup` falhou com exit 1
  (`STATUS=FALHOU`, motivo `docker ps falhou para o servico postgres`, bundle
  parcial `20261226-075907` preservado). O daemon Docker subiu às 07:50 e os
  containers às 07:56; a execução de recuperação pós-boot ocorreu antes de a
  stack ficar pronta.
- `deploy/home-server/backup-official.ps1` agora aceita `-DockerWaitSeconds`
  (default 180) e repete a descoberta do container saudável a cada 5 s até o
  limite; falha real continua com exit 1. Testes ajustados para `-DockerWaitSeconds 0`
  no cenário de falha.
- Execuções manuais após a correção: `20261226-090734` (`COMPLETO`, exit 0) e
  `20261226-095324` (`COMPLETO`, exit 0, `git_commit=6a8c1b2`,
  `manifest.json` SHA-256 `41c51760456ceed391646059e7cc868064f2d10eddb5e84cc846b2fa8b15535a`,
  `postgres.dump` `6e34a91ed78e03be3f344f4611d376d6a2d5b1d1902c99bd2a387db4c4df6981`,
  `app.db` `72ad0a8960c1e04ddb22b486b5b423942b83b64736564e8356d783592b5ee025`,
  `quick_check=ok`, 11 hashes OK em `sha256sum -c`).
- `verify-official-backup.ps1` (09:53): `TOTAL_DIRS=26 COMPLETE=16 INCOMPLETE=10`,
  `LATEST_VALID_BUNDLE=C:\GasFlowBackups\official\20261226-095324`,
  `SHA256_VERIFIED=OK`, `STATUS=OK`, exit 0.

### 11.2 SSD externo — instabilidade USB observada e restore a partir do SSD

- No início (09:04): `Disk 1` `Mass Storage Device`, serial `116AC2101219`,
  GPT, `Healthy`; `Z:` `GASFLOW-BACKUP` NTFS 111,8 GiB (110,7 GiB livres); GUID
  `27b24345-6346-4af5-99c2-1a60916597ea`; marcador `.gasflow-ssd-id` confere com
  `C:\ProgramData\GasFlow\ssd-id`; identidade OK.
- **Cópia existente no SSD:** `Z:\GasFlowBackups\official\20261225-130211`
  (formato v2, em texto claro) já estava presente no início desta execução;
  `sha256sum -c SHA256SUMS` → 11 OK. Não foi criada nem alterada por esta missão.
- **Restore comprovado a partir do SSD (formato v2):**
  - Origem: `Z:\GasFlowBackups\official\20261225-130211`; hashes no SSD
    `postgres.dump=5222d5431cb47b6f32c142de1dac2ccf76bbd45c1adceaaa4d490c76ac67ca72`,
    `app.db=72ad0a8960c1e04ddb22b486b5b423942b83b64736564e8356d783592b5ee025`.
  - PostgreSQL: container descartável `gasflow-restore-ssd-20261226`,
    `postgres:16-alpine`, `--network none`, `--tmpfs /var/lib/postgresql/data`,
    sem porta/volume de produção; `pg_restore -U postgres -d gasflow_restore
    --no-owner --no-privileges --exit-on-error` → exit 0 em 999 ms; ciclo total
    23,8 s.
  - Resultado: 86 tabelas públicas, 381 índices, 138 constraints
    (`pg_constraint` em `public`), `alembic_version=c4d5e6f7a8b9`; contagens
    `tenants=4, users=6, products=6, orders=5, order_items=5, inventory=4`
    (iguais à produção).
  - SQLite: `PRAGMA quick_check=ok`, `PRAGMA integrity_check=ok`, 13 tabelas.
  - Container temporário removido (`NO_RESTORE_CONTAINERS`); produção intocada.
- **Instabilidade do SSD:** por volta de 09:15–09:25 UTC-3 o `Disk 1` sumiu do
  Windows (apenas `Disk 0`; PnP `Unknown`; sem evento de disco no System log) e
  voltou por volta de 09:50 com a mesma identidade. `sync-official-ssd.ps1`
  retornaria `SSD_STATE=ABSENT` (exit 4) durante a ausência. O restore acima foi
  concluído antes da queda. Investigar cabo/porta/alimentação USB antes de
  confiar no SSD para cópia externa.
- **Cifragem (inalterada):** `Get-BitLockerVolume` → `C:` e `Z:`
  `FullyDecrypted`, `ProtectionStatus=Off`, `EncryptionMethod=None`;
  `gpg --list-keys` vazio. `sync-official-ssd.ps1` executado às 09:52 com o SSD
  presente: `SSD_IDENTITY=OK ... drive=Z:` → `SSD_STATE=ENCRYPTION_REQUIRED`,
  exit 6, sem gravar dados. O bundle novo **não** foi copiado; a cópia externa
  cifrada continua pendente do proprietário.

### 11.3 Retenção, ACL e testes

- **Retenção:** novo `deploy/home-server/prune-official-backups.ps1`, dry-run por
  padrão, política configurável (`-DailyKeep` 7, `-WeeklyKeep` 4,
  `-MonthlyKeep` 6), nunca apaga bundle inválido/legado, nunca apaga o mais novo,
  respeita locks ativos e revalida hashes antes de remover. Execução real em
  dry-run: `TOTAL_VALID=2 TOTAL_INVALID=23 TO_PRUNE=0`; nenhum arquivo removido;
  não agendado.
- **Testes PowerShell:** `test-official-backup-ps.ps1` → **12 passed / 0 failed**
  (SSD presente; com SSD ausente, 9 passed/0 failed e os 3 cenários que exigem o
  volume real são pulados). `test-prune-official-backups.ps1` → **6 passed /
  0 failed**.
- **Backend (suíte completa após as mudanças):** 3502 passed, 42 skipped,
  5 failed em 1014,56 s (16m54s). As 5 falhas são
  `tests/test_routing_optimizer.py` por `OSError: [WinError 4551]` ao carregar
  `ortools.dll` — política Smart App Control do Windows bloqueia a DLL;
  reproduzido no teste focal (5 failed, 3 passed). Não tem relação com backup e
  não pode ser corrigido sem desativar o Smart App Control (proibido).
  `tests/test_prod_stack_config.py` (contrato dos scripts) → **26 passed**.
- **Server-app:** `npm run typecheck` exit 0; `npm test` 32/32; `npm run test:ui`
  21/21; `npm run test:overview` 10/10; `npm run test:all` exit 0.
- **E2E Playwright:** não reexecutado com sucesso em 26/12. Duas tentativas no
  stack isolado `gasflow-e2e-verify` (`docker-compose.e2e.yml`, porta 8080,
  `--no-build`) falharam porque `postgres:16-alpine` não ficou `healthy`
  (init/health timeout, depois `connection refused`). Stack e volume do projeto
  foram removidos (`down -v`); nenhum container/volume E2E restou; produção
  intocada. O resultado verde de 25/12 (21 passed, 1 skipped) continua sendo a
  última execução válida; nenhum código de aplicação mudou em 26/12.
- **Frontend/mobile/desktop:** não reexecutados em 26/12 (sem mudança de código
  de aplicação); resultados de 25/12 permanecem como última evidência.

### 11.4 `.env.production` e tarefas

- `.env.production` (raiz do repo) estava com ACL herdada ampla
  (`Usuários:(RX)`, `Usuários autenticados:(M)`). ACL restrita aplicada
  (`SYSTEM`, `Administradores`, `marcos-gas\marcos gas` somente); SDDL anterior
  salvo em `C:\ProgramData\GasFlow\acl-backups\env-production-acl-20261226-092357.txt`;
  SHA-256 do arquivo `3816d6a4729a9e0d56a185236b683c34dadec31492382c18108f807891e41da4`
  (não lido/imprimido). `refresh-official-network.ps1` agora reaplica a ACL após
  reescrever o arquivo; conferido após a execução da tarefa às 09:34.
  Conteúdo continua em texto claro; proteção em repouso depende da mesma decisão
  de cifragem do proprietário. `env-backups` e `.env` continuam restritos
  (hash do backup em `env-backups` inalterado: `f34d1bec...8c2710a`).
- Tarefas: nenhuma alterada; `GasFlow Backup Internal` e `... Watchdog` seguem
  `Ready` com `LastTaskResult=2147942667` (os `.sh` chamados pelos `.vbs` não
  existem em `C:\Users\mathe\.gasflow\backup-state`). `consolidate-backup-tasks.ps1`
  seguiu em dry-run (`tasks_to_disable=2`); `-Apply` continua bloqueado porque o
  pré-requisito de cópia externa cifrada não foi atendido.

### 11.5 Saúde, TLS e produto (somente leitura)

- `/health` 200 (`status=healthy`), `/ready` 200 (`database/redis/whatsapp=ok`),
  Node `https` estrito com CA 200; CA `CN=Caddy Local Authority - 2026 ECC Root`,
  fingerprint `09:D2:E6:D1:41:4D:DE:0E:C4:91:EF:D5:88:C3:85:28:86:33:0D:2A:4D:71:49:F3:1D:B9:B0:58:6E:FF:A4:98`,
  válida até 2036-10-27; `docker compose ... --env-file .env.production config --quiet`
  exit 0; Zrok `https://gasflow-server.shares.zrok.io/` e `/health` = 200;
  migration head `c4d5e6f7a8b9`.
- Catálogo público `GET /api/v1/public/catalog/products` = `[]`; `/config` =
  `ordering_enabled=false`; IA em `.env.production`: `AI_ZERO_COST_ONLY=true`,
  `AI_ALLOW_PAID_MODELS=false`, `AI_PROVIDER=multi` (sem chaves impressas).
- WhatsApp: `baileys_auth` vazio (0 arquivos); diretórios `wwebjs_auth`/`export`
  vazios e sem referência ativa de wwebjs em `backend/app`/`whatsapp/src`;
  `secondary` continua pendente.
- Smart App Control `VerifiedAndReputablePolicyState=1`; nenhum certificado de
  code signing em `CurrentUser\My`/`LocalMachine\My`; instalador NSIS continua
  bloqueado.
- SSD, cifragem, `.env.production` em repouso, tarefas legadas, WhatsApp
  secundário, coordenada do depósito, catálogo/P45, NSIS e deploy continuam
  pendentes/bloqueados conforme seção 8 e relatório final.

## 12. Terceiro ciclo — 2026-12-26 (10:21–11:40 UTC-3)

- **Reconciliação:** Git `HEAD = origin/main =
  8f6d73a1e8ad4fced08430049d21c016e50d45da`, árvore limpa, sem stash. Host
  `MARCOS-GAS`, usuário `marcos gas`. `Disk 0` TOSHIBA `6142P49HT` e `Disk 1`
  Mass Storage Device `116AC2101219` Healthy/GPT; `Z:` `GASFLOW-BACKUP` NTFS
  Healthy (111,8 GiB, 110,7 livres); BitLocker Off em `C:` e `Z:`;
  `gpg --list-keys` vazio.
- **Serviços:** 6 containers `healthy`; `/health`, `/ready` e `/` 200 via Node
  com TLS estrito e SNI `gasflow.home` (CA pública do Caddy); Zrok 200;
  `docker compose -f docker-compose.prod.yml -f docker-compose.home-server.yml
  --env-file .env.production config -q` exit 0; `alembic_version=c4d5e6f7a8b9`.
- **Backup local:** `20261226-095324` `COMPLETO`; `verify-official-backup.ps1`
  → `TOTAL_DIRS=26 COMPLETE=16 INCOMPLETE=10`, `AGE_HOURS=1.56`,
  `SHA256_VERIFIED=OK`, `STATUS=OK`, exit 0.
- **Retenção:** `prune-official-backups.ps1` dry-run real →
  `STATE=NOTHING_TO_PRUNE`, exit 0 (nada apagado).
- **Sync SSD:** `sync-official-ssd.ps1` → `SSD_IDENTITY=OK serial=116AC2101219
  volume=27b24345-6346-4af5-99c2-1a60916597ea drive=Z:`,
  `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6; nenhuma cópia feita.
- **Tarefas:** XMLs das 17 tarefas `*GasFlow*` exportados para
  `C:\ProgramData\GasFlow\task-backups\20261226-102500`. Erro `2147942667`
  (`0x8007010B`, ERROR_DIRECTORY) das tarefas legadas: `WorkingDirectory`
  aponta para `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow-m2-global`,
  inexistente. `consolidate-backup-tasks.ps1` dry-run → 2 tarefas `DISABLE`,
  `DRY_RUN=NO_CHANGES`; nenhuma tarefa alterada.
- **Watchdog:** novos `deploy/home-server/watchdog-official-backup.ps1` (somente
  leitura) e `deploy/home-server/tests/test-watchdog-official-backup.ps1`
  (8/8). Execução real: `STATUS=WARN` —
  `TASK_LAST_RESULT_NONZERO task=GasFlow Official Backup result=1` (execução
  das 07:50), `SSD_ENCRYPTION_OFF`, `SSD_COPY_PENDING bundle=20261226-095324`.
  Log em `C:\ProgramData\GasFlow\logs\backup-watchdog.log`, estado em
  `C:\ProgramData\GasFlow\backup-watchdog-state.json`. Tarefa de watchdog não
  instalada.
- **E2E Playwright:** causa da falha do PostgreSQL isolado identificada:
  `initdb` no volume nomeado levou ~2m50s e o healthcheck (`start_period: 30s`,
  `retries: 10`) marcava `unhealthy` em ~80s. Ajuste em `docker-compose.e2e.yml`:
  `start_period: 180s`, `retries: 30`. Stack `gasflow-e2e-verify` saudável;
  execução final limpa → **20 passed, 2 skipped, 0 failed**, exit 0, 2,1 min
  (skips: empty da Visão Geral e sessão WhatsApp pareada). Tentativas anteriores:
  1 falha intermitente de `fill` (passou no foco 3/3) e 2 falhas por `429` ao
  reutilizar o stack (limitador em memória); backend E2E reiniciado e stack
  removido com `down -v` (nenhum container/volume E2E restou). Logs em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\e2e-run*.log`.
- **OR-Tools:** `test_routing_optimizer.py` → 5 failed, 3 passed (13,3 s),
  todas `OSError [WinError 4551]` ao carregar `ortools.dll`. Causa: Smart App
  Control (`VerifiedAndReputablePolicyState=1`) bloqueia a DLL; no container
  Linux `gasflow-backend` `ortools 9.15.6755` importa. Classificação: bloqueio
  de segurança do ambiente, não defeito de código; testes não alterados.
- **Suítes (26/12):** backend completo 3502 passed, 42 skipped, 5 failed
  (1014,6 s); `test_prod_stack_config.py` 26/26; foco WhatsApp backend 205/205;
  WhatsApp service 198/198; server-app `test:all` exit 0 (32/21/10); frontend
  594/594 (98 arquivos, exit 0); mobile 375/375 + 28/28 Jest (exit 0); desktop
  172/172 (exit 0); PS backup 12/12, prune 6/6, watchdog 8/8. Logs em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`.
- **Desktop/WhatsApp:** instalador NSIS `GasFlow Desktop Setup 1.2.1.exe`
  `NotSigned` e SAC ativo → bloqueado; `baileys_auth` vazio no container
  (nenhuma sessão pareada), sem referência ativa de wwebjs; `secondary` segue
  pendente do proprietário.
- **Pendências:** inalteradas (cifragem/recovery key, conexão física do SSD,
  consolidação de tarefas, watchdog instalado, WhatsApp secundário, coordenada
  do depósito, catálogo/P45, certificado Authenticode, metas RPO/RTO, gate de
  deploy).

## 13. Quarto ciclo — 2026-12-26 (auditoria de criptografia do SSD; bloqueado)

- **Veredito:** `BLOQUEADO / PENDENTE DO PROPRIETÁRIO`. A Fase 0 foi concluída,
  mas a criptografia **não foi iniciada**: os gates de Fase 0 falharam por
  (1) edição do Windows sem suporte a BitLocker To Go e (2) instabilidade USB
  documentada. `AUTORIZO CRIPTOGRAFAR Z:` não foi solicitado; nenhuma
  recovery key foi gerada ou armazenada; `C:` e `Z:` não foram alterados.
- **Host:** `MARCOS-GAS`, usuário `marcos gas`, administrador; Windows 11 Home
  Single Language, `10.0.26300` build 26300, edição `CoreSingleLanguage`.
- **Identidade e saúde do SSD:** `Disk 1` `Mass Storage Device`, serial
  `116AC2101219`, USB, GPT, Healthy/Online, não é sistema/boot; `Z:`
  `GASFLOW-BACKUP` NTFS Healthy, GUID
  `27b24345-6346-4af5-99c2-1a60916597ea`, 120.016.859.136 bytes (111,77 GiB),
  118.810.701.824 livres (110,65 GiB); marcador `.gasflow-ssd-id` confere com
  `C:\ProgramData\GasFlow\ssd-id`. `Get-PhysicalDisk`: Healthy/OK,
  `Wear=0`, `ReadErrorsTotal=0`, `WriteErrorsTotal=0`, `PowerOnHours=3491`,
  31 °C. `chkdsk Z:` somente leitura exit 0, sem problemas, 0 KB em setores
  defeituosos, volume não sujo.
- **BitLocker:** `Get-BitLockerVolume` e `manage-bde -status Z:` → `C:` e `Z:`
  `FullyDecrypted`, `ProtectionStatus=Off`, `EncryptionMethod=None`, sem
  protetores, auto-unlock desabilitado; WMI `Win32_EncryptableVolume` `Z:`
  `VolumeType=2`, status 0. A feature opcional `BitLocker` consta `Enabled` e
  os cmdlets/`manage-bde` respondem a consultas, mas a edição Home Single
  Language não é suportada pela Microsoft para habilitar BitLocker To Go
  (habilitação documentada apenas em Pro/Enterprise/Pro Education/SE/Education);
  nenhuma tentativa de ativação foi feita. `gpg --list-keys` vazio.
- **Plano preparado (não executado):** BitLocker To Go, criptografia do volume
  inteiro (não só espaço usado), XTS-AES 256 se compatível, protetor de senha +
  recovery password de 48 dígitos, sem auto-unlock; recuperação a apresentar
  somente em sessão interativa do proprietário, guardada fora do SSD, sem
  logs/arquivos. Método de criptografia efetivo: `Nenhum` (não iniciado).
- **Cópia independente (gate atendido):** `C:\GasFlowBackups\ssd-pre-encryption-20261226`
  criada em `C:` (676.975.280.128 bytes livres; conteúdo do SSD: 11.368
  arquivos, 1.072.433.063 bytes). `robocopy` exit 1 = cópia OK, 0 falhas,
  1.022,75 MiB; total no destino 11.369 arquivos com `SHA256SUMS-ssd.txt`.
  Verificação por hash: `COPY_VERIFY match=11368 diff=0 missing=0`; manifesto
  `phase0-ssd-source-sha256.txt` SHA-256
  `d737260dbc64f23b688edc10ef67cb611b2ded23ae51b70744a71c9d79ac3318`; ACL
  da cópia restrita a `SYSTEM`, `Administradores` e `marcos-gas\marcos gas`.
  Cópia local prévia: 11.356 arquivos iguais, 0 divergentes, 8 ausentes
  (6 `lab\daily` GPG + 2 de `official\gasflow-pre-migration-20261224T153621Z-715484e7`).
- **Integridade e sync:** `verify-official-backup.ps1` 12:31 →
  `TOTAL_DIRS=26 COMPLETE=16 INCOMPLETE=10`,
  `LATEST_VALID_BUNDLE=C:\GasFlowBackups\official\20261226-095324`,
  `AGE_HOURS=2.63`, `SHA256_VERIFIED=OK`, `STATUS=OK`, exit 0.
  `sync-official-ssd.ps1` → `SSD_IDENTITY=OK serial=116AC2101219
  volume=27b24345-6346-4af5-99c2-1a60916597ea drive=Z:`,
  `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6; nenhuma cópia nova. O SSD preserva
  24 diretórios (históricos/legados + `20261225-130211 COMPLETO`); nenhum
  arquivo do SSD foi alterado ou apagado. O bundle `20261226-095324` continua
  apenas em `C:`.
- **Instabilidade USB (gate reprovado):** 123 eventos de disco/NTFS em 7 dias
  (90 `disk 51`, 15 `Ntfs 50`, 16 `Ntfs 140`, 1 `disk 153`, 1 `Ntfs 7`):
  20/12 07:23 `Harddisk1` + `Z:`; 22/12 08:50–08:51 `Disco 1` + `Z:`/`$Mft`;
  24/12 17:25 `Z:` com dispositivo inexistente, serial `116AC2101219` USB;
  25/12 12:39:34 gravação interrompida no GUID atual `27b24345-...`
  (`$LogFile`); 26/12 ~09:15–09:50 desconexão observada no ciclo anterior,
  retorno com a mesma identidade. Último erro de disco no System: 25/12
  12:39:34. `chkdsk` não achou danos, mas a causa física não foi corrigida.
- **Tarefas e automação (Fase 2 e 7):** nenhuma tarefa alterada.
  `GasFlow Official Backup` Ready, última 07:50:09 result 1, próxima 27/12
  03:15; `GasFlow Official SSD Sync` Ready, última 12:04:15 result 6, próxima
  12:34:14, gatilho a cada `PT30M`, usuário `marcos gas`, Highest,
  Interactive; `GasFlow Backup Internal`/`Watchdog` Ready com
  `2147942667`; único lock `zrok-share.lock`, nenhum lock de backup/sync/prune.
  Impacto na modalidade A (desbloqueio manual): após reboot/reconexão o volume
  fica bloqueado e `sync-official-ssd.ps1` tende a `SSD_STATE=ABSENT` (exit 4)
  até o desbloqueio; `backup-official.ps1` (grava só em `C:`), `verify` e
  `prune` locais não dependem do SSD; o watchdog (não instalado) alertaria.
  Auto-unlock (modalidade B) não habilitado. Proposta separada, não
  implementada: desbloqueio manual em janela operacional autorizada **ou**
  cifragem por arquivo com GPG (chave pública no host, privada offline) para
  manter a automação não assistida.
- **Fases 3–6:** não executadas (BitLocker, validação pós-criptografia, sync e
  restore da cópia cifrada). O restore isolado continua sendo o último
  comprovado nos ciclos anteriores; a cópia cifrada ainda não existe.
- **Logs:** `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`
  (`phase0-host-audit-20261226.log`, `phase0-ssd-source-sha256.txt`,
  `phase0-ssd-audit-20261226.log`, `phase0-ssd-copy-robocopy.log`,
  `phase0-ssd-copy-verify-20261226.log`,
  `phase0-verify-official-backup-20261226.log`,
  `phase0-sync-ssd-20261226.log`).
- **Próximo passo:** corrigir/reavaliar a conexão física do SSD
  (cabo/porta/hub/alimentação), decidir edição suportada (ex.: Windows Pro)
  **ou** a alternativa GPG, e agendar a cerimônia interativa de recovery
  password; somente depois emitir `AUTORIZO CRIPTOGRAFAR Z:` e executar as
  Fases 3–7.

## 14. Quinto ciclo — 2026-12-26 (backup remoto Restic/Rest Server/WireGuard; Fase 0 bloqueada)

- **Escopo:** auditoria e preparação técnica da terceira camada de backup (Restic + Rest
  Server + WireGuard). Nada foi instalado, nenhum serviço foi criado, nenhuma tarefa foi
  alterada; `C:` e `Z:` não foram modificados.
- **Fase 0:** `BLOQUEADO POR AUSÊNCIA DE SERVIDOR REMOTO` — o proprietário confirmou que
  não existe segundo equipamento físico nem acesso externo para WireGuard. Não declarar
  proteção remota operacional.
- **Auditoria:** host `MARCOS-GAS`, Windows 11 Home Single Language, PowerShell 5.1,
  `restic`/WireGuard não instalados, Docker 29.10.2, LAN `192.168.0.0/24`, IP público
  observado `179.234.216.18`; `verify-official-backup.ps1` → `STATUS=OK`,
  `LATEST_VALID_BUNDLE=20261226-095324`, exit 0; SSD `Z:` saudável e identidade conferida;
  cópia independente `ssd-pre-encryption-20261226` preservada (11.369 arquivos).
- **Log:** `C:\ProgramData\GasFlow\logs\remote-backup\phase0-audit-20261226-135243.log`
  (pasta com ACL restrita); auditoria reproduzível por
  `deploy/remote-backup/audit-remote-backup-readiness.ps1`.
- **Artefatos:** `docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md` (projeto completo) e
  modelos em `deploy/remote-backup/` (`server/install-remote-node.sh`, unit systemd,
  `wg0-*.conf.example`, `nftables-gasflow-backup.conf`, `client/remote-backup.config.example.json`).
- **Próximo passo:** proprietário providenciar segundo equipamento físico em outro local
  com endpoint WireGuard alcançável; depois Fases 1–8, cerimônia interativa da senha
  Restic, testes de resiliência e ativação agendada. Detalhes em
  `docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md`.
