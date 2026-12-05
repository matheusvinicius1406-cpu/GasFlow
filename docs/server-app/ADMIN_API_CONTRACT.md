# `GET /api/admin/server/overview` — contrato implementado (F3.4)

Implementado no backend que atende o Home Server (`/srv/gasflow-native`, clone
do repositório `GasFlow`, branch `release/monorepo-home-server-cloudflare`,
HEAD `6f565b4`). O endpoint é **somente leitura**, exige ADMIN/SYSTEM pela
autorização existente (`require_admin`) e não expõe segredo, caminho interno
ou mensagem crua de exceção.

## Caminho

| Camada | Caminho |
|---|---|
| Cliente Electron | `/api/admin/server/overview` |
| nginx (frontend) | remove `/api` e encaminha |
| Backend | `/admin/server/overview` (também `/api/...` quando `FRONTEND_DIST` está ativo) |

## Autenticação

`Authorization: Bearer <token>` obtido em `POST /auth/login`. Sem token → 401;
token de usuário sem papel administrativo → 403. O Electron envia a credencial
somente nesta rota, a partir de `GASFLOW_SERVER_ADMIN_TOKEN` no processo
principal; o token nunca entra no preload, no renderer ou no arquivo de config.

## Resposta (exemplo real, resumido)

```jsonc
{
  "generated_at": "2026-11-28T17:21:46Z",
  "backend": { "status": "healthy", "version": "1.1.7", "uptime_seconds": 125.4, "source": "GET /health" },
  "services": [
    { "id": "gasflow-backend", "name": "Backend", "status": "healthy",
      "health": "up", "last_seen_at": "2026-11-28T17:21:46Z", "reason": null, "source": "prometheus/up" }
  ],
  "database": { "status": "healthy", "engine": "postgresql", "latency_ms": 2.0,
                "measured_at": "2026-11-28T17:21:46Z", "last_backup_at": null,
                "source": "SELECT 1", "reason": null },
  "backups": { "status": "unknown", "last_run_at": null, "last_result": null,
               "last_success_at": null, "destinations": [], "history": [],
               "source": "BACKUP_DIR/status.json",
               "reason": "Nenhum metadado de backup (status.json) encontrado no diretório monitorado." },
  "monitoring": {
    "cpu": { "percent": 9.4, "cores": 3, "measured_at": "2026-11-28T17:21:46Z",
             "source": "prometheus/node-exporter", "scope": "wsl2", "reason": null },
    "memory": { "total_bytes": 6214758400, "used_bytes": 1479397376,
                "available_bytes": 4735361024, "percent": 23.8,
                "measured_at": "2026-11-28T17:21:46Z",
                "source": "prometheus/node-exporter", "scope": "wsl2", "reason": null },
    "storage": { "volume": "/dev/sdd", "total_bytes": 1081101176832,
                 "used_bytes": 68665532416, "free_bytes": 1012435644416, "percent": 6.4,
                 "measured_at": "2026-11-28T17:21:46Z",
                 "source": "prometheus/node-exporter", "scope": "wsl2", "reason": null },
    "alerts": []
  },
  "network": {
    "local_ok": true, "local_reason": null,
    "caddy": { "status": "unknown", "reason": "A API administrativa do Caddy não é acessível pela rede interna do backend." },
    "tunnel": { "status": "unknown", "public_url": null, "last_check_at": null,
                "reason": "O cloudflared não expõe endpoint de métricas configurado neste stack." }
  },
  "whatsapp": { "status": "healthy", "last_seen_at": "2026-11-28T17:21:46Z",
                "detail": "Resultado do scrape do Prometheus.", "source": "prometheus/up" },
  "containers": { "available": false,
                  "reason": "O socket Docker não é exposto ao backend; o healthcheck por container não está disponível." },
  "logs": [], "settings": []
}
```

## Fontes reais e limites

| Bloco | Fonte | Observação |
|---|---|---|
| CPU / memória / disco | Prometheus → node-exporter | `scope: "wsl2"`: é a VM Linux do Home Server, **não** o Windows hospedeiro. |
| Serviços / WhatsApp | métrica `up` do Prometheus | Estado = resultado real do scrape; não é healthcheck de container. |
| Banco | `SELECT 1` no engine da aplicação | `latency_ms` medido no request. |
| Backups | `status.json` opcional em `BACKUP_DIR` | Sem metadado → `unknown` + motivo, sem inventar execução. |
| Rede local | chamada interna ao frontend | `local_ok` real. |
| Caddy | não acessível pela rede interna | `unknown` explícito, nunca “healthy” falso. |
| Túnel | cloudflared sem endpoint de métricas | `unknown` explícito. |
| Containers | socket Docker **não** exposto | `available: false` + motivo; nenhum proxy/mount do socket. |

Cada métrica carrega `source` e `measured_at`; valores ausentes ficam `null`
com `reason`. O endpoint nunca retorna 200 “vazio” fingindo saúde.

## Segurança

- `require_admin` (ADMIN/SYSTEM) antes de qualquer leitura.
- Sem métodos de escrita (POST/PUT/PATCH/DELETE → 405).
- Sem shell, sem interpolação de comando, sem Docker socket.
- Prometheus é consultado com timeout de 1,5 s; falha vira métrica ausente,
  nunca mensagem de exceção.
- Metadados de backup passam por allowlist (`_safe_text`): URL/DSN, senha,
  token e caminhos internos são descartados.
- `generated_at`, `measured_at` em UTC ISO 8601.

## Cache e desempenho

A coleta é feita a cada request com timeouts curtos (Prometheus 1,5 s, HTTP
interno 1 s, banco local). O Dashboard atualiza a cada 30 s. Não há cache
persistente nem série histórica armazenada pelo endpoint.

## Limitações conhecidas nesta fase

1. Backups reais existem no host (`/var/backups/gasflow-lab`), mas não são
   montados no container; o endpoint reporta `unknown` em vez de ler arquivos
   fora do escopo do backend.
2. O stack em execução foi construído em 2026‑11‑11 (imagem anterior ao HEAD
   `6f565b4`). O endpoint foi validado em um container isolado com o código
   atual sobre a mesma rede/banco/Prometheus do lab; **o stack em execução não
   foi substituído**.
3. Não há cAdvisor nem socket proxy; por isso `containers.available=false`.
