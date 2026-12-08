# Arquitetura Proposta — GasFlow Marketing

> **Proposta, não implementação.** Nada deste documento foi codificado nesta
> missão. A arquitetura reutiliza os padrões existentes; não cria um segundo
> produto.

## Princípios

1. **Mesmo backend, mesmo banco, mesmo SPA.** Novas features em
   `frontend/src/features/marketing`, novos domínios em `backend/app/domain/marketing`.
2. **Aprovação humana por padrão.** Publicar e gastar exigem autorização.
3. **Tokens são segredos de máquina.** Criptografados em repouso, nunca no frontend.
4. **Tudo idempotente.** Retentativa não duplica post nem anúncio.
5. **Degradação segura.** Provider ausente/erro não derruba o GasFlow.
6. **Fonte de verdade continua no PostgreSQL do Home Server.**

## Módulos de domínio

```
backend/app/domain/marketing/
├── accounts/       # contas conectadas, tokens, capabilities
├── content/        # drafts, mídia, templates, variantes por rede
├── calendar/       # slots, recorrência
├── publishing/     # jobs, tentativas, resultados
├── campaigns/      # campanhas de mídia paga (Meta/Google)
├── ads/            # adsets, ads, criativos, orçamento
├── analytics/      # métricas normalizadas + snapshots
├── leads/          # lead atribuído, origem/UTM
├── attribution/    # toque → pedido → receita
└── ai/             # planejamento, geração, análise (tools)
```

Cada um segue o padrão vigente: entidade + interface de repositório no domínio;
caso de uso em `application/marketing/*`; model/repo em
`infrastructure/repositories/marketing_*`; rotas em
`presentation/api/marketing/*`; schemas em `presentation/schemas/marketing*`.

## Visão de componentes

```mermaid
flowchart TB
    FE["SPA · features/marketing"] --> API["API /api/v1/marketing"]
    API --> UC["Casos de uso"]
    UC --> DOM["Domínio marketing.*"]
    UC --> REPO["Repositórios PostgreSQL"]
    UC --> QUEUE[("marketing_jobs<br/>(fila no banco)")]
    WORKER["Worker de publicação<br/>(processo separado)"] --> QUEUE
    WORKER --> PROV["Providers<br/>Meta · Google · TikTok"]
    WORKER --> REPO
    PROV -->|webhooks| API
    API --> VAULT["Token vault<br/>(AES-GCM, chave em env)"]
    UC --> AI["GasFlow AI (tools marketing)"]
    REPO --> PG[(PostgreSQL)]
```

## Fila e agendador

O backend hoje usa poll de banco (`AUTOMATION_POLL_SECONDS`). Para marketing,
o mesmo padrão escala melhor que adicionar Celery/Redis como dependência nova:

- Tabela `marketing_jobs` (tipo, payload, run_at, status, attempts, locked_at).
- Worker `marketing_worker.py` com `SELECT ... FOR UPDATE SKIP LOCKED`
  (PostgreSQL) e backoff exponencial.
- Idempotência por `(job_id, platform, external_id)`.
- Frequência mínima de 30 s; publicação agendada com tolerância de ±1 min.

**Por que não Celery agora:** evita nova infra no Home Server; o volume é baixo
(dezenas/dia). Migrar depois é possível mantendo a interface do worker.

## Tokens e segurança

| Requisito | Implementação proposta |
|---|---|
| Criptografia em repouso | AES-GCM com chave em `MARKETING_TOKEN_KEY` (env), nonce por registro |
| Nunca expor | API devolve estado da conta, nunca o token |
| Renovação | Job diário renova tokens a < 7 dias do fim; alerta se falhar |
| Revogação | Desconectar apaga token e cancela jobs pendentes |
| Escopo | Token por tenant/conta; RBAC `marketing.accounts.connect` |
| Auditoria | Quem conectou, quem autorizou gasto, quando |

## Proteções financeiras (tráfego pago)

1. `marketing_budgets`: teto diário e mensal por conta e por campanha.
2. `marketing_approvals`: registro de quem aprovou e valor autorizado.
3. **Kill switch**: botão que pausa todas as campanhas do tenant.
4. Verificação antes de qualquer mutação: `valor_proposto <= teto_restante`.
5. Bloqueio se a aprovação estiver expirada.
6. A IA **nunca** aumenta orçamento; só sugere, e a sugestão vira aprovação.
7. Alerta em 80% e 100% do teto.

## Permissões novas (RBAC)

```
marketing.read
marketing.content.write
marketing.publish
marketing.accounts.connect
marketing.ads.read
marketing.ads.manage
marketing.budget.approve
marketing.analytics.read
marketing.settings.write
```

`MANAGER` recebe leitura + conteúdo; `ADMIN` recebe tudo;
`OPERATOR` recebe `marketing.read` e `marketing.content.write` (sem publicar).

## Observabilidade

Métricas: `marketing_jobs_pending`, `marketing_publish_failures_total`,
`marketing_token_expiring_days`, `marketing_spend_today`,
`marketing_api_latency_seconds`. Logs com `job_id`, `platform`, `tenant_id`
(sem token). Alertas para falha repetida e token expirado.

## LGPD e consentimento

- Lead guarda `source`, `utm_*`, `consent_basis`, `consent_at`.
- Atribuição guarda apenas o necessário; retenção configurável.
- Exclusão do titular remove lead e vínculos de atribuição.
- Dados de público (custom audience) exigem base legal e finalidade explícitas.

## Integração com vendas (o diferencial)

```mermaid
flowchart LR
    AD[Anúncio] --> CLICK[Clique + UTM]
    CLICK --> WA[WhatsApp/Formulário]
    WA --> LEAD[Lead com origem]
    LEAD --> ORDER[Pedido]
    ORDER --> DELIV[Entrega]
    DELIV --> REV[Receita]
    REV --> ROAS[ROAS atribuído]
```

Regra de honestidade: **ROAS atribuído ≠ receita comprovada**. O dashboard deve
rotular claramente métricas de plataforma, métricas internas e estimativas.

## Riscos de arquitetura

| Risco | Mitigação |
|---|---|
| Worker e API concorrendo no mesmo job | `SKIP LOCKED` + idempotência |
| Token vazando em log | Redaction no logger; nunca serializar credencial |
| Rate limit da Meta | Fila com throttling e backoff |
| Migração de schema em produção | Migrations incrementais + backup obrigatório |
| Acoplamento com o SPA | feature isolada, mesmas rotas/base |
