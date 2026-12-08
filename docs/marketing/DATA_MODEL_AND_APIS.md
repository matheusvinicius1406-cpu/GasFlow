# GasFlow Marketing — Dados e APIs

> Proposta. Nomes seguem o padrão do repositório (`snake_case`, `tenant_id`,
> migrations Alembic incrementais). Nada foi migrado.

## Entidades propostas

| Tabela | Campos principais | Notas |
|---|---|---|
| `marketing_accounts` | id, tenant_id, platform, external_id, display_name, account_type, status, connected_by, connected_at | uma linha por conta/página |
| `marketing_tokens` | account_id, encrypted_token, scopes, expires_at, refreshed_at, revoked_at | nunca exposta via API |
| `marketing_media` | id, tenant_id, kind (image/video), path, mime, size, width, height, checksum, source | biblioteca |
| `marketing_templates` | id, tenant_id, name, body, variables, visual_ref | modelos reutilizáveis |
| `marketing_drafts` | id, tenant_id, title, caption, cta, hashtags, network, media_id, status | estúdio |
| `marketing_posts` | id, draft_id, account_id, scheduled_at, published_at, external_id, status, error_code, attempts | publicação |
| `marketing_jobs` | id, tenant_id, type, payload, run_at, status, attempts, locked_at, last_error | fila |
| `marketing_campaigns` | id, tenant_id, platform, external_id, name, objective, status, daily_budget, monthly_budget | espelho local |
| `marketing_adsets` | campaign_id, external_id, audience, budget, status | |
| `marketing_ads` | adset_id, external_id, creative_id, status | |
| `marketing_creatives` | id, tenant_id, media_id, headline, body, cta | |
| `marketing_metrics_daily` | account_id/campaign_id, date, impressions, reach, clicks, spend, leads, conversions, revenue_attributed, source | métrica normalizada |
| `marketing_leads` | id, tenant_id, client_id, source, utm_source/medium/campaign/content/term, consent_basis, created_at | liga a `clients` |
| `marketing_attribution` | lead_id, order_id, touch_type, weight, model | atribuição |
| `marketing_budgets` | tenant_id, account_id, period, cap_amount, spent_amount, alert_thresholds | proteção |
| `marketing_approvals` | id, tenant_id, action, amount, approved_by, approved_at, expires_at, status | autorização de gasto |
| `marketing_settings` | tenant_id, approval_required, timezone, default_hashtags, kill_switch | |

### Relacionamentos chave

```mermaid
erDiagram
    marketing_accounts ||--o{ marketing_posts : publica
    marketing_accounts ||--o{ marketing_tokens : possui
    marketing_drafts ||--o| marketing_posts : origina
    marketing_media ||--o{ marketing_drafts : usa
    marketing_campaigns ||--o{ marketing_adsets : contém
    marketing_adsets ||--o{ marketing_ads : contém
    marketing_leads }o--|| clients : referencia
    marketing_leads ||--o{ marketing_attribution : converte
    marketing_attribution }o--|| orders : gera
```

## Migrations (nomes sugeridos)

```
mkt_001_marketing_accounts_tokens
mkt_002_marketing_media_drafts_posts
mkt_003_marketing_jobs
mkt_004_marketing_campaigns_ads
mkt_005_marketing_metrics_daily
mkt_006_marketing_leads_attribution
mkt_007_marketing_budgets_approvals
mkt_008_marketing_rbac_permissions
```

Cada uma deve ser reversível e idempotente em dados. Antes de criar, garantir
**um** head (`alembic heads`).

## APIs propostas (`/api/v1/marketing`)

| Método | Rota | Permissão |
|---|---|---|
| GET | `/accounts` | `marketing.read` |
| POST | `/accounts/oauth/start` | `marketing.accounts.connect` |
| GET | `/accounts/oauth/callback` | `marketing.accounts.connect` |
| DELETE | `/accounts/{id}` | `marketing.accounts.connect` |
| GET/POST | `/media` | `marketing.content.write` |
| GET/POST | `/drafts` | `marketing.content.write` |
| POST | `/drafts/{id}/schedule` | `marketing.publish` |
| GET | `/calendar?from&to` | `marketing.read` |
| GET | `/posts?status` | `marketing.read` |
| POST | `/posts/{id}/retry` | `marketing.publish` |
| GET | `/campaigns` | `marketing.ads.read` |
| POST | `/campaigns` | `marketing.ads.manage` + aprovação |
| PATCH | `/campaigns/{id}/budget` | `marketing.ads.manage` + `marketing.budget.approve` |
| POST | `/campaigns/{id}/pause` | `marketing.ads.manage` |
| POST | `/kill-switch` | `marketing.ads.manage` |
| GET | `/analytics/summary?from&to` | `marketing.analytics.read` |
| GET | `/analytics/attribution` | `marketing.analytics.read` |
| POST | `/ai/plan` | `marketing.read` |
| POST | `/ai/generate-content` | `marketing.content.write` |

## Webhooks

| Rota | Origem | Verificação |
|---|---|---|
| `/webhooks/meta` | Meta (leads, status de anúncio) | `X-Hub-Signature-256` |
| `/webhooks/google` | Google Ads (se aplicável) | token/verificação oficial |
| `/webhooks/tiktok` | TikTok (futuro) | assinatura oficial |

Requisitos: responder 200 rápido, enfileirar processamento, idempotência por
`external_event_id`, e nunca confiar no corpo sem validar assinatura.

## Contratos de resposta (princípios)

- Nunca retornar token, nem parcial.
- `status` de conta: `CONNECTED`, `EXPIRING`, `EXPIRED`, `REVOKED`, `ERROR`.
- `status` de post: `DRAFT`, `SCHEDULED`, `PUBLISHING`, `PUBLISHED`, `FAILED`,
  `CANCELED`.
- Métricas sempre com `source` (`META`, `GOOGLE`, `INTERNAL`, `ESTIMATED`) e
  `updated_at`.

## Índices e performance

- `(tenant_id, status, scheduled_at)` em `marketing_posts`.
- `(tenant_id, run_at, status)` em `marketing_jobs`.
- `(account_id, date)` em `marketing_metrics_daily`.
- `(tenant_id, created_at)` em `marketing_leads`.

## Segurança de dados

- Tokens cifrados (AES-GCM) e chave em `MARKETING_TOKEN_KEY`.
- Logs sem PII de lead além do necessário.
- Exclusão LGPD remove lead, atribuição e mídia associada quando aplicável.
