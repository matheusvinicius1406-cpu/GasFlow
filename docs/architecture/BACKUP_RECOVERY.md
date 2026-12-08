# Backup e Recuperação

## O que é crítico

| Dado | Criticidade | Backup |
|---|---|---|
| PostgreSQL (pedidos, clientes, financeiro) | P0 | dump diário para SSD |
| Sessão WhatsApp (Baileys) | P1 | cópia do diretório de dados |
| Uploads/comprovantes | P1 | volume |
| Configuração (`.env`) | P0 | cofre do operador, **nunca** no Git |
| Evidências de boot | P3 | `deploy/home-server/boot-evidence/` |

## Scripts existentes

| Script | Função |
|---|---|
| `deploy/home-server/backup-ssd.sh` | backup para SSD externo |
| `deploy/home-server/backup-external-d.sh` | backup para disco D: |
| `deploy/home-server/backup-lab.sh` | backup do laboratório |
| `deploy/home-server/check-scheduled-backup.sh` | valida agendamento |
| `deploy/home-server/restore-verify-ssd-postgres.sh` | restore verificado do Postgres |
| `deploy/home-server/restore-verify-ssd-whatsapp.sh` | restore verificado do WhatsApp |
| `deploy/home-server/restore-verify-lab.sh` | restore do lab |
| `scripts/home-server/db_backup.py`, `pg_backup.py` | backup programático |
| `scripts/home-server/db_restore.py`, `pg_restore.py` | restore programático |
| `scripts/home-server/db_verify.py`, `pg_deploy_gate.py` | verificação e gate |
| `scripts/home-server/verify_backup_restore.sh` | prova ponta a ponta |

Agendamento: `install-backup-ssd-task.ps1` (Windows), `install-lab-backup-timer.sh`
+ `systemd/gasflow-lab-backup.timer` (Linux), com watchdog
(`install-backup-watchdog-task.ps1`).

## Procedimento de backup

1. Executar `backup-ssd.sh` (ou o agendador).
2. Confirmar arquivo gerado e tamanho.
3. Copiar para mídia externa/offsite conforme política da empresa.
4. Registrar data e resultado.

## Procedimento de recuperação (visão geral)

1. Parar a stack (`stop-lab-stack.sh` ou parar os containers de produção).
2. Restaurar o dump com `pg_restore`/`db_restore.py`.
3. Rodar `alembic upgrade head` (o boot faz automaticamente).
4. Restaurar dados do WhatsApp se necessário.
5. Subir a stack e validar `server-health.sh` + login + um pedido de teste.

Detalhe operacional: [home-server/BACKUP_SSD.md](../home-server/BACKUP_SSD.md) e
[manual do operador](../manual/OPERATOR_MANUAL.md#recuperação-do-servidor).

## Lacunas

- Não há backup contínuo (PITR) do Postgres; é dump periódico.
- Retenção e rotação devem estar explícitas na política da empresa (não
  definidas no código).
- Teste de restore é manual/agendado, não automático no CI.
