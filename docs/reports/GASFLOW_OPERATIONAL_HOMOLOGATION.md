# GASFLOW — Homologação Operacional

**Data:** 22/12/2026 (ciclo 4 — fechamento)
**Referência de código:** `890284b` (`45f1110` credencial do agente/rate limit, `335e40b` isolamento multi-tenant no estoque da entrega, `890284b` build desktop). Commit documental final: este arquivo.
**CI/E2E/Build verdes:** `45f1110` — CI `50873131516` (Trivy + Migrations PostgreSQL), E2E `50873131464`, Build & Push `50873131543` = success. Runs do commit final acompanhados no relatório executivo da sessão.

## Ambiente e evidências

| Ambiente | Estado | Evidência |
|---|---|---|
| Local (testes) | Verificado | Backend **3357 passed / 41 skipped**, ruff e mypy (402 arquivos) OK; agente **31**; desktop **200**; WhatsApp **198**; mobile/driver **375 node --test + 28 Jest**; frontend build+lint OK (Vitest local 453 testes aprovados com erros de fork do Windows; CI Linux verde) |
| Homologação isolada (cópia restaurada do backup + backend isolado `127.0.0.1:18000`) | **Executada: 47/47 PASS** | `C:/ProgramData/GasFlow/logs/homolog-isolated.log`; dados fictícios `HOMOLOG` apenas na cópia isolada; containers/rede removidos ao final |
| CI (GitHub Actions) | Verde | `45f1110`: CI `50873131516`, E2E `50873131464`, Build & Push `50873131543` = success; runs do commit final acompanhados. |
| Staging | Não existe separado | Ambiente isolado/E2E é a única pré-produção |
| Produção | **Deploy autorizado concluído e validado** | 6 containers healthy; `https://gasflow.home` e `https://gasflow-server.shares.zrok.io` health/ready 200; backend em `alembic_version=c4f9a2b7d1e6`; WhatsApp com imagem nova |
| Dispositivo físico (Galaxy S10) | Bloqueado | `adb devices` sem dispositivos conectados |
| WhatsApp real / OSRM / PSP | Bloqueado por dependência externa | Requer credenciais/dispositivo; não simulado |

## Banco, backup e migrations (executado)

1. Backup operacional em `C:\GasFlowBackups\official\20261221-154817`: `postgres.dump` 297.386 bytes, SHA-256 `e5a9b1d2b6fe676545c4831bda65818807b87317676456b8c844c0f89cf59df9`, `SHA256SUMS` conferido, `pg_restore --list` 769 linhas, `manifest.json`.
2. Restore em PostgreSQL isolado: 82 tabelas; contagens iguais à origem (`auth_users=6`, `auth_memberships=9`, `auth_tenants=4`, `clients=5`, `orders=5`, `products=6`, `integrations=0`); `alembic_version=a9d4e2f7c1b0`.
3. Migrations validadas na cópia: `upgrade head` → `c4f9a2b7d1e6`; `downgrade a9d4e2f7c1b0`; re-upgrade head; `import_token_hash`/`import_token_prefix` presentes, sem `import_token`.
4. Janela coordenada em produção: backend parado; `alembic upgrade head` via compose run (exit 0); `alembic_version=c4f9a2b7d1e6`; backend novo iniciado healthy.
5. Remediação `admin-001`: removidas em transação exatamente 3 memberships de laboratório (`8b55815a...`, `6870ef12...`, `ea01f356...`), preservada `default` (`c6e85286...`); memberships 9 → 6; usuários/clientes/pedidos/produtos intactos; login admin 200 (tenant `default`, role `ADMIN`).

## Deploy e validação em produção

- Imagens locais novas: `gasflow-home-server-backend:latest` (com `335e40b` e migrations) e `gasflow-home-server-whatsapp:latest` (com `METRICS_KEY`); `up -d --no-build backend whatsapp`; ambos healthy.
- Segredos gerados em `.env.production` (não impressos): `INTEGRATION_AUTH_CONFIG_KEY`, `METRICS_KEY`, `AGENT_SERVICE_KEY`, `INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS=`, `INTEGRATION_AGENT_LEASE_SECONDS=60`.
- Validações: `/health` e `/ready` 200 em `gasflow.home` e Zrok; `/metrics` e `/api/metrics` na borda 404; backend `/metrics` 401/401/200; WhatsApp `/metrics` 401/401/200 (Bearer `METRICS_KEY`); `GET /api/integrations/agent/credentials` 401/401/200 com `Cache-Control: no-store` e lease 60; login admin 200.
- Tarefas `GasFlow Home Server Official` e `GasFlow Official LAN Refresh` foram desabilitadas durante a janela e reativadas (`Ready`); `GasFlow Official Zrok Share` está `Running` após religar o share.

## Homologação ponta a ponta — resultado 47/47 PASS

Roteiro executado na cópia isolada com dados fictícios `HOMOLOG`:

1. Admin `default` autenticado; produto `HOMOLOG` criado e listado; entrada de estoque 10; catálogo público consultado.
2. Cliente fictício criado; pedido público com `Idempotency-Key` e `lgpdConsent`: `PENDING`, total 200; replay idempotente devolve o mesmo código; sem consentimento 422; honeypot 400.
3. Transições `PENDING → CONFIRMED → PREPARING → DELIVERING`; transição inválida rejeitada (422).
4. Entregador fictício criado; login com senha temporária; troca de senha obrigatória; login `DRIVER`; entrega criada e atribuída; `GET /driver/deliveries` sincroniza a entrega; GPS aceito.
5. Driver: `start → arrive → proof (PNG válido) → complete`; entrega `DELIVERED`; pedido `DELIVERED`; estoque 10 → 8; movimento `SALE` (`reference_type=DELIVERY`, quantidade 2). O primeiro ensaio revelou bug multi-tenant no débito de estoque, corrigido em `335e40b` e revalidado.
6. Financeiro: caixa aberto (100), pagamento 200 `CASH`, pedido `PAID`, recebível `PAID`, saldo consultado, caixa fechado (300); relatórios diário/período/resumo 200.
7. Acompanhamento público por código+telefone e por token: respostas sem PII (nome, telefone e rua ausentes); `track-by-token` com chaves mínimas.
8. Auditoria consultada com o código do pedido; 401 sem token/inválido; 403 de driver em integrações e financeiro; 404 para pedido inexistente.
9. Agente real: integração criada com `auth_type=basic` e `auth_config` cifrado (API não expõe credencial); agente executado com `GASFLOW_AGENT_SERVICE_KEY`, obteve lease, fez scraping Basic autenticado em origem local controlada, executou `sync-run` e importou pedido `AGT-*` com `success`.

A produção não recebeu pedidos, clientes, produtos ou mensagens fictícias. Os containers isolados `gasflow-homolog-backend`/`gasflow-restore-verify` e a rede `gasflow-homolog-net` foram removidos após as evidências.

## Pendências externas

1. Homologação física Driver Galaxy S10 (aguardando dispositivo).
2. WhatsApp real com número autorizado e credenciais OSRM/PSP.
3. Toolchain Rust/Tauri para POC documental.
4. Instalador Desktop assinado (decisão do dono).
5. Playwright E2E e Trivy locais no Home Server (evidência via CI dedicado; execução pesada local evitada).
