# PIX IMPLEMENTATION PLAN — GasFlow

**Data:** 2026-12-31
**Estado geral:** PIX real **DESLIGADO**; Gate P não aprovado. Este plano é
incremental e cada fase exige critérios de saída verificáveis. Nenhuma fase
autoriza deploy ou transação real por si só.

## Fase 0 — Auditoria e contenção (concluída nesta missão, sem commit)

- [x] Ler integralmente o fluxo PIX existente e testes.
- [x] Corrigir BR Code (ponto decimal, TLV, limites, CRC, chaves).
- [x] Endurecer webhook (event_id, timestamp, valor, moeda, recebedor, tenant,
      limite de corpo, inbox idempotente).
- [x] RBAC e mascaramento de DTO de configuração PIX.
- [x] Validar máquina de estados e bloquear estorno PIX local.
- [x] Corrigir rota `/summary` sombreada.
- [x] Testes de regressão locais (Python + Rust).
- [ ] Obter aprovação do proprietário para commit/push (não solicitado nesta
      missão; nada foi commitado).

## Fase 1 — Núcleo Rust interno (unidade criada; em evolução)

- [x] Criar `services/gasflow-pay-core/` com `Cargo.lock` fixado.
- [x] BR Code builder/validator com vetores compartilhados.
- [x] Domínio/estado com centavos inteiros e estorno condicionado ao provedor.
- [x] Webhook HMAC/timestamp/event_id/validações.
- [x] API interna `/internal/v1` com token de serviço e bind loopback default.
- [x] Testes e benchmark baseline em container isolado.
- [x] Cliente Python de contrato desligado por padrão.
- [x] Funções puras do plano (parcelas, soma das alocações, split PIX) com
      vetores compartilhados Python/Rust (`contracts/payment-plan-vectors.json`).
- [x] Compilar/executar `cargo fmt/clippy/test` em container Docker
      `rust:1-slim-bookworm` (11 testes verdes, incluindo paridade do plano).
- [ ] Persistência durável/inbox no núcleo (definir banco/ownership de tabelas).
- [ ] Outbox transacional no backend Python.
- [ ] `cargo audit`/SCA e revisão de licenças no CI (GFS-SEC-009).
- [ ] CI dedicado para build/test Rust (não foi alterado workflow nesta missão).

## Fase 2 — Autoridade de valor e conciliação

- [x] Derivar valor devido do pedido/recebível no backend; remover confiança no
      `amount` enviado pelo cliente em `POST /payments/`.
- [x] Plano dividido (7 modalidades), reconciliação pedido/plano/recebível,
      baixa por componente e PIX parcial via conferência manual.
- [x] Transação única com rollback total em falhas injetadas, idempotência por
      alocação e sessão isolada por requisição.
- [x] Agente PIX somente leitura no AIOrchestrator existente.
- [x] Migration `e6f7a8b9c0d1` validada em PostgreSQL 16 descartável
      (upgrade do zero, downgrade/upgrade incremental, constraints, rollback e
      concorrência com `FOR UPDATE`).
- [x] Painel de conferência PIX e plano dividido na seção financeira existente
      (web/Desktop shell) com testes de componente.
- [x] Checkout público escolhendo plano dividido antes de criar o pedido,
      com cotação oficial, criação transacional pedido+plano+PIX, QR/copia-e-cola
      e declaração PIX manual sem confirmação automática.
- [ ] Tela administrativa de conferência PIX no app Mobile — **impedimento
      arquitetural documentado**: o app é exclusivo do entregador, sem navegação
      nem permissões administrativas; conferência mantida no Desktop/web para
      não elevar privilégios em aparelho de motorista.
- [ ] E2E Playwright completo do checkout/divisão/PIX (não executado).
- [ ] PIX estático: rotular explicitamente como assistido, sem conciliação
      automática (mantido: confirmação sempre humana).

## Fase 3 — PSP real (bloqueada)

- [ ] Proprietário informa a instituição que já recebe os PIX da distribuidora.
- [ ] Obter documentação oficial e tabela de custos (sem enviar tokens/certificados
      no chat).
- [ ] Aprovar custos por transação/mensalidade e modelo de contrato.
- [ ] Implementar adapter dedicado (mTLS/OAuth, webhook oficial, consulta,
      estorno, conciliação).
- [ ] Homologar em sandbox; testes de contrato e carga.
- [ ] Submitted ao Gate P (15 critérios em `PIX-SECURITY-GATES.md`).

## Fase 4 — Produção controlada (somente após Gate P)

- [ ] Aprovação formal registrada do proprietário.
- [ ] Migração aditiva com backup verificado.
- [ ] Rollout por tenant/flag com kill switch.
- [ ] Monitoramento, alertas, runbook e auditoria.
- [ ] Expurgo/retenção LGPD validados juridicamente.

## Riscos e dependências

- Sem PSP identificado, Fases 3–4 permanecem bloqueadas.
- Rust não deve ser promovido a produção antes de persistência, SCA, CI e
  métricas; o backend Python continua sendo a autoridade atual.
- Frontend React/TS e Driver React Native permanecem fora do escopo de migração.
- Nenhum gate (A/B/C/M/R/S/P) é aberto automaticamente.
