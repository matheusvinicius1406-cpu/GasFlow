# Automação de backup e proteção de dados (P0-A / P0-B / P0-C)

Implementação do fluxo completo: backup local verificado, réplica no SSD
externo, segunda cópia, conferência de checksums, retenção conservadora e
limpeza reversível de conversas do WhatsApp — com estado final verdadeiro
(`complete` / `partial` / `failed`) exposto no admin.

> Estado: implementação pronta para homologação. **A aprovação em produção
> pertence à IA do computador**, que executa os testes no Home Server real.
> Nada neste documento foi validado contra `/mnt/z`, `Z:` ou o banco de
> produção — o ambiente de desenvolvimento não tem esses discos.

## 1. Componentes

| Arquivo | Papel |
|---|---|
| `deploy/home-server/lib/backup-common.sh` | SHA-256, sidecars, verificação tolerante a legado, reparo em dry-run, escrita atômica, lock, manifesto, retenção conservadora. |
| `deploy/home-server/lib/external-disk.sh` | Validação de destino: mountpoint real, classificação de filesystem, device distinto do sistema, proteção contra symlink, identidade persistente, escrita+leitura, revalidação. |
| `deploy/home-server/backup-lab.sh` | Backup local PostgreSQL + snapshot consistente do SQLite do WhatsApp (`VACUUM INTO` + `quick_check`), sidecars e retenção diária/semanal. |
| `deploy/home-server/backup-ssd.sh` | Bundle no SSD com identidade de hardware, cifragem opcional e `MANIFEST.sha256` (fluxo pré-existente, agora incluído no bundle de config). |
| `deploy/home-server/backup-external-d.sh` | Bundle de segunda cópia; reutiliza o dump local validado (`SKIP_LOCAL_BACKUP=1`), valida mount/device/identidade e confere hash no destino. |
| `deploy/home-server/backup-orchestrator.sh` | **P0-C**: orquestra local → SSD → segunda cópia, verifica cada destino e publica `status.json` + `runs.jsonl`. |
| `deploy/home-server/verify-backup-integrity.sh` | Verificação automática (somente leitura) e reparo de sidecar em simulação por padrão. |
| `deploy/home-server/whatsapp-retention.sh` | Executa o job de retenção dentro do backend e publica `retention.json`. |
| `deploy/home-server/install-lab-backup-timer.sh` | Instalação reproduzível de libs, scripts e timers. |
| `backend/scripts/whatsapp_retention.py` | Job de retenção (PostgreSQL), dry-run por padrão. |
| `backend/app/domain/whatsapp/retention.py` | Política pura de classificação (protegida / descartável / manter). |
| `backend/app/infrastructure/repositories/whatsapp_retention_repository.py` | Arquivo reversível (`whatsapp_message_archive`) + purga/restauração por lote. |
| `backend/app/presentation/api/backup_ops.py` | `/ops/backup/*` e `/ops/whatsapp/retention/*` (admin). |
| `frontend/src/features/admin/BackupPage.tsx` | Tela `/admin/backup` conectada às APIs reais. |

## 2. Fluxo e estados (P0-C)

```
backup-orchestrator.sh
 ├─ 1. backup local (backup-lab.sh)          → valida tamanho, sidecar e TOC
 ├─ 2. SSD externo (backup-ssd.sh)           → só se destino validado
 ├─ 3. segunda cópia (backup-external-d.sh)  → reutiliza o dump local
 ├─ 4. checksums por destino                 → MANIFEST.sha256 / sidecars
 └─ 5. status.json + runs.jsonl              → complete | partial | failed
```

| Estado | Condição | Exit |
|---|---|---|
| `complete` | backup local válido **e** todas as réplicas obrigatórias (`GASFLOW_REQUIRED_REPLICAS`, default `ssd,secondary`) verificadas | 0 |
| `partial` | backup local válido, ao menos uma réplica obrigatória não concluída | 2 |
| `failed` | não existe backup local válido | 1 |

Regras aplicadas:

- falha externa **nunca** impede o backup local;
- `ssd=0` e `secundaria=0` nunca produzem `complete`;
- réplica não configurada/indisponível entra como `unavailable` (não como sucesso);
- destino é revalidado **depois** da cópia (disco removido/trocado no meio → falha).

`status.json` (consumido pela API) traz: estado, motivo, timestamps, réplicas
exigidas, detalhe do backup local (dump, bytes, sha256, WhatsApp), cada
destino (status, motivo, filesystem, identidade, espaço) e uso de disco.

## 3. P0-A — integridade, sidecars e retenção

- Sidecar é sempre `<arquivo>.sha256` no formato `sha256sum -c`.
- **Defeito corrigido:** o backup semanal copiava o sidecar do diário, que
  continuava apontando para o nome do arquivo diário; `sha256sum -c` no
  diretório `weekly/` falhava e a retenção semanal nunca rodava. Agora o
  sidecar é gerado a partir do **próprio arquivo semanal**.
- Compatibilidade: `bk_artifact_state` valida pelo **hash** e aceita sidecar
  com nome divergente; `verify-backup-integrity.sh --repair-sidecars` corrige
  o nome (simulação por padrão, `--apply` grava).
- Hash divergente **nunca** é “consertado” — é reportado como corrupção.
- Retenção conservadora (`bk_retention`): preserva o mais novo, só remove
  arquivo com hash válido, nunca desce abaixo de `MIN_KEEP` (piso 3) e
  preserva/registra arquivos sem hash.

Variáveis: `DAILY_KEEP` (7), `WEEKLY_KEEP` (4), `WHATSAPP_KEEP` (=DAILY_KEEP),
`MIN_KEEP` (3).

## 4. P0-B — destino externo

`ed_validate_target` executa, antes de qualquer escrita:

1. destino existe e é diretório;
2. mountpoint real (`findmnt`/`/proc/mounts`) e filesystem;
3. classificação explícita: `native`, `drvfs`/`9p` (`virtualized`), `network`
   (recusado), `other`;
4. **device distinto do sistema** (`stat -c %d` de `/` vs destino) — `/mnt/d`
   não conta como externo se for o mesmo device;
5. caminho resolvido dentro do mountpoint e sem symlink em nenhum componente;
6. identidade persistente (serial + GUID) — `lsblk`, PowerShell (somente
   leitura) ou marcador `.gasflow-volume-id` gravado na autorização;
7. espaço livre mínimo; 8. escrita + leitura de volta + `sync`.

DrvFS/9p: aceitos com identidade provada por marcador, marcados como
`virtualized=true` e com a limitação declarada (sem serial de device no
namespace Linux; `fsync` não garantido pelo driver). `network` é recusado.
**Nunca** se cria identidade automaticamente para aceitar um disco novo.

Identidades: `deploy/home-server/backup-ssd.identity` (SSD) e
`backup-secondary.identity` (segunda cópia). Modelo em
`backup-secondary.identity.example` — os valores reais vêm do Home Server.

## 5. Retenção de conversas do WhatsApp

Política de 7 dias com três grupos:

- **Protegidas** (nunca descartadas): conversa com cliente cadastrado,
  rascunho de pedido, status `HUMAN_PENDING`/`HUMAN_ACTIVE`/
  `AWAITING_CONFIRMATION`/`BUILDING_ORDER`/`BROWSING`, ou conteúdo com
  palavra sensível (reclamação, estorno, comprovante, pix, garantia, procon…).
- **Mantidas**: status não elegível, sem data de última mensagem, ou recente.
- **Descartáveis**: `CLOSED`/`ORDER_CREATED`/`IDLE`, sem cliente/rascunho,
  sem palavra protegida e parada há ≥ 7 dias.

A remoção **arquiva** cada mensagem em `whatsapp_message_archive` (lote +
motivo) e marca `whatsapp_conversations.retention_purged_at`; pode ser
desfeita por `POST /ops/whatsapp/retention/restore`. A conversa permanece
como registro de relacionamento.

SQLite do gateway (`app.db`): **não é aberto nem limpo** por este job. O
histórico consistente do SQLite continua sendo o snapshot `VACUUM INTO` do
backup local (nunca cópia de arquivo em uso, nunca WAL/SHM copiados soltos).

## 6. API (admin)

Todas exigem `admin.*`.

| Método | Rota | Função |
|---|---|---|
| GET | `/api/v1/ops/backup/status` | estado publicado + integridade + diretório |
| GET | `/api/v1/ops/backup/history?limit=` | últimas execuções (`runs.jsonl`) |
| GET | `/api/v1/ops/backup/integrity` | último relatório de integridade |
| POST | `/api/v1/ops/backup/verify` | roda verificação somente leitura (comando fixo, timeout 120s) |
| GET | `/api/v1/ops/backup/retention-policy` | política efetiva |
| GET | `/api/v1/ops/whatsapp/retention/preview` | classificação sem escrever |
| POST | `/api/v1/ops/whatsapp/retention/run` | `{"confirm":"PRUNE"}` — arquiva+remove |
| POST | `/api/v1/ops/whatsapp/retention/restore` | `{"batch_id":"...","confirm":"PRUNE"}` |
| GET | `/api/v1/ops/whatsapp/retention/batches` | lotes arquivados |

Sem `status.json` montado, a API responde `available:false` com o motivo —
nunca zeros otimistas.

## 7. Instalação

```bash
# no Home Server (root)
sudo bash deploy/home-server/install-lab-backup-timer.sh
```

Instala:

- libs em `/usr/local/lib/gasflow/backup/`;
- `/usr/local/sbin/gasflow-backup.sh` (orquestrador), `gasflow-lab-backup.sh`,
  `gasflow-backup-ssd.sh`, `gasflow-backup-external.sh`,
  `gasflow-backup-verify.sh`, `gasflow-whatsapp-retention.sh`;
- units/timers:
  - `gasflow-whatsapp-retention.timer` 02:45 (retenção automática)
  - `gasflow-lab-backup.timer` 03:15 (orquestrador)
  - `gasflow-backup-integrity.timer` 04:15 (verificação)
- diretórios `0700` e logs `0600`.

O backend precisa enxergar o diretório de estado — montar
`/var/lib/gasflow/backup` no container e/ou definir
`GASFLOW_BACKUP_STATUS_DIR`. A verificação via API espera o script em
`GASFLOW_BACKUP_VERIFY_CMD` (default `/usr/local/sbin/gasflow-backup-verify.sh`).

Identidades: copiar o modelo e preencher com os valores reais do disco
(`Get-Volume`/`Get-Disk`). Sem `backup-secondary.identity`, a segunda cópia
fica `unavailable` — e o estado é `partial`, não `complete`.

### Variáveis principais

| Variável | Default |
|---|---|
| `BACKUP_ROOT` | `/var/backups/gasflow-lab` |
| `GASFLOW_BACKUP_STATE` | `/var/lib/gasflow/backup` |
| `GASFLOW_REQUIRED_REPLICAS` | `ssd,secondary` |
| `DEST_ROOT` / `GASFLOW_BACKUP_DEST` | da identidade do SSD |
| `SECONDARY_DEST_ROOT` | `/mnt/e/GasFlow-Backups` |
| `SECONDARY_IDENTITY` | `deploy/home-server/backup-secondary.identity` |
| `ED_MIN_FREE_MB` | `512` |
| `WHATSAPP_RETENTION_DAYS` | `7` |
| `GASFLOW_BACKUP_KEEP` | `30` (bundles externos) |

## 8. Migrations e banco

- `d2_004_whatsapp_retention_archive` (aditiva): cria
  `whatsapp_message_archive` (+3 índices) e adiciona
  `whatsapp_conversations.retention_purged_at`.
- Nenhuma outra migration foi necessária: o histórico de execuções do backup
  é o `runs.jsonl` publicado pelo orquestrador (fonte única), evitando
  duplicar estado entre host e banco.
- Downgrade remove apenas o que a migration criou.

## 9. Testes executados no ambiente de desenvolvimento

| Teste | Resultado |
|---|---|
| `bash deploy/home-server/tests/test-backup-p0.sh` | **40/40** (sidecars, legado semanal, retenção, symlink/device, estados do orquestrador, `backup-lab.sh` com docker simulado) |
| `pytest backend/tests/test_whatsapp_retention.py` | **17/17** (política, preview, apply/restore, API sem inventar estado) |
| `npm run build` (`tsc -b`) | OK |
| `vitest BackupPage` | **2/2** |
| `alembic heads` | `d2_004` (head único) |
| `bash -n` em todos os scripts | OK |

## 10. Entrega — arquivos

Criados:

```
deploy/home-server/lib/backup-common.sh
deploy/home-server/lib/external-disk.sh
deploy/home-server/backup-orchestrator.sh
deploy/home-server/verify-backup-integrity.sh
deploy/home-server/whatsapp-retention.sh
deploy/home-server/backup-secondary.identity.example
deploy/home-server/systemd/gasflow-backup-integrity.service
deploy/home-server/systemd/gasflow-backup-integrity.timer
deploy/home-server/systemd/gasflow-whatsapp-retention.service
deploy/home-server/systemd/gasflow-whatsapp-retention.timer
deploy/home-server/tests/test-backup-p0.sh
docs/home-server/BACKUP_AUTOMATION.md
backend/app/domain/whatsapp/retention.py
backend/app/application/whatsapp/retention_service.py
backend/app/infrastructure/repositories/whatsapp_retention_repository.py
backend/app/presentation/api/backup_ops.py
backend/migrations/versions/d2_004_whatsapp_retention_archive.py
backend/scripts/whatsapp_retention.py
backend/tests/test_whatsapp_retention.py
frontend/src/features/admin/BackupPage.tsx
frontend/src/features/admin/__tests__/BackupPage.test.tsx
```

Modificados:

```
deploy/home-server/backup-lab.sh            (sidecar semanal, retenção, lib)
deploy/home-server/backup-external-d.sh     (lib, identidade, reuso de dump, hash no destino)
deploy/home-server/backup-ssd.sh            (raiz/identidade pós-instalação, lib no bundle)
deploy/home-server/install-lab-backup-timer.sh
deploy/home-server/systemd/gasflow-lab-backup.service
backend/app/main.py                         (monta /ops/backup e /ops/whatsapp/retention na raiz)
backend/app/api/v1/router.py                (idem sob /api/v1)
backend/app/infrastructure/database/init_db.py
backend/app/infrastructure/repositories/whatsapp_model.py  (retention_purged_at)
frontend/src/App.tsx                        (rota /admin/backup)
frontend/src/features/admin/index.ts
frontend/src/components/layout/nav.tsx      (item Backup)
```

Arquivos de estado publicados no host (`/var/lib/gasflow/backup`):

```
status.json      estado da última execução (local, réplicas, disco)
runs.jsonl       histórico append-only (500 execuções)
integrity.json   última verificação de integridade
retention.json   último resultado da retenção de conversas
orchestrator.log / integrity.log / whatsapp-retention.log
alerts.jsonl     (backup-ssd/watchdog, já existente)
```

## 11. Limitações e validação obrigatória no Home Server

Não validado aqui (sem acesso físico):

1. `/mnt/z`, `Z:` e `/mnt/d` reais — `findmnt -T`, `lsblk` e `Get-Disk`
   precisam confirmar qual volume é o SSD e se `/mnt/d` é o **mesmo device**
   da instalação (nesse caso será recusado, como deve ser).
2. Identidade real (`backup-ssd.identity` já existe na máquina; a segunda
   cópia precisa de `backup-secondary.identity`).
3. `systemd` ativo no WSL2 e montagem automática do SSD antes das 03:15.
4. Execução real de `docker exec ... python /app/scripts/whatsapp_retention.py`
   (caminho do script no container) e a presença da migration `d2_004`.
5. Montagem de `/var/lib/gasflow/backup` no container do backend.
6. Gate de aprovação: rodar o backup com `--local-only`, depois completo;
   conferir `status.json`, `runs.jsonl` e `integrity.json`; testar retenção
   com `preview` antes de qualquer `--apply`.

## 12. Rollback

```bash
# parar a automação nova, preservando dados
sudo systemctl disable --now gasflow-whatsapp-retention.timer \
  gasflow-backup-integrity.timer gasflow-lab-backup.timer

# voltar ao backup local anterior (unit antiga apontava para o script local)
sudo sed -i 's|^ExecStart=.*|ExecStart=/usr/local/sbin/gasflow-lab-backup.sh|' \
  /etc/systemd/system/gasflow-lab-backup.service
sudo systemctl daemon-reload && sudo systemctl enable --now gasflow-lab-backup.timer

# reverter a migration (remove só o arquivo de retenção)
cd backend && alembic downgrade d2_003
```

A remoção de mensagens é reversível sem downgrade: cada lote pode ser
restaurado por `POST /ops/whatsapp/retention/restore` enquanto o registro
existir em `whatsapp_message_archive`.

## 13. Pendências reais

- `backup-ssd.identity` não está versionado (é específico da máquina) — por
  design; o arquivo deve existir no Home Server.
- Segunda cópia física depende de um segundo volume autorizado; até lá o
  estado correto é `partial`.
- `/mnt/d` da documentação antiga diverge do SSD `Z:`/`/mnt/z` citado na
  missão: o código não presume nenhum dos dois; a identidade decide.
- Gestão de chave GPG (quando habilitada) continua manual.

## 14. Atualização 2026-12-25 — fluxo oficial Windows (stack `gasflow-home-server`)

- O fluxo oficial em uso é o PowerShell: `deploy/home-server/backup-official.ps1`
  (bundle v2 em `C:\GasFlowBackups\official\<timestamp>`, com `manifest.json`,
  `SHA256SUMS`, `MANIFEST.sha256`, `STATUS` e histórico
  `C:\ProgramData\GasFlow\backup-status.jsonl`), `sync-official-ssd.ps1` e
  `verify-official-backup.ps1`. O fluxo Bash/P0.9 (`backup-ssd.sh`) continua
  restrito a containers `-lab-` e não é apontado para produção.
- `sync-official-ssd.ps1` identifica o SSD por serial físico + GUID do volume +
  rótulo + filesystem + marcador (identidade host-only em
  `C:\ProgramData\GasFlow\backup-ssd.identity.json`), retorna exit não zero
  quando SSD ausente/identidade incompatível/espaço insuficiente e **recusa**
  copiar dados sensíveis em texto claro quando o SSD não tem BitLocker e o bundle
  não é cifrado (`SSD_STATE=ENCRYPTION_REQUIRED`, exit 6).
- Em 25/12: SSD `Z:` presente (serial `116AC2101219`, GUID
  `27b24345-6346-4af5-99c2-1a60916597ea`), sem BitLocker; sem chave pública GPG;
  novo bundle local `20261225-130211` `COMPLETO`; réplica no SSD bloqueada pelo
  gate de cifragem; restore do bundle legado no SSD aprovado. Detalhes:
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md`.
- Testes dos scripts: `deploy/home-server/tests/test-official-backup-ps.ps1`
  (12 passed).

## 15. Atualização 2026-12-26 — retry Docker, retenção e ACL

- `backup-official.ps1`: `-DockerWaitSeconds` (default 180) aguarda Docker e
  containers `healthy` antes de falhar; corrige a falha transitoria de 26/12
  07:59 (`docker ps falhou para o servico postgres` durante subida pos-boot).
  Execucoes manuais `20261226-090734` e `20261226-095324` `COMPLETO`.
- Novo `deploy/home-server/prune-official-backups.ps1`: retencao configuravel
  (`DailyKeep=7`, `WeeklyKeep=4`, `MonthlyKeep=6`), **dry-run por padrao**,
  somente bundles v2 verificados, nunca remove legado/invalido nem o mais novo,
  respeita locks ativos e revalida hash antes de remover. Nao agendado.
- `refresh-official-network.ps1` reaplica ACL restrita em `.env.production`
  (`SYSTEM/Administradores/usuario`) apos cada escrita.
- Testes: `test-official-backup-ps.ps1` 12/12 (SSD presente; 9/9 com SSD
  ausente, pulando os cenarios de hardware real) e
  `test-prune-official-backups.ps1` 6/6.
- Tarefas legadas e watchdog continuam inalterados; `-Apply` da consolidacao
  segue bloqueado ate a copia externa cifrada. Detalhes em
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §11.

## 16. Terceiro ciclo — 2026-12-26 (10:21–11:40 UTC-3)

- **Watchdog do backup oficial:** `deploy/home-server/watchdog-official-backup.ps1`
  criado (somente leitura): valida bundle via `verify-official-backup.ps1`,
  histórico `backup-status.jsonl` (falhas recorrentes), última execução da
  tarefa, identidade/disponibilidade/cifragem do SSD e
  `ssd-sync-status.jsonl`; redige segredos no log. Testes:
  `tests/test-watchdog-official-backup.ps1` 8/8. Execução real: `STATUS=WARN`
  (avisos: tarefa com último resultado 1, SSD sem cifragem, cópia pendente);
  log em `C:\ProgramData\GasFlow\logs\backup-watchdog.log`,
  estado em `C:\ProgramData\GasFlow\backup-watchdog-state.json`. Tarefa de
  watchdog **não instalada**.
- **Tarefas:** XMLs das 17 tarefas `*GasFlow*` exportados antes de qualquer
  mudança para `C:\ProgramData\GasFlow\task-backups\20261226-102500`.
  `consolidate-backup-tasks.ps1` dry-run → `tasks_to_disable=2`;
  `-Apply` não executado.
- **Erro `2147942667`:** equivale a `0x8007010B` (ERROR_DIRECTORY); as tarefas
  legadas usam `WorkingDirectory`
  `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow-m2-global`, que não
  existe. Evidência: `C:\ProgramData\GasFlow\logs\finalizacao-20261226\consolidate-dryrun-20261226.log`.
- **Testes PS (26/12):** `test-official-backup-ps.ps1` 12/12,
  `test-prune-official-backups.ps1` 6/6,
  `test-watchdog-official-backup.ps1` 8/8; todos exit 0. Logs em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\ps-test-*.log`.

## 17. Quarto ciclo — 2026-12-26 (auditoria de criptografia do SSD; bloqueado)

- **Veredito:** `BLOQUEADO / PENDENTE DO PROPRIETÁRIO`. Fase 0 concluída;
  criptografia **não iniciada**; nenhuma recovery key gerada/armazenada;
  `AUTORIZO CRIPTOGRAFAR Z:` não solicitado; `C:` e `Z:` intactos.
- **SSD:** `Disk 1` `116AC2101219` USB, `Z:` `GASFLOW-BACKUP` NTFS Healthy,
  GUID `27b24345-6346-4af5-99c2-1a60916597ea`, 111,77 GiB (110,65 livres),
  marcador confere, host `MARCOS-GAS` (Windows 11 Home Single Language build
  26300, `CoreSingleLanguage`). `Get-PhysicalDisk` Healthy/OK, contadores 0
  erros; `chkdsk Z:` somente leitura exit 0, sem problemas, 0 KB defeituosos.
- **BitLocker:** `C:` e `Z:` `FullyDecrypted`, `ProtectionStatus=Off`,
  `EncryptionMethod=None`, sem protetores, auto-unlock desabilitado. Feature
  opcional `BitLocker` `Enabled`, mas Home não suporta habilitar BitLocker To
  Go (documentação Microsoft: Pro/Enterprise/Pro Education/SE/Education);
  nenhuma ativação tentada. Método planejado (não executado): XTS-AES 256,
  volume inteiro, senha + recovery password 48 dígitos, sem auto-unlock;
  `gpg --list-keys` vazio.
- **Cópia independente:** `C:\GasFlowBackups\ssd-pre-encryption-20261226`
  (robocopy exit 1 = OK, 11.368 arquivos, 1.022,75 MiB, 0 falhas;
  `COPY_VERIFY match=11368 diff=0 missing=0`; manifesto `SHA256SUMS-ssd.txt` e
  `phase0-ssd-source-sha256.txt` SHA-256
  `d737260dbc64f23b688edc10ef67cb611b2ded23ae51b70744a71c9d79ac3318`; ACL
  restrita). Cópia local prévia: 11.356 iguais, 0 divergentes, 8 ausentes.
- **Backups/sync/restore:** `verify-official-backup.ps1` `STATUS=OK`,
  `LATEST_VALID_BUNDLE=20261226-095324`, `AGE_HOURS=2.63` (exit 0);
  `sync-official-ssd.ps1` `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6, sem cópia
  nova; restore da cópia cifrada não executado (Fases 3–6 não iniciadas).
- **Instabilidade USB:** 123 eventos de disco/NTFS em 7 dias (20, 22, 24 e
  25/12; último 25/12 12:39:34 gravação interrompida no GUID atual) e
  desconexão em 26/12 ~09:15–09:50 → gate de Fase 0 reprovado.
- **Tarefas/automação:** nenhuma tarefa alterada; `GasFlow Official SSD Sync`
  Ready, última 12:04:15 result 6, próxima 12:34:14, gatilho `PT30M`, usuário
  `marcos gas`, Highest, Interactive; `GasFlow Official Backup` próxima 27/12
  03:15; `GasFlow Backup Internal`/`Watchdog` Ready com `2147942667`; único
  lock `zrok-share.lock`, nenhum de backup/sync/prune. Modalidade A (manual)
  deixa o volume bloqueado após reboot/reconexão → sync tende a
  `SSD_STATE=ABSENT` (exit 4) até desbloqueio; `backup-official.ps1` (só `C:`)
  não depende do SSD; watchdog (não instalado) alertaria. Auto-unlock (B) não
  habilitado. Proposta: correção física + edição suportada **ou** GPG por
  arquivo com chave privada offline; não implementado.
- **Próximo passo:** corrigir conexão física do SSD, definir edição/alternativa
  e agendar cerimônia interativa de recovery password; depois emitir
  `AUTORIZO CRIPTOGRAFAR Z:` e executar Fases 3–7. Logs `phase0-*.log` em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`; detalhes em
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §13.

## 18. Quinto ciclo — 2026-12-26 (backup remoto Restic; Fase 0 bloqueada)

- **Resultado:** `BLOQUEADO POR AUSÊNCIA DE SERVIDOR REMOTO`; nenhuma tarefa foi criada
  ou alterada. A futura tarefa `GasFlow Remote Backup (Restic)` está especificada (lock,
  timeout, retry limitado, exit codes) mas não implantada; ativação agendada depende de
  homologação e autorização.
- **Tarefas existentes:** inalteradas (`GasFlow Official Backup`, `GasFlow Official SSD
  Sync`, `GasFlow Backup Internal`, `GasFlow Official Backup Watchdog`).
- **Log:** `C:\ProgramData\GasFlow\logs\remote-backup\phase0-audit-20261226-135243.log`;
  projeto em `docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md`.
- **Próximo passo:** segundo equipamento físico em outro local com endpoint WireGuard
  alcançável.
