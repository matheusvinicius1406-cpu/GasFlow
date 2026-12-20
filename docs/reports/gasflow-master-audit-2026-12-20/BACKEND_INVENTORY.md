# Inventário do Backend — 2026-12-20

Escopo: inspeção estática de `backend/app`, `backend/migrations`, `backend/tests` e `backend/app/main.py`; sem importar `app.main` (o módulo executa `init_db()` e seed no import). Contagens de rotas obtidas por AST/regex nos arquivos-fonte.

## 1. Estrutura e volume

- `backend/app`: **396 arquivos `.py`** (397 incluindo `__all__`/inicialização de pacote), arquitetura DDD em `domain`, `application`, `infrastructure`, `presentation`.
- Domínios em `backend/app/domain`: **24 pacotes** — `ai`, `audio`, `automation`, `client`, `communication`, `coupon`, `delivery`, `events`, `financial`, `inventory`, `order`, `order_item`, `payment`, `product`, `purchase`, `reorder`, `routing`, `security`, `segmentation`, `settings`, `tracking`, `whatsapp`, `whatsapp_automation`, `whatsapp_provider`; **94 arquivos `.py`**.
- Casos de uso em `backend/app/application`: **28 domínios de aplicação** (incluindo `ai`, `audio`, `automation`, `client`, `community`, `contacts`, `coupon`, `delivery`, `dispatch`, `financial`, `guardian`, `integrations`, `inventory`, `lgpd`, `order`, `printing`, `product`, `purchase`, `qr`, `reorder`, `reports`, `routing`, `security`, `segmentation`, `settings`, `tracking`, `whatsapp`, `whatsapp_automation`).
- Migrations: **40 revisões** em `backend/migrations/versions`, raiz única `12f8390d5be4`, **head único `a9d4e2f7c1b0`** (`a9d4e2f7c1b0_delivery_priority.py`). Todas as revisões alcançam o head; não há `down_revision` ausente. Três revisões de merge: `c3d4e5f6a7b8`, `d2_002`, `d2_005`.
- Banco: **81 tabelas SQLAlchemy** no código, todas criadas em migrations; não foi identificada tabela de modelo sem migração.

## 2. Superfície HTTP

- **47 arquivos de rota** em `backend/app/presentation/api` (47 instâncias de `APIRouter` concentradas em 46 arquivos; `backup_ops.py` define dois routers).
- **447 decorators de rota** observados (202 `GET`, 194 `POST`, 22 `PATCH`, 13 `PUT`, 16 `DELETE`; `websocket` não aparece no regex de decorators de router, mas há `/ws` no router de realtime).
- **44 `include_router` na raiz** (`backend/app/main.py:358-404`) + `realtime_ws_router` (`/ws`, `/realtime/stats`) + `api_v1_router`.
- O agregador `backend/app/api/v1/router.py` monta boa parte dos mesmos routers sob `/api/v1`; isso cria superfície duplicada de rotas (não endpoints distintos). Routers apenas versionados incluem `alerts_webhook`, `whatsapp/cloud_webhook`, `driver_v1` e `driver_relay`; routers apenas raiz incluem `public_tracking`, `guardian`, `server_overview`, `settings`, `segmentation`, `reorder`, `whatsapp/automation`, `driver_self` e `mobile_version`.
- Quando `FRONTEND_DIST` aponta para um build React (modo Desktop embutido), `backend/app/main.py:436-530` adiciona um espelho `/api` para um subconjunto manual de routers e um fallback SPA. Esse espelho **não inclui `public_tracking_router`** — ver `TECHNICAL_DEBT.md` e `FEATURE_GAPS.md`.

### Grupos de routers por prefixo
- Núcleo/auth: `/auth`, `/admin`, `/admin/server`, `/dashboard`, `/settings`, `/ops/guardian`, `/ops/backup`, `/ops/whatsapp/retention`, `/health`, `/ready`, descoberta em `/.well-known/gasflow-server.json`.
- Operação: `/clients`, `/crm`, `/orders`, `/products`, `/inventory`, `/delivery-drivers`, `/delivery`, `/dispatch`, `/driver`, `/api/driver`, `/internal/driver`, `/mobile`.
- Financeiro: `/finance`, `/payments`, `/reports`.
- Canais/automação: `/whatsapp`, `/whatsapp/contacts`, `/whatsapp/cloud-api`, `/automation`, `/automation/whatsapp`, `/communication`, `/integrations`, `/leads`, `/coupons`, `/segments`, `/reorder`, `/purchase-notes`.
- Públicos existentes: `/public/referral`, `/public/tracking`, `/webhooks/alerts`, `/payments/webhook/pix`, `/whatsapp/cloud-api/webhook`, `POST /leads`, `POST /demo-request`.
- Não existem routers públicos de catálogo, criação de pedido, acompanhamento de pedido de cliente ou atendimento.

## 3. Autenticação, autorização e multiempresa

- `POST /auth/login`, `/auth/refresh`, `/auth/logout`, `GET /auth/me`, troca de senha, desafios QR e endpoints administrativos em `backend/app/presentation/api/core/auth.py`.
- Login com bcrypt, rate limit por usuário/IP, resposta genérica para usuário inexistente, JWT de acesso HS256 de 15 min, refresh opaco de 48 bytes rotacionado e hash de sessão (`application/security/auth_service.py`, `operator_token.py`, `jwt_crypto.py`).
- RBAC em `backend/app/domain/security/models.py` e dependências em `presentation/dependencies.py`: `get_tenant_context`, `require_admin`, `require_role`, `require_permission`, credenciais de serviço com escopos.
- Produto é **single-company** por desenho, com tenant constante `COMPANY_TENANT_ID = "default"`; ainda assim existem tabelas/colunas `tenant_id` e testes de isolamento.
- **Bloqueio operacional conhecido:** `_resolve_company_membership()` (`auth_service.py:1467-1504`) falha fechado com `AMBIGUOUS_MEMBERSHIP` quando há 2+ memberships. O admin local possui memberships em `default` e em tenants adicionais de laboratório, e o login retorna 401 antes da emissão de sessão. Não foi alterado o banco nem repetidas tentativas de login nesta auditoria.
- Endpoints públicos de tracking usam token HMAC com expiração (máx. 24 h), epoch de revogação e `PUBLIC_TRACKING_SECRET` dedicado (`application/tracking/public_tracking.py`).

## 4. IA e orçamento zero

- Defaults seguros em `backend/app/core/config.py`: `AI_ZERO_COST_ONLY` padrão `true`, `AI_ALLOW_PAID_MODELS` padrão `false`, `AI_PROVIDER` padrão `multi`, provedores pagos desabilitados por padrão, limites globais/usuário/RPM/concorrência.
- `build_openrouter_provider()` e `build_multi_provider()` recusam executar se os flags de custo estiverem inseguros; `ModelCatalog` exige preço zero e fail-closed; `CostGuard`/`ProviderRouter` não fazem fallback pago.
- **Ponto de atenção:** o caminho direto `get_llm_provider()` para `AI_PROVIDER=openai` ou `hf` (`application/ai/provider_factory.py:436-474`) e `get_renamer_provider()` para `hf` (`:477-511`) não aplicam os mesmos guards de custo zero. O ambiente local está em `multi` com flags seguras, mas a defesa precisa fechar esses caminhos antes de qualquer mudança de configuração.

## 5. Testes e contratos

- `backend/tests`: **186 arquivos `test_*.py`** + suporte (`conftest.py`, `integrity_audit.py`, `service_credentials_helper.py`, `__init__.py`) = 190 `.py`.
- `conftest.py` isola SQLite em arquivo temporário, remove variáveis operacionais de ambiente, zera credenciais de IA e reseta rate limiter entre testes.
- Cobertura estática relevante: autenticação/negativos/permissões/tenant, tracking público, referral/signup, leads, webhooks, mobile version, migrations, WhatsApp, drivers, caixa e `test_app_integrity.py`.
- CI backend (`ci.yml`) roda `ruff check app tests`, `mypy app`, `vulture app --min-confidence 80`, `pytest tests/ -q` e job PostgreSQL com `alembic upgrade head` repetido.
