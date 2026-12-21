# GASFLOW — Prontidão para Publicação

**Data:** 21/12/2026 (ciclo 2)
**Último commit de código com CI/E2E/Build verdes:** `55a967b` (CI `50835367959` com Trivy, E2E `50835367553`, Build `50835371684`)
**Candidato atual:** `17cdf45` (código novo `ba5f2d8`+`0bdc75e`, merges Dependabot 110/111/113/114/115/116/117; E2E e Build verdes; CI em validação)
**Estado:** PENDENTE / BLOQUEADO POR AUTORIZAÇÃO — nenhum deploy foi executado.

## Checklist de prontidão

| Item | Estado |
|---|---|
| Base de código sincronizada com `origin/main` | OK |
| CI, E2E e Build & Push verdes no commit candidato | `55a967b` verde (inclui Trivy). `17cdf45`: E2E `50842441518` e Build `50842441484` verdes; CI `50842441521` em validação |
| Sem segredos no diff | OK (revisão manual; nenhum `.env` alterado) |
| Correções de segurança da Sprint 1.3 aplicadas em código | OK (`77189a6`, `ba5f2d8`, `0bdc75e`) |
| Migration de hash dos tokens de integração (`b3e7f1a5c9d2`) | Validada em SQLite (backfill/downgrade/re-upgrade) e PostgreSQL zerado (CI Migrations); **não aplicada no banco operacional** — requer autorização |
| `METRICS_KEY` repassada pelo compose de produção | OK em `docker-compose.prod.yml`; variável ainda não definida em `.env.production` — decisão do dono |
| Login administrativo funcionando | BLOQUEADO por dados (`AMBIGUOUS_MEMBERSHIP`) — requer autorização para corrigir memberships |
| Homologação operacional controlada | Pendente |
| E2E isolado ampliado | Pendente (janela dedicada) |
| Validar Caddy/Zrok em ambiente controlado | Pendente |
| `METRICS_KEY` definida no deploy | Pendente — decisão do dono |
| `RATE_LIMIT_MODE=redis` conferido no compose de produção | Compose usa default `redis`; `.env.production` define a variável (valor não verificado). Confirmar valor efetivo na janela de deploy |
| Backup pré-deploy do PostgreSQL | Preparar na janela de deploy |
| Plano de rollback | Preparar na janela de deploy (imagens/commit anterior `c80fda2` ou `77189a6` conforme validação) |

## Plano de publicação (NÃO executar sem autorização)

1. Confirmar CI/E2E/Build verdes no commit candidato.
1b. Atualizar `docs/reports/GASFLOW_MASTER_STATUS.md` com o resultado da CI do candidato.
2. Fazer backup lógico do PostgreSQL e verificar integridade.
2b. Executar `alembic upgrade head` (inclui `b3e7f1a5c9d2`, hash dos tokens de integração) em ambiente isolado antes do operacional; agentes com tokens antigos continuam válidos pelo backfill.
3. Registrar imagens/versões atuais em execução (tag de rollback).
4. Revisar variáveis/secrets do compose sem imprimir valores (`METRICS_KEY`, `RATE_LIMIT_MODE`, JWT secrets ≥32 bytes).
5. Aplicar somente migrations revisadas (se houver) em ambiente isolado primeiro.
6. Atualizar stack e aguardar health checks dos 6 containers.
7. Verificar URL pública: `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`, `/app/login`, `/health`, `/ready`.
8. Validar `/metrics` fechado para anônimo, CORS e headers de segurança.
9. Validar login administrativo e um pedido controlado.
10. Monitorar logs/erros por janela definida.

## Imagens e deploy

- O stack operacional usa imagens **construídas localmente** (`docker-compose.prod.yml` + overrides `homeserver.yml`/`home-server.yml`, build local); o workflow `Build & Push Images` publica em `ghcr.io/matheusvinicius1406-cpu/GasFlow/gasflow-<serviço>` com tags `latest`, `main` e `sha-<sha>` a cada push em `main` (e semver em tags `v*.*.*`). Produção **não consome** GHCR automaticamente; push de código não faz deploy.

## Rollback

- Reverter imagens/tags para a versão anterior registrada.
- Restaurar backup apenas se houver alteração de dados incompatível (exige autorização).
- Critérios de interrupção: health check falhando, erro 5xx sustentado, login quebrado, pedido público falhando, exposição de dados/segredo.
