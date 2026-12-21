# GASFLOW — Estado Central da Missão

**Data da auditoria:** 21/12/2026
**Repositório:** `matheusvinicius1406-cpu/GasFlow` (`main`)
**Commit-base auditado:** `98d5444` (pós-correções de segurança desta rodada)
**CI verde comprovada:** `98d5444` — CI (run `50830445827`), E2E (run `50830446167`, repetido uma vez por falha externa de apt do runner) e Build & Push Images (run `50830445872`) = success

Este é o documento central de estado. Relatórios históricos em `docs/reports/` e `docs/finalizacao/` ficam preservados; quando houver divergência, vale este arquivo.

## 1. Estado do repositório (verificado em 21/12/2026)

- Branch local `main` sincronizada com `origin/main`; working tree limpo após os commits desta rodada.
- Histórico recente: `c80fda2` (timeout do teste offline) ← `191b459` (auditoria de rotas + `/login`) ← `03ef396` (sequência de códigos + rollback) ← `dbe7396` (docs Sprint 2.1/2.2).
- Novos commits desta rodada:
  - `77189a6` — correções de segurança (ordem dos middlewares, credencial dedicada de `/metrics`, mínimo de 32 bytes para segredo JWT em produção) + testes de regressão;
  - `7677f4b` — documentos centrais de estado, segurança, homologação e prontidão;
  - `f8003fa` — teste de ordem dos middlewares comparando por nome (resistente a reload de módulo);
  - `98d5444` — remoção de import não usado no teste (limpeza de lint).
- Nenhuma alteração local de terceiros encontrada.
- 9 PRs Dependabot abertos (110–118), não mesclados em lote; ver seção 6.
- `.env` e segredos não são rastreados; auditoria anterior confirmou 0 segredos em 1.915 arquivos de texto.

## 2. Infraestrutura operacional (somente leitura)

Stack `gasflow-home-server` com 6 containers **healthy** (4h de uptime na verificação):

| Container | Estado |
|---|---|
| `gasflow-caddy` | Up (healthy) |
| `gasflow-backend` | Up (healthy) |
| `gasflow-frontend` | Up (healthy) |
| `gasflow-whatsapp` | Up (healthy) |
| `gasflow-postgres` | Up (healthy) |
| `gasflow-redis` | Up (healthy) |

Nenhum container, volume, reserva Zrok ou dado operacional foi alterado. O banco operacional foi consultado apenas em leitura para diagnóstico de memberships.

## 3. Aplicações e componentes

| Componente | Diretório | Estado |
|---|---|---|
| Backend FastAPI/DDD | `backend/` | Operacional; CI verde em `c80fda2`; `77189a6` em validação de CI |
| Site público + painel React | `frontend/` | Operacional; rotas públicas `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`; painel em `/app` e `/admin` |
| Driver Mobile (React Native) | `mobile/` | CI verde; homologação física pendente (Galaxy S10 não conectado; `adb devices` vazio) |
| Desktop (Electron) | `desktop/` | CI verde; `dist/` compilado versionado (débito conhecido) |
| WhatsApp (Node + Baileys) | `whatsapp/` | Container healthy; homologação real de envio/recebimento pendente |
| Agente de impressão | `agent/` | CI verde |
| Relay de rastreio | `relay/` | Existe; revisão de credencial compartilhada registrada em auditoria anterior |
| Infraestrutura | `docker-compose*.yml`, `deploy/` | Operacional; deploy bloqueado por autorização |
| IA | `backend/app/application/ai` | Guarda de custo zero aplicada em todos os factories (commit anterior `0eec88e`); flag padrão `AI_ZERO_COST_ONLY=true`, `AI_ALLOW_PAID_MODELS=false` |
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
| Middlewares globais, CORS, rate limit, headers | Sprint 1.3 consolidada em código (ordem dos headers, `/metrics` dedicado, JWT ≥32 bytes em produção) | commit `77189a6`, `test_sprint_1_3_security_hardening.py` |
| Rate limit distribuído via Redis multi-worker | Implementado (`RATE_LIMIT_MODE=redis`); padrão `memory` fora do compose de produção — validar configuração antes do deploy | `core/rate_limit.py`, `test_rate_limit_redis.py` |
| Auditoria dos endpoints públicos | Revisão estática concluída nesta rodada; ver `GASFLOW_SECURITY_AUDIT.md` | — |
| E2E Playwright no CI | CONCLUÍDO E COMPROVADO (workflow E2E success em `c80fda2`) | GitHub Actions |
| E2E isolado local com cenários extras de segurança/concorrência | PENDENTE (não executado localmente nesta rodada para não sobrecarregar o Home Server com imagens/builds simultâneos à stack operacional; cenários cobertos por testes de backend) | — |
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

## 6. PRs Dependabot (revisão individual registrada — nenhum mesclado)

| PR | Dependência | Avaliação | Decisão |
|---|---|---|---|
| 110 | `@playwright/test` 1.65.2 → 1.66.0 (patch) | Baixo risco; CI do PR verde, porém check externo "Workers Builds: gasflow" (Cloudflare) falhou — não é workflow do repo | Não mesclado; validar o check externo ou mesclar em janela dedicada |
| 111 | `cryptography` >=42 → >=51.0.1 (major) | Salto major; pode afetar TLS/JWT libs | Requer validação dedicada antes do merge |
| 112 | `protobuf` 6.33.6 → 7.37.0 (major) | Salto major; impacto em dependências gRPC/telemetria | Requer validação dedicada |
| 113 | `eslint` 10.12.0 → 10.17.0 (minor, dev) | Baixo risco; lockfile com muitas mudanças transitivas | Requer rodar lint do WhatsApp antes |
| 114 | `pyyaml` 6.0.3 → 6.0.5 (patch) | Baixo risco | Candidato seguro para janela dedicada |
| 115 | `prometheus-client` 0.26.0 → 0.27.0 (minor) | Baixo/médio risco em `/metrics` | Validar coleta Prometheus antes |
| 116 | grupo React (react 19.3.1, react-router 7.18.8, jest-dom 8.0.0 major etc.) | Inclui major `@testing-library/jest-dom` 7→8 | Requer validação de testes frontend antes |
| 117 | grupo Vite (vite 8.4.4, vitest 5.1.2, plugin-react 6.3.1) | Lockfile extenso ($+236/-217$), mas versões minor | Validar build+testes frontend |
| 118 | `@vitest/coverage-v8` 5.0.1 → 5.1.2 (minor) | Baixo risco; acoplado ao grupo Vite | Avaliar junto com PR 117 |

Nenhum PR foi aprovado ou rejeitado definitivamente nesta rodada; todos são `MERGEABLE` no Git.

## 7. Testes e evidências desta rodada

- `pytest tests/test_sprint_1_3_security_hardening.py tests/test_auth_negative_matrix.py -q` → **29 passed**.
- `pytest tests/test_public_orders.py tests/test_public_catalog.py tests/test_public_contact.py tests/test_public_tracking.py tests/test_public_signup.py tests/test_company_context_fail_closed.py tests/test_membership_canonical_bootstrap_atomic.py -q` → **96 passed**.
- `ruff check` nos arquivos alterados → **All checks passed**.
- `mypy app` → **401 arquivos sem erros**.
- CI/E2E/Build de `c80fda2` → **success** (runs `50820596978`, `50820597049`, `50820597073`).
- CI/E2E/Build de `98d5444` → **success** (CI `50830445827`, E2E `50830446167` após 1 repetição, Build `50830445872`). O primeiro E2E falhou por erro externo do runner (apt `packages.microsoft.com` 403); o rerun passou.

## 8. Bloqueios

| Item | Tipo | O que falta |
|---|---|---|
| Remover memberships de laboratório de `admin-001` | BLOQUEADO POR AUTORIZAÇÃO | Aprovação do dono para alteração de dados + backup prévio |
| Deploy em produção / migrations / rotação de segredos | BLOQUEADO POR AUTORIZAÇÃO | Aprovação explícita e plano de rollback revisado |
| Homologação Driver S10 | BLOQUEADO POR DEPENDÊNCIA EXTERNA | Dispositivo conectado/autorizado |
| Homologação WhatsApp real / OSRM / PSP | BLOQUEADO POR DEPENDÊNCIA EXTERNA | Credenciais e autorização de envio controlado |
| POC Rust/Tauri | BLOQUEADO POR DEPENDÊNCIA EXTERNA | Toolchain Rust instalado (exige decisão do dono) |
| E2E isolado local ampliado | BLOQUEADO POR RECURSO (política de não sobrecarregar o Home Server) | Janela dedicada com stack operacional sem carga simultânea |

## 9. Pendências prioritárias

1. Aguardar CI verde de `77189a6`.
2. Autorização para corrigir memberships do `admin-001` (plano na seção 5) e comprovar login.
3. Rodar E2E isolado ampliado em janela dedicada (incluindo os cenários de segurança listados na Sprint 2.3.2).
4. Validar Caddy/Zrok em ambiente controlado e revisar checklist de publicação.
5. Homologação operacional controlada (pedido → entrega → estoque → financeiro → relatório).
6. Revisar e decidir os PRs Dependabot individualmente.
7. Atualizar docs de arquitetura/Rust quando houver decisão.

## 10. Próximas ações

- Continuar pela validação de login admin (com autorização) e pelo roteiro de homologação operacional.
- Manter `docs/reports/GASFLOW_SECURITY_AUDIT.md`, `GASFLOW_RELEASE_READINESS.md` e `GASFLOW_OPERATIONAL_HOMOLOGATION.md` em sincronia com este documento.
