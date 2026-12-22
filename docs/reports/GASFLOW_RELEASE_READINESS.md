# GASFLOW — Prontidão para Publicação

**Data:** 22/12/2026 (ciclo 5 — estabilização de testes; ver `GASFLOW_TEST_STABILIZATION_2026-12-22.md`)
**HEAD de código:** `890284b` (`45f1110` entrega segura de credencial ao agente + rate limit; `335e40b` isolamento multi-tenant no débito de estoque; `890284b` build desktop). Commit documental final: este arquivo.
**CI/E2E/Build verdes (inclui Trivy):** `45f1110` — CI `50873131516` (Trivy + Migrations PostgreSQL), E2E `50873131464`, Build & Push `50873131543` = success. Runs do commit documental final acompanhados no relatório executivo da sessão.
**Estado:** **IMPLANTADO EM PRODUÇÃO E HOMOLOGADO EM CÓPIA ISOLADA**; pendências externas de dispositivo/credenciais.

## Checklist de prontidão

| Item | Estado |
|---|---|
| Base de código sincronizada com `origin/main` | OK (`main...origin/main` sincronizado; commits pequenos e push normal) |
| Sem segredos no diff/repositório | OK (segredos apenas em `.env.production`/backups fora do Git; nenhum valor impresso) |
| CI, E2E e Build & Push verdes | OK em `45f1110`; `5ad86c9`/`731b89d` anteriores verdes; runs do commit final acompanhados até success |
| Correções de segurança em código | OK (`45f1110`, `335e40b`; histórico `77189a6`, `ba5f2d8`, `0bdc75e`, `731b89d`) |
| Rate limit por categoria/famílias reais | OK: `public_write`, `public_track`, `integration_import`, `login` fail-closed; cobertura de `/admin`, `/settings`, `/ops`, `/crm` etc.; testes aprovados |
| Migration `b3e7f1a5c9d2` (token só em hash) | **Aplicada em produção** após validação em cópia restaurada (upgrade/downgrade/re-upgrade) |
| Migration `c4f9a2b7d1e6` (cifra de `auth_config`) | **Aplicada em produção**; `alembic_version=c4f9a2b7d1e6` |
| `INTEGRATION_AUTH_CONFIG_KEY` / `AGENT_SERVICE_KEY` / `METRICS_KEY` | **Geradas e configuradas** em `.env.production` (não versionadas); backend e WhatsApp recriados com as novas variáveis |
| `METRICS_KEY` dedicada | OK: backend (401/401/200 via `X-GasFlow-Key`), WhatsApp (401/401/200 via Bearer), borda 404; Prometheus com secret |
| `RATE_LIMIT_MODE` efetivo / workers | Redis; backend `--workers 1` |
| Credencial do agente com lease curto | OK: `GET /integrations/agent/credentials` 401/401/200, `Cache-Control: no-store`, lease 60; agente real importou pedido via origem controlada |
| `admin-001` funcionando | OK: memberships de laboratório removidas em transação (9 → 6, `default` preservada); login 200 tenant `default` role `ADMIN` |
| Backup pré-deploy e restore comprovado | OK: `C:\GasFlowBackups\official\20261221-154817` conferido (SHA-256, `pg_restore --list`, 82 tabelas, contagens iguais, schema `a9d4e2f7c1b0`) |
| Deploy coordenado | OK: backend parado → migration → backend imagem nova healthy; WhatsApp imagem nova healthy |
| Homologação operacional ponta a ponta | OK em cópia isolada do backup: **47/47 PASS** (pedido público → painel → entrega/Driver/comprovante → estoque → financeiro/caixa → relatórios → auditoria → tracking sem PII → agente real) |
| Dados reais preservados | OK: nenhum pedido/cliente fictício criado em produção; apenas remediação de memberships |
| Caddy/Zrok | OK: `https://gasflow.home` health/ready 200; `https://gasflow-server.shares.zrok.io` health/ready 200; tarefa Zrok Running |
| Tarefas agendadas restauradas | OK: `GasFlow Home Server Official` e `GasFlow Official LAN Refresh` em `Ready` (reativadas após a janela) |
| Containers | OK: 6 containers `healthy` (`backend`, `whatsapp`, `caddy`, `frontend`, `postgres`, `redis`) |
| Imagens e deploy | Locais (`gasflow-home-server-backend:latest`, `gasflow-home-server-whatsapp:latest`, `gasflow-home-server-frontend:latest` `d3e5e0f66b06` com o site público); GHCR é publicado pelo workflow `Build & Push Images`, sem consumo automático em produção |
| Plano de rollback | Documentado em `docs/operations/RUNBOOK.md` §5 e abaixo |

## Evidências de execução (ciclo 4)

- Testes locais (ciclo 5): backend **3359 passed / 41 skipped** (2 testes novos de `TestClient`/`httpx2`), ruff OK, mypy OK (402 arquivos), vulture OK, sem warning Starlette/pytest-asyncio; agente **31**; desktop **200**; WhatsApp **198**; mobile/driver **375 + 28 Jest**; frontend build+lint OK e Vitest local no Windows **95 arquivos / 576 testes, exit 0**, sem warnings `act(...)`, sem `DEPRECATED`, sem erros de worker e sem processos órfãos (pool `threads`, `isolate: true`, 2 workers). Detalhes e medições em `docs/reports/GASFLOW_TEST_STABILIZATION_2026-12-22.md`.
- Homologação isolada: `C:/ProgramData/GasFlow/logs/homolog-isolated.log` (47 PASS, 0 FAIL); containers/rede isolados removidos ao final.
- Produção: health/ready públicos 200, login admin 200, métricas fechadas, agente autenticado via lease, WhatsApp healthy com métrica dedicada. Página pública corrigida em 22/12: `/` renderiza a homepage institucional e `/app/login` permanece exclusivo para o login interno (`docs/reports/GASFLOW_PUBLIC_ROUTING_FIX_2026-12-22.md`).
- Segurança de segredos: nenhuma chave/token/senha foi impressa; `.env.production` e backups permanecem fora do Git.

## Pendências externas (não bloqueiam o deploy já realizado)

| Item | O que falta |
|---|---|
| Homologação física Driver (Galaxy S10) | Dispositivo conectado/autorizado (`adb devices` vazio) |
| WhatsApp real / OSRM / PSP | Credenciais e autorização de teste controlado com número/provedor reais; não simulado |
| POC Rust/Tauri | Toolchain Rust instalado |
| Instalador Desktop assinado | Decisão do dono; `dist/` versionado está atualizado |
| Playwright E2E e Trivy locais no Home Server | Evidência atual via CI dedicado; execução local pesada evitada |

## Rollback

- Reverter imagens/tags locais para a imagem anterior registrada **junto** com o banco compatível.
- `alembic downgrade a9d4e2f7c1b0` restaura `import_token` com tokens novos (hash é irreversível); agentes precisam ser reconfigurados.
- Restaurar backup apenas se houver alteração de dados incompatível; o backup pré-deploy está preservado com hash conferido.
- Critérios de interrupção: health check falhando, 5xx sustentado, login quebrado, pedido público falhando, agente recebendo 401, exposição de dados/segredo.
