# Sprint 2.1 e 2.2 — APIs públicas mínimas e site institucional público

**Data:** 2026-12-21
**Escopo:** backend FastAPI (Sprint 2.1) e frontend React/TypeScript (Sprint 2.2)
**Natureza:** aditiva e local; nenhum deploy em produção foi realizado.

## 1. Resumo executivo

As Sprints 2.1 e 2.2 foram concluídas e comprovadas em ambiente local
(SQLite dos testes / `pytest` e Vitest/TypeScript/Vite). Nenhum middleware
global, schema de banco, credencial de produção ou rota interna existente foi
alterado. A Sprint 2.3 (validação ponta a ponta com Docker/Caddy/zrok e
publicação em produção) permanece **BLOQUEADA POR AUTORIZAÇÃO**.

## 2. Sprint 2.1 — Contratos públicos mínimos (backend)

**Estado:** CONCLUÍDO E COMPROVADO (local, sem deploy)

### Entregue

- `GET /public/catalog/products` (`backend/app/presentation/api/public_catalog.py`):
  apenas produtos ativos, campos `codigo`, `nome`, `tipo`, `preco`,
  `disponivel`, `cartao_habilitado`, `preco_cartao_1x`, `preco_cartao_2x`;
  rate limit por IP.
- `POST /public/orders` (`public_orders.py` + `application/order/public_order_service.py`):
  reutiliza `CreateOrderUseCase` (tenant `default`, `source="WEB"`); cliente
  resolvido/criado pelo telefone normalizado (`normalize_phone`), nunca por
  `client_codigo`; `Idempotency-Key` obrigatória (mín. 8) com fingerprint do
  payload (replay devolve o mesmo pedido; divergência retorna 409); honeypot
  `website` vazio (400); consentimento LGPD obrigatório (422); rate limit por
  telefone e por IP; campos internos proibidos (`extra="forbid"`); resposta 201
  com `order_codigo`, status, totais, `tracking_token` e `tracking_expires_in`.
- `POST /public/orders/track`: consulta por `orderCodigo` + `telefone`, retorna
  status mínimo + token novo; 404 genérico sem distinguir motivo.
- `POST /public/orders/track-by-token`: status mínimo sem PII, endereço ou
  telefone; token HMAC-SHA256 opaco com escopo dedicado `public_order_tracking`
  e segredo dedicado `PUBLIC_ORDER_TRACKING_SECRET`/`_FILE`, TTL padrão 7 dias
  (teto 30) — não reutiliza `PUBLIC_TRACKING_SCOPE`/`public_tracking_secret()`.
- `GET /public/contact/info` e `POST /public/contact`
  (`public_contact.py`): `whatsapp_url` só vem de
  `PUBLIC_CONTACT_WHATSAPP_URL` se for `https://` (vazio → `null`, nunca inventa
  número); lead em `site_leads` com consentimento obrigatório, honeypot, rate
  limit por e-mail/IP; auditoria `LGPD_PRIVACY_NOTICE_ACK` versionada (`1.0`) em
  `auth_audit_log`, sem PII.
- Todos os routers novos foram registrados em `api_v1_router` e no espelho `/api`
  do modo embutido, sem alterar middlewares globais.

### Evidências de verificação (local)

- `pytest` focado novo: 38 passed (`test_public_catalog.py`,
  `test_public_orders.py`, `test_public_contact.py` e contrato de espelho).
- Regressão focada: 162 passed.
- `ruff check app tests`: ok.
- `vulture app --min-confidence 80`: ok.
- `mypy app`: ok (401 arquivos).
- Commits: `faa54a2 feat(backend): pedido publico idempotente e acompanhamento por token (Sprint 2.1)`
  e `6594e2e feat(api): expoe catalogo, pedidos, acompanhamento e atendimento publicos (Sprint 2.1)`;
  push normal para `origin/main`.

## 3. Sprint 2.2 — Site público e reorganização de rotas (frontend)

**Estado:** CONCLUÍDO E COMPROVADO em ambiente local; publicação em produção
**BLOQUEADA POR AUTORIZAÇÃO** (Sprint 2.3)

### Entregue

- Páginas públicas em `frontend/src/features/public/`:
  `/` (`PublicHomePage`), `/produtos` (`PublicCatalogPage`), `/pedir`
  (`PublicOrderPage`), `/acompanhar` (`PublicTrackPage`), `/atendimento`
  (`PublicContactPage`), sob `PublicLayout` próprio sem sidebar/menu interno.
- Cliente `publicApi.ts` com `fetch` cru, sem token/axios/redirect de login,
  `API_BASE_URL=/api`, tratamento genérico de erros sem vazar detalhes internos.
- Pedido público com validação local, honeypot `order-website` (`tabIndex=-1`,
  `aria-hidden`), consentimento LGPD obrigatório, `Idempotency-Key` estável por
  fingerprint do payload (reaproveitada no retry; trocada quando o payload muda)
  e encaminhamento do `tracking_token` ao acompanhamento.
- Acompanhamento por token recebido do pedido (sem pedir telefone) ou por
  código de 6 dígitos + telefone; resposta mínima sem PII.
- Atendimento com consentimento LGPD, honeypot e link de WhatsApp exibido
  somente quando `/public/contact/info` retorna URL `https://`.
- Rotas em `App.tsx`:
  - login em `/app/login`; `/login` redireciona para `/app/login`;
  - painel interno em `/app/*` sob `ProtectedRoute` + `DashboardLayout`;
  - `/admin` e subrotas (`users`, `audit`, `backup`) sob `ProtectedRoute` +
    `PermissionRoute`;
  - redirects de compatibilidade: `/reports` → `/app/finance`;
    `/reports/heatmap` → `/app/finance?secao=mapa-de-calor`; prefixos internos
    antigos (pedidos, clientes, produtos, whatsapp, dispatch, deliveries,
    drivers, inventory, finance, segments, reorder, promotions, purchase-notes,
    settings, automation) → `/app/...` preservando path, query e hash.
- Navegação e redirects internos atualizados (`nav.tsx`, `NAV_GROUPS`,
  `AuthProvider`, `client.ts` 401, `LoginPage`, `FloatingCopilot`,
  `InviteSignupPage`, `PermissionDenied` e links das features).

### Evidências de verificação (local)

- Vitest/Testing Library: 95 arquivos, 576 testes passando, incluindo:
  - `frontend/src/features/public/__tests__/publicPages.test.tsx` (14 testes:
    layout público sem menu interno, catálogo, pedido/LGPD/honeypot/
    idempotência, acompanhamento por token e por código+telefone, atendimento
    com/sem WhatsApp e LGPD, redirect legado);
  - `frontend/src/__tests__/App.routes.test.tsx` (9 testes: raiz pública sem
    sessão, `/login` → `/app/login`, guards de `/app` e `/admin`, dashboard
    interno, permissões admin, redirects de relatórios e URL interna antiga com
    query/hash).
- `npm run lint` (eslint): ok.
- `npm run build` (`tsc -b && vite build`): ok (2.859 módulos).
- Specs E2E atualizados para as rotas canônicas `/app/...`
  (`e2e/tests/*.spec.ts` e `e2e/scripts/*.ts`); execução Playwright **não
  realizada** nesta máquina por depender do stack Docker E2E.

## 4. Rust e Go — avaliação gradual

| Item | Estado | Evidência |
|---|---|---|
| Fase A — planejamento Rust | CONCLUÍDO (documentado) | Sem `.rs`, `Cargo.toml` ou Tauri no repositório; nenhuma reescrita do backend. Rust segue restrito a componentes nativos isolados, com POC e benchmarks antes de qualquer adoção. |
| Fase B — POC Rust com benchmarks | BLOQUEADO POR AUTORIZAÇÃO / AMBIENTE | `cargo` e `rustc` não estão instalados nesta máquina (`Get-Command` vazio). Requer instalar toolchain e autorização explícita antes de criar POC. |
| Go como alternativa para agente | PENDENTE | `go` também não está instalado nesta máquina; sem POC/benchmark não há decisão. Regra mantida: Rust e Go não serão usados juntos no mesmo problema. |
| Fase C — decisão final Rust/Go | PENDENTE | Depende das evidências da Fase B/benchmark; não há conclusão antecipada. |

## 5. Itens não executados / bloqueios

- **Sprint 2.3 (deploy/homologação em produção):** BLOQUEADA POR AUTORIZAÇÃO
  explícita; não foram alterados Caddy, zrok, Docker de produção, `.env` ou
  credenciais.
- **Sprint 1.3 (middlewares/headers/rate limit/credenciais `/metrics`):**
  permanece pendente de autorização explícita por tocar segurança/credenciais.
- **Login admin local/produção:** bloqueado por `AMBIGUOUS_MEMBERSHIP` (401
  fail-closed); nenhum dado foi alterado.
- **Homologação física:** bloqueada por dispositivo Android 12/WhatsApp real/
  QR/OSRM/PSP.
- **E2E Playwright:** não executado (`docker compose -f docker-compose.e2e.yml`
  não foi levantado); apenas revisão/atualização estática dos specs.
- **Fase B Rust / POC Go:** bloqueadas por ausência de toolchain (`cargo`,
  `rustc`, `go` não instalados).

## 6. Matriz final de estados

| Entrega | Estado |
|---|---|
| Sprint 2.1 — APIs públicas mínimas | CONCLUÍDO E COMPROVADO |
| Sprint 2.2 — Site público + reorganização de rotas | CONCLUÍDO E COMPROVADO (local; deploy não executado) |
| Sprint 2.3 — Integração ponta a ponta e publicação | BLOQUEADO POR AUTORIZAÇÃO |
| Sprint 1.3 — Headers/rate limit/credenciais | BLOQUEADO POR AUTORIZAÇÃO |
| Rust Fase A — planejamento | CONCLUÍDO |
| Rust Fase B — POC/benchmarks | BLOQUEADO POR AUTORIZAÇÃO / AUSÊNCIA DE TOOLCHAIN |
| Rust Fase C — decisão | PENDENTE (depende da Fase B) |
| Avaliação Go (alternativa para agente) | PENDENTE (sem toolchain/POC) |
| Correção de dados/login admin | BLOQUEADO POR AUTORIZAÇÃO |
| Homologação física (S10/WhatsApp/OSRM/PSP) | BLOQUEADO POR DISPOSITIVO/CREDENCIAIS |
