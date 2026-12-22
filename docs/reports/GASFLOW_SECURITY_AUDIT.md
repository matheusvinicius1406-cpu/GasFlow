# GASFLOW — Auditoria de Segurança (atualizada em 22/12/2026)

Escopo: revisão estática, correções autorizadas de código/testes/configuração e **execução autorizada em produção** (backup/restore verificado, migrations, geração de segredos sem exposição, remediação de memberships, deploy, validações e homologação isolada). Último commit de código com CI/E2E/Build verdes: `45f1110` (CI `50873131516`, E2E `50873131464`, Build `50873131543`). Correções pós-`45f1110`: `335e40b` (isolamento multi-tenant no débito de estoque) e `890284b` (build desktop). Commit documental final: este arquivo.

## 0. Ciclo 4 — deploy autorizado e correções

| Item | Arquivo | Correção / evidência | Teste / validação |
|---|---|---|---|
| Credencial do agente sem expor segredo a JWT de usuário | `backend/app/presentation/api/integrations.py`, `backend/app/presentation/dependencies.py`, `backend/app/domain/security/service_credential.py`, `backend/app/infrastructure/database/init_db.py`, `agent/src/*`, `desktop/src/main/*` | Nova identidade de serviço `integration.agent` (`AGENT_SERVICE_KEY`, header `X-GasFlow-Key`, seed no boot). `GET /integrations/agent/credentials` exige esse escopo, devolve `auth_config` decifrado somente por lease curto (`INTEGRATION_AGENT_LEASE_SECONDS`, padrão 60), com `Cache-Control: no-store`, e recusa JWT de usuário. `sync-run`/`test-connection` aceitam serviço ou usuário com `integration.write`; `GET /integrations` continua redigido. Agente faz cache/expiração do lease; Desktop guarda `agentServiceKey` no cofre. | `test_integration_agent_credentials.py` (9 testes), `agent/tests/credentials.test.ts` (4), `desktop/tests/secrets-store.test.ts`; produção: anônimo 401, chave errada 401, chave válida 200 com `no-store`, lease 60; agente real importou pedido via scraping Basic autenticado em origem controlada |
| Rate limit sem cobertura de famílias reais | `backend/app/core/rate_limit.py` | `PATH_POLICIES` cobre `/admin`, `/settings`, `/ops` (admin), `/crm`, `/purchase-notes`, `/segments`, `/reorder`, `/communication`, `/automation`, `/printer`, `/internal`, `/lgpd`, `/leads` (mutation) e `/dashboard`, `/mobile`, `/metrics` (read), além das políticas públicas/importação fail-closed. | `test_rate_limit_hardening.py` (`TestCoberturaDeFamiliasReais`), `test_rate_limit_redis.py`, `test_rate_limit_behavior.py` |
| Isolamento multi-tenant no débito de estoque da entrega | `backend/app/infrastructure/repositories/delivery_persistence_repository.py`, `backend/tests/test_delivery_debit.py` | A consulta de itens do pedido ao concluir a entrega filtrava só por `order_codigo`; com códigos colidindo entre tenants, podia debitar produto de outro tenant. Passou a filtrar também por `tenant_id`. Encontrado na homologação isolada e corrigido em `335e40b`. | Novo `test_delivery_delivered_ignores_order_items_from_other_tenant`; homologação isolada revalidou débito 10 → 8 e movimento `SALE`/`DELIVERY` (47/47 PASS) |
| `/metrics` com chave dedicada também no WhatsApp | `whatsapp/src/auth.ts`, `whatsapp/src/infrastructure-routes.ts`, `docker-compose.prod.yml`, `backend/tests/test_prod_stack_config.py`, `backend/tests/test_ops01b_homeserver_profile.py` | `hasValidMetricsKey` usa `METRICS_KEY` com precedência e fail-closed (`Authorization: Bearer`), alinhado ao backend (`X-GasFlow-Key`) e ao secret `metrics_key` do Prometheus. `METRICS_KEY` foi gerada e aplicada no deploy. | Produção interna: WhatsApp anônimo 401, Bearer errado 401, Bearer correto 200; backend anônimo 401, errado 401, correto 200; borda `/metrics` e `/api/metrics` 404 |
| `auth_config` cifrado em repouso | `backend/app/core/credential_cipher.py`, `backend/presentation/api/integrations.py`, migration `c4f9a2b7d1e6` | AES-256-GCM com chave fora do Git (`INTEGRATION_AUTH_CONFIG_KEY`), rotação por `_PREVIOUS_KEYS`; escrita sempre cifra, uso server-side falha fechado sem chave. **Deploy aplicado**: schema em `c4f9a2b7d1e6`; chave gerada e configurada. | `test_credential_cipher.py`, `test_integrations.py`, `scripts/ci_migration_backfill.py` (PostgreSQL), homologação isolada (criação cifrada, API sem `auth_config`, agente via lease) |
| Token de importação só em hash | `backend/app/infrastructure/repositories/integration_model.py`, migration `b3e7f1a5c9d2` | Token armazenado só como hash SHA-256 + prefixo; rotação invalida o antigo; listagem/GET não expõem. **Deploy aplicado** junto com `c4f9a2b7d1e6`; schema validado em cópia restaurada (upgrade/downgrade/re-upgrade) antes da produção. | `test_integrations.py`, job Migrations no CI, validação na cópia restaurada e `alembic_version=c4f9a2b7d1e6` em produção |
| Remediação de dados `admin-001` | banco operacional | Removidas em transação exatamente as 3 memberships de laboratório (`8b55815a...`, `6870ef12...`, `ea01f356...`); preservada `default` (`c6e85286...`). Memberships 9 → 6; demais contagens intactas. Login admin passou a 200 (tenant `default`, role `ADMIN`). | Verificação direta pós-remediação e login em produção |
| Backup e restore | `C:\GasFlowBackups\official\20261221-154817` | Backup lógico com SHA-256 conferido, `pg_restore --list` (769 linhas) e restore isolado com 82 tabelas e contagens iguais à origem; `alembic_version` restaurada em `a9d4e2f7c1b0` e migrada na cópia antes da produção. | Validação manual equivalente ao gate (drive externo ausente no host); evidências em `manifest.json` e logs da sessão |
| Segredos operacionais | `.env.production` (não versionado) | Gerados `INTEGRATION_AUTH_CONFIG_KEY` (44 chars base64), `METRICS_KEY` (43), `AGENT_SERVICE_KEY` (43), `INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS=`, `INTEGRATION_AGENT_LEASE_SECONDS=60`; backup do env fora do repositório. Nenhum valor foi impresso em log/chat/commit. | Revisão manual; `.env*` não rastreados; `git status` limpo de segredos |
| Tarefas agendadas durante a janela | `GasFlow Home Server Official`, `GasFlow Official LAN Refresh` | Desabilitadas durante o deploy porque o refresh podia recriar o backend com imagem nova contra schema antigo; reativadas ao final (`Ready`). `GasFlow Official Zrok Share` religado e validado (`Running`, health/ready 200). | `Get-ScheduledTask` e teste HTTPS público |

## 0.1 Ciclo 3 (`731b89d`)

Correções anteriores preservadas: políticas públicas `public_write` (20/min), `public_track` (30/min) e `integration_import` (120/min por hash de token), `FAIL_CLOSED_POLICIES` com 503 + `Retry-After`, cifra AES-256-GCM de `auth_config`, migration de backfill/downgrade testada em PostgreSQL no CI, tolerância a token legado vazio. Detalhes históricos permanecem registrados no commit `5ad86c9`.

## 0.2 Ciclo 2

Token de importação em hash SHA-256 + prefixo; fallback local de rate limit para todas as políticas; `METRICS_KEY` repassada pelo compose; testes de regressão correspondentes.

## 1. Achados anteriores — situação atual

| Achado | Situação |
|---|---|
| `provider_factory` liberava provedores pagos sem guarda | **Corrigido** em `0eec88e`; `AI_ZERO_COST_ONLY=true` e `AI_ALLOW_PAID_MODELS=false` confirmados no ambiente. |
| `public_tracking_router` fora do espelho `/api` | **Corrigido** em `82b348f`. |
| Ordem de middlewares permitia 429/preflight sem headers | **Corrigido** em `77189a6`. |
| `/metrics` compartilhava chave do WhatsApp | **Mitigado e implantado**: `METRICS_KEY` dedicada no backend, WhatsApp e Prometheus; backend/WhatsApp rejeitam anônimo/chave errada; borda devolve 404. |
| Segredo JWT de ambiente sem mínimo de tamanho | **Corrigido** em `77189a6`. |
| `admin-001` com 4 memberships (`AMBIGUOUS_MEMBERSHIP`) | **Remediado em produção** em 21/12/2026; login admin 200. |
| Tokens de integração em texto claro | **Corrigido e implantado** (`b3e7f1a5c9d2`; produção em `c4f9a2b7d1e6`). |
| `auth_config` em texto claro | **Corrigido e implantado** (`c4f9a2b7d1e6` + chave fora do Git). |
| Lacuna de entrega de credencial ao agente | **Fechada** em `45f1110` com identidade `integration.agent`, lease curto, `no-store` e `X-GasFlow-Key`; validada com agente real. |
| Rate limit sem cobertura de famílias reais | **Corrigido** em `45f1110` com testes de cobertura. |
| Isolamento multi-tenant no débito de estoque da entrega | **Corrigido** em `335e40b`; teste de regressão e homologação isolada 47/47. |
| Rate limit em memória / multi-worker | Política de produção usa Redis; backend em `--workers 1`; fallback local cobre todas as políticas. |
| Desktop `dist/` versionado sem assinatura | Débito conhecido; `dist/` atualizado em `890284b`; instalador assinado não gerado. |
| Sem SAST/DAST (apenas Trivy) | Pendente como melhoria futura; Trivy no CI. |

## 2. Revisão dos endpoints públicos (Sprint 2.3.3)

Controles confirmados em código e testes: catálogo público somente tenant `default`/ativos/sem estoque exato; `POST /public/orders` com `extra="forbid"`, honeypot, consentimento LGPD, telefone validado, rate limit por telefone/IP, `Idempotency-Key` com fingerprint/TTL, reserva atômica, preço/estoque autoridade do backend, resposta sem PII e token HMAC; acompanhamento por código+telefone com comparação em tempo constante e mesma resposta 404 para inexistente/telefone divergente; acompanhamento por token com resposta mínima sem PII; contato com honeypot/LGPD/rate limit; tracking público com token de escopo dedicado.

Homologação isolada confirmou ausência de PII nas respostas de acompanhamento e chaves mínimas em `track-by-token`.

## 3. Itens que ainda dependem de terceiros/decisão

1. Homologação física do Driver (Galaxy S10; `adb devices` vazio).
2. WhatsApp real (número autorizado, envio/recebimento controlado) e credenciais OSRM/PSP.
3. Toolchain Rust/Tauri (POC documental).
4. Instalador Desktop assinado (decisão do dono).
5. Playwright E2E e Trivy locais no Home Server (evidência atual via CI dedicado; execução local pesada evitada por política de carga).
