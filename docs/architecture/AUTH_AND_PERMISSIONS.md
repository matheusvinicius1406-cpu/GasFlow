# Autenticação e Permissões

## Atores

| Ator | Credencial | Onde |
|---|---|---|
| Operador/admin (painel, desktop) | usuário + senha → JWT | `presentation/api/core/auth.py` |
| Entregador (Driver PRO) | credenciais do entregador + QR pairing | `logistics/driver_mobile_auth.py`, `driver_self.py` |
| Serviço WhatsApp | `X-GasFlow-Key` | `whatsapp/*` |
| Agente | token de serviço | `agent/` |
| Público | nenhuma | leads, signup, tracking |

## Fluxo do operador

```mermaid
sequenceDiagram
    participant U as Usuário
    participant API as Backend
    U->>API: POST login (usuário, senha)
    API->>API: bcrypt verify
    API-->>U: access token (curto) + refresh token
    U->>API: requisição com Bearer
    API->>API: valida assinatura, exp, permissão
    U->>API: POST refresh (ao expirar)
    API-->>U: novo access token
```

Refresh tokens ficam em `operator_jwt_refresh_tokens` (migration
`a4c8e2f6b1d3`), com rotação e revogação. `SESSION_TTL_MINUTES` controla a
sessão.

## RBAC

Definido em `backend/app/domain/security/models.py`.

### Permissões (recurso, ação)

`customer.read/write/create`, `order.read/create/update/cancel`,
`product.read/write/create`, `inventory.read/adjust`,
`finance.read/receive/refund/write`, `whatsapp.read/send/takeover`,
`conversation.read/takeover`, `workflow.read/execute`,
`agent.read/execute`, `automation.read/pause`,
`user.read/create/update`, `settings.read/write`,
`coupon.read/write`, `integration.read/write`, `admin.*`.

Há também `ai.use` e `ai.configure` usados nos roles (ver `ROLE_PERMISSIONS`).

### Roles padrão

| Role | Escopo |
|---|---|
| `ADMIN` | `admin.*` (tudo) |
| `MANAGER` | todos os recursos operacionais + `user.read`, `settings.read`, `ai.use`, `ai.configure` |
| `OPERATOR` | leitura/escrita operacional, sem admin, sem exclusões sensíveis |
| `DRIVER` | apenas entregas atribuídas: `delivery.read.assigned/accept/start/arrive/complete` + leitura de cliente/pedido |

Resolução: `has_permission` aceita curinga (`admin.*`, `customer.*`) e
prefixo; `has_any_permission` para alternativas.

## Regras importantes

1. **Serviço não usa JWT.** `X-GasFlow-Key` é obrigatória e não tem fallback
   para JWT (decisão explícita no README e em testes).
2. **Produção exige chave de serviço.** O serviço WhatsApp aborta o boot sem
   `MARCOS_GAS_API_KEY` quando `ENVIRONMENT=production`.
3. **Tenant.** Toda consulta de negócio deve filtrar `tenant_id`.
4. **Auditoria.** Ações administrativas gravam before/after (`/admin/audit`).
5. **Público.** Endpoints sem auth são justificados em
   `docs/STATUS_E_PLANO.md` (matriz de 18 `SEM_AUTH?`).

## Testes de auth

`test_auth_middleware.py`, `test_auth_negative_matrix.py`,
`test_auth_persistence.py`, `test_auth_refresh_platform.py`,
`test_driver_credentials.py`, `test_service_credentials.py`,
`test_delivery_authorization.py`, `test_client_ip_chain.py`.

## Implicação para o Marketing

O módulo precisa de **novas permissões**, seguindo a mesma convenção:

```
marketing.read
marketing.content.write
marketing.publish
marketing.ads.read
marketing.ads.manage
marketing.budget.approve   # sensível: autoriza gasto
marketing.accounts.connect
```

E de um **novo ator**: o token OAuth de plataforma (Meta/Google), que é
credencial de máquina, não de usuário — deve ser criptografado em repouso e
nunca exposto ao frontend. Ver
[marketing/ARCHITECTURE.md](../marketing/ARCHITECTURE.md).
