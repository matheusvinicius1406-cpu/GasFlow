-- =====================================================================
-- GasFlow — PostgreSQL: separacao de roles (menor privilegio)
--
-- NAO e executado automaticamente. Rodar em ambiente isolado (gasflow_lab)
-- primeiro, com backup verificado e janela de manutencao:
--
--   psql -h <host> -U <superuser> -d gasflow_lab \
--     -v ON_ERROR_STOP=1 \
--     -v db_name=gasflow_lab \
--     -v app_password='<senha-forte-app>' \
--     -v migrator_password='<senha-forte-migrator>' \
--     -f deploy/home-server/postgres-roles.sql
--
-- Resultado:
--   gasflow_migrator : LOGIN, dono do schema public (DDL + DML) — usado so
--                      por `alembic upgrade head`.
--   gasflow_app      : LOGIN, NOSUPERUSER/NOCREATEDB/NOCREATEROLE, apenas
--                      DML (SELECT/INSERT/UPDATE/DELETE) e uso de sequencias.
--   aplicacao        : DATABASE_URL passa a usar gasflow_app.
--   superusuario     : apenas administracao e backup (pg_dump).
--
-- Reexecutavel (role existente tem a senha atualizada, grants reaplicados).
-- =====================================================================

\set ON_ERROR_STOP on

SELECT format(
  'CREATE ROLE gasflow_migrator LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT',
  :'migrator_password'
) WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gasflow_migrator') \gexec

SELECT format(
  'CREATE ROLE gasflow_app LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT',
  :'app_password'
) WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gasflow_app') \gexec

ALTER ROLE gasflow_migrator WITH LOGIN PASSWORD :'migrator_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
ALTER ROLE gasflow_app      WITH LOGIN PASSWORD :'app_password'      NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;

-- Ninguem conecta como PUBLIC; apenas os dois roles e o owner administrativo.
REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db_name" TO gasflow_migrator, gasflow_app;

-- Schema public: aplicacao nao pode criar objetos; migrator e dono.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO gasflow_migrator;
GRANT USAGE ON SCHEMA public TO gasflow_app;

-- Tabelas/sequencias existentes: app so DML.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM gasflow_app;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM gasflow_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gasflow_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gasflow_app;

-- Objetos futuros criados pelo migrator seguem o mesmo contrato.
ALTER DEFAULT PRIVILEGES FOR ROLE gasflow_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO gasflow_app;
ALTER DEFAULT PRIVILEGES FOR ROLE gasflow_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO gasflow_app;

-- A aplicacao nao pode criar banco nem role, e nao herda privilegios de outro role.
ALTER ROLE gasflow_app SET search_path = public;

-- Verificacao (saida sem segredos):
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolcanlogin
FROM pg_roles WHERE rolname IN ('gasflow_migrator', 'gasflow_app')
ORDER BY rolname;
