# Backup no SSD externo (P0.9)

Proteção local dos dados do GasFlow: backup versionado em SSD externo, com
identidade de disco verificada, manifesto de integridade, restauração
comprovada e execução agendada.

Estado: **laboratório**. Produção não aprovada nesta missão.

> **P09.4 (2026-11-20) — contingência ativa:** o SSD externo está fora
> (`B15` reprovado por hardware) e o destino oficial passou a ser o **HD interno**,
> em `C:\GasFlow-Backup-Staging\GasFlow-Backups`. O engine usado também mudou:
> o backup fala com o **daemon nativo do WSL `GasFlow-HS`**, não com o Docker
> Desktop. Ver §17. O HD interno **não** é segunda cópia física: DR continua
> bloqueado.

## 1. Topologia

```
Windows 11 (host)
├── HDD interno (C:)        operação do servidor, Docker Desktop, WSL2
├── SSD externo (D:)        D:\GasFlow-Backups\<YYYYmmdd_HHMMSS>\   ← backup local
└── WSL2 Ubuntu-24.04 / GasFlow-HS   (systemd inativo nesta máquina)
        └── containers do LAB: postgres, whatsapp, backend, redis, caddy
```

O SSD é um **volume Windows**, não um device repassado ao WSL2. Por isso o
backup é orquestrado do lado Windows (`docker.exe` + Git Bash) e a tarefa
agendada é do Windows Task Scheduler. Nada depende de a distro WSL2 estar
viva.

## 2. Identidade do disco (antes de qualquer escrita)

`deploy/home-server/backup-ssd.identity` fixa:

| Campo | Valor |
|---|---|
| Serial do disco (USBSTOR) | `116AC2101219` |
| GUID do volume | `0a2a0bd7-a43f-4010-8908-4bfb0cafc5b5` |
| Letra | `D:` |
| Raiz relativa | `GasFlow-Backups` |

Antes de gravar, o script consulta o Windows (somente leitura) e exige que o
volume que contém o destino tenha **exatamente** esse GUID e esse serial, e
que o destino seja `<raiz do volume>/GasFlow-Backups`. Divergência → exit 3,
alerta CRITICAL e **nenhuma escrita**.

Não existe fallback: o script nunca grava em `/tmp`, no HDD interno ou em
outro volume quando o SSD está ausente ou trocado.

## 3. Por que Windows Task Scheduler (e não systemd no WSL2)

| Critério | Task Scheduler | systemd no WSL2 |
|---|---|---|
| Inicia sem sessão interativa | sim (no logon do usuário) | depende da distro viva |
| Estado atual da máquina | disponível | systemd inativo/instável |
| Acesso ao SSD `D:` | nativo | via `/mnt/d` (drvfs; some se o disco cair) |
| Precisa admin | não | root dentro da distro |
| Duplicidade | `MultipleInstances=IgnoreNew` | `Type=oneshot` |

Escolhido: **Task Scheduler**, tarefa `GasFlow Backup SSD`, diária às 03:15,
`StartWhenAvailable`, limite de 2 h, sem retentativa (exit 2 não entra em loop).

## 4. Conteúdo do bundle

```
<SSD>/GasFlow-Backups/<id>/
├── postgres/gasflow_lab_<id>.dump     pg_dump -Fc (consistente)
├── postgres/toc_<id>.txt              pg_restore -l (prova de legibilidade)
├── postgres/INFO.txt                  versão, database, tabelas com dados, sha256
├── whatsapp/app.db                    VACUUM INTO + PRAGMA quick_check
├── whatsapp/INFO.txt                  quick_check, tabelas, sha256
├── whatsapp/auth.tar.gz               credenciais de sessão (0600, secreto)
├── files/uploads.tar.gz               uploads/comprovantes (quando existirem)
├── config/                            compose, Caddyfile, scripts, systemd, docs
├── config/env.lab                     secreto (0600 no Git Bash; ver §15.2)
├── manifest.json                      metadados + status + sha256 por artefato
├── MANIFEST.sha256                    cobre todos os arquivos, inclusive o manifesto
└── STATUS                             COMPLETO | PARCIAL | FALHOU (+ exit_code)
```

SHA-256 é sempre recalculado **depois** da gravação, lendo o arquivo do SSD.

### Dados deliberadamente fora do backup

| Origem | Conteúdo | Motivo |
|---|---|---|
| volume `gasflow-hs-lab_gasflow_secrets` | segredos de runtime do backend | não são dados de recuperação; devem viver em cofre/selo separado e ser reemitidos na reconstrução |
| `baileys_auth` / `wwebjs_auth` | credenciais de sessão | só entram se houver arquivos; nesta instalação estão vazias, e a sessão é repareada por QR |
| `/app/export` (volume `whatsapp_export`) | relatórios `duplicados-excluidos-*.json` da deduplicação de contatos | **decisão de 19/11/2026**: é trilha de auditoria, não estado operacional. Nenhum código lê os arquivos, o restore não os consome e a base de contatos está em `whatsapp/app.db`, que vai no bundle. O relatório carrega nome/telefone das linhas removidas (PII), então duplicá-lo em mídia removível só amplia a exposição. A exclusão é **declarada em `manifest.json > exclusions`**, com contagem medida a cada execução; a deduplicação é reexecutável por `POST /contacts/dedupe` |
| `/app/backups` (volume `backups_data`) | saída do container | não é fonte de verdade; quando tiver arquivos, entra em `files/uploads.tar.gz` |

### Bundles antigos (formato anterior)

Os sete diretórios de 12–17/11 foram gerados pelo fluxo antigo e usam marcador
`OK` em vez de `STATUS`: **cinco** são legados válidos (manifesto de 26 arquivos,
rc=0), o `20261112_125709` está vazio (sem arquivo algum, sem manifesto) e o
`20261113_141558` foi marcado pelo próprio autor como incompleto
(`INCOMPLETE_BUNDLE.txt`, só o dump). Os scripts de restore selecionam apenas
bundles com `STATUS=COMPLETO`, portanto **não** restauram automaticamente o
formato antigo — eles permanecem preservados e continuam restauráveis por
caminho explícito (`restore-verify-lab.sh <dump>`).

## 5. Classificação e códigos de saída

| Código | Estado | Significado |
|---|---|---|
| 0 | COMPLETO | PostgreSQL + WhatsApp + config + hashes conferidos |
| 2 | PARCIAL | um componente obrigatório falhou (ex.: WhatsApp ausente) |
| 3 | — | preflight: disco ausente/errado, caminho inesperado, sem espaço |
| 1 | FALHOU | erro de dump/manifesto/hash divergente |
| 4 | — | já existe execução em andamento (lock) |

Um bundle só é COMPLETO se os dois bancos estiverem presentes e todos os
hashes conferirem. Hash divergente rebaixa para FALHOU.

`LAST_STATUS` guarda o estado publicado da última execução:

| Valor | Significado |
|---|---|
| `RUNNING` | execução em andamento (gravado no início) |
| `COMPLETO` | terminou com todos os hashes conferidos |
| `PARCIAL` | um componente obrigatório falhou |
| `FALHOU` | integridade/manifesto não conferiu |
| `ABORTADO` | preflight falhou (disco/caminho/espaço) — nada foi escrito |

`RUNNING` é gravado antes de qualquer coleta justamente para que um processo
morto (SIGKILL, desligamento, Task Scheduler) **não** deixe `COMPLETO` de uma
execução antiga passando por sucesso atual. Na execução seguinte, um lock
órfão gera alerta `WARNING` de "execução anterior interrompida".

## 6. Retenção

Política definida, **não aplicada automaticamente** nesta missão:

- diária: 7 bundles
- semanal: 4
- mensal: 6

Nenhum bundle antigo foi removido. A aplicação da política exige autorização
explícita e deve apagar apenas bundles com `STATUS` válido e manifesto
conferido.

## 7. Alertas

`~/.gasflow/backup-state/`:

- `alerts.log` / `alerts.jsonl` — um registro por evento (INFO/WARNING/CRITICAL)
- `LAST_STATUS` — último estado publicado
- `logs/backup-YYYYMM.log` — log detalhado da execução
- `logs/scheduled-run.log` — saída da execução agendada + código de saída
- `logs/watchdog-YYYYMM.log` — verificação pós-horário (seção 13)
- `LAST_WATCHDOG` — último resultado da verificação pós-horário

Cada execução registra uma linha `SESSAO:` com usuário, sessão Windows,
`tty` e pai do processo. Isso separa "rodou sem Docker" de "o console foi
encerrado no meio" — as duas causas possíveis de falha silenciosa.

Alertas cobertos: SSD desconectado, disco errado, caminho inesperado, falta de
espaço, backup PARCIAL, backup FALHOU, hash divergente, execução anterior
interrompida (lock órfão) e **execução agendada do dia ausente ou incompleta**
(source `backup-watchdog`).

Limitação importante: se o processo for morto de forma abrupta (por exemplo
`0xC000013A`, console encerrado), ele não consegue emitir alerta. O estado fica
em `RUNNING` (nunca `COMPLETO`), a execução seguinte emite `WARNING` de lock
órfão e a verificação pós-horário da seção 13 falha alto no mesmo dia.
**O código de saída do Task Scheduler, sozinho, não é sinal de sucesso** — ver
seção 14.

Limitação: não há push externo configurado (sem conta/serviço pago). Se
`GASFLOW_ALERT_WEBHOOK` estiver definido, o script faz POST do evento.

## 8. Segunda cópia (recuperação de desastre)

Ainda **não implementada**: exige destino externo (nuvem ou segundo disco
físico) e autorização do proprietário. Enquanto não existir, a proteção cobre
apenas falha do HDD interno, não incêndio/roubo/criptografia.

## 9. Runbook

```bash
# 0) pré-checagem sem escrever
bash deploy/home-server/backup-ssd.sh --self-check

# 1) backup manual
bash deploy/home-server/backup-ssd.sh; echo $?   # 0/2/3/1

# 2) restore verificado (usa o bundle COMPLETO mais recente)
bash deploy/home-server/restore-verify-ssd-postgres.sh
bash deploy/home-server/restore-verify-ssd-whatsapp.sh

# 3) agendamento
powershell -ExecutionPolicy Bypass -File deploy/home-server/install-backup-ssd-task.ps1
powershell -Command "Start-ScheduledTask -TaskName 'GasFlow Backup SSD'"

# 3b) verificação pós-horário (alarme se o backup do dia não aconteceu)
bash deploy/home-server/check-scheduled-backup.sh; echo $?   # 0 ok / 2 falha
powershell -ExecutionPolicy Bypass -File deploy/home-server/install-backup-watchdog-task.ps1
# remover:  ...install-backup-watchdog-task.ps1 -Remove

# 4) cenários negativos
bash deploy/home-server/tests/p09-negative-scenarios.sh

# 5) inspeção de um bundle
cd /d/GasFlow-Backups/<id> && sha256sum -c MANIFEST.sha256 && cat STATUS
```

Diagnóstico rápido:

| Sintoma | Causa provável |
|---|---|
| exit 3 "destino inexistente" | SSD desconectado ou não montado em D: |
| exit 3 "GUID do volume != esperado" | outro disco ocupou a letra D: |
| exit 3 "caminho fora de /GasFlow-Backups" | destino apontado para subpasta errada |
| exit 2 PARCIAL | container do WhatsApp (ou PostgreSQL) fora do ar |
| exit 1 FALHOU | hash divergente, dump ilegível ou manifesto inconsistente |
| `LastTaskResult=3221225786` (`0xC000013A`) | console do `bash.exe` encerrado (sessão interativa caiu / retomada de suspensão) |
| nenhum log, nenhum bundle | execução morreu antes da primeira linha — ver seção 13 e 14 |

## 10. Limitações conhecidas

- O adaptador USB expõe modelo genérico (`Mass Storage Device`,
  `MediaType: Unspecified`); SMART não é conclusivo por esse bridge.
- O disco de backup tem layout de instalação Windows (EFI/MSR/Recovery). O
  backup usa apenas `D:\GasFlow-Backups`; nenhuma partição é alterada.
- Os volumes de upload estão vazios nesta instalação: o componente `files`
  registra `arquivos=0` em vez de fingir conteúdo.
- A base do WhatsApp tem 10 listas e 0 contatos; isso é o conteúdo real do
  laboratório, não a base comercial.
- A tarefa roda em `LogonType=Interactive`: depende da sessão do usuário
  permanecer viva durante a execução. Como o `docker` CLI depende do Docker
  Desktop (que é por usuário), não é possível tornar a tarefa totalmente
  independente de sessão sem mudar a arquitetura do banco.
- O canal `Microsoft-Windows-TaskScheduler/Operational` foi habilitado em
  19/11/2026 para auditoria (seção 14). Antes disso o arquivo nem existia e
  não havia trilha de eventos.

## 11. Procedimentos de emergência

### 11.1 O backup agendado não rodou

Sintoma: `Get-ScheduledTaskInfo -TaskName 'GasFlow Backup SSD'` mostra
`LastTaskResult` diferente de 0, ou não existe bundle novo no SSD.

| `LastTaskResult` | Leitura |
|---|---|
| `0` | sucesso (bundle `COMPLETO`) |
| `2` / `1` | o script rodou e publicou `PARCIAL` / `FALHOU` — ler `STATUS` do bundle |
| `3` | preflight abortou (disco/caminho/espaço) — nenhum bundle criado |
| `3221225786` (`0xC000013A`) | processo morto por Ctrl+C/desligamento/suspensão |
| `267009` | ainda em execução |

Passos:

1. `ls -la ~/.gasflow/backup-state/` e ler `LAST_STATUS`, `alerts.log`,
   `logs/backup-YYYYMM.log`, `logs/scheduled-run.log`.
2. `Get-Service com.docker.service` e `docker version`: se o Docker Desktop
   não estiver de pé, o backup **não** roda. Isso é falha de dependência, não
   de disco.
3. Corrigir a causa (ligar Docker Desktop, reconectar o SSD) e executar o
   backup manual (`bash deploy/home-server/backup-ssd.sh`).
4. Só depois rodar `Start-ScheduledTask -TaskName 'GasFlow Backup SSD'` para
   revalidar o caminho automático.

Nunca "resolver" apagando bundle ou mexendo em partição. Um bundle `PARCIAL`
do dia anterior continua sendo a última cópia confiável.

### 11.2 O SSD não é reconhecido / letra D: mudou

1. `Get-Disk` / `Get-Volume -DriveLetter D` — conferir serial `116AC2101219` e
   GUID `0a2a0bd7-a43f-4010-8908-4bfb0cafc5b5`.
2. Se outro disco ocupou `D:`, **não** alterar `backup-ssd.identity` para
   "fazer passar": o script aborta (exit 3) de propósito.
3. Reconectar o disco correto (ou atribuir outra letra ao intruso) e rodar
   `--self-check`.

### 11.3 Preciso recuperar dados agora

1. Escolher o bundle `COMPLETO` mais recente:
   `ls -1dt /d/GasFlow-Backups/*/ | head`. **Não** usar bundle `PARCIAL`,
   `FALHOU` ou com `sha256sum -c` quebrado.
2. Validar antes de restaurar:
   `cd <bundle> && sha256sum -c MANIFEST.sha256`.
3. PostgreSQL: `bash deploy/home-server/restore-verify-ssd-postgres.sh <bundle>`
   (container descartável; serve como ensaio do restore real).
4. WhatsApp: `bash deploy/home-server/restore-verify-ssd-whatsapp.sh <bundle>`.
5. O restore para o ambiente **operacional** não é automatizado por esses
   scripts: exige janela autorizada e backup do estado atual antes de
   sobrescrever qualquer volume.

### 11.4 Suspeita de perda do SSD inteiro

A segunda cópia (seção 8) ainda não existe. Nesse cenário o GasFlow depende
apenas de: (a) bundles antigos eventualmente copiados para outro meio, e
(b) reconstrução a partir do código e dos dados ainda presentes no HDD
interno. Esse é o risco explicitamente aceito até a Fase DR ser concluída.

## 12. Homologação de laboratório vs dados reais

| Dimensão | Comprovado | Não comprovado |
|---|---|---|
| Banco PostgreSQL | dump/restore de `gasflow_lab` (69 tabelas, 299 índices, 113 constraints, 44 sequences) em container 16.15 | restore de base comercial com volume de dados real |
| WhatsApp | snapshot/restore com 10 listas e 0 contatos | base comercial (contatos, campanhas, histórico) |
| Uploads/fotos/comprovantes | componente `files` registra `arquivos=0` corretamente | caminho com arquivos reais gravados e restaurados |
| Destino | SSD físico identificado por serial + GUID | modelo real do SSD e SMART completo (bridge USB genérico) |
| Agendamento | tarefa diária 03:15 registrada e executada | execução com usuário deslogado (principal `Interactive`) |

Conclusão: o **mecanismo** de backup e restauração está homologado em
laboratório. A conclusão sobre recuperação de dados comerciais reais fica
pendente até repetir o ciclo com a base autorizada, e a recuperação de
desastre fica pendente até existir a segunda cópia.

## 13. Verificação pós-horário (watchdog)

O backup roda às 03:15. Se ele morrer sem deixar rastro, nada avisa até alguém
olhar o SSD. `check-scheduled-backup.sh` fecha essa lacuna respondendo uma
pergunta por dia: **a execução agendada de hoje aconteceu, terminou com exit 0
e deixou um bundle `COMPLETO` no SSD?**

Não faz backup, não apaga nada e não reinicia a tarefa. Só verifica e alarme.

```bash
bash deploy/home-server/check-scheduled-backup.sh   # 0 ok / 2 falha
```

O que ele reprova:

| Condição | Mensagem |
|---|---|
| nenhuma execução agendada no log | `nenhuma execucao agendada registrada` |
| execução do dia esperado ausente | `execucao agendada de <data> nao aconteceu` |
| última execução com exit != 0 | `terminou exit=N (nao e COMPLETO)` |
| `LAST_STATUS` preso em `RUNNING` > 90 min | `continua marcada RUNNING ... processo morto no meio` |
| `LAST_STATUS` = `ABORTADO` | `ultimo estado publicado foi ABORTADO` |
| bundle do dia ausente no SSD | `nenhum bundle <stamp>* existe` |
| bundle do dia com `STATUS` != `COMPLETO` | `STATUS='PARCIAL' (esperado COMPLETO)` |

Execução real (19/11/2026, após o backup de 11:50):

```
2026-11-19T11:55:49-03:00 verificacao: esperado=2026-11-19 ultima_execucao=2026-11-19 ultimo_exit=0 destino=/d/GasFlow-Backups
2026-11-19T11:55:50-03:00 OK: backup de 2026-11-19 comprovado (bundle 20261119_115040, exit=0)
WATCHDOG_EXIT=0
```

Caminhos de falha exercitados em sandbox (`GASFLOW_BACKUP_STATE=mktemp -d`),
sem tocar no estado real:

```
FALHA: nenhuma execucao agendada registrada em .../logs/scheduled-run.log (backup diario nao esta rodando)   [exit=2]
FALHA: execucao iniciada em 2026-11-19T07:57:20-03:00 continua marcada RUNNING ha mais de 90min (processo morto no meio)   [exit=2]
```

Agendamento (tarefa separada, diária 06:00, `StartWhenAvailable`,
`MultipleInstances=IgnoreNew`, limite 15 min):

```powershell
powershell -ExecutionPolicy Bypass -File deploy/home-server/install-backup-watchdog-task.ps1
powershell -ExecutionPolicy Bypass -File deploy/home-server/install-backup-watchdog-task.ps1 -Remove
```

Estado após instalação em 19/11: `State=Ready`, execução ao vivo
`LastRunTime=19/11/2026 11:58:43`, `LastTaskResult=0`,
`NextRunTime=20/11/2026 06:00:00`, `LAST_WATCHDOG` = `OK / date=2026-11-19 /
bundle=20261119_115040`.

Ajuste fino: `GASFLOW_WATCHDOG_GRACE_MIN` (default 90) define a margem depois
das 03:15 antes de exigir o bundle do dia.

## 14. Auditoria do agendador (canal Operational)

Até 19/11/2026 o canal `Microsoft-Windows-TaskScheduler/Operational` estava
desabilitado e o arquivo `…TaskScheduler%4Operational.evtx` **nem existia**:
não havia nenhuma trilha de eventos do Windows para explicar falhas da tarefa.
O canal `Maintenance` (habilitado) não registra tarefas do usuário.

Estado anterior registrado antes da mudança: `enabled=false`,
`retention=false`, `autoBackup=false`, `maxSize=10485760`, sem arquivo.

```bash
# habilitar (requer administrador)
wevtutil sl Microsoft-Windows-TaskScheduler/Operational /e:true
# REVERTER (volta exatamente ao estado anterior)
wevtutil sl Microsoft-Windows-TaskScheduler/Operational /e:false
```

Nada mais é alterado: nem política de retenção, nem tamanho, nem GPO. Em
Git Bash use `MSYS_NO_PATHCONV=1`, senão `/e:true` é convertido em caminho.

Sequência real capturada para uma execução (bundle `20261119_115040`):

| Hora | ID | Significado |
|---|---|---|
| 11:50:35 | 325 | instância colocada na fila |
| 11:50:35 | 110 | tarefa acionada por gatilho/solicitação |
| 11:50:35 | 129 | processo criado (`C:\Program Files\Git\bin\bash.exe`) |
| 11:50:35 | 100 | instância iniciada |
| 11:50:35 | 200 | ação iniciada |
| 11:51:51 | 201 | ação concluída, **código de retorno 0** |
| 11:51:51 | 102 | instância concluída |

Falha correspondente (execução de 11:45, exit 2):

```
O Agendador de Tarefas concluiu a tarefa "\GasFlow Backup SSD" com sucesso ... com código de retorno 2147942402.
```

Duas conclusões que importam para operação:

1. **201 diz "com sucesso" mesmo com retorno não-zero.** Quem olhar só a
   mensagem acredita em sucesso. `LastTaskResult` mostra `2`.
2. O retorno aparece como `HRESULT`: `2` → `0x80070002` (`2147942402`),
   indistinguível de "arquivo não encontrado". Por isso a fonte de verdade é
   `STATUS`/`manifest.json`/`LAST_STATUS` no SSD e em `~/.gasflow/backup-state`,
   não o código do agendador.

### Reconstrução do incidente de 19/11 08:08

Fatos verificados (somente leitura, com privilégio administrativo):

- `LastTaskResult=3221225786` (`0xC000013A`, `STATUS_CONTROL_C_EXIT`);
- nenhuma linha em `scheduled-run.log`, nenhum bundle;
- `LastBootUpTime=18/11 07:54:45` — **sem reboot** desde então;
- 18/11 15:19:11 Kernel-Power **42** (suspensão) e 15:19:41 **107** (retomada);
- 19/11 08:02:17 Kernel-General **1** (retomada/ajuste de hora);
- tarefa dispara às 08:08:38 (recuperação do horário perdido de 03:15);
- de 08:07 a 08:45, **92** eventos `LiveKernelEvent 141` (watchdog) no log
  Application — sessão instável na janela exata da execução;
- **zero** ocorrências de `bash.exe` em Windows Error Reporting;
- `RunOnlyIfIdle=False` → `StopOnIdleEnd=True` é inerte (descartado).

Leitura: o script não falhou — o **console** que hospedava o `bash.exe` foi
encerrado durante uma retomada de suspensão com a sessão degradada, e com ele
o processo, antes da primeira linha de log. `0xC000013A` é exatamente
"console fechado", não erro de código. Docker Desktop também não sobrevive à
suspensão, o que explica o PostgreSQL fora do ar (e o `fsync` de ~35 min na
retomada).

Mudanças de 16–18/11 mostram padrão anterior diferente: Kernel-Power **41** +
`6008` nos boots, ou seja, desligamentos que não completaram (o log para antes
da energia cair). Nesses dias a causa é energia/desligamento, não o console.

## 15. P09.1-R — lacunas fechadas (19/11/2026)

Rodada de fechamento documental/técnico. Nenhum bundle foi alterado, nenhum
backup físico novo foi gerado (contagem permanece 17) e nada foi commitado.
Evidência completa: `evidence-p09-ssd-backup-20261118/13-P091R-B13-SECRETS-SCHEDULER-DISK.md`.

### 15.1 `whatsapp_export` (`/app/export`) — encerrado

Classificação: **derivado de auditoria, não estado operacional**. Justificativa
técnica verificada em código:

| Verificação | Resultado |
|---|---|
| Quem grava | só `whatsapp/src/dedupe.ts` (`export/duplicados-excluidos-<ts>.json`), quando a deduplicação remove/consolida linhas |
| Quem lê | ninguém — as rotas devolvem apenas o nome do arquivo; o restore não o consome |
| Fonte da verdade | `whatsapp/app.db`, incluído no bundle |
| Reexecutável | `POST /contacts/dedupe` (ou `/customers/sync`) |
| Conteúdo atual | 0 arquivos / 0 bytes desde 28/10 |
| PII | sim: `{id, name, phone}` das linhas removidas |

Consequência: continua fora do backup, mas agora **declarado** em
`manifest.json > exclusions` (componente, volume, motivo, decisão, se é
reconstruível, se contém PII e a contagem medida no momento). `contents_at_backup`
é medido por execução com montagem `ro`; em modo sandbox fica `null`.

Reconstrução do que foi excluído: chamar `POST /api/contacts/dedupe` com a API
key de serviço. Nada operacional depende disso.

### 15.2 Secrets e confidencialidade — PENDENTE

Inventário do que o bundle carrega: `config/env.lab` (variáveis sensíveis:
`ADMIN_PASSWORD`, `POSTGRES_PASSWORD`, `MARCOS_GAS_API_KEY`,
`GASFLOW_SERVICE_KEY`, `ALERTS_WEBHOOK_SECRET`, `GRAFANA_ADMIN_PASSWORD`,
`WA_CRITICAL_WEBHOOK_URL`) e, quando existir, `whatsapp/auth.tar.gz`. Hoje
**nenhum** dos 17 bundles tem `auth.tar.gz` (`auth_files=0`).

Nenhum valor aparece em log, manifesto ou evidência (varredura por
`(PASSWORD|SECRET|API_KEY|TOKEN)=` em `evidence-*/` e em
`~/.gasflow/backup-state/`: zero arquivos).

**O que está errado hoje:**

- `D:` está `FullyDecrypted`, `ProtectionStatus=Off`, `EncryptionMethod=None`
  (`Get-BitLockerVolume` e `manage-bde -status` concordam) — o SSD não tem
  criptografia alguma;
- `chmod 600` no Git Bash **não** vira ACL no NTFS: `config/env.lab` sai com
  `Usuários autenticados:(M)` e `Usuários:(RX)`, e a raiz
  `D:\GasFlow-Backups` também dá **Modify** a usuários autenticados.

Correção sugerida (exige autorização, não aplicada):

```powershell
icacls "D:\GasFlow-Backups" /inheritance:r `
  /grant "Administradores:(OI)(CI)F" /grant "SYSTEM:(OI)(CI)F" `
  /grant "marcos gas:(OI)(CI)F"
```

### 15.3 Arquitetura recomendada de proteção e recuperação de chave

**Camada 1 — GPG por arquivo (recomendada).** Cifrar somente o que é segredo
(`config/env.lab` e `whatsapp/auth.tar.gz`) com a chave **pública** do backup:

```bash
gpg --encrypt --recipient <fingerprint> --output config/env.lab.gpg config/env.lab
```

- não pede senha para cifrar → backup continua 100% não interativo;
- a chave pública fica versionada (`deploy/home-server/backup-recipient.asc`);
- a chave **privada** nunca fica no servidor nem no SSD;
- o resto do bundle segue legível (dados de negócio, não credenciais), o que
  mantém o restore simples;
- `manifest.json` deve passar a declarar `secrets.encrypted: true` e o
  fingerprint.

**Camada 2 — BitLocker To Go com senha (opcional).** Protege o volume inteiro,
ao custo de desbloqueio manual antes da janela. **Não** usar auto-unlock: é
preso à máquina e inútil se o PC for perdido.

**Recuperação da chave:**

1. `gpg --quick-generate-key "GasFlow Backup <backup@lab>" rsa3072 encr 0` (uma vez).
2. Exportar a pública para o repositório e registrar o fingerprint aqui.
3. Exportar a privada duas vezes, em mídias offline distintas, cada uma em
   envelope lacrado com custodiosos diferentes; anotar só o fingerprint.
4. Passphrase guardada separadamente da chave (cofre físico).
5. Teste trimestral: decifrar um arquivo fictício com a chave do envelope, em
   outra máquina, registrando data e responsável.
6. Restauração em máquina nova: `gpg --import` da chave privada →
   `gpg --decrypt config/env.lab.gpg > .env.lab` → restore normal.
7. Suspeita de vazamento: novo par, re-cifrar bundles correntes, revogar o anterior.

Comparação resumida (detalhe no relatório 13 §3.2): BitLocker com senha quebra o
backup não assistido; auto-unlock não sobrevive à perda do PC; DPAPI/EFS são
presos ao usuário/máquina; 7-Zip e VeraCrypt não estão instalados; GPG já está
disponível em `C:\Program Files\Git\usr\bin\gpg.exe`.

### 15.4 Segunda cópia (B1) — segue bloqueada

Reinspeção: 2 discos (TOSHIBA SATA interno + "Mass Storage Device" USB com
serial `116AC2101219`), nenhum mapeamento (`net use` vazio), nenhum destino de
rede. A pasta OneDrive está no disco interno — não é cópia independente.
Requisito mínimo: ≥ 120 GB, cópia *pull* dos bundles `COMPLETO` verificados por
`MANIFEST.sha256`, retenção própria, restauração pelos mesmos
`restore-verify-ssd-*`.

### 15.5 Agendador (B11) — o que é fato e o que é hipótese

Fatos (XML da tarefa + eventos): `LogonType=InteractiveToken`, ação
`C:\Program Files\Git\bin\bash.exe` com `run-scheduled-backup.sh`, sem
`RunLevel` elevado, `IgnoreNew`, `StartWhenAvailable=true`, limite de 2 h,
gatilho diário 03:15; `IdleSettings.StopOnIdleEnd=true` é inerte porque
`RunOnlyIfIdle` não existe. O evento **201** escreve "concluiu a tarefa com
sucesso" mesmo com retorno não-zero e entrega o código convertido em HRESULT —
caso real capturado: `ResultCode=2147942402` (`0x80070002`) para um `exit 2`.
Logo, `ResultCode` não serve como fonte de verdade: use `STATUS`,
`manifest.json` e `LAST_STATUS`.

Provável, sem prova: que a retomada da suspensão (Kernel-Power 42/107 em
18/11 15:19, Kernel-General 1 em 19/11 08:02, 92 `LiveKernelEvent 141` entre
08:07 e 08:45) tenha derrubado o console do `bash.exe` às 08:08 — proximidade
temporal não é causalidade.

Irrecuperável: os eventos de 08:08 (canal desabilitado até 19/11 ~11:44) e o
`LastTaskResult` original (sobrescrito; `3221225786` sobrevive só no relatório
09).

**Pendentes de teste, dependentes do proprietário:** bloqueio de tela, logoff e
reboot durante a execução (esperado: `0xC000013A`/`ABORTADO` com o watchdog
alertando às 06:00).

### 15.6 Instabilidade do dispositivo USB (B15)

`D:` ficou fora por ~1 minuto com o disco em `Online/Healthy`. Evidência:
273 eventos `disk 51` + 10 `disk 153` em 9 dias, **todos** no `Harddisk1`
(o SSD `116AC2101219`), e o volume re-enumerado (`HarddiskVolume19` →
`HarddiskVolume27`) na janela do incidente. Pagefile está só em `C:`. Nenhum
dado perdido (17 bundles íntegros, `sha256sum -c` rc=0).

Conclusão: **causa provável = instabilidade do dispositivo/barramento USB;
causa física (cabo, porta, hub, energia) não determinada** — exige ação do
proprietário. Um backup que caia no meio é detectado por hash/`STATUS` e pelo
watchdog, mas o dia fica sem bundle novo.

### 15.7 Inventário dos 17 bundles

| Classe | Quantidade | Situação |
|---|---|---|
| Atuais `COMPLETO` (manifest + STATUS) | 9 | `sha256sum -c MANIFEST.sha256` rc=0 em todos |
| Legados válidos (`OK`, sem STATUS) | 5 | rc=0; restauráveis por caminho explícito |
| Legado incompleto autodeclarado (`20261113_141558`) | 1 | `INCOMPLETE_BUNDLE.txt`; não usar |
| Incompleto sem manifesto (`20261119_114550`) | 1 | ignorado pela auto-seleção (sem `STATUS`) |
| Diretório vazio (`20261112_125709`) | 1 | sem evidência; não usar, não remover |
| **Total** | **17** | 9+5+1+1+1 |

> Correção P09.1-S: a versão anterior desta tabela somava 18 porque contava o
> `20261113_141558` em duas linhas (legado e incompleto). Ver §15.8.

Nenhum bundle foi removido, renomeado ou sobrescrito.

### 15.8 Reconciliação P09.1-S (19/11/2026, 13:40)

Rodada de consistência: nenhum backup foi gravado em `D:`, nenhum bundle
alterado, nada commitado. Evidência: `evidence-p09-ssd-backup-20261118/14-P091S-RECONCILIACAO.md`.

**Inventário reconciliado — 17 diretórios** (9 atuais `COMPLETO`, 5 legados
válidos, 1 legado incompleto, 1 incompleto sem manifesto, 1 vazio). A tabela
de §15.7 somava 18 por contar o `20261113_141558` duas vezes; corrigida.

| Diretório | STATUS | manifest.json | MANIFEST | Arq. | Hash | Classe |
|---|---|---|---|---|---|---|
| 20261112_125709 | — | não | não | 0 | n/a | vazio |
| 20261112_131612 | — | não | 26 | 28 | rc=0 | legado válido |
| 20261113_084446 | — | não | 26 | 28 | rc=0 | legado válido |
| 20261113_141558 | — | não | 2 | 5 | rc=0 | incompleto |
| 20261113_141755 | — | não | 26 | 28 | rc=0 | legado válido |
| 20261116_151437 | — | não | 26 | 28 | rc=0 | legado válido |
| 20261117_092436 | — | não | 26 | 28 | rc=0 | legado válido (restore testado) |
| 20261118_141924 | COMPLETO | sim | 25 | 28 | rc=0 | atual — `manifest.json` fora do hash |
| 20261118_142149 | COMPLETO | sim | 26 | 28 | rc=0 | atual |
| 20261118_144034 | COMPLETO | sim | 29 | 31 | rc=0 | atual |
| 20261118_144848 | COMPLETO | sim | 30 | 32 | rc=0 | atual |
| 20261118_151226 | COMPLETO | sim | 30 | 32 | rc=0 | atual |
| 20261118_151353 | COMPLETO | sim | 31 | 33 | rc=0 | atual |
| 20261119_094928 | COMPLETO | sim | 31 | 33 | rc=0 | atual |
| 20261119_101937 | COMPLETO | sim | 31 | 33 | rc=0 | atual |
| 20261119_114550 | — | não | não | 7 | n/a | incompleto |
| 20261119_115040 | COMPLETO | sim | 31 | 33 | rc=0 | atual (vigente) |

Cobertura do hash: nos bundles atuais ficam fora apenas `MANIFEST.sha256` (não
pode conter o próprio hash) e `STATUS` (escrito depois). **Exceção:** o
`20261118_141924` também deixa `manifest.json` fora do manifesto — anomalia
pontual, sem impacto nos demais.

**Restauração de formato antigo — comprovada.** Dump do `20261117_092436` copiado
para `%TEMP%` (sha256 conferido contra o `.sha256` do bundle e contra o
`MANIFEST.sha256`), restaurado em `postgres:16-alpine` descartável com `PGDATA`
em tmpfs, sem volume de produção: `pg_restore` exit 0, **77 tabelas**, 19 com
linhas, `auth_audit_log=122`, `clients=23` — igual ao `tables=77` do marcador
`OK`. Conclusão: o formato antigo **é restaurável**, mas pelo caminho manual/
`restore-verify-lab.sh`; o script SSD o rejeita (exit 3) por não ter
`manifest.json`. Os três bundles inválidos também são rejeitados com exit 3,
antes de qualquer escrita.

**B13 — estado operacional × histórico de auditoria.** O estado é reconstruível
(`POST /api/contacts/dedupe`, com `app.db` no bundle). O **histórico não é**: os
relatórios registram o que foi removido e quando, e uma nova execução cria um
novo relatório — não recupera o anterior. Perder esse histórico não afeta a
operação, mas remove a prova de mesclagens antigas; aceitar essa perda é decisão
do proprietário. A exclusão do backup permanece, agora declarada no manifesto.

**Agendador — achado novo.** `LogonType=Interactive` e `RunLevel=Limited` nas
**duas** tarefas, e `"AutoStart": false` no Docker Desktop: após reiniciar, o
engine só sobe quando alguém abre o Docker Desktop — às 03:15 isso significa
falha. Somado à dependência de `C:\Program Files\Git` e do caminho fixo dentro do
OneDrive, B11 fica **MITIGADO** (o watchdog detecta), não resolvido.

**Destino físico.** Sem escrita nova. 273 `disk 51` + 10 `disk 153` no
`Harddisk1` em 9 dias e re-enumeração de volume: **NÃO VALIDADO PARA
CONTINUIDADE DE BACKUP** até inspeção física (cabo/porta/hub) e observação de
7 dias limpos. `Healthy` do `Get-Disk` é instantâneo e não contradiz o histórico.

**Procedimentos preparados, não aplicados:** ACL restritiva em
`D:\GasFlow-Backups` (com `/save` para reversão) e cifra GPG por arquivo com
chave privada offline — ambos no relatório 14, §5 e §6. Confidencialidade segue
**PENDENTE**.

### 15.9 P09.2 — estabilização executada (19/11/2026, 14:10–14:45)

Rodada de execução (não de auditoria). Evidência:
`evidence-p09-ssd-backup-20261118/15-P09-2-ESTABILIZACAO.md`.

**O que foi feito de fato**

1. **ACL restritiva aplicada em `D:\GasFlow-Backups`** — herança desligada,
   `Usuários autenticados` e `Usuários` removidos, acesso só para `SISTEMA`,
   `Administradores` e o SID do proprietário (`*S-1-5-18`, `*S-1-5-32-544`,
   `*S-1-5-21-…-1001`, todos `(OI)(CI)F`). Reversão salva em
   `~/.gasflow/backup-state/acl-gasflow-backups-before.txt`
   (`icacls "D:\" /restore …`). Validado: escrita/leitura do proprietário,
   `--self-check` rc=0, 17 bundles intactos.
2. **Cifragem GPG implementada** em `backup-ssd.sh` (detalhes abaixo), com
   testes reais de cifra, restauração, hash divergente, chave errada e chave
   ausente.
3. **Watchdog ampliado**: hash do bundle do dia, cifragem declarada × real e
   presença da chave pública.
4. **`AutoStart` do Docker Desktop** passou a `true` (backup do JSON em
   `~/.gasflow/backup-state/docker-settings-store.json.bak`).

**Dispositivo novo: não conectado.** `Get-Disk` mostra apenas o disco interno
(`6142P49HT`) e o SSD instável (`116AC2101219`). Nada foi formatado, a
identidade **não** foi trocada e os 17 bundles seguem no lugar. Para concluir:
conectar o dispositivo (≥ 120 GB, USB 3.x, sem hub) e avisar — a troca de
identidade e a ACL no novo destino vêm em seguida.

**Como a cifragem funciona**

- Ativação: `GASFLOW_BACKUP_GPG_RECIPIENT=<fingerprint>` em
  `backup-ssd.identity` (ou no ambiente). Definido ⇒ obrigatória.
- Todo artefato com dado comercial/PII nasce em rascunho local 0700
  (`$STATE_DIR/.stage-$$`), é cifrado (`gpg --encrypt --cipher-algo AES256`) e
  só o `.gpg` chega ao SSD. `config/` (com `env.lab`) vira
  `config.tar.gz.gpg`.
- `MANIFEST.sha256` cobre o **ciphertext**; `manifest.json > encryption` guarda
  algoritmo, fingerprint, componentes protegidos e `plaintext_sha256`.
- Falha de cifra → `FALHOU`; chave pública ausente → exit 3 **antes** de
  escrever. O bundle nunca fica `COMPLETO` com texto claro.
- Restauração (`restore-verify-ssd-postgres.sh` / `-whatsapp.sh`) identifica o
  `.gpg`, confere o manifesto, exige chave secreta, decifra em diretório 0700,
  confere o `plaintext_sha256` e apaga o temporário no `trap EXIT`.
- Sem `GASFLOW_BACKUP_GPG_RECIPIENT` o formato antigo continua sendo gerado —
  é o que mantém os 17 bundles históricos restauráveis.

**Chave de produção: ainda não existe (decisão e custódia do proprietário).**
O chaveiro da máquina tem **0 chaves** hoje, e o backup continua em texto claro
até este passo. Procedimento (executar no servidor, uma vez):

```bash
# 1) gerar par com passphrase (a privada NUNCA sai deste passo em claro)
gpg --quick-generate-key "GasFlow Backup <backup@gasflow.local>" rsa3072 encr 0
FP=$(gpg --with-colons --list-keys backup@gasflow.local | awk -F: '/^fpr:/ {print $10; exit}')
echo "fingerprint=$FP"   # anotar em local físico (envelope)

# 2) exportar pública (vai no servidor) e privada (vai para as 2 cópias offline)
gpg --armor --export "$FP" > deploy/home-server/backup-recipient.asc
gpg --armor --export-secret-keys "$FP" > /media/<midia-offline>/gasflow-backup-secret.asc

# 3) ativar a cifragem no backup
echo "GASFLOW_BACKUP_GPG_RECIPIENT=$FP" >> deploy/home-server/backup-ssd.identity

# 4) recuperação em outra máquina (prova de DR da chave)
gpg --import gasflow-backup-secret.asc && gpg --list-secret-keys
```

Custódia: **duas** cópias offline da privada, em mídias distintas, com
custodiosos distintos; senha da passphrase guardada separada das mídias; nunca
no repositório, no SSD, no manifesto ou em log. A execução agendada das 03:15
**não** pede senha (só a chave pública é usada para cifrar). Restaurar em outro
computador só é considerado comprovado depois de executado de fato.

**Pendências do proprietário:** chave GPG + custódia; dispositivo USB novo;
segunda cópia (B1); logoff/reboot com o agendador (B11); 7 dias sem `disk 51`
no dispositivo em uso (B15).

---

## 16. P09.3 — Recuperação do USB, contingência no HDD e limpeza (19/11/2026)

Evidência: `evidence-p09-ssd-backup-20261118/16-P09-3-RECUPERACAO-USB.md`.

### 16.1 Contingência local (não é segunda cópia)

Antes de qualquer operação destrutiva no USB, os 17 diretórios foram copiados
para `C:\GasFlow-Backup-Staging\GasFlow-Backups` (fora do OneDrive, ACL só
`SISTEMA` + `Administradores` + proprietário):

- 435/435 arquivos com SHA-256 idêntico ao USB, 0 ausentes, 0 extras, 0
  divergências de tamanho; 187/187 diretórios; 6 diretórios vazios preservados.
- 15 manifestos antigos revalidados (`sha256sum -c` rc=0 em todos).
- Inventário independente: `C:\GasFlow-Backup-Staging\GasFlow-Backups-SHA256.txt`.
- Log da cópia: `~/.gasflow/backup-state/logs/robocopy-staging-20261119.log`.

Esta cópia fica no **mesmo HDD** do sistema operacional: protege contra falha
do pendrive, **não** contra falha do PC. B1 continua aberto.

### 16.2 Dispositivo `116AC2101219` — REPROVADO

O dispositivo lê tudo, mas não sustenta escrita: `Format-Volume` devolve
`Invalid Parameter`, `format.com` devolve `Parâmetro incorreto` em 0%, e
`diskpart clean` aborta com `Objeto não localizado` (o disco desaparece do
barramento durante a escrita). Após as tentativas o disco está em `RAW`, sem
volume, e a tabela de partições não persiste (`Initialize-Disk` reporta sucesso,
`New-Partition` responde "disk has not been initialized"). `Repair-Volume -Scan`
e `chkdsk /scan` nunca funcionaram: o dispositivo não sustenta snapshot VSS.

Não há como recuperar este pendrive por software. Ele **não deve** ser
reaproveitado como destino de backup. Antes de descartá-lo, se houver
necessidade de recuperação forense, tratar como mídia somente leitura.

### 16.3 Consequências operacionais

- `D:` não existe ⇒ `backup-ssd.sh` aborta com **exit 3** (destino ausente) e o
  watchdog registra a falha. Nenhum bundle pode ser corrompido por isso.
- `backup-ssd.identity` foi **mantido como está** de propósito: enquanto não
  houver volume com o GUID esperado, o script deve recusar o destino.
- A ACL de `D:\GasFlow-Backups` deixou de existir com o volume; deve ser
  reaplicada ao novo destino.
- Enquanto não houver destino, a única cópia dos bundles é a contingência do
  HDD interno — não remova `C:\GasFlow-Backup-Staging`.

### 16.4 Próximo dispositivo

Ao conectar um pendrive novo (≥ 128 GB, USB 3.x, direto na porta, sem hub):

1. `Get-Disk` → confirmar serial/GUID do dispositivo novo (nunca pela letra).
2. Criar volume NTFS rotulado `GASFLOW_BACKUPS`.
3. Aplicar ACL restritiva e salvar a ACL anterior.
4. Atualizar `backup-ssd.identity` (`GASFLOW_BACKUP_SERIAL`,
   `GASFLOW_BACKUP_VOLUME_GUID`, `GASFLOW_BACKUP_SIZE_GB`).
5. Recopiar a contingência do HDD para o dispositivo e revalidar os hashes.
6. Rodar teste de escrita/leitura/`sha256sum` e observar `disk 51` por 7 dias
   antes de considerar o destino aprovado.

### 16.5 Limpeza executada

1.642 MB liberados em `%TEMP%` (diretórios `gasflow-tests-*`,
`gasflow-manifest-*`, `gasflow-ledger-*`, `gasflow-antiban-*`,
`gasflow-print-test-*`, `gasflow-routes-*`, `gf-cfg-test-*`, `tmp*.db.backups`,
`_MEI*` de extração PyInstaller e `wct*.tmp` de instalador), mais 7,4 MB de
temporários com mais de 30 dias. Nada de repositório, worktree, `node_modules`,
volume Docker, banco operacional, evidência P09 ou arquivo pessoal foi tocado.

## 17. P09.4 — Contingência no HD interno (2026-11-20)

Enquanto não houver uma segunda mídia física funcional (B15 reprovado, B1 aberto),
o backup roda no **HD interno**, com o mesmo mecanismo de identidade, manifesto e
restauração comprovada. Esta seção é a fonte de verdade do destino ativo.

### 17.1 Topologia em vigor

```
HDD interno (C:, TOSHIBA MQ04ABF100, serial 6142P49HT)
└── C:\GasFlow-Backup-Staging\GasFlow-Backups\<YYYYmmdd_HHMMSS>\   ← destino ativo
        postgres/ whatsapp/ files/ config/
        manifest.json  MANIFEST.sha256  STATUS

WSL2 GasFlow-HS  →  daemon Docker NATIVO  →  stack gasflow-m2-lab
    gasflow-hs-lab-postgres   (fonte dos dados)
    gasflow-hs-lab-whatsapp
```

O destino adotado é o diretório de staging já existente: **nada foi movido** e os
17 bundles históricos continuam no mesmo lugar, agora como raiz oficial. Fora do
repositório, fora do OneDrive, ACL restrita a proprietário/Administradores/SISTEMA.

### 17.2 Mudança de engine (correção de defeito)

O script falava com o **Docker Desktop** (`npipe:////./pipe/dockerDesktopLinuxEngine`),
um engine separado que hospeda uma cópia antiga do banco: 69 tabelas contra as 77
do engine nativo (as 8 ausentes eram `auth_qr_challenge`, `client_addresses`,
`client_tag`, `client_tag_link`, `client_vip_history`, `product_segment_price`,
`service_credential`, `whatsapp_account`). Bundles "COMPLETO" estavam sendo gerados
a partir da base errada.

Agora todo comando docker atravessa `wsl.exe -d GasFlow-HS` (`GASFLOW_DOCKER_MODE=wsl`)
e os volumes do projeto correto (`gasflow-m2-lab_*`). Saídas binárias (`pg_dump`,
`docker cp`, `tar`) são redirecionadas **dentro** da distro, para não atravessar o
pipe do `wsl.exe`.

### 17.3 Identidade do destino

`deploy/home-server/backup-internal.identity`:

| Campo | Valor |
|---|---|
| Serial do disco | `6142P49HT` (TOSHIBA MQ04ABF100, SATA, `IsBoot`) |
| GUID do volume | `a40b8d1c-5236-422f-bc80-5c80a6a7ef1f` (Volume C:) |
| Raiz absoluta (obrigatória) | `/c/GasFlow-Backup-Staging/GasFlow-Backups` |
| Folga mínima | 20.480 MB (`MIN_FREE_MB`) |

Além de GUID + serial, o script exige que o destino seja **exatamente** a raiz
autorizada — um `GASFLOW_BACKUP_DEST` apontando para outro diretório do mesmo
volume aborta com `exit 3`.

### 17.4 Agendamento

`deploy/home-server/install-backup-internal-task.ps1` registra:

| Tarefa | Horário | Execução |
|---|---|---|
| `GasFlow Backup Internal` | 03:15 | `wscript.exe` oculto → `run-scheduled-backup.sh` |
| `GasFlow Backup Internal Watchdog` | 06:00 | verifica bundle, `MANIFEST.sha256` e cifragem declarada |

- Logon **S4U**: roda na sessão 0, sem console → imune ao `0xC000013A`
  (`STATUS_CONTROL_C_EXIT`) que matava as tarefas `Interactive` quando a sessão caía.
- O `.vbs` lança o bash **sem janela e aguardando o término**, então o Task
  Scheduler registra o exit code real (não "iniciou").
- `MultipleInstances=IgnoreNew` + lock em `~/.gasflow/backup-state/backup.lock`.
- As tarefas antigas do SSD (`GasFlow Backup SSD` e `... Watchdog`) estão
  **desabilitadas**, não removidas: reativar quando houver mídia nova.
- O timer `gasflow-lab-backup.timer` do WSL foi **desabilitado**: rodava às 03:15 e
  fazia um `pg_dump` concorrente na mesma base, só de PostgreSQL e sem manifesto.
  Os dumps antigos em `/var/backups/gasflow-lab` foram preservados.

### 17.5 Retenção

`GASFLOW_BACKUP_KEEP` (default **30**), aplicada só quando o bundle novo está
`COMPLETO` e verificado:

- remove apenas os mais antigos, um por um, com linha no log;
- nunca remove o bundle da execução corrente;
- `KEEP=0` desativa.

Com 19 bundles hoje, nada é removido. Os 17 históricos seguem intactos.

### 17.6 Criptografia — ainda **inativa**

O código de cifragem (GPG por arquivo, AES256, rascunho local 0700) continua no
script e testado, mas **nenhuma chave existe**: o chaveiro tem 0 chaves e não foi
gerada chave privada sem custódia definida (B17). Os bundles atuais estão em texto
claro — inclusive `config/env.lab` — protegidos apenas pela ACL do diretório.

### 17.7 Limitações conhecidas

- **Sem redundância física**: mesmo disco do SO e do banco. Não cobre falha de disco,
  incêndio, roubo ou ransomware. DR segue bloqueado (B1).
- Uploads/fotos seguem vazios na instalação (B6); o bundle registra `empty`.
- Base comercial do WhatsApp ainda não é a de produção (B7).
- A restauração foi comprovada em PostgreSQL descartável; restore sobre o banco
  oficial continua fora de escopo (B4).

### 17.8 Procedimento de restauração (HD interno)

```bash
# 1. escolher o bundle mais recente aprovado
bundle=$(ls -1d /c/GasFlow-Backup-Staging/GasFlow-Backups/2026* | tail -1)
cd "$bundle" && sha256sum -c MANIFEST.sha256

# 2. restaurar o dump em um PostgreSQL temporário (nunca no banco oficial)
docker run -d --name gasflow-restore -e POSTGRES_USER=gasflow_lab \
  -e POSTGRES_PASSWORD=tmp -e POSTGRES_DB=gasflow_restore postgres:16-alpine
docker cp postgres/*.dump gasflow-restore:/tmp/restore.dump
docker exec gasflow-restore pg_restore -U gasflow_lab -d gasflow_restore \
  --no-owner --no-privileges /tmp/restore.dump

# 3. devolver o WhatsApp: copiar whatsapp/app.db para o volume de dados
#    (com o container parado) e conferir PRAGMA integrity_check
```

### 17.9 Volta para o SSD (quando houver mídia nova)

1. `Get-Disk` → atualizar `backup-ssd.identity` com serial/GUID do disco novo.
2. `install-backup-ssd-task.ps1` → reativar as tarefas do SSD.
3. `install-backup-internal-task.ps1 -Remove` → retirar as tarefas internas.
4. Rodar `backup-ssd.sh --self-check` e depois uma execução completa.

`backup-ssd.sh` aceita qualquer identidade; nada do código precisa ser revertido.

---

## 18. Atualização 2026-12-25 — SSD reconectado (identidade atual)

- SSD externo reconectado em `Z:` (`GASFLOW-BACKUP`, NTFS, disco USB
  `Mass Storage Device`, serial `116AC2101219`, `Disk 1`, não é disco de
  sistema/boot, saúde `Healthy`).
- **O GUID do volume mudou**: atual `27b24345-6346-4af5-99c2-1a60916597ea`
  (o valor histórico `0a2a0bd7-a43f-4010-8908-4bfb0cafc5b5` não corresponde mais
  ao volume montado). A identidade atual foi gravada em
  `C:\ProgramData\GasFlow\backup-ssd.identity.json`; o marcador `.gasflow-ssd-id`
  na raiz do SSD confere com `C:\ProgramData\GasFlow\ssd-id`.
- Nada foi formatado, particionado ou apagado; bundles históricos em
  `Z:\GasFlowBackups\official` (até `20261224-132146`) foram preservados.
- `C:` e `Z:` estão sem BitLocker (`FullyDecrypted`, proteção Off) e não há
  chave pública GPG de backup. Por isso `sync-official-ssd.ps1` recusa copiar o
  bundle novo em texto claro (`SSD_STATE=ENCRYPTION_REQUIRED`, exit 6). É
  necessário o proprietário definir a cifragem (BitLocker com recovery key
  guardada fora do SSD, ou chave pública GPG).
- O bundle legado do SSD foi testado: hashes conferidos, `pg_restore` isolado
  exit 0 (86 tabelas, `alembic=c4d5e6f7a8b9`), `whatsapp.tgz` `quick_check=ok`.
- Fluxo oficial Windows atualizado (`backup-official.ps1` v2, `sync-official-ssd.ps1`,
  `verify-official-backup.ps1`) — ver
  `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md`.

## 19. Atualização 2026-12-26

- **Copia existente no SSD:** o bundle v2 `Z:\GasFlowBackups\official\20261225-130211`
  ja estava presente em 26/12 (11 hashes OK, texto claro). Nenhuma copia nova foi
  feita: `C:` e `Z:` continuam sem BitLocker e sem chave GPG;
  `sync-official-ssd.ps1` retorna `SSD_STATE=ENCRYPTION_REQUIRED` (exit 6).
- **Restore validado a partir do SSD (v2):** `postgres:16-alpine` descartavel
  (`--network none --tmpfs`), `pg_restore --exit-on-error` exit 0 (999 ms,
  86 tabelas, 381 indices, 138 constraints, `alembic=c4d5e6f7a8b9`, contagens
  iguais a producao); SQLite do SSD `quick_check=ok`/`integrity_check=ok`.
- **Instabilidade USB:** o `Disk 1` (serial `116AC2101219`) desapareceu do
  Windows por volta de 09:15 e voltou por volta de 09:50 com a mesma identidade
  (GUID `27b24345-6346-4af5-99c2-1a60916597ea`). Quando ausente o sync retorna
  `SSD_STATE=ABSENT` (exit 4). Verificar cabo/porta/alimentacao antes de uso.
- **Backup local novo:** `20261226-095324` `COMPLETO` (manifesto
  `41c5176...5535a`, `git_commit=6a8c1b2`), 11 hashes OK; `verify-official-backup.ps1`
  `STATUS=OK`. `backup-official.ps1` agora aguarda ate 180 s por Docker/container
  saudavel (`-DockerWaitSeconds`) para evitar falha transitoria pos-boot.
- **Retencao:** `deploy/home-server/prune-official-backups.ps1` (dry-run padrao,
  `-DailyKeep 7 -WeeklyKeep 4 -MonthlyKeep 6`, preserva legado/invalido e o mais
  novo). Execucao real em dry-run: `TOTAL_VALID=2 TOTAL_INVALID=23 TO_PRUNE=0`.
- Detalhes e hash completo: `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §11.

## 20. Terceiro ciclo — 2026-12-26 (10:21–11:40 UTC-3)

- **SSD:** `Disk 1` `116AC2101219` presente em `Z:` (`GASFLOW-BACKUP` NTFS,
  Healthy). BitLocker continua Off em `C:`/`Z:` e sem chave GPG. Manual run de
  `sync-official-ssd.ps1`: `SSD_IDENTITY=OK`, `SSD_STATE=ENCRYPTION_REQUIRED`,
  exit 6; nenhuma cópia feita.
- **Backup local:** `verify-official-backup.ps1` → `LATEST_VALID_BUNDLE=20261226-095324`,
  `AGE_HOURS=1.56`, `SHA256_VERIFIED=OK`, `STATUS=OK`, exit 0.
- **Retenção:** `prune-official-backups.ps1` dry-run real →
  `STATE=NOTHING_TO_PRUNE`, exit 0.
- **Watchdog:** `deploy/home-server/watchdog-official-backup.ps1` criado e
  testado (`tests/test-watchdog-official-backup.ps1` 8/8). Execução real:
  `STATUS=WARN` (`SSD_ENCRYPTION_OFF`, `SSD_COPY_PENDING bundle=20261226-095324`,
  `TASK_LAST_RESULT_NONZERO result=1`). Log em
  `C:\ProgramData\GasFlow\logs\backup-watchdog.log`; tarefa não instalada.
- **Logs:** `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`
  (`verify-official-backup`, `prune-dryrun`, `sync-ssd`, testes PS).

## 21. Quarto ciclo — 2026-12-26 (auditoria para criptografia; bloqueado)

- **Veredito:** `BLOQUEADO / PENDENTE DO PROPRIETÁRIO`. Fase 0 concluída;
  criptografia **não iniciada**; nenhuma recovery key gerada ou armazenada;
  `AUTORIZO CRIPTOGRAFAR Z:` não solicitado; `C:` e `Z:` intactos.
- **Identidade:** `Disk 1` `Mass Storage Device`, serial `116AC2101219`, USB,
  GPT, Healthy/Online; `Z:` `GASFLOW-BACKUP` NTFS Healthy, GUID
  `27b24345-6346-4af5-99c2-1a60916597ea`, 120.016.859.136 bytes (111,77 GiB),
  118.810.701.824 livres; marcador `.gasflow-ssd-id` confere; host
  `MARCOS-GAS` (`marcos gas`, admin), Windows 11 Home Single Language build
  26300 (`CoreSingleLanguage`).
- **BitLocker:** `C:` e `Z:` `FullyDecrypted`, `ProtectionStatus=Off`,
  `EncryptionMethod=None`, sem protetores, auto-unlock desabilitado
  (`Get-BitLockerVolume`/`manage-bde -status Z:`); WMI `Z:` `VolumeType=2`.
  Feature opcional `BitLocker` `Enabled`, mas edição Home não suporta
  habilitar BitLocker To Go (documentação Microsoft: Pro/Enterprise/Pro
  Education/SE/Education); nenhuma ativação tentada. Método planejado (não
  executado): XTS-AES 256, volume inteiro, senha + recovery password 48
  dígitos, sem auto-unlock; `gpg --list-keys` vazio. Método efetivo: `Nenhum`.
- **Saúde:** `Get-PhysicalDisk` Healthy/OK, contadores 0 erros, 31 °C,
  `PowerOnHours=3491`; `chkdsk Z:` somente leitura exit 0, sem problemas,
  0 KB defeituosos, volume não sujo. **Instabilidade USB:** 123 eventos
  disco/NTFS em 7 dias (20, 22, 24 e 25/12; último 25/12 12:39:34 gravação
  interrompida no GUID atual) e desconexão em 26/12 ~09:15–09:50 → gate de
  Fase 0 reprovado.
- **Cópia independente:** `C:\GasFlowBackups\ssd-pre-encryption-20261226`
  (robocopy exit 1 = OK, 11.368 arquivos, 1.022,75 MiB, 0 falhas;
  `COPY_VERIFY match=11368 diff=0 missing=0`; `SHA256SUMS-ssd.txt` + manifesto
  `phase0-ssd-source-sha256.txt` SHA-256
  `d737260dbc64f23b688edc10ef67cb611b2ded23ae51b70744a71c9d79ac3318`; ACL
  restrita a `SYSTEM`, `Administradores`, `marcos-gas\marcos gas`). Cópia
  local prévia: 11.356 iguais, 0 divergentes, 8 ausentes (6 `lab\daily` GPG +
  2 de `official\gasflow-pre-migration-20261224T153621Z-715484e7`).
- **Backup/sync/restore:** `verify-official-backup.ps1` `STATUS=OK`,
  `LATEST_VALID_BUNDLE=20261226-095324`, `AGE_HOURS=2.63` (exit 0);
  `sync-official-ssd.ps1` `SSD_IDENTITY=OK`, `SSD_STATE=ENCRYPTION_REQUIRED`,
  exit 6, sem cópia nova; SSD preserva 24 diretórios históricos/legados +
  `20261225-130211`; restore da cópia cifrada não executado (Fases 3–6 não
  iniciadas).
- **Tarefas/proposta:** nenhuma alterada; `GasFlow Official SSD Sync` Ready,
  última 12:04:15 result 6, próxima 12:34:14, gatilho `PT30M`, `marcos gas`,
  Highest, Interactive; `GasFlow Official Backup` próxima 27/12 03:15; sem
  lock de backup/sync. Modalidade A (manual) quebra o sync após reboot até o
  desbloqueio; B (auto-unlock) desabilitado. Proposta: corrigir conexão física
  + edição suportada (ex.: Windows Pro) **ou** GPG por arquivo com chave
  privada offline; não implementado.
- **Próximo passo:** corrigir/reavaliar a conexão física (cabo/porta/hub/
  alimentação), decidir edição/alternativa e agendar a cerimônia interativa de
  recovery password; só então `AUTORIZO CRIPTOGRAFAR Z:` e Fases 3–7. Logs
  `phase0-*.log` em `C:\ProgramData\GasFlow\logs\finalizacao-20261226\`;
  detalhes em `docs/home-server/FINALIZACAO-SSD-RESTORE-2026-12.md` §13.

## 22. Quinto ciclo — 2026-12-26 (backup remoto Restic; Fase 0 bloqueada)

- **Resultado:** `BLOQUEADO POR AUSÊNCIA DE SERVIDOR REMOTO`. O proprietário confirmou
  que não existe segundo equipamento físico nem acesso externo; nenhuma instalação foi
  feita no Home Server e a terceira camada não está operacional.
- **SSD `Z:`:** inalterado nesta auditoria; `GASFLOW-BACKUP` NTFS saudável, identidade
  `serial=116AC2101219` / `volume_guid=27b24345-6346-4af5-99c2-1a60916597ea`;
  `GasFlow Official SSD Sync` continua exit 6 (`ENCRYPTION_REQUIRED`, ver §21).
- **Cópia independente:** `C:\GasFlowBackups\ssd-pre-encryption-20261226` preservada.
- **Log:** `C:\ProgramData\GasFlow\logs\remote-backup\phase0-audit-20261226-135243.log`.
- **Projeto:** `docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md`; modelos em
  `deploy/remote-backup/`. Próximo passo: segundo equipamento físico em outro local com
  endpoint WireGuard alcançável.
