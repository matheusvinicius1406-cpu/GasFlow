# GASFLOW — Prontidão para Publicação

**Data:** 21/12/2026 (ciclo 3)
**Último commit de código com CI/E2E/Build verdes (inclui Trivy):** `731b89d` (CI `50859686400`, E2E `50859686584`, Build `50859686237` = success; job Migrations passou com backfill PostgreSQL de dados legados)
**Commit documental anterior:** `cc63761` (CI `50848643860`, E2E `50848644059`, Build `50848644042` = success)
**Candidato atual:** `731b89d` (rate limit fail-closed + identidade por hash, cifra de `auth_config`, migrations `b3e7f1a5c9d2` + `c4f9a2b7d1e6`, compose repassando chave, CI PostgreSQL backfill)
**Estado:** PENDENTE / BLOQUEADO POR AUTORIZAÇÃO — nenhum deploy foi executado.

## Checklist de prontidão

| Item | Estado |
|---|---|
| Base de código sincronizada com `origin/main` | OK |
| CI, E2E e Build & Push verdes no commit candidato | OK em `731b89d`: CI `50859686400` (Trivy + Migrations PostgreSQL com dados legados), E2E `50859686584`, Build `50859686237` = success |
| Sem segredos no diff | OK (revisão manual; nenhum `.env` alterado; chaves apenas em variáveis de ambiente) |
| Correções de segurança em código | OK (`77189a6`, `ba5f2d8`, `0bdc75e`, `731b89d`) |
| Rate limit com políticas por categoria | OK: `public_write`, `public_track`, `integration_import`, `login` fail-closed; identidade de integração por hash do token |
| Migration de hash dos tokens (`b3e7f1a5c9d2`) | Validada em SQLite e PostgreSQL descartável com dados legados (backfill/downgrade/re-upgrade); **não aplicada no banco operacional** — requer autorização |
| Migration de cifra de `auth_config` (`c4f9a2b7d1e6`) | Validada em SQLite e PostgreSQL descartável; exige `INTEGRATION_AUTH_CONFIG_KEY` antes da janela; **não aplicada no banco operacional** |
| `INTEGRATION_AUTH_CONFIG_KEY` no ambiente operacional | AUSENTE (verificado sem ler valores) — gerar e guardar fora do Git antes do deploy; compose já repassa ao backend |
| `METRICS_KEY` no ambiente operacional | AUSENTE; compose repassa; `/metrics` protegido hoje pelo fallback `MARCOS_GAS_API_KEY` (401 anônimo/chave errada, 200 chave correta) — decisão do dono |
| `RATE_LIMIT_MODE` efetivo | Confirmado no container: `redis`; `BACKEND_WORKERS=1` efetivo (uvicorn `--workers 1`) |
| Login administrativo funcionando | BLOQUEADO por dados (`AMBIGUOUS_MEMBERSHIP`; `admin-001` com 4 memberships) — requer autorização para corrigir memberships |
| Homologação operacional controlada | Pendente (depende de login admin) |
| E2E isolado ampliado | Pendente (janela dedicada) |
| Validar Caddy/Zrok em ambiente controlado | Pendente |
| Backup pré-deploy do PostgreSQL | Preparar na janela via `pg_deploy_gate.py` |
| Plano de rollback | Documentado em `docs/operations/RUNBOOK.md` §5 |

## Plano de publicação (NÃO executar sem autorização)

1. Confirmar CI/E2E/Build verdes no commit candidato (`731b89d`).
2. Gerar `INTEGRATION_AUTH_CONFIG_KEY` (base64 de 32 bytes) e adicionar ao ambiente de deploy (nunca no Git); opcionalmente `METRICS_KEY`.
3. Fazer backup lógico do PostgreSQL pelo `pg_deploy_gate.py` e verificar integridade (`PGDMP`, hash, `pg_restore --list`).
4. Registrar imagens/tags locais atuais para rollback.
5. **Janela coordenada (Alternativa B):** confirmar backend único; parar backend antigo; rodar `alembic upgrade head` pelo gate (aplica `b3e7f1a5c9d2` e `c4f9a2b7d1e6`); subir somente a imagem nova. Nunca rodar código antigo sobre o schema novo nem código novo antes da migration.
6. Aguardar health checks dos 6 containers.
7. Verificar URL pública: `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`, `/app/login`, `/health`, `/ready`.
8. Validar `/metrics` fechado para anônimo, CORS e headers de segurança.
9. Validar login administrativo e um pedido controlado.
10. Validar integrações: listagem sem token/credencial, `POST /integrations/import` com token antigo (backfill) aceito, teste de conexão decifrando credencial.
11. Monitorar logs/erros por janela definida.

## Imagens e deploy

- O stack operacional usa imagens **construídas localmente** (`docker-compose.prod.yml` + overrides `homeserver.yml`/`home-server.yml`, build local); o workflow `Build & Push Images` publica em `ghcr.io/matheusvinicius1406-cpu/GasFlow/gasflow-<serviço>` com tags `latest`, `main` e `sha-<sha>` a cada push em `main` (e semver em tags `v*.*.*`). Produção **não consome** GHCR automaticamente; push de código não faz deploy.

## Rollback

- Reverter imagens/tags para a versão anterior registrada **junto** com o banco compatível.
- Restaurar backup apenas se houver alteração de dados incompatível (exige autorização).
- `alembic downgrade a9d4e2f7c1b0` restaura `import_token` com tokens novos: agentes precisam ser reconfigurados (hash é irreversível).
- Critérios de interrupção: health check falhando, erro 5xx sustentado, login quebrado, pedido público falhando, agente configurado recebendo 401, exposição de dados/segredo.
