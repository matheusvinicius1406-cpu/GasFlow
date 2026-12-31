# Relatório de homologação — Payment Core (missão complementar)

**Data:** 2026-12-31  
**Branch:** `main` — HEAD `e82c77c`  
**Estado Git:** alterações apenas no worktree; **nenhum commit, push, merge ou deploy**.  
**Produção/Cloudflare/zrok/Caddy/dados reais:** não alterados.  
**PIX real / transações reais:** nenhuma transação executada.  
**`PAY_CORE_ENABLED`:** permanece desligado; Rust não faz escrita financeira.  
**Container PostgreSQL descartável:** `gasflow-pg-homolog` removido ao final.

## 1. Entregue nesta missão

| Área | Estado | Descrição |
|---|---|---|
| Checkout público com planos | **APROVADO (testes)** | Novo `POST /public/orders/payment-quote`; `POST /public/orders` aceita `pricingPlan`/`pixAmount`/`paymentTiming`, recalcula no backend e grava pedido + itens + plano + alocações + PIX na mesma transação. Resultado traz QR/copia-e-cola, valor exato, aviso de conferência manual e declaração PIX pública vinculada ao token do pedido. |
| Desktop | **APROVADO (build/testes)** | Frontend compilado (`dist`) e carregado pelo shell via `FRONTEND_DIST`; `PixConferenciaPanel` na seção financeira existente; `npm test` do Desktop passou. Não foi aberta janela Electron/GUI nesta sessão. |
| Mobile | **IMPEDIDO/DOCUMENTADO** | App é exclusivo do entregador (login, consentimento, rota/entregas, histórico, perfil, ajuda, troca de senha). Não há navegação nem permissões administrativas. Não foi adicionada tela financeira para não elevar privilégios em aparelho de motorista. App preservado e testes existentes verdes. Conferência administrativa permanece no Desktop/web. |
| Rust | **APROVADO (Docker)** | `rust:1-slim-bookworm`: `cargo fmt --check`, `cargo clippy --all-targets --all-features -- -D warnings` e `cargo test --all-targets` verdes. `#[allow(clippy::too_many_arguments)]` adicionado em `Payment::new`; arquivos formatados com `cargo fmt`. |
| Agente PIX | **APROVADO (testes)** | Somente consultivo/leitura; sem ferramentas de escrita; `agent_can_write=false`, recomendação de revisão humana; teste de injeção incluso. |
| PostgreSQL descartável | **APROVADO** | `alembic upgrade head` do zero e head único `e6f7a8b9c0d1`; script de homologação retornou `HOMOLOG_PG_OK`. |
| Testes integração A–G | **APROVADO (focados)** | Cenários financeiros e de isolamento consolidados em `test_payment_split.py`; concorrência validada no script PostgreSQL (`FOR UPDATE`). Suíte completa backend não concluiu por timeout nesta sessão. |
| Documentação | **APROVADO** | `docs/payments/*` atualizados com checkout, Mobile, Rust, testes e relatório. |

## 2. Funcionalidades e garantias implementadas

- Backend é autoridade de preço: frontend não envia preço e não fixa valor definitivo; qualquer `unit_price`/`preco` é rejeitado.
- Cotação oficial valida bairro, horário, produtos, estoque, água/distância, frete, métodos habilitados, cartão do produto e regra de água sem 2x.
- Acréscimo de cartão aplicado uma única vez; parcelas determinísticas em centavos; soma das alocações sempre igual ao total; valores negativos ou PIX acima do total rejeitados.
- Criação de pedido com plano usa `commit=False` em pedido e itens e commit único do plano; falha simulada no plano não deixa pedido/plano órfão.
- PIX manual: valor exato do componente, QR Code e copia-e-cola gerados pelo backend com a configuração PIX do tenant; declaração pública só registra revisão manual (`PENDING`/`AWAITING_MANUAL_REVIEW`), sem confirmação automática; reenvio duplicado é rejeitado; token de outro pedido não declara.
- Mobile não recebeu nenhuma permissão financeira; RBAC existente permanece bloqueando `finance.*` para entregador.
- Relatório de declaração agora rejeita `order_codigo` diferente do pedido do pagamento; confirmação repetida não duplica ledger; alocação/relatório de outro tenant não são baixados.
- `PAY_CORE_ENABLED` não foi habilitado; Rust continua unidade interna somente leitura para planos/BR Code.

## 3. Testes executados (comandos e resultados)

| Comando | Resultado |
|---|---|
| `cd backend && python -m pytest tests/test_public_checkout_plans.py tests/test_public_orders.py tests/test_embedded_api_mirror_contracts.py tests/test_pay_core_plan_parity.py tests/test_pix_ai_agent.py -q` | **65 passed** |
| `cd backend && python -m pytest tests/test_payment_split.py tests/test_public_checkout_plans.py tests/test_public_orders.py -q` | **88 passed** (33 de `test_payment_split.py`) |
| `cd backend && python -m ruff check --output-format=concise app/application/order/public_order_service.py app/presentation/api/public_orders.py app/application/order/use_cases.py app/domain/order_item/repository.py app/infrastructure/repositories/order_item_repository.py tests/test_public_checkout_plans.py` | **All checks passed** |
| `cd backend && python -m ruff check --output-format=concise app/domain/payment/service.py tests/test_payment_split.py` | **All checks passed** |
| `docker run --rm -v .../services/gasflow-pay-core:/app -w /app rust:1-slim-bookworm sh -c 'rustup component add rustfmt clippy && cargo fmt --check && cargo clippy --all-targets --all-features -- -D warnings && cargo test --all-targets'` | **OK** — clippy sem warnings; **8 core + 3 paridade = 11 passed** |
| `cd frontend && npx tsc --noEmit` | **OK** |
| `cd frontend && npx vitest run src/features/public/__tests__/publicPages.test.tsx` | **18 passed** (inclui PIX/QR/declaração, plano dividido, bloqueio por cotações rejeitadas) |
| `cd frontend && npx vitest run src/features/finance/__tests__/PixConferenciaPanel.test.tsx src/features/finance/__tests__/PagamentosSection.test.tsx` | **8 passed** |
| `cd frontend && npm run build` | **OK** — build Vite gerado |
| `cd desktop && npm test` | **OK** — build TypeScript + **172 passed**, 0 fail |
| `cd mobile && npm test` | **OK** — 7 suítes, **28 passed** |
| `DATABASE_URL=...55432... python -m alembic upgrade head && python -m alembic current` | **OK** — `e6f7a8b9c0d1 (head)` |
| `DATABASE_URL=...55432... PYTHONPATH=. python scripts/homolog_payment_plans_pg.py` | **HOMOLOG_PG_OK** — CRUD, UNIQUE, FK, CHECK, ROLLBACK, CONCORRÊNCIA (`FOR UPDATE`) |

## 4. Não executados / limitações

| Item | Motivo / observação |
|---|---|
| Suíte completa backend (`python -m pytest -q`) | Tentativa excedeu 600s nesta sessão; não concluída. Suítes focadas relacionadas passaram. |
| E2E Playwright | Não executado; exige `docker-compose.e2e.yml` + Chromium e stack completa. Nenhuma aprovação E2E declarada. |
| Janela real do Electron/Desktop | Não aberta (sem GUI/headless); validados build, fluxo nativo sem Electron e testes do Desktop. |
| Build Android/Mobile release | Não executado (requer JDK/keystore/ambiente ASCII); testes JS/UI do app preservado passaram. |
| Downgrade/upgrade incremental da migration nesta sessão | A revalidação atual fez upgrade do zero + script; downgrade/upgrade incremental já haviam sido validados anteriormente em PostgreSQL descartável. |
| `cargo audit`/SCA/licenças | Não executado; GFS-SEC-009 continua pendente. |
| Carga k6/Locust, PSP sandbox, pentest/LGPD externo | Fora do escopo / dependem de PSP e contratação; Gate P permanece fechado. |

## 5. Arquivos principais alterados/criados nesta missão

- Backend: `backend/app/application/order/public_order_service.py`, `backend/app/presentation/api/public_orders.py`, `backend/app/application/order/use_cases.py`, `backend/app/domain/order_item/repository.py`, `backend/app/infrastructure/repositories/order_item_repository.py`, `backend/app/domain/payment/service.py`, `backend/tests/test_public_checkout_plans.py`, `backend/tests/test_payment_split.py`.
- Frontend público: `frontend/src/features/public/publicApi.ts`, `frontend/src/features/public/PublicOrderPage.tsx`, `frontend/src/features/public/PublicPixPaymentPanel.tsx`, `frontend/src/features/public/__tests__/publicPages.test.tsx`.
- Rust: `services/gasflow-pay-core/src/domain.rs` e formatação `cargo fmt` nos fontes do crate.
- Docs: `docs/payments/PIX-ARCHITECTURE.md`, `PIX-IMPLEMENTATION-PLAN.md`, `PIX-TEST-PLAN.md`, `PIX-SECURITY-GATES.md`, `PIX-HOMOLOGATION-REPORT.md`.

## 6. Pendências e critério final

- Gate P (PIX real) continua **NÃO APROVADO**: sem PSP real, sandbox, conciliação bancária automática e aprovação jurídica.
- E2E Playwright e suíte completa backend devem rodar em CI/homologação antes de qualquer liberação.
- Mobile administrativo permanece **impedido por arquitetura** (app do entregador); conferência PIX fica no Desktop/web.
- Nenhuma transação financeira real foi executada; `PAY_CORE_ENABLED` desligado; nenhum commit/push/deploy realizado.
