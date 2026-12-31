# PIX AS-IS AUDIT — GasFlow

**Data:** 2026-12-31
**Base Git:** `main` / `origin/main` em `e82c77c8861b497d370311c3df36eec2df7089cc`
(worktree local com correções desta missão, **sem commit/push**).
**Escopo:** auditoria do PIX existente no backend Python, integração Rust
incremental (`services/gasflow-pay-core`), testes com dados sintéticos/mocks e
documentação. Nenhuma credencial bancária, chamada real, PSP real, dado real de
cliente ou ambiente de produção foi acessado ou alterado.

> Este documento separa **observado no código**, **testado localmente** e
> **desconhecido**. Não declara PIX em produção, estorno real, conformidade
> LGPD ou homologação bancária.

## 1. Estrutura encontrada

| Camada | Arquivo | Papel observado |
|---|---|---|
| Domínio PIX | `backend/app/domain/payment/pix_service.py` | BR Code copy-paste, CRC16, validação de chave, payload/QR |
| Domínio pagamento | `backend/app/domain/payment/models.py` | `Payment`, `PaymentStatus`, `PaymentMethod`, `PixConfig` |
| Serviço | `backend/app/domain/payment/service.py` | CRUD de métodos/config PIX/pagamentos, transições, resumo |
| Repositórios | `backend/app/infrastructure/repositories/payment_model.py`, `payment_repository.py` | ORM SQLAlchemy e repositórios |
| API | `backend/app/presentation/api/finance/payments.py` | Rotas `/payments/*`, `/payments/pix*`, webhook PIX |
| PSP genérico | `backend/app/domain/payment/psp_gateway.py` | `MockPixProvider`, `HttpPixProvider` genérico, aliases |
| Config | `backend/app/core/config.py` | `PSP_WEBHOOK_SECRET`, `PSP_WEBHOOK_MAX_AGE_SECONDS`, flags do pay-core |
| Financeiro FASE 8 | `backend/app/presentation/api/finance/finance.py`, `backend/app/application/financial/`, `financial_models.py` | Recebíveis/ledger/cash separados (`Decimal`/`Numeric`) |
| Frontend | `frontend/src/features/settings/PaymentSettingsPage.tsx`, `PagamentosSection.tsx` | Configuração admin e acompanhamento |
| E2E | `e2e/tests/pix.spec.ts` | Fluxo PIX via API com chave RANDOM |
| Rust (novo) | `services/gasflow-pay-core/` | Núcleo interno (BR Code, estado, webhook, API `internal/v1`) |

## 2. O que funcionava (observado)

- Geração de BR Code estático com chave PIX, merchant, cidade, valor opcional,
  descrição e TXID; CRC16-CCITT calculado.
- Validação de chave PIX nos tipos principais (CPF, CNPJ, e-mail, telefone,
  aleatória/EVP) — porém com regras frouxas em alguns tipos.
- Persistência de `Payment`, `PaymentMethod`, `PixConfig` em SQLAlchemy.
- Fluxo de criação/consulta/confirmação/cancelamento/estorno no serviço e API.
- Webhook PIX com HMAC-SHA256 do corpo cru e fail-closed sem `PSP_WEBHOOK_SECRET`.
- Resumo financeiro por tenant e RBAC básico de autenticação.
- Testes unitários/integração existentes para PIX, PSP, persistência e contrato.

## 3. Mocks, lacunas e incompletos (observado)

| Item | Evidência | Situação |
|---|---|---|
| Provider PIX real | `psp_gateway.py` só tem `MockPixProvider` e `HttpPixProvider` genérico em `/pix`; aliases `gerencianet`/`pagseguro`/`mercadopago` apontam para o mesmo HTTP genérico | **Não homologado / não usar**. Não há PSP/instituição identificado, contrato, sandbox, OAuth/mTLS ou webhooks oficiais |
| `MockPixProvider` ligado ao fluxo | Serviço/rotas não criam cobrança dinâmica via provider | Mock existe apenas para testes; não confirma pagamento real |
| PIX dinâmico | Sem contrato real de PSP (txid, expiração, QR dinâmico, consulta, estorno) | Bloqueado por Gate P |
| Conciliação automática | BR Code estático não garante conciliação; `POST /payments/` aceita `amount` do cliente | Parcial; autoridade de valor é pendência de Gate P |
| Duplicidade estrutural | `service_payments`/`payments` (Float legado) vs financeiro FASE 8 (`receivables`/`financial_ledger`, `Decimal`/`Numeric`) sem vínculo transacional | Pendência arquitetural documentada; não migrada |
| Outbox/inbox | Inbox de webhook PIX criada (`pix_webhook_events`); outbox transacional ainda não implementada | Parcial |
| Estorno PIX | Sem chamada real ao PSP; estorno local bloqueado para PIX/PSP | Correto bloquear; estorno real desconhecido |
| Percentual 10/16 = 62,5% | Origem da tabela de 16 critérios não localizada | **Desconhecido / herdado**; não usado como métrica |

## 4. Vulnerabilidades e falhas comprovadas (antes das correções)

| ID | Achado | Severidade | Correção nesta missão |
|---|---|---|---|
| PIX-A01 | Campo 54 do BR Code usava vírgula (`150,00`) em vez de ponto decimal (EMV/BACEN) | Alta | Gerador usa ponto; teste de regressão e vetores compartilhados |
| PIX-A02 | Parser/validador aceitava apenas CRC correto como conformidade; sem validação TLV, duplicatas, campos obrigatórios, moeda/país, limites e ASCII | Alta | `parse_tlv`, `parse_br_code`, `validate_br_code`, autoverificação no build |
| PIX-A03 | Validação de chave PIX frouxa (ex.: e-mail sem domínio válido, aleatória curta, tipos desconhecidos) | Média | `validate_pix_key` endurecido; validação aplicada na borda API |
| PIX-A04 | DTO de configuração PIX expunha chave/documento/copy-paste para qualquer role autenticada | Média | `PixConfig.to_public_dict()` mascara para não-admin; RBAC `finance.read` |
| PIX-A05 | Webhook PIX sem timestamp/janela, sem `event_id`/idempotência persistente, sem validar valor/moeda/recebedor/tenant, sem limite de corpo | **Alta** (GFS-SEC-014) | Payload assinado com `event_id`, `timestamp`, `amount`, `currency`, `recipient_key`, `tenant_id`; inbox `pix_webhook_events`; limite 64 KiB; divergência nunca confirma |
| PIX-A06 | `GET /payments/{payment_id}` declarado antes de `GET /payments/summary`, sombreando `/summary` | Média | Rota movida antes de `/{payment_id}` |
| PIX-A07 | `PaymentService` permitia transições inválidas no caminho DB (ex.: cancelar confirmado) | Alta | Verificação de estado na máquina de estados em confirm/cancel/refund |
| PIX-A08 | Estorno PIX local podia marcar `REFUNDED` sem confirmação do PSP | Alta | API bloqueia estorno PIX/PSP com 409; estorno manual de outros meios marca `provider_status="LOCAL_REFUND"` |
| PIX-A09 | Pagamento PIX criado sem `external_id`/`provider`, dificultando conciliação | Média | `external_id` (txid determinístico) e `provider="static_brcode"` gravados |
| PIX-A10 | Rotas de pagamento sem permissões granulares (`finance.*`) | Média | RBAC aplicado em list/get/create/confirm/cancel/refund/pix/payload/summary |
| PIX-A11 | Método inexistente/desabilitado podia ser usado na criação | Baixa/Média | Método desabilitado rejeitado com 400; método inexistente mantido por compatibilidade com testes legados (documentado) |

## 5. Correções aplicadas e testadas localmente

**Observado no worktree (não commitado):**

- `backend/app/domain/payment/pix_service.py`
- `backend/app/domain/payment/models.py`
- `backend/app/domain/payment/service.py`
- `backend/app/infrastructure/repositories/payment_model.py` (`PixWebhookEventRecord`)
- `backend/app/infrastructure/repositories/payment_repository.py` (`SQLAlchemyPixWebhookEventRepository`)
- `backend/app/presentation/api/finance/payments.py`
- `backend/app/core/config.py` (`psp_webhook_max_age_seconds`, flags `pay_core_*`)
- `backend/migrations/versions/d4e5f6a7b8c9_pix_webhook_events.py`
- `backend/app/infrastructure/payment/pay_core_client.py` (contrato Python ↔ Rust, desligado por padrão)
- Testes: `backend/tests/test_pix_audit_hardening.py`, `backend/tests/test_pay_core_client.py`, ajustes em `test_pix_service.py` e `test_psp_gateway.py`.
- `services/gasflow-pay-core/` (Rust): BR Code/validador, domínio/estado, webhook, API `internal/v1`, testes, bench, `Cargo.lock`, vetores compartilhados.

**Testado localmente (ver `PIX-TEST-PLAN.md`):**

- PIX/PSP/persistência/hardening/pay-core client: **78 passed**.
- Regressão adicional (finance P3/contrato/breakdowns/RBAC): **58 passed** + teste isolado.
- Rust: `cargo test --all-targets` **8 passed** em container `rust:1-slim-bookworm`; benchmark release executado (números na seção 6).

## 6. Riscos residuais / desconhecidos

- **PSP/instituição que recebe os PIX da distribuidora não identificado** —
  nenhum adapter real, contrato, sandbox ou custo verificado; produção PIX
  continua **desligada** para novas integrações.
- Webhook validado contra campos do payload assinado, mas **sem confirmação
  ativa no PSP** (consulta de cobrança) — depende de contrato real.
- `POST /payments/` ainda aceita `amount` enviado pelo cliente; autoridade de
  valor do pedido/recebível é pendência de Gate P.
- Inbox de webhook em memória/DB criada, mas outbox transacional de eventos de
  pagamento não foi implementada.
- Tabela `pix_webhook_events` criada via migração aditiva; não aplicada em
  produção (proibido nesta missão).
- Nenhum teste de carga/concorrência real, LGPD, PCI ou auditoria externa.
- Rust é uma unidade interna isolada; **não está integrado ao caminho de
  produção** (`PAY_CORE_ENABLED=false`), sem deploy, sem métricas de produção.
- Backups/SSD: ver `docs/home-server/SSD-RECHECK-Z.md`; Z: permanece
  inacessível e não foi reparado.

## 7. Conclusão do AS-IS

O PIX existente era um **gerador de BR Code estático + registro de pagamento**
com webhook HMAC simples, não um sistema de cobrança PIX homologado. As falhas
comprovadas de conformidade do BR Code, exposição de dados, transições de
estado e webhook foram corrigidas e cobertas por testes locais. O sistema
continua **sem PSP real, sem conciliação automática garantida e sem autorização
para transações reais**.

## 8. Atualização — pagamento dividido e conferência (2026-12-31)

- O total do pedido passou a ser reconciliado com o plano comercial antes da
  primeira baixa (`order.total == plan.total_due == receivable.original_amount`),
  com histórico em `pricing_snapshot.reconciliation` e lançamento
  `RECEIVABLE_ADJUSTED` quando havia recebível com valor diferente.
- A baixa por componente, a confirmação PIX e a criação do plano são atômicas
  (uma transação, commit único, rollback em falha) e idempotentes.
- A sessão de banco é injetada por requisição; não há mais singleton com sessão
  global no `PaymentService`.
- Agente `pix` somente leitura foi integrado ao AIOrchestrator existente; não
  recebe ferramentas de escrita financeira.
- Limitações remanescentes: checkout público e Mobile administrativo sem plano
  dividido/fila PIX; sem PSP real; Rust sem escrita financeira habilitada;
  compilação Rust e suíte completa/E2E não executadas nesta finalização.
