# PIX SECURITY GATES — Gate P (PIX real)

**Data:** 2026-12-31
**Regra:** o **Gate P** controla qualquer uso de PIX real (cobrança, confirmação
automática, estorno, conciliação com PSP/instituição). Status atual:
**FECHADO**. Nenhum gate (A, B, C, M, R, S, P) é aberto automaticamente. Abertura
exige decisão humana formal do proprietário com data, responsável e evidências.
Aprovar um gate não aprova os demais.

## Gate P — 15 critérios obrigatórios

| # | Critério | Status atual | Evidência / pendência |
|---|---|---|---|
| 1 | PSP/instituição que já recebe os pagamentos da distribuidora identificado, com API PIX adequada e documentação oficial obtida fora do chat | **NÃO ATENDIDO** | Provedor desconhecido (`PIX-PROVIDER-COMPARISON.md`) |
| 2 | Contrato/DPA e custos aprovados por escrito (tarifa por transação, mensalidade, estorno/consulta; sem tarifa desconhecida nem fallback pago automático) | **NÃO ATENDIDO** | Custos desconhecidos; política de custo exige aprovação prévia |
| 3 | Adapter real dedicado implementado e homologado em sandbox oficial (cobrança dinâmica, consulta, webhook oficial, estorno, conciliação) | **NÃO ATENDIDO** | Só existem `MockPixProvider`, HTTP genérico não homologado e aliases |
| 4 | Webhook oficial validado: assinatura do PSP, timestamp/janela, `event_id` idempotente persistente, limite de corpo, validação de valor/moeda/recebedor/tenant | **PARCIAL** | Implementado e testado no webhook genérico + inbox `pix_webhook_events`; falta contrato/assinatura oficial do PSP real |
| 5 | Liquidação comprovada pelo PSP/instituição (consulta ativa/estado oficial) antes de confirmar; webhook isolado não basta | **NÃO ATENDIDO** | Sem adapter/consulta real; confirmação atual depende do evento assinado |
| 6 | Autoridade de valor no backend: valor devido derivado de pedido/recebível; cliente não define valor; IA não calcula/confirma dinheiro | **PARCIAL** | Financeiro FASE 8 valida recebível em rota própria; `POST /payments/` ainda aceita `amount` do cliente |
| 7 | Máquina de estados única e obrigatória em todas as transições (confirmar/cancelar/estornar/expirado/falha), com testes de transições inválidas | **ATENDIDO (Python + Rust local)** | Service/API e domínio Rust; testes de regressão; falta convergir tabelas legadas x FASE 8 |
| 8 | Estorno somente após confirmação real do PSP; bloqueio de estorno local PIX/PSP; rastreabilidade | **PARCIAL** | Bloqueio local 409 e `provider_confirmed` no Rust; estorno real não implementado (depende de PSP) |
| 9 | Conciliação financeira: vínculo transacional entre pagamento, recebível e ledger; sem duplicidade estrutural; outbox/inbox transacional | **NÃO ATENDIDO** | `service_payments` x financeiro FASE 8 separados; sem outbox; inbox só de webhook |
| 10 | BR Code conforme notação oficial: campo 54 com ponto decimal, TLV/CRC/limites/Unicode/TXID validados, vetores compartilhados e leitor independente | **ATENDIDO (local)** | Python+Rust + 10 vetores compartilhados; leitor bancário real não testado |
| 11 | Chaves/segredos protegidos: `PSP_WEBHOOK_SECRET` em cofre/ambiente, sem segredos em repo/chat/logs; DTO mascarado para não-admin; RBAC financeiro | **ATENDIDO (local)** | Mascaramento + RBAC + testes; revisão de logs do adapter real e rotação ficam para homologação |
| 12 | Núcleo Rust interno não exposto à internet, autenticação de serviço fail-closed, `Cargo.lock` fixado, SCA/licenças/CVEs revisadas | **PARCIAL** | Bind loopback + token + `Cargo.lock` + testes; `cargo audit`/SCA/licenças e CI Rust pendentes (GFS-SEC-009) |
| 13 | Testes completos verdes no CI: suíte backend, regressão PIX, Rust, E2E PIX, migração Alembic em homologação, carga/concorrência | **PARCIAL** | Testes locais focados verdes (78 + 58; Rust 8); suíte completa/CI/E2E/migração/carga não concluídos nesta missão |
| 14 | Observabilidade e operação: métricas, alertas de divergência/erro, runbook, kill switch, rollback e plano de incidente aprovados | **PARCIAL** | Runbook documentado e kill switch por flag; métricas/alertas e ensaio de rollback não implementados |
| 15 | Aprovação formal do proprietário registrada (data/responsável/condicionantes), com evidências anexadas e ciência de que LGPD/segurança não estão garantidas por esta auditoria | **NÃO ATENDIDO** | Nenhuma aprovação registrada; Gate P fechado |

**Critérios comprovadamente atendidos:** 3 de 15 (itens 7, 10, 11 — todos em
escopo local/sintético; item 11 com ressalva de homologação de logs/rotação).
**Parciais:** 6 (itens 4, 6, 8, 12, 13, 14). **Não atendidos:** 6 (itens 1, 2, 3,
5, 9, 15).

> A contagem acima refere-se apenas aos 15 critérios do Gate P e não representa
> percentual de conclusão do sistema nem autoriza abertura do gate.

## Decisão do proprietário

`[ ] Aprovado  [ ] Rejeitado  [ ] Adiado` — data/responsável/condicionantes:
______________________________________________________________

## Gates existentes

Permanecem **FECHADOS** conforme `docs/security-master/SECURITY-GATES.md`:
Gate A (voz remota), Gate B (voz local), Gate C (telefonia), Gate M
(marketing/tráfego pago), Gate R (produção), Gate S (supply chain).

## Evidências adicionadas em 2026-12-31 (sem abrir Gate P)

- [x] Total do plano reconciliado com pedido e recebível; baixa bloqueada se
      divergir.
- [x] Transação única com rollback em falhas injetadas (alocação e PIX).
- [x] Sessão de banco isolada por requisição (sem singleton global).
- [x] Migration `e6f7a8b9c0d1` homologada em PostgreSQL descartável, com FK,
      check constraints, rollback e concorrência.
- [x] Agente `pix` somente leitura no AIOrchestrator; sem ferramentas de
      escrita financeira.
- [x] Compilação/testes Rust em container Docker (fmt/clippy `-D warnings`/testes: 11 passed).
- [x] Checkout público com plano, cotação oficial e PIX manual (QR/copia-e-cola/declaração) coberto por testes backend e Vitest.
- [ ] E2E Playwright do checkout/dividido/PIX — não executado (requer stack E2E + Chromium).
- [ ] Suíte completa backend concluída — tentativa excedeu 600s; suítes focadas verdes.
- [ ] PSP real, sandbox, conciliação bancária automática e aprovação jurídica
      LGPD — continuam bloqueadores do Gate P.

Nenhum critério acima abre Gate P; produção e PIX real continuam desligados.
