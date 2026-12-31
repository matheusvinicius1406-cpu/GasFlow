# PLANO DE BACKUP GASFLOW

Data: 2026-12-30
Referência: docs/home-server/BACKUP_SSD.md, docs/architecture/BACKUP_RECOVERY.md
Estado: CONTINGÊNCIA ATIVA (SSD externo inacessível, backup no HDD interno)

## 1. Objetivo

Garantir proteção dos dados do GasFlow com:
- Backup local automático no HDD interno (contingência).
- Verificação de integridade por SHA-256.
- Restauração comprovada em ambiente isolado.
- Alertas de falha e desconexão.
- Política de retenção aplicada.

## 2. Topologia atual (contingência)

```
HDD interno (C:, TOSHIBA MQ04ABF100, serial 6142P49HT)
└── C:\GasFlow-Backup-Staging\GasFlow-Backups\<YYYYmmdd_HHMMSS>\
        postgres/    ← pg_dump -Fc (consistente)
        whatsapp/    ← VACUUM INTO + PRAGMA quick_check
        files/       ← uploads/comprovantes (quando existirem)
        config/      ← compose, Caddyfile, scripts, env.lab
        manifest.json ← metadados + status + sha256
        MANIFEST.sha256 ← cobre todos os arquivos
        STATUS       ← COMPLETO | PARCIAL | FALHOU
```

SSD externo (Z:): INACESSÍVEL (corrupção de sistema de arquivos).

## 3. Componentes críticos e backup

| Dado | Criticidade | Backup | Frequência |
|------|-------------|--------|------------|
| PostgreSQL (pedidos, clientes, financeiro) | P0 | dump diário para HDD interno | Diário 03:15 |
| Sessão WhatsApp (Baileys) | P1 | cópia do diretório de dados | Diário 03:15 |
| Uploads/comprovantes | P1 | volume (quando existirem) | Diário 03:15 |
| Configuração (.env) | P0 | cofre do operador, nunca no Git | Manual |
| Evidências de boot | P3 | deploy/home-server/boot-evidence/ | Sob demanda |

## 4. Estratégia de backup

### 4.1 Backup automático (contingência HDD interno)

- **Tarefa:** GasFlow Backup Internal (Windows Task Scheduler)
- **Horário:** 03:15 diário
- **Logon:** S4U (sessão 0, sem console — imune a 0xC000013A)
- **Engine:** WSL2 GasFlow-HS (daemon Docker nativo)
- **Destino:** C:\GasFlow-Backup-Staging\GasFlow-Backups
- **Script:** `deploy/home-server/backup-ssd.sh` executado pelo wrapper gerado por `deploy/home-server/install-backup-internal-task.ps1` (com `GASFLOW_DOCKER_MODE=wsl` e `GASFLOW_BACKUP_IDENTITY=deploy/home-server/backup-internal.identity`); não existe `backup-internal.sh` separado neste repositório.
- **Identidade:** `deploy/home-server/backup-internal.identity` (serial + GUID + raiz absoluta; arquivo local, não rastreado pelo Git)
- **Preflight:** verifica disco, GUID, serial, raiz, espaço mínimo (20.480 MB)

### 4.2 Watchdog (verificação pós-horário)

- **Tarefa:** GasFlow Backup Internal Watchdog
- **Horário:** 06:00 diário
- **Script:** deploy/home-server/check-scheduled-backup.sh
- **Verifica:** bundle do dia, MANIFEST.sha256, STATUS=COMPLETO, cifragem declarada
- **Alerta:** se backup não rodou, bundle ausente, hash divergente, STATUS != COMPLETO

### 4.3 Retenção

- **Política:** GFS (Grandfather-Father-Son) — 7 diários, 4 semanais, 6 mensais
- **Aplicação:** G (default 30), aplicada só quando bundle novo é COMPLETO e verificado
- **Regra:** nunca remove bundle da execução corrente; nunca remove bundles com STATUS inválido
- **Estado atual:** 19 bundles, nenhum removido (KEEP=30)

### 4.4 Verificação de integridade

- **SHA-256:** recalculado após gravação, lendo do destino
- **MANIFEST.sha256:** cobre todos os arquivos exceto si mesmo e STATUS
- **PRAGMA integrity_check:** no SQLite (WhatsApp) e no dump PostgreSQL
- **Restore drill:** pg_restore em container descartável, comparação de tabelas/índices/constraints/alembic_version/contagens

## 5. Alertas e monitoramento

### Estado publicado (~/.gasflow/backup-state/)

| Arquivo | Significado |
|---------|-------------|
| LAST_STATUS | Último estado publicado (COMPLETO/PARCIAL/FALHOU/ABORTADO/RUNNING) |
| alerts.log / alerts.jsonl | Histórico de alertas |
| LAST_WATCHDOG | Último resultado da verificação pós-horário |
| logs/backup-YYYYMM.log | Log detalhado da execução |
| logs/scheduled-run.log | Saída da execução agendada + código de saída |

### Alertas cobertos

- SSD desconectado (exit 3, nenhum bundle criado)
- Disco errado (GUID/serial divergente)
- Caminho inesperado (raiz não autorizada)
- Falta de espaço (preflight)
- Backup PARCIAL (componente obrigatório falhou)
- Backup FALHOU (hash divergente, dump ilegível, manifesto inconsistente)
- Hash divergente
- Execução anterior interrompida (lock órfão)
- Execução agendada do dia ausente ou incompleta (watchdog)

### Limitação importante

Se o processo for morto de forma abrupta, ele não emite alerta. O estado fica em RUNNING. A execução seguinte emite WARNING de lock órfão. O código de saída do Task Scheduler, sozinho, não é sinal de sucesso — use STATUS/manifest.json/LAST_STATUS.

## 6. Segurança e criptografia

### Estado atual

- **Criptografia: INATIVA** (nenhuma chave GPG, BitLocker desativado).
- Backups em texto claro, protegidos apenas por ACL do diretório.
- config/env.lab (credenciais) incluído no bundle em texto claro.

### Recomendação (pendente do proprietário)

1. Gerar par de chaves GPG (rsa3072, encr, passphrase).
2. Exportar chave pública para deploy/home-server/backup-recipient.asc.
3. Exportar chave privada para 2 mídias offline distintas, com custodiosos distintos.
4. Ativar cifragem no backup-ssd.sh (GASFLOW_BACKUP_GPG_RECIPIENT).
5. Teste trimestral de decifração.

### ACL (já aplicada)

- Herança desligada em C:\GasFlow-Backup-Staging\GasFlow-Backups.
- Acesso somente para SISTEMA, Administradores, proprietário (marcos gas).
- Usuários autenticados e Usuários removidos.

## 7. Restauração

### Procedimento de restauração (HDD interno)

```bash
# 1. Escolher bundle mais recente aprovado
bundle=$(ls -1d /c/GasFlow-Backup-Staging/GasFlow-Backups/2026* | tail -1)
cd "$bundle" && sha256sum -c MANIFEST.sha256

# 2. Restaurar dump em PostgreSQL temporário (nunca no banco oficial)
docker run -d --name gasflow-restore -e POSTGRES_USER=gasflow_lab \
  -e POSTGRES_PASSWORD=tmp -e POSTGRES_DB=gasflow_restore postgres:16-alpine
docker cp postgres/*.dump gasflow-restore:/tmp/restore.dump
docker exec gasflow-restore pg_restore -U gasflow_lab -d gasflow_restore \
  --no-owner --no-privileges /tmp/restore.dump

# 3. WhatsApp: copiar whatsapp/app.db para volume de dados (container parado)
#    e conferir PRAGMA integrity_check
```

### Scripts de restore

| Script | Função |
|--------|--------|
| deploy/home-server/restore-verify-ssd-postgres.sh | Restore verificado do Postgres |
| deploy/home-server/restore-verify-ssd-whatsapp.sh | Restore verificado do WhatsApp |
| scripts/home-server/db_restore.py | Restore programático |
| scripts/home-server/pg_restore.py | Restore PostgreSQL |
| scripts/home-server/db_verify.py | Verificação de integridade |

## 8. Lacunas e limitações

| Lacuna | Status | Mitigação |
|--------|--------|-----------|
| Sem redundância física (mesmo disco do SO) | Aberto (B1) | Cópia independente em C:\GasFlowBackups\ssd-pre-encryption-20261226 |
| Sem segunda cópia offsite | Bloqueado (sem servidor remoto) | Projeto Restic documentado |
| Criptografia inativa | Pendente do proprietário | GPG ou BitLocker To Go |
| Restauração de produção não automatizada | Somente laboratório comprovado | Restore manual com autorização |
| SSD externo inacessível | Contingência no HDD interno | Backup-internal.sh (mesmo mecanismo) |
| Retenção não aplicada automaticamente | Política definida, não implementada | Aplicar manualmente |
| Teste de restore não automático no CI | Manual/agendado | verify_backup_restore.sh |

## 9. Ações necessárias

### Imediatas (proprietário)

1. Substituir cabo USB do SSD e testar em outra porta.
2. Se SSD voltar, copiar dados para armazenamento saudável.
3. Gerar chave GPG e ativar cifragem.
4. Conectar dispositivo USB novo (se SSD irrecuperável).

### Curto prazo

1. Aplicar política de retenção (remover bundles antigos).
2. Automatizar teste de restore no CI.
3. Instalar tarefa de watchdog (se não instalada).
4. Verificar 7 dias sem eventos disk 51/153.

### Longo prazo

1. Implementar segunda cópia (Restic ou segundo disco físico).
2. Habilitar BitLocker To Go (se Windows Pro disponível).
3. Teste de restore trimestral com chave GPG.
4. Monitoramento contínuo de saúde do dispositivo.

## 10. Regra fundamental

**Não deve informar sucesso quando o dispositivo estiver desconectado ou quando os arquivos não tiverem sido gravados e verificados.**

O sistema detecta quando o SSD externo desaparece e marca o backup como falho (exit 3, ABORTADO). Nenhum backup é sobrescrito por backup incompleto. O watchdog verifica diariamente se a execução agendada ocorreu e deixou bundle COMPLETO.

## 11. Referências

- docs/home-server/BACKUP_SSD.md — documentação completa do backup no SSD
- docs/architecture/BACKUP_RECOVERY.md — arquitetura de backup e recuperação
- deploy/home-server/backup-ssd.sh — script de backup para SSD
- deploy/home-server/install-backup-internal-task.ps1 — instalador das tarefas de contingência no HDD interno (usa backup-ssd.sh com identidade interna)
- deploy/home-server/restore-verify-ssd-postgres.sh — restore verificado PostgreSQL
- deploy/home-server/restore-verify-ssd-whatsapp.sh — restore verificado WhatsApp
- deploy/home-server/check-scheduled-backup.sh — watchdog
- scripts/home-server/db_backup.py, pg_backup.py — backup programático
- scripts/home-server/db_restore.py, pg_restore.py — restore programático
- scripts/home-server/db_verify.py — verificação de integridade
- scripts/home-server/verify_backup_restore.sh — prova ponta a ponta

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Revalidação complementar — 2026-12-31 (somente leitura)

- Disco 1 `Mass Storage Device`, serial `116AC2101219`, 120.034.122.752 bytes, GPT Healthy/Online; partição Z: 120.016.863.232 bytes (offset 16.777.216). Volume Z: sem FileSystem, `Size 0`, `SizeRemaining 0`, `OperationalStatus Unknown`, `Test-Path Z:\` = `False`, listagem inacessível.
- Eventos (últimos 30 dias): **310** `disk 51` em Harddisk1 (aumento de 273 no diagnóstico anterior; mais recente 28/12/2026 08:15:43), 1 `disk 11`; `Ntfs 55` em Z: 29/12/2026 16:05:34 (corrupção, exige verificação offline); `Ntfs 130` 29/12/2026 16:05:30; `Ntfs 98` de 31/12/2026 referem-se a outro volume (C:), não ao SSD externo.
- Conclusão: diagnóstico anterior **confirmado e agravado**; volume Z: continua inacessível. **Desconhecido:** integridade dos dados/backups no SSD e causa raiz. Nenhum reparo, formatação, `chkdsk`, escrita, restauração ou alteração de arquivo foi realizada. Recomenda-se recuperação profissional e teste de cabo/porta somente leitura.
- Detalhes em `docs/home-server/SSD-RECHECK-Z.md`.
