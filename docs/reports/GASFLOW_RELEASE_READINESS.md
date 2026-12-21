# GASFLOW — Prontidão para Publicação

**Data:** 21/12/2026
**Commit candidato:** `77189a6` (aguardar CI/E2E/Build verdes antes de qualquer publicação)
**Estado:** PENDENTE / BLOQUEADO POR AUTORIZAÇÃO — nenhum deploy foi executado.

## Checklist de prontidão

| Item | Estado |
|---|---|
| Base de código sincronizada com `origin/main` | OK |
| CI, E2E e Build & Push verdes no commit candidato | Verificar run de `77189a6`; `c80fda2` estava verde |
| Sem segredos no diff | OK (revisão manual; nenhum `.env` alterado) |
| Correções de segurança da Sprint 1.3 aplicadas em código | OK (`77189a6`) |
| Login administrativo funcionando | BLOQUEADO por dados (`AMBIGUOUS_MEMBERSHIP`) — requer autorização para corrigir memberships |
| Homologação operacional controlada | Pendente |
| E2E isolado ampliado | Pendente (janela dedicada) |
| Validar Caddy/Zrok em ambiente controlado | Pendente |
| `METRICS_KEY` definida no deploy | Pendente — decisão do dono |
| `RATE_LIMIT_MODE=redis` conferido no compose de produção | Pendente de verificação antes do deploy |
| Backup pré-deploy do PostgreSQL | Preparar na janela de deploy |
| Plano de rollback | Preparar na janela de deploy (imagens/commit anterior `c80fda2` ou `77189a6` conforme validação) |

## Plano de publicação (NÃO executar sem autorização)

1. Confirmar CI/E2E/Build verdes no commit candidato.
2. Fazer backup lógico do PostgreSQL e verificar integridade.
3. Registrar imagens/versões atuais em execução (tag de rollback).
4. Revisar variáveis/secrets do compose sem imprimir valores (`METRICS_KEY`, `RATE_LIMIT_MODE`, JWT secrets ≥32 bytes).
5. Aplicar somente migrations revisadas (se houver) em ambiente isolado primeiro.
6. Atualizar stack e aguardar health checks dos 6 containers.
7. Verificar URL pública: `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`, `/app/login`, `/health`, `/ready`.
8. Validar `/metrics` fechado para anônimo, CORS e headers de segurança.
9. Validar login administrativo e um pedido controlado.
10. Monitorar logs/erros por janela definida.

## Rollback

- Reverter imagens/tags para a versão anterior registrada.
- Restaurar backup apenas se houver alteração de dados incompatível (exige autorização).
- Critérios de interrupção: health check falhando, erro 5xx sustentado, login quebrado, pedido público falhando, exposição de dados/segredo.
