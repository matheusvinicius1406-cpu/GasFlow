# Banco de Dados e Relacionamentos

**SGBD:** PostgreSQL em produção/Home Server; SQLite em desenvolvimento e no
Desktop. **Schema:** Alembic (`backend/migrations/versions`, 33 revisões,
cabeça única). O boot executa `alembic upgrade head`.

> Este documento descreve as entidades a partir dos models em
> `backend/app/infrastructure/repositories/*_model.py`. Colunas exatas devem
> ser conferidas nos models e migrations — o objetivo aqui é o mapa mental.

## Núcleo operacional

```mermaid
erDiagram
    CLIENT ||--o{ ORDER : faz
    ORDER ||--|{ ORDER_ITEM : contém
    PRODUCT ||--o{ ORDER_ITEM : referenciado
    PRODUCT ||--|| INVENTORY : estoque
    DRIVER ||--o{ DELIVERY : realiza
    ORDER ||--o| DELIVERY : gera
    DELIVERY ||--o{ DRIVER_LOCATION : telemetria
    ORDER ||--o{ PAYMENT : paga
    PAYMENT ||--o{ RECEIVABLE : gera
    PAYMENT ||--o{ LEDGER_ENTRY : lança
    DRIVER ||--|| DRIVER_STOCK : carga
    ROUTE_PLAN ||--o{ ROUTE_PLAN_STOP : paradas
```

| Entidade | Model | Papel |
|---|---|---|
| Cliente | `client_model.py` | CRM, código permanente, telefones, endereço, consentimento |
| Pedido | `order_model.py` | status `PENDING→CONFIRMED→PREPARING→DELIVERING→DELIVERED` |
| Item de pedido | `order_item_model.py` | produto, quantidade, preço praticado |
| Produto | `product_model.py` | GÁS/ÁGUA, código único, preço, estoque |
| Estoque | `inventory_model.py` | movimentos, mínimos, snapshot diário |
| Entregador | `delivery_model.py` | cadastro, credenciais, carga |
| Entrega | `delivery_persistence_model.py` | execução, comprovantes, status |
| Rota | `route_model.py`, `route_plan_model.py` | plano do dia + sequência otimizada |
| Financeiro | `financial_models.py` | caixa, sessões, budgets, relatórios salvos |
| Pagamento | `payment_model.py` | PIX/cartão/dinheiro, status |
| Compra | `purchase_note_model.py` | notas de compra internas |
| Cupom | `coupon_model.py` | promoções e indicações |

## CRM, WhatsApp e marketing

| Entidade | Papel |
|---|---|
| `crm_extras` | campos estendidos do cliente (origem, tags, notas) |
| `segmentation` | listas/segmentos de clientes |
| `whatsapp_account_tenants` | vínculo conta WhatsApp ↔ tenant |
| `contact_job_model` | jobs de enriquecimento/renomeação de contatos |
| `lead_model` (`site_leads`) | newsletter/demo do site institucional |
| `integration_model` | integrações e logs de sincronização |
| `service_credential_model` | credenciais service-to-service com rotação |
| `coupon` / `referral_invite_token` | indicação e conversão |

## Segurança e plataforma

| Entidade | Papel |
|---|---|
| `auth_model` | usuários do painel |
| `rbac_model` | roles e permissões |
| `driver_credentials` | vínculo do entregador ao app |
| `qr_challenge_repository` | pareamento QR (login do driver) |
| `operator_jwt_refresh_tokens` | refresh tokens do operador |
| `settings_model` | configurações por tenant |
| `audit` (em `e4f7a9b1c3d5`) | trilha de auditoria com before/after |
| `idempotency` | chaves de idempotência por tenant |
| `geocode_cache`, `ibge` | cache de geocoding e malha IBGE |
| `print_jobs` | fila de impressão do agente |

## Migrations relevantes

| Revisão | Tema |
|---|---|
| `12f8390d5be4` | baseline completo (39 tabelas) |
| `c1a2b3d4e5f6` | tenant em conversas WhatsApp (P0) |
| `e4f7a9b1c3d5` | RBAC, auditoria, estoque (P0) |
| `e5a7c9d1f3b6` | idempotência com escopo de tenant |
| `d2_001` + `d2_002` | QR auth + merge de heads |
| `d2_003` | sessões de caixa |
| `a8b6c4d2e9f7` / `b9c7d5e3f1a2` | credenciais de serviço + rotação |
| `c4e8a2f6b1d7` | budgets e relatórios financeiros salvos |
| `c5e8a1f4b7d2` | sync mobile do driver |

> A revisão `d2_002_merge_alembic_heads` existe justamente porque houve dois
> heads em determinado momento (documentado em
> `docs/reports/GASFLOW_FINALIZATION_READINESS_2026-11-10.md`). Antes de criar
> migration nova, rode `alembic heads` e garanta **um** head.

## Multi-tenancy

- `tenant_id` presente nas tabelas de negócio.
- Isolamento coberto por `tests/test_cross_tenant_isolation.py`.
- Credenciais de serviço e idempotência têm escopo de tenant.
- **Não** há multi-tenant de SaaS (troca de empresa pelo usuário) nesta fase;
  o modelo atual é multiempresa com isolamento por tenant no mesmo banco.

## Boas práticas ao evoluir o schema

1. Nunca editar migration aplicada; criar nova.
2. Toda tabela de negócio recebe `tenant_id` e índice.
3. Índices para buscas por telefone, código e status.
4. Campos de dinheiro em `Numeric`, nunca `float`.
5. Migrations de dados grandes devem ser idempotentes e reversíveis.
6. Atualizar este documento e [Relatório A](../reports/A_AUDITORIA_GLOBAL.md)
   quando o modelo mudar.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## PIX — atualização 2026-12-31

- Nova tabela `pix_webhook_events` (migração Alembic aditiva e reversível `d4e5f6a7b8c9`, revisa `b8e1f2a3c4d5`): `id`, `event_id` (unique), `txid` (index), `payment_id`, `tenant_id`, `payload_hash`, `outcome`, `received_at`. É inbox idempotente de webhooks PIX; sem tela própria (allowlist de integridade declarada).
- Migração **não aplicada em produção**. Ownership: escrita via `SQLAlchemyPixWebhookEventRepository`/`PaymentService` no backend Python; núcleo Rust ainda usa estado em memória (sem tabelas).
- `service_payments`/`payments` (Float legado) e financeiro FASE 8 (`receivables`/`financial_ledger`, `Decimal`/`Numeric`) permanecem separados sem vínculo transacional; convergência é pendência de Gate P.
