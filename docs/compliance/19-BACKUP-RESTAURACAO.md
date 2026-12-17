# 19 — Backup e Restauração

**Data:** 2026-12-17

## 1. O que existe no projeto

| Item | Evidência | Observação |
|---|---|---|
| Volume de backup no compose de produção | `docker-compose.prod.yml`: `backups_data:/app/backups` | Fora de diretório público |
| Script SSD externo | `deploy/home-server/backup-ssd.sh` | `pg_dump -Fc`, manifesto, verificação; **GPG obrigatório** (sem `GASFLOW_BACKUP_GPG_RECIPIENT` aborta com exit 3 e nada é escrito; exceção só para `GASFLOW_BACKUP_TEST_SANDBOX=1`) |
| Script de backup interno/lab | `backup-internal.ps1`? / `backup-lab.sh`, `backup-external-d.sh` | Verificar agendamento no host |
| Orquestrador e watchdog | `backup-orchestrator.sh`, `check-scheduled-backup.sh`, tasks do Windows | Monitoramento de execução |
| API de estado | `/ops/backup/status`, `/history`, `/integrity`, `POST /verify` | Não executa exclusão; verify com comando fixo |
| Backup automático do SQLite antes de migration | `init_db.py` (`_backup_before_migration`, até 5 cópias em `<db>.backups`) | Local, não substitui backup externo |
| Restauração/verificação | `restore-verify-*.sh`, `scripts/home-server/data/db_restore.py`, `db_verify.py`, `tests/test_ops01d_backup_restore.py` | Procedimentos já existentes |
| Política de retenção | Definida nos scripts (verificar valores no host) | Documentar no relatório operacional |

## 2. Requisitos por backup

Cada backup deve identificar:
- banco/arquivo de origem e ambiente;
- data/hora;
- versão do schema (`alembic_version`/`_schema_version`);
- hash de integridade (manifesto);
- método de proteção (GPG se configurado);
- responsável;
- prazo de retenção.

## 3. Regras obrigatórias

1. Backup **nunca** em pasta servida pelo frontend (`frontend/public`, `dist`, `var/proofs` não é backup).
2. Não usar backup de produção como fonte de dados de teste.
3. Restauração deve ser testada em **ambiente isolado** (não sobrescrever produção).
4. Criptografar backup quando sair do disco do servidor (nuvem/SSD externo removível): **exigido** `GASFLOW_BACKUP_GPG_RECIPIENT` em produção no `backup-ssd.sh` (S10 corrigido no código).
5. Acesso ao backup restrito a pessoas autorizadas; chave privada GPG fora do host de produção.
6. Retenção e expurgo definidos (quantidade/dias) e verificados pelo watchdog.
7. Backups contêm dados pessoais e credenciais (hash de senha, hash de chave de serviço): tratar como **Restrito**.

## 3.1 Evidência local (2026-12-17)

- Laboratório temporário com chave GPG descartável: banco SQLite sintético →
  cifrado AES256 para a chave pública (sem cabeçalho `SQLite format`) →
  decifrado em diretório temporário → `PRAGMA integrity_check=ok` e contagem
  preservada. Chave e arquivos temporários descartados; nenhum dado real usado.
- `backup-ssd.sh` sem `GASFLOW_BACKUP_GPG_RECIPIENT` aborta com exit 3 antes
  de qualquer escrita (verificado também o preflight de identidade).
- Scripts de backup/restauração do WhatsApp passaram a resolver o banco pela
  mesma regra do serviço (legado/canônico/`WA_DB_PATH`, ambiguidade = falha).
- **Não verificado:** execução completa do `backup-ssd.sh` no host com Docker,
  GPG e SSD reais; restauração completa do PostgreSQL de produção.

## 4. Lacunas e ações

- [ ] Confirmar no Home Server qual é a retenção atual e se a chave pública GPG está configurada no arquivo de identidade (o script agora a exige).
- [ ] Confirmar que a chave privada GPG de recuperação está fora do host, com cópia segura e procedimento de uso.
- [ ] Confirmar que o backup do WhatsApp cobre o nome novo (`gasflow_whatsapp.sqlite3`) após a transição.
- [ ] Confirmar se o backup inclui `BAILEYS_AUTH_DIR`, `var/proofs` e uploads,
      e se isso é necessário/seguro.
- [ ] Registrar teste de restauração mais recente (data, resultado, responsável).
- [ ] Garantir segunda cópia fora do disco principal (já previsto em SSD/segundo destino — validar).
- [ ] Não expandir escopo de backup para logs com PII sem necessidade.
