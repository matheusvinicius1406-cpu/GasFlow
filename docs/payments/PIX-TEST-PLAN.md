# PIX TEST PLAN — GasFlow

**Data:** 2026-12-31
**Escopo:** testes executados nesta missão com dados sintéticos/mocks, sem PSP
real, sem credenciais bancárias e sem produção. Separa **executado** de
**planejado/não executado**.

## 1. Princípios

- Nenhum teste com dinheiro real, conta real ou chave PIX real de produção.
- Vetores compartilhados entre Python e Rust (leitor independente) para BR Code.
- Testes de segurança negativos: assinatura inválida, replay, timestamp
  expirado, valor/moeda/recebedor/tenant divergentes, corpo gigante, transição
  inválida, estorno PIX bloqueado.
- Dados de teste claramente fictícios (`loja@teste.com`, UUID de exemplo, etc.).

## 2. Executado nesta missão

### 2.1 Backend Python

| Comando (workdir `C:\Dev\GasFlow`) | Resultado |
|---|---|
| `PYTHONPATH=backend pytest backend/tests/test_pix_service.py backend/tests/test_psp_gateway.py backend/tests/test_payment_persistence.py backend/tests/test_pix_audit_hardening.py backend/tests/test_pay_core_client.py -q` | **78 passed** |
| `PYTHONPATH=backend pytest backend/tests/test_finance_p3.py backend/tests/test_payment_contract.py -q` | **58 passed** |
| `PYTHONPATH=backend pytest backend/tests -q` (suíte completa) | **3695 passed, 41 skipped, 1 failed** — falha era asserção legada de vírgula em `test_money_decimal_adversarial.py`; ajustada para ponto decimal e reexecutada: **24 passed** nesse arquivo (suíte completa não foi repetida após o ajuste) |
| Regressão de finance breakdowns / read guard / auth middleware | executada (ver relatório final; sem falhas relevantes após ajuste de compatibilidade) |

Cobertura adicionada em `backend/tests/test_pix_audit_hardening.py`:
- BR Code: campo 54 com ponto; payload com vírgula rejeitado mesmo com CRC
  recalculado; TLV malformado/não-ASCII; CRC errado; lixo no fim; PFI/moeda/país
  inválidos; limites de merchant; TXID; validação de chaves; normalização ASCII.
- Vetores compartilhados Python/Rust (válidos aceitos, inválidos rejeitados).
- Mascaramento de configuração PIX para não-admin.
- Webhook: corpo >64 KiB (413), sem `event_id`, timestamp expirado, valor/moeda/
  recebedor/tenant divergentes, confirmação válida única, replay idempotente,
  persistência do `event_id` em `pix_webhook_events` (SQLite em memória).
- Endpoints: chave PIX inválida (400), `/payments/summary` não sombreado,
  método desabilitado (400), estorno PIX bloqueado (409), cancelar confirmado
  bloqueado.

Cobertura do contrato Rust em `backend/tests/test_pay_core_client.py`:
- Cliente desligado por padrão (`PayCoreDisabled`);
- Envio de `X-Internal-Token` e `X-GasFlow-Contract: internal/v1`;
- Mapeamento de 409 `REFUND_REQUIRES_PROVIDER` para `PayCoreError`.

### 2.2 Rust (`services/gasflow-pay-core`)

Executado em container isolado `rust:1-slim-bookworm` (host sem Rust/Cargo):

| Comando | Resultado |
|---|---|
| `cargo test --all-targets` | **8 passed, 0 failed** |
| `BENCH_ITERATIONS=20000 cargo run --release --bin bench` | executado (baseline abaixo) |

Testes Rust: 4 vetores válidos idênticos ao Python, 6 vetores inválidos, parsing
exato de valor, autenticação de serviço, build/validate de BR Code, ciclo de
vida/transições, webhook hardening (assinatura, valor, timestamp, moeda,
recebedor, replay), 503 sem secret, 413 corpo grande.

**Benchmark baseline (release, host atual, 20.000 iterações):**

| Operação | Tempo médio | Throughput |
|---|---|---|
| `build_br_code` | 21,61 µs/op | ~46.274 ops/s |
| `validate_br_code` | 7,39 µs/op | ~135.299 ops/s |
| `webhook_hmac` | 5,81 µs/op | ~172.255 ops/s |

> Baseline de bancada em container; **não** é benchmark de produção nem prova
> ganho sobre Python (não foi executado benchmark equivalente do Python).

## 3. Planejado / não executado

| Item | Motivo |
|---|---|
| Testes com PSP real/sandbox | PSP não identificado; sem contrato/credenciais |
| Teste com leitor QR independente de mercado (app bancário) | Sem dispositivo/PSP autorizado; vetores e parser independente usados como proxy |
| Carga/concorrência (k6/Locust) no webhook e API | Requer ambiente de homologação e limites definidos |
| Caos/falha de rede e timeout do PSP | Sem adapter real |
| Testes E2E Playwright PIX | Não executados nesta sessão; preservar suíte existente |
| Teste de migração Alembic em PostgreSQL real | Não aplicar em produção; validar em CI/homologação |
| `cargo audit`/SCA Rust | Ferramenta não executada nesta sessão; GFS-SEC-009 permanece parcial |
| Auditoria LGPD/pen test externo | Fora do escopo e não contratado |

## 3.1 Execução desta finalização (2026-12-31)

| Item | Resultado |
|---|---|
| `test_payment_split.py` (22 originais + 7 de reconciliação/atomicidade + 4 de duplicidade/isolamento) | **33 passed** |
| `test_public_checkout_plans.py` (novo: cotação, planos, criação transacional, adulteração, PIX manual) | **17 passed** |
| `test_public_orders.py` + contrato de espelho + paridade + agente PIX | **48 passed** (65 com o novo arquivo) |
| `test_pix_ai_agent.py` (novo: agente `pix`, allowlist somente leitura, fila/análise, referência duplicada, injeção) | **5 passed** |
| `test_pay_core_plan_parity.py` (novo: vetores Python/Rust) | **3 passed** |
| Suíte relacionada (pagamentos, PIX, PSP, finance P3, regras comerciais, decimal, orquestrador AI, tools fase 2) | **244 passed** |
| Ruff nos arquivos alterados | **All checks passed** |
| Migration em PostgreSQL 16 descartável (Docker) | upgrade do zero, downgrade `e6f7` -> `d5e6`, upgrade incremental: **OK**, head único `e6f7a8b9c0d1` |
| `scripts/homolog_payment_plans_pg.py` | CRUD, UNIQUE, FK, CHECK, ROLLBACK e CONCORRÊNCIA (`FOR UPDATE`): **HOMOLOG_PG_OK** |
| Frontend (vitest) `PixConferenciaPanel` + `PagamentosSection` | **8 passed** |
| Rust em Docker `rust:1-slim-bookworm` | `cargo fmt --check` OK; `cargo clippy --all-targets --all-features -- -D warnings` OK; `cargo test --all-targets` **11 passed** (8 core + 3 paridade) |
| Frontend público (`publicPages.test.tsx`) | **18 passed**; `npx tsc --noEmit` OK; `npm run build` OK |
| Desktop (`npm test`) | **172 passed** (build + testes); frontend servido via `FRONTEND_DIST` |
| Mobile (`npm test`) | **28 passed** (7 suítes; app do entregador preservado) |
| Suíte completa backend (`pytest -q`) | **NÃO concluída** — excedeu 600s nesta sessão; suítes focadas relacionadas verdes |
| E2E Playwright | **NÃO executado** — exige stack Docker E2E + Chromium; sem alegação de aprovação |
| PostgreSQL 16 descartável (revalidado) | `alembic upgrade head` OK, head `e6f7a8b9c0d1`; `HOMOLOG_PG_OK` (CRUD/UNIQUE/FK/CHECK/ROLLBACK/CONCORRÊNCIA) |
| Mobile administrativo | **Impedimento documentado** — app exclusivo do entregador; sem tela financeira adicionada |

## 4. Critérios de saída para homologação (Gate P)

- Todos os testes acima verdes no CI, incluindo suíte completa do backend.
- Migração `d4e5f6a7b8c9_pix_webhook_events` aplicada e testada em ambiente de
  homologação com backup.
- Testes de contrato contra sandbox oficial do PSP escolhido, incluindo
  webhook oficial, consulta, estorno e conciliação.
- Teste de carga e plano de capacidade aprovados.
- Evidências anexadas ao Gate P.
