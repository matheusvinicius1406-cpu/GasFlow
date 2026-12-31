# PIX ARCHITECTURE — GasFlow

**Data:** 2026-12-31
**Status:** arquitetura-alvo documentada; implementação parcial (Python
endurecido + unidade Rust interna desligada). **Nenhum PSP real integrado.**

## 1. Princípios não negociáveis

1. **Autoridade financeira é o backend.** Valor devido vem do pedido/recebível;
   cliente não define livremente o valor; IA não calcula nem confirma dinheiro.
2. **Máquina de estados explícita.** Toda transição valida estado de origem:
   `PENDING → CONFIRMED | CANCELLED | EXPIRED | FAILED`;
   `CONFIRMED → REFUNDED` (somente com confirmação do PSP).
3. **Webhook não é verdade isolada.** Assinatura HMAC + timestamp + `event_id`
   idempotente + validação de valor/moeda/recebedor/tenant; confirmação real
   exige liquidação comprovada pelo PSP/instituição.
4. **Sem custódia.** GasFlow não mantém saldo/wallet, não transfere entre
   usuários e não acessa SPI/DICT diretamente.
5. **Custo controlado.** Nenhum PSP pago, fallback pago automático ou tarifa
   desconhecida sem aprovação do proprietário.
6. **Serviço interno Rust não exposto à internet**, com autenticação de serviço
   (`X-Internal-Token`), bind loopback/rede privada.
7. **Um único escritor por conjunto de tabelas**; integração incremental via
   contrato versionado `internal/v1`, outbox/inbox transacional.

## 2. Visão atual (Python)

```
Frontend/Painel ──HTTP──> FastAPI /payments/* (RBAC finance.*)
                              │
                              ├─ PaymentService (domínio/estado)
                              │     ├─ Payment / PaymentMethod / PixConfig
                              │     ├─ PixService (BR Code estático)
                              │     └─ Inbox webhook (memória + pix_webhook_events)
                              ├─ SQLAlchemy (payments, pix_configs, pix_webhook_events)
                              └─ Webhook público /payments/webhook/pix
                                     HMAC + timestamp + event_id + validações
```

- `POST /payments/pix/payload` gera BR Code estático (não há cobrança dinâmica).
- `POST /payments/webhook/pix` só confirma `PENDING → CONFIRMED` quando todos os
  campos conferem com o pagamento; replay do mesmo `event_id` é idempotente.
- `POST /payments/{id}/refund` é bloqueado (409) para PIX/PSP; meios manuais
  marcam `provider_status="LOCAL_REFUND"`.
- Financeiro FASE 8 (`receivables`, `financial_ledger`) coexiste separado; a
  convergência é pendência documentada (não migrar dados sem backup/janela).

## 3. Núcleo Rust — `services/gasflow-pay-core`

Unidade isolada, primeira etapa de migração incremental:

| Componente | Arquivo | Responsabilidade |
|---|---|---|
| BR Code | `src/brcode.rs` | Geração/validação TLV estrita, campo 54 com ponto, moeda 986, país BR, limites, ASCII, TXID, CRC16, chaves PIX |
| Domínio | `src/domain.rs` | `Payment`, `PaymentStatus`, transições; valores em centavos (`i64`), sem float; estorno exige `provider_confirmed` |
| Webhook | `src/webhook.rs` | HMAC-SHA256, janela de timestamp, `event_id`, validação contra pagamento |
| Estado | `src/state.rs` | Estado em memória (fase atual); idempotência e inbox em memória |
| API interna | `src/api.rs` | `/internal/v1/{health,brcode,brcode/validate,payments,payments/{id}/...,webhooks/pix}` com token de serviço em tempo constante |
| Binário | `src/main.rs` | Bind default `127.0.0.1:8091`; fail-closed sem `PAY_CORE_INTERNAL_TOKEN` |
| Vetores | `contracts/pix-brcode-vectors.json` | Vetores compartilhados Python/Rust (leitor independente) |
| Benchmark | `src/bin/bench.rs` | Baseline reproduzível |

**Contrato interno `internal/v1` (resumo):**
- `GET /internal/v1/health` — sem token (liveness interno).
- `POST /internal/v1/brcode` — gera BR Code; retorna `br_code`, `amount_cents`, `txid`.
- `POST /internal/v1/brcode/validate` — valida TLV/CRC/limites e retorna parsed.
- `POST /internal/v1/payments` — cria pagamento (idempotência por `idempotency_key`).
- `GET /internal/v1/payments/{id}` — consulta.
- `POST /internal/v1/payments/{id}/confirm|cancel|refund` — transições validadas (409 em inválida).
- `POST /internal/v1/webhooks/pix` — webhook assinado, 503 sem secret, 413 corpo >64 KiB, 401 assinatura inválida, 400 divergência, 200 confirmação/duplicado/NOT_FOUND.

**Cliente Python:** `backend/app/infrastructure/payment/pay_core_client.py`,
desligado por padrão (`PAY_CORE_ENABLED=false`), testado com
`httpx.MockTransport`; nenhuma rota de produção o utiliza.

## 4. Arquitetura-alvo (quando Gate P for aprovado)

```
Cliente/Painel ─> FastAPI (autoridade de valor, RBAC, pedido/recebível)
                     │  outbox transacional (mesma transação do pagamento)
                     ▼
             gasflow-pay-core (Rust, rede interna, token de serviço)
                     │  adapter do PSP homologado (mTLS/OAuth/webhook)
                     ▼
             PSP / instituição financeira ── webhook assinado ──> inbox
                     │
                     └─ liquidação comprovada ─> confirmação + ledger
```

- Valor devido calculado no backend a partir do pedido/recebível; payload do
  cliente não define valor.
- Cobrança dinâmica somente com contrato real do PSP (txid, expiração, QR,
  consulta, estorno, webhook oficial).
- Outbox transacional no backend Python para eventos de pagamento; inbox
  idempotente no núcleo (persistência durável a definir antes de produção).
- Adapter real desligado por feature flag e allowlist de tenant; kill switch.
- Observabilidade: logs estruturados sem PII/chave completa, métricas de
  latência/erro/divergência, alertas de webhook rejeitado e fila.

## 5. Decisões e limites atuais

- O núcleo Rust usa estado em memória e provider mock; **não é persistente nem
  pronto para produção**.
- O PSP/instituição que já recebe os pagamentos da distribuidora não foi
  identificado; nenhum provedor alternativo foi escolhido.
- PIX estático não garante conciliação automática; permanece apenas como
  ferramenta de cobrança assistida até existir PSP dinâmico homologado.
- Frontend React/TS e Driver React Native permanecem inalterados em stack.

## 6. Fluxo PIX manual (conferência administrativa)

O fluxo PIX manual permite que o cliente declare uma transferência PIX e o
administrador confirme manualmente após verificar o crédito no banco.

### Estados

```
PENDING → AWAITING_MANUAL_REVIEW → CONFIRMED | REVIEW_REJECTED | CANCELLED | EXPIRED
```

### Endpoints

- `POST /payments/{payment_id}/report` — Cliente declara transferência PIX
- `GET /payments/reports` — Fila de conferência (admin)
- `GET /payments/{payment_id}/reports` — Relatórios de um pagamento
- `POST /payments/{payment_id}/reports/{report_id}/confirm` — Admin confirma
- `POST /payments/{payment_id}/reports/{report_id}/reject` — Admin rejeita

### Regras

1. O valor do pagamento vem do backend (pedido), não do cliente.
2. O cliente declara nome do pagador, banco de origem, valor declarado e
   conta de destino (selecionada de contas habilitadas).
3. O administrador verifica o crédito diretamente no aplicativo bancário.
4. A confirmação exige que o valor verificado seja igual ao valor devido.
5. Referências bancárias duplicadas são bloqueadas.
6. A confirmação é atômica: pagamento + auditoria em uma transação.
7. O nome declarado pelo cliente é separado do nome verificado pelo admin.
8. O gateway automático permanece desligado (`PIX_AUTOMATIC_GATEWAY_ENABLED=false`).

## 7. Pagamento dividido e plano de pagamento

### Autoridade de preço
- O preço vem do catálogo (`products`: `preco`, `preco_cartao_1x`,
  `preco_cartao_2x`) e das regras comerciais (`unit_price_for_payment`).
- O cliente escolhe o plano e quanto paga de PIX; nunca define o total.
- `POST /payments/` deriva o valor do pedido persistido e rejeita pedido
  inexistente (não há mais fallback de `amount`).

### Planos suportados
`PIX`, `DINHEIRO`, `CREDITO_1X`, `CREDITO_2X`, `PIX_DINHEIRO`,
`PIX_CREDITO_1X`, `PIX_CREDITO_2X`.

### Regra matemática
- Plano cartão: total = preço de cartão do produto × quantidade + frete −
  desconto. O adicional de cartão é aplicado UMA vez.
- Dividido: `restante = total_due − pix_amount`; a alocação do outro método
  recebe o restante. Soma das alocações == total devido.

### Modelo
- `payment_plans`: total devido, plano, parcelas, snapshot de preços.
- `payment_allocations`: componente por método (PIX/CASH/CARD), valor em
  centavos, parcelas, status, vínculo ao `service_payments` (PIX).

### Endpoints
- `POST /payments/plans/quote` — cotação oficial (finance.write).
- `POST /payments/plans` — cria plano + alocações (idempotente por pedido).
- `GET /payments/orders/{order_codigo}/plan` — plano, alocações, recebido e saldo.
- `POST /payments/allocations/{id}/settle` — confirma CARD/CASH recebido
  (finance.receive) e faz a baixa do componente.

### Baixa por componente
- Cada componente confirmado gera exatamente um pagamento financeiro via
  `RegisterPaymentUseCase` (chave de idempotência `allocation:<id>`).
- PIX é confirmado apenas pelo fluxo de conferência manual (relatório PIX),
  com valor igual ao valor da alocação PIX.
- Plano só fica `PAID` quando `received_total == total_due`. Enquanto houver
  saldo, o plano fica `PARTIALLY_PAID` e o pedido não é marcado como quitado.

## 8. Fonte única do total e reconciliação

- Fonte de verdade antes da primeira baixa: `payment_plans.total_due_cents`,
  calculado pelo backend a partir do catálogo (`unit_price_for_payment`).
- Ao criar o plano (`POST /payments/plans`), a mesma transação alinha
  `orders.total`/`subtotal`/itens congelados, cria ou ajusta o recebível e
  registra o histórico em `pricing_snapshot.reconciliation`
  (`previous_order_total`, `previous_receivable_total`, `new_total_due`,
  `reconciled_at`).
- Ajuste de recebível existente gera lançamento `RECEIVABLE_ADJUSTED` com a
  diferença (assinada) no ledger.
- Depois de qualquer recebimento confirmado (alocação CONFIRMED, relatório PIX
  CONFIRMED, recebível com `paid_amount > 0` ou pedido PARTIAL/PAID), a
  alteração de total é bloqueada.
- Antes de toda baixa, `_ensure_totals_aligned` exige
  `order.total == plan.total_due == receivable.original_amount`; se divergir,
  a baixa é rejeitada sem compensação silenciosa.
- O snapshot comercial preserva plano, parcelas, preço por item, frete,
  desconto, total base, total devido e data de cálculo; não recalcula preços
  históricos a partir do catálogo atual.

## 9. Atomicidade, idempotência e sessões

- `settle_allocation`, `confirm_payment_report`, `create_payment_report`,
  `reject_payment_report` e `create_payment_plan` abrem UMA transação:
  posse da sessão pelo chamador, repositórios com `commit=False` (flush),
  commit único no fim e rollback completo em qualquer exceção.
- `RegisterPaymentUseCase` é chamado com `commit=False`; pagamento financeiro,
  recebível, caixa, ledger, status do pedido e alocação/plano confirmam juntos.
- A baixa usa chave de idempotência única `allocation:<id>` no pagamento
  financeiro e `SELECT ... FOR UPDATE` na alocação (PostgreSQL).
- A API injeta a sessão por requisição (`db=Depends(get_db)`); o antigo
  singleton com sessão global foi removido. `get_payment_service(db)` usa a
  sessão recebida e não compartilha sessão entre usuários.
- `payment_reports.verified_reference` fica NULL até a verificação (o índice
  único permite vários NULL, mas bloqueia referência bancária repetida).

## 10. Agente de Conferência PIX (AIOrchestrator)

- Agente registrado: `pix` (intenções `pix.review`, `pix.reconciliation`,
  `pix.report`), no `default_agent_registry()` existente.
- Ferramentas somente leitura: `get_pix_review_queue` e
  `get_pix_report_analysis` (além de consultas existentes de pedido, cliente e
  financeiro). Nenhuma ferramenta de confirmação, rejeição, baixa, estorno ou
  escrita financeira está na allowlist.
- As ferramentas comparam total do plano, PIX esperado, cartão/dinheiro
  restantes, valor já confirmado, saldo pendente, valor declarado e referência
  duplicada. Sempre retornam `recommendation=REVIEW_HUMAN` e
  `agent_can_write=false`.
- Prompt de sistema proíbe confirmar/rejeitar/alterar valores, proíbe enviar
  PII a provedores externos não aprovados e manda recomendar revisão humana.
- Injeção de prompt é sinalizada pelo `AIPrivacyGuard`; o roteador prioriza
  intenção PIX de conferência antes do roteamento comercial.

## 11. Desktop/web, checkout e Mobile

- Desktop (shell que carrega o web): a seção financeira existente de
  Pagamentos ganhou `PixConferenciaPanel` com fila de PIX pendentes, dados
  declarados, confirmação/rejeição e consulta do plano dividido (total,
  recebido, saldo, alocações e parcelas) via endpoints oficiais. O build do
  frontend gera o `dist` consumido pelo Desktop (`FRONTEND_DIST`).
- Checkout público (`PublicOrderPage`): escolhe um dos 7 planos, envia
  `pricingPlan`/`pixAmount`/`paymentTiming`; `POST /public/orders/payment-quote`
  calcula a prévia oficial no backend e `POST /public/orders` recalcula e grava
  pedido + itens + plano + alocações + PIX na mesma transação. Resultado exibe
  QR/copia-e-cola, valor exato, aviso de conferência manual e formulário de
  declaração PIX (`POST /public/orders/{codigo}/pix-declaration`) vinculado ao
  token do pedido; não há confirmação automática.
- Mobile: permanece exclusivamente o app do entregador (login, consentimento,
  rota/entregas, histórico, perfil, ajuda, troca de senha). Não foi adicionada
  tela financeira administrativa: o app não possui navegação/permissões
  administrativas e ampliar privilégios em aparelho de motorista aumentaria a
  superfície de risco. A conferência administrativa fica no Desktop/web.
  Impedimento e decisão registrados em `PIX-HOMOLOGATION-REPORT.md`.

## 12. Paridade Rust e homologação PostgreSQL

- `services/gasflow-pay-core/src/plan.rs`: funções puras em centavos
  (`split_installments_cents`, `validate_allocation_sum`,
  `split_pix_allocation`); sem banco, sem escrita, `PAY_CORE_ENABLED=false`.
- Vetores compartilhados: `contracts/payment-plan-vectors.json`; testes
  Python (`test_pay_core_plan_parity.py`) e Rust (`tests/plan_parity.rs`)
  consomem o mesmo arquivo. Rust compilado e testado em container
  `rust:1-slim-bookworm`: `cargo fmt --check`, `cargo clippy --all-targets
  --all-features -- -D warnings` e `cargo test --all-targets` (11 passed).
- Migration `e6f7a8b9c0d1`: upgrade do zero, downgrade para `d5e6f7a8b9c0` e
  upgrade incremental validadas em PostgreSQL 16 descartável (Docker).
  Inclui FK `payment_allocations.plan_id -> payment_plans.id` (CASCADE),
  unique `(tenant_id, order_codigo)`, checks de valor não negativo e parcelas.
- Script de homologação: `backend/scripts/homolog_payment_plans_pg.py`
  (CRUD, unique, FK, check, rollback e concorrência com `FOR UPDATE`).
