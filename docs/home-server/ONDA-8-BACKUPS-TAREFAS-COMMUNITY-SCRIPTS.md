# Onda 8 — Backups, tarefas agendadas e Community Scripts

- **Data da auditoria:** 2026-12-25, ~11:10 (America/Belém, UTC-3)
- **Escopo:** leitura de `C:\GasFlowBackups`, `deploy/home-server/`, tarefas
  agendadas do Windows e stack `gasflow-home-server` em execução.
- **Regra seguida:** nenhuma tarefa foi habilitada/desabilitada, nenhum arquivo
  de backup foi apagado, nenhum container de produção foi parado/reiniciado e
  nenhuma regra de rede/firewall/DNS foi alterada. O único container iniciado
  foi um PostgreSQL descartável (tmpfs, sem volume e sem porta publicada),
  removido ao final do teste de restore.

## 1. Estado atual dos backups

### 1.1 `C:\GasFlowBackups\official` (backup oficial do stack em execução)

| Item | Valor observado |
|---|---|
| Diretórios | 20 (`20261219-200005` a `20261224-132146`) |
| Com os 3 artefatos (`postgres.dump`, `whatsapp.tgz`, `postgres.restore-list.txt`) | 14 |
| Com `SHA256SUMS` conferido por `Get-FileHash` | 13 |
| Sem `SHA256SUMS` | 1 (`20261220-075441`, 3 arquivos, não verificável) |
| Diretórios vazios (execuções falhas) | 6 (`20261220-084138`, `084725`, `085004`, `085148`, `085307`, `20261221-075739`) |
| Com `manifest.json` | 1 (`20261221-154817`) |
| Tamanho total | 4,77 MB (57 arquivos) |
| Último bundle válido | `20261224-132146` (24/12 13:21:46, ~21,8 h antes da auditoria) |
| SHA-256 do último bundle | `postgres.dump` `38F64648…F9A0445`; `postgres.restore-list.txt` `53DAF2CF…625DA07`; `whatsapp.tgz` `82927935…1B0D9A` — todos conferem |
| `postgres.restore-list.txt` do último bundle | `dbname: gasflow_lab`, TOC 798 entradas, dump custom/gzip, arquivo criado em 2026-12-24 16:21:47 UTC |
| `whatsapp.tgz` do último bundle | 3 arquivos: `data/app.db` (114.688 B), `data/app.db-shm`, `data/app.db-wal`; `baileys_auth/`, `uploads/`, `export/`, `wwebjs_auth/` vazios |

Verificação reexecutável (somente leitura):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File deploy/home-server/verify-official-backup.ps1
# TOTAL_DIRS=20 COMPLETE=13 INCOMPLETE=7
# LATEST_VALID_BUNDLE=C:\GasFlowBackups\official\20261224-132146
# AGE_HOURS=21.82  SHA256_VERIFIED=OK  STATUS=OK  (exit 0)
```

### 1.2 Restore isolado executado em 2026-12-25

Procedimento: container `gasflow-onda8-restore-pg` (`postgres:16-alpine`) com
`--mount type=tmpfs,destination=/var/lib/postgresql/data`, banco
`gasflow_restore`, `pg_restore --no-owner --no-privileges --exit-on-error` do
dump `20261224-132146`, sem tocar no volume de produção. Container removido ao
final (`CONTAINER_LEFT=False`).

| Medida | Resultado real |
|---|---|
| Exit do `pg_restore` | 0 |
| Tempo do `pg_restore` (imagem já em cache) | 1.101 ms (1,10 s) |
| Tempo total do ciclo (criar container + copiar + restaurar + validar + remover) | 27,6 s em execução anterior do mesmo teste |
| Tabelas públicas restauradas | 86 |
| `alembic_version` restaurada | `c4d5e6f7a8b9` (igual à produção e ao head em `backend/migrations/versions`) |
| Dados restaurados (contagens) | `auth_tenants=4`, `auth_users=6`, `products=6`, `orders=5`, `order_items=5`, `inventory=4` |

WhatsApp: `whatsapp.tgz` extraído em diretório temporário fora do repositório;
`PRAGMA quick_check` = `ok`; 13 tabelas; `lists=10`, `contacts=0`,
`customers=0`, `campaigns=0`, `send_history=0`; `baileys_auth` vazio (igual ao
container em produção, conferido com `docker exec gasflow-whatsapp ls -la`).
Diretório temporário removido.

### 1.3 Outros diretórios em `C:\GasFlowBackups`

| Caminho | Conteúdo observado | Situação |
|---|---|---|
| `apps\pre-update-20261224-132150` | 11.273 arquivos, 1.016,6 MB (cópia do app Desktop antes de atualização) | Preservado; fora do escopo do backup de dados |
| `env-backups\.env.production.20261221-154449.bak` | 6.074 B | **Contém segredos em texto claro**; não lido nem copiado; recomenda-se ACL restrita/criptografia (não alterado) |
| `whatsapp-sessions\20261224-161104\gasflow-wa-sessions-20261224-161104.tgz` | 3.939 B (sessões vazias) | Criado na Onda 2; sem segredos |
| `lab\daily` e `lab\weekly` | 7 diários + 2 semanais `.dump.gpg` (09–14/12 e semanas 48/50) | Pipeline P0.9 antigo parado desde 14/12; cifrado com GPG |

## 2. Tarefas agendadas — inventário (2026-12-25)

| Tarefa | Estado | Gatilho | Ação | Último resultado | Observação |
|---|---|---|---|---|---|
| `GasFlow Official Backup` | Ready | diário 03:15 + `StartWhenAvailable`, limite PT10M | `deploy/home-server/backup-official.ps1` | 25/12 10:05:34 — `3221225786` (`0xC000013A`) | Tarefa oficial ativa. Falhou na execução de hoje e **não há watchdog próprio**; último bundle válido é de 24/12 13:21 |
| `GasFlow Backup Internal` | Ready | diário 03:15 + `StartWhenAvailable`, PT2H | `C:\Users\mathe\.gasflow\backup-state\run-backup-hidden.vbs` → pipeline P0.9 em `OneDrive\Desktop\automação zap\GasFlow-m2-global` | 25/12 10:05:34 — `2147942667` (`0x8007010B`, diretório inválido) | **Duplicada/legada**; `LAST_STATUS=FALHOU` desde 08/12 e log parado em 14/12. Colide no mesmo horário da oficial |
| `GasFlow Backup Internal Watchdog` | Ready | diário 06:00 + `StartWhenAvailable`, PT1H | `run-watchdog-hidden.vbs` → monitora o pipeline P0.9 antigo | 25/12 10:05:34 — `2147942667` | **Duplicada/legada**; não monitora o backup oficial |
| `GasFlow Backup SSD` | Disabled | diário 03:15 | `run-scheduled-backup.sh` (P0.9) | 20/11 08:47 — `3221225786` | Já desabilitada |
| `GasFlow Backup SSD Watchdog` | Disabled | diário 06:00 | `check-scheduled-backup.sh` (P0.9) | 20/11 — `3221225786` | Já desabilitada |
| `GasFlow Official SSD Sync` | Ready | a cada 30 min desde 20/12 08:04 | `deploy/home-server/sync-official-ssd.ps1` | 25/12 11:04:15 — 0 | `Z:\` ausente → `SSD_STATE=ABSENT_OR_UNIDENTIFIED` com exit 0 (silencioso); **sem segunda cópia física** |
| `GasFlow Official LAN Refresh` | Ready | a cada 10 min | `refresh-official-network.ps1` | 25/12 11:04:26 — 0 | Não é backup; preservada, sem alteração |
| `GasFlow Official Network Failover` | Ready | a cada 5 min | `network-failover.ps1` | 25/12 11:04:27 — 0 | `INTERNET_OK`, sem redes alternativas configuradas |
| `GasFlow Official Zrok Share` | Running | boot + logon | `start-zrok-share.ps1` | 25/12 10:00:06 | Preservada; reserva/URL não alteradas |
| `GasFlow Official Zrok Watchdog` | Ready | a cada 1 min | `watchdog-zrok-share.ps1` | 25/12 11:05:51 — 0 | Preservada |
| `GasFlow Home Server`, `GasFlow Home Server Health`, `GasFlow LAN IP`, `GasFlow Boot Evidence Collector`, `GasFlow Backup SSD*` | Disabled | — | legado | — | Mantidas desabilitadas |
| `GasFlowAndroidEmulator`, `GasFlowStackPublish` | Disabled | — | scripts temporários | — | Fora do escopo; não alteradas |

### 2.1 Lock, stale recovery e falhas silenciosas

- **`backup-official.ps1`**: grava PID em `C:\ProgramData\GasFlow\backup-official.lock`;
  se o PID existir, sai com `BACKUP_STATE=ALREADY_RUNNING`; se o lock for de
  processo morto, remove e prossegue (stale recovery). Limitação: não há
  `try/finally`, então uma exceção no meio deixa o lock para trás (o próximo
  ciclo recupera como stale). Não grava `manifest.json` nem `status.json` e
  inclui o diretório legado vazio `wwebjs_auth` no tar.
- **`sync-official-ssd.ps1`**: tem lock com PID/stale recovery; porém, quando
  `Z:` está ausente, retorna exit 0. Para o Task Scheduler isso aparece como
  sucesso, então a ausência da segunda cópia não gera alarme.
- **`GasFlow Official Backup`**: tarefa de hoje terminou com `0xC000013A`
  (`STATUS_CONTROL_C_EXIT`, sessão/console encerrado) às 10:05:34, sem produzir
  bundle. A oficial **não tem watchdog** que alerte ausência/atraso de bundle;
  o watchdog ativo monitora o pipeline antigo.
- **`verify-official-backup.ps1`** (novo, somente leitura): confere o bundle
  válido mais recente, hash e idade; retorna exit 2 se o RPO de 26 h for
  excedido. Pode ser usado como base de watchdog futuro, mas **não foi
  agendado** nesta onda.

### 2.2 Consolidação de tarefas duplicadas (pendente de autorização)

`deploy/home-server/consolidate-backup-tasks.ps1` foi criado em modo
**dry-run por padrão**. Execução de hoje:

```text
PLAN task=GasFlow Backup Internal exists=True state=Ready action=DISABLE
PLAN task=GasFlow Backup Internal Watchdog exists=True state=Ready action=DISABLE
DRY_RUN=NO_CHANGES tasks_to_disable=2
```

Nenhuma tarefa foi alterada. Para aplicar (requer autorização explícita do
proprietário):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File deploy/home-server/consolidate-backup-tasks.ps1 -Apply
# exporta o XML para C:\ProgramData\GasFlow\task-backups\<timestamp>\ antes de desabilitar
# rollback: Enable-ScheduledTask -TaskName "GasFlow Backup Internal"
#           Enable-ScheduledTask -TaskName "GasFlow Backup Internal Watchdog"
```

Ação recomendada (não executada): desabilitar as duas tarefas legadas do
pipeline P0.9, manter as oficiais, instalar watchdog baseado em
`verify-official-backup.ps1` e revisar a condição de `Z:` ausente para emitir
alerta em vez de exit 0.

## 3. Retenção, RPO e RTO

| Política | Estado observado | Recomendação (não aplicada) |
|---|---|---|
| Retenção | Nenhuma limpeza automática em `official/`: 20 diretórios acumulados (inclui 6 vazios e 1 sem hash) | Apagar somente diretórios vazios e bundles com `SHA256SUMS` conferido; manter 7 diários, 4 semanais e 6 mensais (política já usada no P0.9), sempre com autorização |
| RPO atual | Tarefa diária às 03:15; último bundle válido 24/12 13:21 → idade ~21,8 h na auditoria; execução de hoje falhou | RPO nominal de 24 h; RPO efetivo de hoje só será conhecido no próximo backup bem-sucedido |
| RTO medido (restore do dump) | 1,10 s de `pg_restore`; 27,6 s de ciclo completo com Postgres descartável e imagem em cache | Meta operacional proposta: ≤ 1 h para banco + WhatsApp + configuração, dependendo de disco/rede e de decisão do proprietário; não homologado como RTO de desastre real |
| Segunda cópia / DR | `Z:` ausente; apenas uma cópia no HD interno (`C:`) | Continua `[!]` bloqueado: exige segundo volume físico ou destino externo autorizado |
| Backup oficial `20261224-132146` | Hash conferido; restore isolado aprovado; `whatsapp.tgz` íntegro | Base válida para rollback; cobre `gasflow_lab` (6 produtos sintéticos do laboratório, 5 pedidos) |

## 4. Runbook de restore oficial (procedimento seguro)

Pré-requisitos: autorização do proprietário, stack parada ou destino isolado,
backup validado por `verify-official-backup.ps1`, espaço livre e rollback
definido.

1. **Validar o bundle (somente leitura):**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File deploy/home-server/verify-official-backup.ps1
   ```
2. **Ensaio isolado (não toca produção):** subir `postgres:16-alpine` com
   `--tmpfs /var/lib/postgresql/data`, copiar `postgres.dump` e executar
   `pg_restore -U postgres -d gasflow_restore --no-owner --no-privileges --exit-on-error`;
   conferir `alembic_version`, número de tabelas e contagens; remover o
   container. Foi o procedimento executado em 2026-12-25 (seção 1.2).
3. **Ensaio do WhatsApp:** extrair `whatsapp.tgz` em diretório temporário e
   rodar `PRAGMA quick_check` em `data/app.db` (resultado `ok` em 25/12).
4. **Restore em produção:** somente com gate explícito; preservar o volume
   atual, parar escrita, restaurar e validar `/health` e `/ready`. Antes de
   qualquer migração, confirmar `alembic current` = head e manter backup do
   estado anterior. Rollback = restaurar o volume/backup anterior.
5. **Não fazer:** restaurar por cima do banco em execução, apagar backup antigo
   sem validar hash, ou tocar no Zrok/Caddy/rede durante o restore.

## 5. Community Scripts — parecer

- A avaliação da Onda 1 (`docs/ONDA-1-DIAGNOSTICO.md`, §3.9) permanece válida:
  `https://community-scripts.org/` é voltado a **Proxmox VE e Incus**
  (containers/VMs Linux), não a Windows 11 nativo.
- O host atual é Windows 11 + Docker Desktop + WSL2, sem Proxmox/Incus
  identificado. **Não se aplica instalar nada neste host.**
- Candidatos apenas para cenário futuro com host Proxmox/Incus, sujeitos a
  inspeção do script no GitHub e autorização: Docker/Portainer CE/Arcane,
  Kopia/PG Back Web, Tailscale/NetBird, Uptime Kuma/Scrutiny/Prometheus+Grafana.
- **Nada foi instalado, baixado ou executado**; nenhuma alteração de firewall,
  DNS, proxy ou rede foi feita. `curl | bash` continua proibido.

## 6. Pendências `[!]`

> Atualização de 2026-12-25 (finalização operacional) — detalhes e hashes em
> `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` e
> `docs/RELATORIO-FINAL-HOMOLOGACAO.md`.

- **SSD externo identificado de novo:** `Z:` `GASFLOW-BACKUP`, disco USB, serial
  `116AC2101219`, GUID atual `27b24345-6346-4af5-99c2-1a60916597ea` (substitui o
  GUID histórico `0a2a0bd7-...`); identidade gravada em
  `C:\ProgramData\GasFlow\backup-ssd.identity.json`.
- **Backup oficial local novo:** `20261225-130211` `COMPLETO` (manifesto,
  `SHA256SUMS`, `MANIFEST.sha256`, `STATUS`), `verify-official-backup.ps1` exit 0;
  restore isolado do bundle novo exit 0 (86 tabelas, head `c4d5e6f7a8b9`).
- **Restore a partir do SSD:** bundle legado `Z:\...\20261224-132146` restaurado em
  PostgreSQL temporário (`--network none`, `--tmpfs`) exit 0, 86 tabelas,
  `alembic=c4d5e6f7a8b9`, contagens iguais à produção; `whatsapp.tgz`
  `quick_check=ok`. Container temporário removido.
- **Gate de cifragem:** `C:` e `Z:` sem BitLocker e sem chave pública GPG;
  `sync-official-ssd.ps1` retorna `SSD_STATE=ENCRYPTION_REQUIRED` (exit 6) e
  **não** copia o bundle novo em texto claro. Cópia externa do backup atual: `[!]`
  pendente do proprietário (habilitar BitLocker com recovery key guardada fora do
  SSD ou fornecer chave pública GPG de backup).
- **Tarefas:** `consolidate-backup-tasks.ps1` continua só em dry-run (nenhuma
  tarefa alterada); aplicar `-Apply` somente após a réplica externa ficar
  comprovada. `GasFlow Official SSD Sync` agora sai com exit não zero quando o
  SSD falta/identidade divergente/sem cifragem (25/12: exit 6).
- **ACL do `.env.production`:** restringida a `SYSTEM`, `Administradores` e
  `marcos-gas\marcos gas`; ACL anterior salva em
  `C:\ProgramData\GasFlow\acl-backups\`. Conteúdo continua em texto claro `[!]`.
- `[!]` Watchdog do backup oficial ainda não instalado.
- `[!]` Retenção automática e limpeza dos diretórios vazios/sem hash não aplicadas.
- `[!]` RTO de desastre completo não homologado (só ensaios isolados).
- `[!]` Ensaio de restore ponta a ponta com backend/frontend/Caddy (não só banco/WhatsApp) não executado.
- `[!]` Exclusão de tarefas/limpeza/criptografia exigem autorização do proprietário.

## 7. Atualização 2026-12-26

- **Falha agendada:** `GasFlow Official Backup` falhou às 07:50/07:59 (Docker ->
  containers ainda subindo). Corrigido com `-DockerWaitSeconds 180`; execuções
  manuais 09:07/09:53 `COMPLETO`. **Nenhuma tarefa foi alterada**; as tarefas
  legadas `GasFlow Backup Internal`/`Watchdog` seguem Ready com
  `LastTaskResult=2147942667` (os `.sh` esperados não existem) e a consolidação
  segue em dry-run (`tasks_to_disable=2`).
- **Retenção:** `prune-official-backups.ps1` criado com dry-run padrão
  (política 7/4/6 configurável, preserva legado/inválido e o mais novo).
  Dry-run real: `TOTAL_VALID=2 TOTAL_INVALID=23 TO_PRUNE=0`.
- **Watchdog do backup oficial:** continua **não instalado**.
- **SSD:** restore validado a partir do bundle v2 do SSD; disco oscilou
  (desconectou/voltou com a mesma identidade) — verificar conexão física.
  BitLocker continua Off em `C:`/`Z:` e sem chave GPG → cópia cifrada pendente.
- **`.env.production`:** ACL restrita também no arquivo da raiz; backup em
  `C:\ProgramData\GasFlow\acl-backups\env-production-acl-20261226-092357.txt`.
- Detalhes: `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §11.

## 8. Terceiro ciclo — 2026-12-26 (10:21–11:40 UTC-3)

- **Causa do erro `2147942667`:** `0x8007010B` (ERROR_DIRECTORY) — o
  `WorkingDirectory` das tarefas legadas (`C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow-m2-global`)
  não existe. Nenhuma tarefa foi alterada ou desabilitada.
- **Preservação:** XMLs das 17 tarefas `*GasFlow*` exportados para
  `C:\ProgramData\GasFlow\task-backups\20261226-102500`.
- **Consolidação:** `consolidate-backup-tasks.ps1` dry-run continua indicando
  `tasks_to_disable=2`; `-Apply` segue bloqueado até cópia externa cifrada e
  autorização do proprietário.
- **Watchdog:** `watchdog-official-backup.ps1` criado e testado (8/8), ainda
  **não instalado** como tarefa. Execução real: `STATUS=WARN`.
- **Sync SSD:** `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6; BitLocker Off em
  `C:`/`Z:`.
- Detalhes: `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §12.

## 9. Quarto ciclo — 2026-12-26 (auditoria de criptografia do SSD; bloqueado)

- **Veredito:** `BLOQUEADO / PENDENTE DO PROPRIETÁRIO`. Fase 0 concluída;
  criptografia **não iniciada**; nenhuma recovery key gerada/armazenada;
  `AUTORIZO CRIPTOGRAFAR Z:` não solicitado; `C:` e `Z:` intactos.
- **Identidade:** `Disk 1` `116AC2101219` USB, `Z:` `GASFLOW-BACKUP` NTFS
  Healthy, GUID `27b24345-6346-4af5-99c2-1a60916597ea`; marcador confere;
  host `MARCOS-GAS`, Windows 11 Home Single Language build 26300
  (`CoreSingleLanguage`); `chkdsk Z:` somente leitura exit 0, sem problemas.
- **BitLocker/cifragem:** `C:` e `Z:` `FullyDecrypted`, `ProtectionStatus=Off`,
  `EncryptionMethod=None`, sem protetores, auto-unlock desabilitado. Feature
  opcional `BitLocker` `Enabled`, mas edição Home não suporta habilitar
  BitLocker To Go (documentação Microsoft); nenhuma ativação tentada. Método
  planejado (não executado): XTS-AES 256, volume inteiro, senha + recovery
  password 48 dígitos, sem auto-unlock; `gpg --list-keys` vazio.
- **Cópia independente:** `C:\GasFlowBackups\ssd-pre-encryption-20261226`
  (robocopy exit 1 = OK, 11.368 arquivos, 1.022,75 MiB, 0 falhas;
  `COPY_VERIFY match=11368 diff=0 missing=0`; manifesto SHA-256
  `d737260dbc64f23b688edc10ef67cb611b2ded23ae51b70744a71c9d79ac3318`; ACL
  restrita). Local prévio: 11.356 iguais, 0 divergentes, 8 ausentes.
- **Backups/sync/restore:** `verify-official-backup.ps1` `STATUS=OK`,
  `LATEST_VALID_BUNDLE=20261226-095324`, `AGE_HOURS=2.63`; `sync-official-ssd.ps1`
  `SSD_STATE=ENCRYPTION_REQUIRED`, exit 6, sem cópia nova; restore da cópia
  cifrada não executado (Fases 3–6 não iniciadas).
- **Instabilidade USB:** 123 eventos disco/NTFS em 7 dias (20, 22, 24 e
  25/12; último 25/12 12:39:34 gravação interrompida no GUID atual) e
  desconexão em 26/12 ~09:15–09:50 → gate de Fase 0 reprovado.
- **Tarefas:** nenhuma alterada; `GasFlow Official SSD Sync` Ready, última
  12:04:15 result 6, próxima 12:34:14, gatilho `PT30M`; `GasFlow Backup
  Internal`/`Watchdog` Ready com `2147942667`; `consolidate-backup-tasks.ps1
  -Apply` segue bloqueado. Modalidade A (desbloqueio manual) quebra o sync
  após reboot até o desbloqueio; B (auto-unlock) desabilitado. Proposta:
  corrigir conexão física + edição suportada **ou** GPG por arquivo com chave
  privada offline; não implementado.
- **Próximo passo:** corrigir conexão física do SSD, definir edição/alternativa
  e agendar cerimônia interativa de recovery password; depois emitir
  `AUTORIZO CRIPTOGRAFAR Z:` e executar as Fases 3–7. Logs `phase0-*.log` em
  `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`; detalhes em
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §13.
