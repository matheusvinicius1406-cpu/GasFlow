# Procedimento — Roles PostgreSQL de menor privilégio

**Data:** 2026-12-17
**Estado:** script pronto (`deploy/home-server/postgres-roles.sql`); **não
executado em produção** (exige janela, backup verificado e autorização).

## 1. Arquitetura de privilégios

| Role | Uso | Privilégios |
|---|---|---|
| `gasflow_migrator` | Apenas `alembic upgrade head` / DDL | LOGIN, dono do schema `public`, CREATE; NOSUPERUSER, NOCREATEDB, NOCREATEROLE |
| `gasflow_app` | Backend em runtime | LOGIN, SELECT/INSERT/UPDATE/DELETE, USAGE em sequências; sem DDL; NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOINHERIT |
| superusuário do container | Administração e `pg_dump` | Mantido fora da aplicação |

## 2. Execução em laboratório (`gasflow_lab`) — pré-requisito

1. Backup verificado: `pg_dump -Fc` + teste de restauração.
2. Rodar o script com senhas fortes fora do repositório:
   ```bash
   psql -h <host> -U <superuser> -d gasflow_lab -v ON_ERROR_STOP=1 \
     -v db_name=gasflow_lab -v app_password="..." -v migrator_password="..." \
     -f deploy/home-server/postgres-roles.sql
   ```
3. Trocar `DATABASE_URL` do backend lab para `gasflow_app` e rodar as
   migrations com `gasflow_migrator`.
4. Testes de aceite (executar em PostgreSQL isolado):
   - `gasflow_app` não consegue `CREATE DATABASE`, `CREATE ROLE`, `CREATE TABLE`.
   - `gasflow_app` lê/escreve tabelas existentes e usa sequências.
   - `gasflow_migrator` executa DDL.
   - Serviço WhatsApp continua sem acesso ao banco do backend (separa por SQLite/API).
   - Backup (`pg_dump`) continua com o role administrativo.

## 3. Promoção para produção

Somente após sucesso no laboratório e aprovação do responsável. Reversão:
voltar `DATABASE_URL` para o usuário anterior e reiniciar o backend; os
roles novos podem ficar (não removem nem alteram dados).

## 4. Pendências

- Execução real em PostgreSQL (isolado e produção) não foi feita nesta sessão.
- `docker-compose.prod.yml` ainda usa `POSTGRES_USER` (default `gasflow`)
  como superusuário do container; a troca de `DATABASE_URL` para
  `gasflow_app` deve acompanhar a execução do script.
- Confirmar com o responsável se algum job (backup, manutenção) usa a mesma
  credencial da aplicação e separar.
