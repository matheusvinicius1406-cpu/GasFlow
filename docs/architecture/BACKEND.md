# Arquitetura do Backend

**Stack:** Python 3.12+, FastAPI, SQLAlchemy 2.1.4, Pydantic, Alembic,
PostgreSQL (produção) / SQLite (dev e Desktop), PyInstaller (executável
embutido no Desktop).

## Estrutura

```
backend/
├── app/
│   ├── domain/            # Entidades e interfaces (23 pacotes)
│   ├── application/       # Casos de uso (28 pacotes)
│   ├── infrastructure/
│   │   ├── database/      # engine, session, init_db (alembic upgrade head)
│   │   ├── repositories/  # ~45 models/repos SQLAlchemy
│   │   ├── ai/            # providers openai/ollama/huggingface/mock/null
│   │   ├── routing/       # haversine, OSRM + circuit breaker
│   │   ├── whatsapp/      # adapter Baileys
│   │   ├── whatsapp_provider/  # Cloud API (graph.facebook.com)
│   │   ├── payment/, pdf/, printing/, geocoding/, realtime/, guardian/
│   ├── presentation/
│   │   ├── api/           # routers por domínio
│   │   └── schemas/       # Pydantic
│   ├── api/v1/router.py   # agregador versionado
│   ├── core/              # config, logging, rate_limit, metrics, security
│   └── main.py            # app factory, middlewares, lifespan, routers
├── migrations/            # Alembic (baseline + 32 incrementais)
├── tests/                 # 165 arquivos pytest
└── scripts/, docs/
```

## Fluxo de uma requisição

```mermaid
flowchart LR
    REQ[HTTP] --> MW[Middlewares<br/>Logging, SecurityHeaders,<br/>RateLimit, Metrics, CORS]
    MW --> ROUTER[Presentation / Router]
    ROUTER --> DEP[Dependência: auth + DB session]
    DEP --> UC[Application: Use Case]
    UC --> DOM[Domain: Entidade + Interface]
    UC --> REPO[Infrastructure: Repository]
    REPO --> DB[(PostgreSQL/SQLite)]
    UC --> PROV[Adapter externo: IA, WhatsApp, OSRM, PIX]
```

## Convenções observadas no código

- Rotas ficam em `presentation/api/<área>/<recurso>.py` e expõem `router`.
- Casos de uso são classes com `execute()`; repositórios entram no construtor.
- Entidades de domínio usam `@dataclass` e não conhecem ORM.
- Erros de negócio sobem como `HTTPException` na borda; validação de entrada
  fica em schemas Pydantic.
- `init_db` aplica `alembic upgrade head` no boot — o schema é 100% versionado.
- Feature flags via `app/core/config.py` (`env_flag`) com default seguro.

## Middlewares e transversalidade (`backend/app/main.py`)

| Middleware | Função |
|---|---|
| `LoggingMiddleware` | Log estruturado com request id |
| `SecurityHeadersMiddleware` | CSP/HSTS/X-Frame-Options etc. |
| `RateLimitMiddleware` | Memory ou Redis (`RATE_LIMIT_MODE`) |
| `MetricsMiddleware` | Contadores/histogramas Prometheus |
| `CORSMiddleware` | Origens de `CORS_ORIGINS` |

Jobs de boot (idempotentes, desligados em `TESTING`): snapshot diário de
estoque, purge LGPD de localizações (90 dias), executor de automações
(`AUTOMATION_POLL_SECONDS`, default `0`), listener de WebSocket em Redis.

## Superfície de API

O agregador `app/api/v1/router.py` registra ~40 routers. Principais grupos:
health/auth, clients, orders, products, inventory, finance/payments/reports,
delivery/driver/dispatch, whatsapp (accounts, gateway, cloud webhook, contacts,
automation), ai, audio, automation, operations, communication, printer,
settings, admin, coupons, public signup/tracking, leads, integrations, purchase
notes, mobile version. Detalhe em [API_CONTRACTS.md](API_CONTRACTS.md).

## Persistência

- Sessões criadas por request; `engine` compartilhado.
- Modelos SQLAlchemy usam `tenant_id` em tabelas de negócio.
- Idempotência: tabela/colunas dedicadas (`e5a7c9d1f3b6_idempotency_tenant_scope`).
- Concorrência de caixa tem teste próprio (`test_cash_concurrency*`).

## Pontos fortes

- Fronteira de domínio limpa; testes de unidade não sobem HTTP.
- Migrations incrementais e reversíveis; baseline documentado.
- Flags permitem desligar IA/roteamento/OSRM sem derrubar o serviço.

## Débitos técnicos (P2)

| Item | Evidência | Impacto |
|---|---|---|
| Routers montados 3× | `main.py` linhas 351–391, 412, 463 | Superfície duplicada, docs divergentes |
| Arquivos gigantes de apresentação | `delivery_ops.py` 57 KB, `whatsapp/gateway.py` 55 KB, `driver_api.py` 49 KB, `finance.py` 48 KB | Difícil revisar/testar |
| Duas camadas de apresentação | `presentation/api` e `api/v1` | Pode confundir novos devs |
| `init_db.py` com seeds extensos | 36 KB | Boot mais lento e acoplamento |

Nenhuma refatoração estrutural foi executada nesta missão: mover arquivos de
apresentação quebraria imports e contratos sem ganho imediato comprovado.
