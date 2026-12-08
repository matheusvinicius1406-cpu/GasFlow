# Relatório F — Arquitetura Proposta do Marketing

Resumo executivo; detalhe em
[marketing/ARCHITECTURE.md](../marketing/ARCHITECTURE.md).

## Decisão central

O Marketing é um **módulo do GasFlow**, não um produto separado:

- mesmo backend FastAPI/DDD;
- mesmo PostgreSQL do Home Server (fonte de verdade);
- mesmo SPA (`frontend/src/features/marketing`);
- mesma IA (`domain/ai` + novas tools);
- mesmo RBAC e auditoria.

## Camadas

```
domain/marketing/{accounts,content,calendar,publishing,campaigns,ads,analytics,leads,attribution,ai}
application/marketing/*        → casos de uso
infrastructure/repositories/marketing_*  → SQLAlchemy
presentation/api/marketing/*   → rotas
presentation/schemas/marketing*
```

## Banco

15 tabelas propostas (contas, tokens, mídia, templates, drafts, posts, jobs,
campanhas, adsets, ads, criativos, métricas diárias, leads, atribuição,
budgets/approvals/settings). Migrations `mkt_001`…`mkt_008`, incrementais e
reversíveis. Ver
[marketing/DATA_MODEL_AND_APIS.md](../marketing/DATA_MODEL_AND_APIS.md).

## Filas e agendador

Fila no banco (`marketing_jobs`) + worker com `FOR UPDATE SKIP LOCKED`,
backoff e idempotência. Não introduz Celery/Redis como dependência nova nesta
fase.

## Segurança

- Tokens com AES-GCM (`MARKETING_TOKEN_KEY`), nunca expostos.
- Renovação antes de expirar, revogação cancela jobs.
- Novas permissões RBAC, incluindo `marketing.budget.approve`.
- Auditoria de conexão e de autorização de gasto.

## Proteções financeiras

Teto diário/mensal por conta e campanha, aprovação com validade, kill switch,
alertas em 80%/100%, bloqueio de mutação acima do teto. **A IA nunca aumenta
orçamento.**

## IA

Tools de marketing read-only por padrão; sugestões de gasto viram aprovação.
Sem alucinação de métrica: o contexto vem do banco.

## Observabilidade

Métricas de fila, falha de publicação, token a expirar, gasto do dia e latência
de API; logs sem token.

## Frontend

Dashboard executivo, contas, calendário, estúdio, biblioteca, anúncios,
relatórios, assistente e configurações — usando os mesmos tokens/componentes.

## Riscos arquiteturais e mitigação

| Risco | Mitigação |
|---|---|
| Concorrência de worker | `SKIP LOCKED` + idempotência |
| Token em log | redaction + testes |
| Rate limit | throttling e backoff |
| Migração em produção | backup + migration incremental |
| Acoplamento ao SPA | feature isolada |
