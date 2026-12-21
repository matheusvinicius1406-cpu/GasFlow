# GASFLOW — Estado Central da Missão

**Data da auditoria:** 21/12/2026 (ciclo 3)
**Repositório:** `matheusvinicius1406-cpu/GasFlow` (`main`, sincronizada com `origin/main`)
**HEAD de código:** `731b89d` — rate limit fail-closed + identidade por hash, cifra de `auth_config` (AES-256-GCM), migrations `b3e7f1a5c9d2` + `c4f9a2b7d1e6` e smoke de migration com dados legados em PostgreSQL no CI.
**Último commit documental anterior:** `cc63761`.
**Último commit com CI completa (inclui Trivy) validada:** `731b89d` — CI `50859686400` = success (inclui job Migrations com backfill PostgreSQL), E2E `50859686584` = success, Build & Push `50859686237` = success. Antecessores: `cc63761` (CI `50848643860`/E2E `50848644059`/Build `50848644042` = success), `8ffa3d8` (CI `50845592276`/E2E `50845592435`/Build `50845592480` = success), `17cdf45` (CI `50842441521`/E2E `50842441518`/Build `50842441484` = success).
**Commits de código dos ciclos 2 e 3:**
- `731b89d` — rate limit: políticas `public_write` (20/min), `public_track` (30/min) e `integration_import` (120/min por hash do `X-Integration-Token`), fail-closed para login/escrita pública/consulta pública/importação; identidade do agente por hash do token (nunca cru no Redis/log); `auth_config` cifrado em repouso (AES-256-GCM, `enc:v1:<key_id>:<nonce+tag>`, chave `INTEGRATION_AUTH_CONFIG_KEY` fora do Git, rotação via `_PREVIOUS_KEYS`); migration `c4f9a2b7d1e6` com backfill/downgrade idempotente; compose repassa a chave ao backend; CI roda backfill/downgrade/re-upgrade em PostgreSQL descartável com dados legados.
- `ba5f2d8` — rate limit: fallback local para todas as políticas (antes só `login`; endpoints públicos/leitura liberavam em exceção do limiter);
- `0bdc75e` — token de integração guardado só em hash SHA-256 + prefixo; API deixa de expor token completo; migration `b3e7f1a5c9d2` com backfill e downgrade; tela de integrações usa prefixo e mostra token uma única vez na criação/rotação.

Este é o documento central de estado. Relatórios históricos em `docs/reports/` e `docs/finalizacao/` ficam preservados; quando houver divergência, vale este arquivo.

## 1. Estado do repositório (verificado em 21/12/2026)

- Branch local `main` sincronizada com `origin/main`; working tree limpo após commits e merges.
- Commits anteriores relevantes: `55a967b` (docs), `98d5444` (lint), `f8003fa` (teste de middlewares), `7677f4b` (docs), `77189a6` (hardening Sprint 1.3), `c80fda2`, `191b459`, `03ef396`.
- **PRs Dependabot (9 abertos → nenhum aberto):** 110, 111, 113, 114, 115, 116 e 117 mesclados individualmente (CI do repo verde em cada PR; o check externo "Workers Builds" da Cloudflare falha em todos, não é workflow do repositório); 112 fechado sem merge (incompatível); 118 fechado automaticamente pelo Dependabot após o 117 já resolver `@vitest/coverage-v8` 5.1.2 no lockfile. Detalhes na seção 6.
- `.env` e segredos não são rastreados; auditoria anterior confirmou 0 segredos em 1.915 arquivos de texto.

## 2. Infraestrutura operacional (somente leitura)

Stack `gasflow-home-server` com 6 containers **healthy** (5h de uptime na verificação):

| Container | Estado |
|---|---|
| `gasflow-caddy` | Up (healthy) |
| `gasflow-backend` | Up (healthy) |
| `gasflow-frontend` | Up (healthy) |
| `gasflow-whatsapp` | Up (healthy) |
| `gasflow-postgres` | Up (healthy) |
| `gasflow-redis` | Up (healthy) |

Nenhum container, volume, reserva Zrok ou dado operacional foi alterado. O banco operacional foi consultado apenas em leitura.

**Imagens em uso:** o stack operacional usa imagens **construídas localmente** (`gasflow-home-server-backend`, `-frontend`, etc., a partir de `docker-compose.prod.yml` + overrides `homeserver.yml`/`home-server.yml`, build local). O workflow `Build & Push Images` publica em `ghcr.io/matheusvinicius1406-cpu/GasFlow/gasflow-<serviço>` com tags `latest`, `main` e `sha-<sha>` a cada push em `main` (e tags semver em `v*.*.*`), mas **produção não consome essas imagens automaticamente**. Push normal em `main` não provoca deploy.

## 3. Aplicações e componentes

| Componente | Diretório | Estado |
|---|---|---|
| Backend FastAPI/DDD | `backend/` | Operacional; CI verde em `55a967b`; `0bdc75e` e merges em validação de CI |
| Site público + painel React | `frontend/` | Operacional; rotas públicas `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`; painel em `/app` e `/admin` |
| Driver Mobile (React Native) | `mobile/` | CI verde; homologação física pendente (Galaxy S10 não conectado; `adb devices` vazio) |
| Desktop (Electron) | `desktop/` | CI verde; `dist/` compilado versionado (débito conhecido) |
| WhatsApp (Node + Baileys) | `whatsapp/` | Container healthy; homologação real de envio/recebimento pendente |
| Agente de impressão | `agent/` | CI verde |
| Relay de rastreio | `relay/` | Existe; revisão de credencial compartilhada registrada em auditoria anterior |
| Infraestrutura | `docker-compose*.yml`, `deploy/` | Operacional; deploy bloqueado por autorização |
| IA | `backend/app/application/ai` | Guarda de custo zero aplicada em todos os factories (`0eec88e`); flag padrão `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false` (ambas definidas em `.env.production`) |
| Rust | — | Sem toolchain (`rustc`/`cargo` ausentes), sem `Cargo.toml`, `.rs` ou `src-tauri`; Fase A apenas documental |

## 4. Matriz de funcionalidades

| Funcionalidade | Classificação | Evidência |
|---|---|---|
| Catálogo público `GET /public/catalog/products` | CONCLUÍDO E COMPROVADO (código + testes + CI) | `test_public_catalog.py` |
| Criação pública de pedido `POST /public/orders` (idempotência, honeypot, rate limit, LGPD) | CONCLUÍDO E COMPROVADO (código + testes + CI) | `test_public_orders.py` |
| Acompanhamento por token e por código + telefone | CONCLUÍDO E COMPROVADO (código + testes + CI) | `test_public_orders.py` |
| Atendimento público `/public/contact` e `/public/contact/info` | CONCLUÍDO E COMPROVADO (código + testes + CI) | `test_public_contact.py` |
| Sequência de códigos de pedido/cliente sob concorrência + rollback | CONCLUÍDO E COMPROVADO (local + CI em `c80fda2`) | `test_order_and_client_code_sequence.py`, `test_public_orders.py` |
| Site público React (rotas e redirects) | CONCLUÍDO E COMPROVADO (Vitest + CI) | `frontend/src/features/public-signup/__tests__`, suíte frontend |
| Auth/RBAC/sessões | Implementado e testado localmente/CI; **login do admin bloqueado na operação por dados** (`AMBIGUOUS_MEMBERSHIP`) | `test_company_context_fail_closed.py`, diagnóstico seção 5 |
| Middlewares globais, CORS, rate limit, headers | Sprint 1.3 consolidada em código; fallback local do rate limit agora vale para todas as políticas (`ba5f2d8`) | `test_sprint_1_3_security_hardening.py`, `test_rate_limit_hardening.py` |
| Rate limit distribuído via Redis multi-worker | Código Redis + fallback local com circuito; `docker-compose.prod.yml` usa `RATE_LIMIT_MODE=${RATE_LIMIT_MODE:-redis}`; `.env.production` define a variável (valor não verificado por não ler segredos/config operacional) e `BACKEND_WORKERS` definido (override homeserver indica 1 worker) | `core/rate_limit.py`, `test_rate_limit_redis.py` |
| Tokens de integração (`POST /integrations/import`) | **Corrigido em código** (`0bdc75e`): armazenamento só em hash SHA-256, prefixo para identificação, comparação em tempo constante, integração inativa recusada, rotação invalida token antigo; migration com backfill/downgrade testada em SQLite; **deploy da migration NÃO aplicado** | `test_integrations.py`, migration `b3e7f1a5c9d2` |
| Acompanhamento/auditoria de endpoints públicos | Revisão estática concluída; ver `GASFLOW_SECURITY_AUDIT.md` | — |
| E2E Playwright no CI | CONCLUÍDO E COMPROVADO (E2E success em `55a967b` e `17cdf45`) | GitHub Actions |
| E2E isolado local com cenários extras de segurança/concorrência | PENDENTE (janela dedicada; não executado para não sobrecarregar o Home Server) | — |
| Operação completa pedido → painel → entrega → estoque → financeiro → relatório | PARCIALMENTE IMPLEMENTADO / bloqueado por homologação operacional e login admin | ver seção 5 |
| Homologação física Driver (S10 Android 12) | BLOQUEADO POR DEPENDÊNCIA EXTERNA (sem dispositivo conectado) | `adb devices` vazio |
| Homologação real WhatsApp (Baileys) / OSRM / PSP | BLOQUEADO POR DEPENDÊNCIA EXTERNA (sem credenciais/dispositivo autorizados) | — |
| POC Rust/Tauri | PENDENTE / BLOQUEADO POR DEPENDÊNCIA EXTERNA (sem toolchain; instalação exige decisão do dono) | — |
| Publicação em produção | BLOQUEADO POR AUTORIZAÇÃO | — |

## 5. Diagnóstico do `AMBIGUOUS_MEMBERSHIP` (somente leitura)

Consulta ao PostgreSQL operacional (`auth_memberships` + `auth_users` associação por ID, sem expor PII):

- `admin-001` (usuário `admin`) possui **4 memberships**: `default` (ADMIN), `gasflow_home_server_lab` (ADMIN), `labficta` (ADMIN) e `labfictb` (ADMIN).
- Os demais usuários possuem 1 membership cada.
- A regra atual em `AuthService._resolve_company_membership` é fail-closed por desenho: 2+ memberships → recusa de login, validate e refresh com `AMBIGUOUS_MEMBERSHIP`, sem escolher tenant em silêncio. Os testes `test_membership_canonical_bootstrap_atomic.py` e `test_company_context_fail_closed.py` garantem esse comportamento.
- **Causa:** dados de laboratório acumulados na conta administrativa, não defeito de lógica. A correção segura é remover as 3 memberships de laboratório de `admin-001`, mantendo `default`.
- **Plano preparado (NÃO executado — requer autorização):**
  1. Backup lógico da tabela: `pg_dump` do schema/banco (ou `COPY auth_memberships TO ...`).
  2. Validação prévia: `SELECT user_id, tenant_id, role_id FROM auth_memberships WHERE user_id='admin-001';`
  3. Correção manual e transacional (autorizada pelo dono):
     `BEGIN; DELETE FROM auth_memberships WHERE user_id='admin-001' AND tenant_id IN ('gasflow_home_server_lab','labficta','labfictb'); COMMIT;`
  4. Validação pós-correção: login do `admin` via `/auth/login` retorna 200; `validate_token` retorna contexto `default` ADMIN; usuários de laboratório (`oplabficta`, `oplabfictb`, `lab_operador`, `lab_admin`, `lab_entregador`) não são afetados.
  5. Rollback: restaurar as 3 linhas a partir do backup/`INSERT` inverso.
- Não há migration de código necessária.

## 6. PRs Dependabot — revisão individual concluída (21/12/2026)

| PR | Dependência | Avaliação | Decisão |
|---|---|---|---|
| 110 | `@playwright/test` 1.65.2 → 1.66.0 (minor, dev/e2e) | CI do repo verde no PR; mudança minor sem breaking notes | **MESCLADO** |
| 111 | `cryptography` >=42 → >=51.0.1 (piso) | Python 3.14 tem wheel; API usada (Ed25519/serialization) não afetada; piso sobe para versão já resolvida | **MESCLADO** |
| 112 | `protobuf` 6.33.6 → 7.37.0 (major) | `ortools==9.15.6755` (pinado em `constraints.txt`) exige `protobuf<6.34,>=6.33.1` — incompatível | **FECHADO sem merge** (comentário registrado no PR) |
| 113 | `eslint` 10.12.0 → 10.17.0 (minor, dev/whatsapp) | CI do PR verde (lint/testes WhatsApp) | **MESCLADO** |
| 114 | `pyyaml` 6.0.3 → 6.0.5 (patch) | Baixo risco; CI verde | **MESCLADO** |
| 115 | `prometheus-client` 0.26.0 → 0.27.0 (minor) | Drop de Python 3.9; projeto em 3.14; CI verde | **MESCLADO** |
| 116 | grupo React (react 19.3.1, react-router-dom 7.18.8, react-hook-form 7.93.0, `@testing-library/jest-dom` 8.0.0, `@types/react` 19.3.4) | `jest-dom` 8 só remove suporte a Vitest <5; projeto usa Vitest 5; typecheck+build+testes frontend verdes no PR | **MESCLADO** |
| 117 | grupo Vite (vite 8.4.4, vitest 5.1.2, plugin-react 6.3.1) | Minor/patch; frontend verde no PR | **MESCLADO** |
| 118 | `@vitest/coverage-v8` 5.0.1 → 5.1.2 | Após o 117, lockfile já resolveu 5.1.2; Dependabot fechou como "up-to-date" | **FECHADO pelo Dependabot (já resolvido)** |

Check externo "Workers Builds: gasflow" (Cloudflare) falha em todos os PRs; não é workflow do repositório. Nenhum PR aberto restante.

## 7. Testes e evidências

### Ciclo 3 (`731b89d`)

- `pytest tests/test_rate_limit_hardening.py tests/test_rate_limit_redis.py tests/test_rate_limit_behavior.py tests/test_credential_cipher.py tests/test_integrations.py tests/test_migrations_schema_alignment.py tests/test_app_integrity.py -q` → **86 passed** (inclui round-trip da migration `c4f9a2b7d1e6` em SQLite e backfill/downgrade).
- `pytest tests/test_public_orders.py tests/test_public_catalog.py tests/test_public_contact.py tests/test_public_tracking.py tests/test_public_signup.py tests/test_auth_negative_matrix.py tests/test_company_context_fail_closed.py -q` → **104 passed**.
- `pytest tests/test_prod_stack_config.py tests/test_ops01b_homeserver_profile.py tests/test_sprint_1_3_security_hardening.py tests/test_ops01d_deploy_gate.py -q` → **68 passed**.
- `pytest` focado em estoque/financeiro/relatórios/entrega/IA custo zero → **170 passed**; WhatsApp/backup/desktop migrations → **80 passed**.
- `ruff check` nos arquivos alterados → **All checks passed**; `mypy app` → **402 arquivos sem erros**.
- `docker compose --env-file .env.production -f docker-compose.prod.yml -f docker-compose.homeserver.yml -f docker-compose.home-server.yml config -q` → **exit 0**.
- CI `50859686400` (inclui Migrations PostgreSQL com o novo script `scripts/ci_migration_backfill.py`: upgrade até `a9d4e2f7c1b0`, seed legado, upgrade head, conferência de hash/cifra, downgrade/re-upgrade e downgrade total) = **success**; E2E `50859686584` = success; Build & Push `50859686237` = success.
- Infraestrutura (somente leitura): 6 containers healthy; `RATE_LIMIT_MODE=redis` efetivo; `BACKEND_WORKERS=1` (cmd uvicorn `--workers 1`); `METRICS_PUBLIC=false`; `METRICS_KEY` ausente (fallback para `MARCOS_GAS_API_KEY`); `INTEGRATION_AUTH_CONFIG_KEY` ausente; segredos JWT em arquivo com 64 bytes cada. `/metrics`: anônimo 401, chave errada 401, chave de serviço 200; `/health` 200 com headers de segurança. `.env.production` confirmou `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false`.
- `adb devices` sem dispositivos; `rustc`/`cargo` ausentes.
- Estado administrativo (leitura): `admin-001` continua com 4 memberships (`default`, `gasflow_home_server_lab`, `labficta`, `labfictb`). Nenhuma alteração de dados foi feita.

### Ciclo 2

- `pytest tests/test_rate_limit_hardening.py tests/test_rate_limit_redis.py tests/test_rate_limit_behavior.py -q` → **39 passed**.
- `pytest tests/test_integrations.py tests/test_migrations_schema_alignment.py -q` → **18 passed**.
- `pytest tests/test_app_integrity.py -q` → **4 passed**.
- Round-trip da migration `b3e7f1a5c9d2` em SQLite descartável (upgrade a partir de `a9d4e2f7c1b0` com token legado em texto claro → hash/prefixo corretos; downgrade gera tokens novos; re-upgrade re-hasheia) → **OK**.
- Frontend: `npx vitest run src/features/settings/IntegrationsPage.test.tsx` → **5 passed**; `tsc --noEmit` e ESLint nos arquivos alterados → **OK**.
- `ruff check app tests migrations` → **All checks passed**; `mypy app` → **401 arquivos sem erros**.
- `docker compose --env-file .env.production -f docker-compose.prod.yml -f docker-compose.homeserver.yml -f docker-compose.home-server.yml config -q` → **exit 0**.
- CI/E2E/Build de `55a967b` → **success** (CI `50835367959` inclui Trivy, E2E `50835367553`, Build `50835371684`).
- `17cdf45`: E2E `50842441518` = success; Build `50842441484` = success; CI `50842441521` (inclui Trivy) = **success**.
- `8ffa3d8` (compose `METRICS_KEY` + docs): E2E `50845592435` = success; Build `50845592480` = success; CI `50845592276` (inclui Trivy) = **success**.
- Observação de infraestrutura: `gasflow-backend` foi recriado às 16:15 UTC com a **mesma imagem** usada antes (imagem local de ~44h, `RestartCount=0`), permanecendo healthy; não foi ação desta sessão. Demais containers seguiram healthy.

## 8. Bloqueios

| Item | Tipo | O que falta |
|---|---|---|
| Remover memberships de laboratório de `admin-001` | BLOQUEADO POR AUTORIZAÇÃO | Aprovação do dono para alteração de dados + backup prévio (IDs verificados: `c6e85286-92c2-46e2-813b-38783107c6bd` default, `8b55815a-92fe-4c86-b19a-8d138722e5b5` lab, `6870ef12-c931-44f4-871b-eb4159003799` labficta, `ea01f356-7dc2-45a0-aca9-ec001a0f8335` labfictb) |
| Deploy em produção / migrations (`b3e7f1a5c9d2` + `c4f9a2b7d1e6`) / rotação de segredos / definição de `INTEGRATION_AUTH_CONFIG_KEY` | BLOQUEADO POR AUTORIZAÇÃO | Aprovação explícita; janela coordenada (parar backend antigo → backup via gate → migration → subir imagem nova), chave AES-256 de 32 bytes gerada e guardada fora do Git; rollback documentado em `docs/operations/RUNBOOK.md` §5 |
| Definir `METRICS_KEY` no ambiente operacional | BLOQUEADO POR AUTORIZAÇÃO (decisão do dono) | Criar segredo e aplicar no deploy; compose já repassa a variável ao backend |
| Homologação Driver S10 | BLOQUEADO POR DEPENDÊNCIA EXTERNA | Dispositivo conectado/autorizado |
| Homologação WhatsApp real / OSRM / PSP | BLOQUEADO POR DEPENDÊNCIA EXTERNA | Credenciais e autorização de envio controlado |
| POC Rust/Tauri | BLOQUEADO POR DEPENDÊNCIA EXTERNA | Toolchain Rust instalado (exige decisão do dono) |
| E2E isolado local ampliado | BLOQUEADO POR RECURSO (política de não sobrecarregar o Home Server) | Janela dedicada com stack operacional sem carga simultânea |

## 9. Pendências prioritárias

1. Autorização para corrigir memberships do `admin-001` (plano na seção 5) e comprovar login.
2. Na janela de deploy: gerar `INTEGRATION_AUTH_CONFIG_KEY` (base64 de 32 bytes) fora do Git, validar backup e executar migrations em janela coordenada; confirmar que agentes com tokens antigos continuam válidos.
3. Rodar E2E isolado ampliado em janela dedicada (incluindo cenários de segurança listados na Sprint 2.3.2).
4. Validar Caddy/Zrok em ambiente controlado e revisar checklist de publicação.
5. Homologação operacional controlada (pedido → entrega → estoque → financeiro → relatório).
6. Decidir `METRICS_KEY` dedicada (hoje `/metrics` usa fallback `MARCOS_GAS_API_KEY`; anônimo/chave errada = 401, chave correta = 200).
7. Lacuna registrada: `GET /integrations` redige `auth_config`, mas o runner do agente espera `auth_config` para scraping autenticado; definir entrega segura dedicada antes de usar credencial via agente.
8. Atualizar docs de arquitetura/Rust quando houver decisão.

## 10. Próximas ações

- Continuar pela validação de login admin (com autorização) e pelo roteiro de homologação operacional.
- Manter `docs/reports/GASFLOW_SECURITY_AUDIT.md`, `GASFLOW_RELEASE_READINESS.md` e `GASFLOW_OPERATIONAL_HOMOLOGATION.md` em sincronia com este documento.
