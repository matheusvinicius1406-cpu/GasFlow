# Infraestrutura e Docker

## Imagens e orquestração

| Arquivo | Uso |
|---|---|
| `docker-compose.yml` | desenvolvimento local |
| `docker-compose.prod.yml` | produção (Home Server) |
| `docker-compose.homeserver*.yml` | variantes LAN/lab/TLS/túnel |
| `docker-compose.osrm.yml` | OSRM para roteamento real |
| `docker-compose.e2e.yml` | stack completa para Playwright |
| `backend/Dockerfile`, `frontend/Dockerfile`, `whatsapp`, `relay` | imagens por serviço |

Imagens publicadas no GHCR pelo workflow `build-push.yml`.

## Topologia de produção

```mermaid
flowchart TB
    INET((Internet)) --> ZR[Zrok public:gasflow-server]
    ZR --> CAD[Caddy :443]
    CAD --> FE[frontend]
    CAD --> BE[backend :8000]
    BE --> PG[(postgres)]
    BE --> RD[(redis)]
    BE --> WA[whatsapp]
    PROM[prometheus] --> BE
    GRAF[grafana] --> PROM
    AM[alertmanager] --> BE
```

## Volumes e persistência

| Dado | Onde |
|---|---|
| PostgreSQL | volume nomeado; backup em `deploy/home-server/backup-ssd.sh` |
| Uploads/comprovantes | volume do backend |
| Sessão WhatsApp (Baileys) | `whatsapp/data` (fora do Git) |
| Configurações locais | `.env` / `.env.homeserver` (fora do Git) |

## Variáveis de ambiente

Referência: [`.env.example`](../../.env.example),
[`.env.production.example`](../../.env.production.example),
`backend/.env.example`, `whatsapp/.env.example`,
`deploy/home-server/.env.lab.example`.

Grupos: banco, backend/auth, CORS, rate limit, WhatsApp, IA (`HF_TOKEN` /
chaves de provider), roteamento (`ROUTING_PROVIDER`, `OSRM_BASE_URL`),
observabilidade, flags de feature.

## CI/CD

| Workflow | Função |
|---|---|
| `ci.yml` | lint, typecheck, testes backend/frontend/whatsapp/desktop, Trivy |
| `build-push.yml` | build e push de imagens |
| `e2e.yml` | Playwright sobre stack Docker |
| `release.yml` | instalador desktop + Release |
| `mobile-ci.yml` | build/test do app |
| `mobile-release.yml` | APK na Release |

## Recomendações (P2/P3)

1. Consolidar os 10 composes em base + overlays.
2. Fixar versões de imagens base (digest) para builds reproduzíveis.
3. Documentar qual compose é o oficial de cada ambiente (hoje o README aponta
   `docker-compose.yml` e `prod.yml`; os demais são operacionais).
