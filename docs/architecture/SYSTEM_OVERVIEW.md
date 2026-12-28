# Visão Geral da Arquitetura

O GasFlow é um **monorepo** com um núcleo de domínio em Python (FastAPI/DDD) e
quatro clientes que compartilham o mesmo contrato REST. O Home Server é a fonte
de verdade dos dados operacionais (PostgreSQL).

## Componentes

```mermaid
flowchart TB
    subgraph Clientes
        F["Painel Web<br/>React 19 + Vite"]
        D["Desktop Windows<br/>Electron 44"]
        M["Driver PRO<br/>React Native 0.76"]
    end

    subgraph Núcleo
        B["Backend<br/>FastAPI + DDD"]
        A["Agente<br/>(Node, impressão/etiquetas)"]
        W["Serviço WhatsApp<br/>(Node + Baileys)"]
    end

    subgraph Dados
        PG[("PostgreSQL<br/>fonte de verdade")]
        WDB[("SQLite<br/>(serviço WhatsApp)")]
    end

    subgraph Infra
        R["Relay de rastreio<br/>(Python)"]
        P["Prometheus/Grafana"]
        C["Caddy / Zrok (public:gasflow-server)"]
    end

    F -->|REST /api| B
    D -->|REST + subprocessos| B
    D --> A
    D --> W
    M -->|REST /api| B
    W -->|X-GasFlow-Key| B
    A -->|REST| B
    B --> PG
    W --> WDB
    B -->|telemetria| R
    B -->|/metrics| P
    C --> B
    C --> F
```

| Componente | Diretório | Responsabilidade | Estado |
|---|---|---|---|
| Backend | `backend/` | API REST, domínio, persistência, migrations | Operacional |
| Painel Web | `frontend/` | SPA de gestão (clientes, pedidos, financeiro, WhatsApp, admin) | Operacional |
| Desktop | `desktop/` | Container Electron do painel + backend embutido + agente + WhatsApp | Operacional (empacotado) |
| Driver PRO | `mobile/` | App Android do entregador, offline-first, auto-update de APK | Operacional |
| Serviço WhatsApp | `whatsapp/` | Conexão Baileys, CRM, campanhas, anti-ban | Operacional (canal não oficial) |
| Agente | `agent/` | Impressão RAW/etiquetas, detector de trabalhos | Operacional |
| Relay | `relay/` | Recebe telemetria de rastreio na nuvem | Existe; ver notas |
| IA | `backend/app/{domain,application,infrastructure}/ai` | Providers, tools, conversas | Operacional |

> **Correção de documentação:** o `README.md` descreve o `relay/` como
> "Go/Compose". O diretório contém `app/main.py`, `requirements.txt` e
> `tests/test_relay.py` — é **Python**. Corrigido aqui; o README raiz deve ser
> ajustado numa próxima passada.

## Camadas do backend (DDD)

```
backend/app/
├── domain/          # Entidades + interfaces de repositório (sem framework)
├── application/     # Casos de uso, orquestração, regras de aplicação
├── infrastructure/  # SQLAlchemy, adapters HTTP/IA/roteamento/impressão
├── presentation/    # Rotas FastAPI + schemas Pydantic
├── api/v1/          # Agregador de routers versionado
└── core/            # config, logging, segurança, rate limit, métricas
```

Os 17 domínios existentes: `client, order, order_item, product, inventory,
delivery, routing, financial, payment, purchase, coupon, reorder, tracking,
segmentation, automation, whatsapp, whatsapp_automation, ai, audio,
communication, events, security, settings`.

## Comunicação entre componentes

### Contratos principais

| Origem → Destino | Protocolo | Autenticação |
|---|---|---|
| Frontend → Backend | REST JSON (`/api`, `/api/v1`) | JWT Bearer |
| Driver PRO → Backend | REST JSON (`/driver/*`, `/api/v1/driver/*`) | JWT do entregador + refresh |
| Desktop → Backend embutido | HTTP em `127.0.0.1` | JWT (mesmo contrato) |
| WhatsApp → Backend | REST | Header `X-GasFlow-Key` (sem fallback JWT) |
| Backend → WhatsApp | REST | Bearer + chave de serviço |
| Agente → Backend | REST | Token de serviço |
| Backend → Relay | HTTPS | Configurável (ver `docs/home-server/`) |
| Prometheus → Backend | `GET /metrics` | Rede interna |

### Fluxo de uma entrega (resumo)

```mermaid
sequenceDiagram
    participant C as Cliente
    participant W as WhatsApp
    participant B as Backend
    participant P as Painel
    participant D as Driver PRO
    participant R as Relay

    C->>W: mensagem/pedido
    W->>B: POST (X-GasFlow-Key)
    B->>B: cria Order, baixa estoque
    P->>B: confirma/despacha
    B->>D: rota do dia
    D->>B: status + localização
    B->>R: telemetria
    P-->>C: rastreio público (/track/:token)
```

## Duplicação de montagem de rotas (achado P2)

`backend/app/main.py` monta **todos** os routers na raiz (linhas ~351–391) e
**também** inclui `api_v1_router` com prefixo `/api/v1` (linha 412). Em seguida
o mesmo conjunto é remontado sob `/api` (linha ~463). Isso mantém
compatibilidade com clientes antigos, mas amplia a superfície de API e exige
que todo novo endpoint seja pensado para três caminhos. Está registrado em
[Relatório A](../reports/A_AUDITORIA_GLOBAL.md); **não foi alterado** nesta
missão para não quebrar contratos.

## Princípios que o código já respeita

- Domínio sem imports de FastAPI/SQLAlchemy.
- Casos de uso recebem repositórios por injeção de dependência.
- Migrations versionadas (33 em `backend/migrations/versions`).
- Flags de feature para mudanças de risco (`DELIVERY_SMART_ROUTING_ENABLED`,
  `DELIVERY_SMART_DISPATCH_ENABLED`, `WA_ENGINE`, etc.).
- Multi-tenant por `tenant_id` com testes de isolamento.

## Princípios que precisam de reforço (P2/P3)

- Arquivos de apresentação muito grandes (`delivery_ops.py` ~57 KB,
  `finance.py` ~48 KB, `admin.py` ~41 KB) — ver [Relatório A](../reports/A_AUDITORIA_GLOBAL.md).
- Documentação histórica extensa e parcialmente contraditória convive com a
  documentação oficial criada agora; a curadoria deve continuar.
