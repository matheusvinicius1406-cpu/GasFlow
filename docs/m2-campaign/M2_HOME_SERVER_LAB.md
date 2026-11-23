# M2 — Home Server: validação do perfil LAB isolado

Data: 11/11/2026
Worktree: `GasFlow-m2-global` (branch `campaign/m2-global-50pct`)
Base: `599e2d3`

## 1. Objetivo

Provar que a pilha do Home Server **resolve e é executável** sem tocar em
nenhum serviço real do host, antes de qualquer autorização para subir
containers. O critério de marco do Home Server exige execução comprovada; aqui
entregamos a parte que **não** depende de autorização externa.

## 2. Ambiente encontrado

| Item | Estado |
|---|---|
| Docker Desktop (daemon) | **parado** — `docker info` não retorna; nenhum container do host foi tocado |
| `.env.lab` (segredos) | ausente na worktree (de propósito: não versionado/contém segredos) |
| `.env.lab.example` | presente — usado para a validação de configuração |
| Porta 80 do host | não disputada (nenhuma publicação em `0.0.0.0`) |
| Containers existentes | não listados (daemon indisponível); nenhum comando de remoção executado |

O daemon estar parado é uma **restrição**, não um erro: subir o Docker Desktop
religaria serviços alheios da máquina, o que a campanha proíbe.

## 3. Comando de validação (executado)

```bash
docker compose \
  -p gasflow-m2-lab \
  -f docker-compose.prod.yml \
  -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml \
  --env-file deploy/home-server/.env.lab.example \
  config -q
```

Resultado: **exit 0** (configuração válida, sem avisos de interpolação).

Config resolvido salvo em
`%TEMP%\opencode\gasflow-m2-campaign\27_lab_compose_resolved.yml`
(7.989 bytes).

## 4. Evidências do config resolvido

### Serviços ativos (5)

| Serviço | Container | `restart` |
|---|---|---|
| backend | `gasflow-hs-lab-backend` | `'no'` |
| frontend | `gasflow-hs-lab-frontend` | `'no'` |
| postgres | `gasflow-hs-lab-postgres` | `'no'` |
| redis | `gasflow-hs-lab-redis` | `'no'` |
| whatsapp | `gasflow-hs-lab-whatsapp` | `'no'` |

`prometheus`, `alertmanager` e `grafana` existem no overlay (`docker-compose.homeserver.yml`)
mas sob `profiles: ["observability"]` — **não** entram no `up` padrão e não
aparecem no config resolvido.

### Isolamento

| Recurso | Nome resolvido | Colide com produção? |
|---|---|---|
| projeto Compose | `gasflow-m2-lab` | não |
| rede | `gasflow-m2-lab_internal` (bridge) | não |
| volume `postgres_data` | `gasflow-m2-lab_postgres_data` | não |
| volume `redis_data` | `gasflow-m2-lab_redis_data` | não |
| volumen `whatsapp_*` | `gasflow-m2-lab_whatsapp_*` | não |
| container names | prefixo `gasflow-hs-lab-` | não |

### Superfície de rede

- **Única porta publicada**: `127.0.0.1:8088 → frontend:80` (loopback).
- `!override` em `ports` garante que a lista herdada de `docker-compose.prod.yml`
  (`${FRONTEND_PORT:-80}:80`) é **substituída**, não somada — logo, nenhuma
  porta `:80` do host é aberta.
- Nenhum outro serviço publica porta.
- `cloudflared` **não** está presente (perfil `tunnel` não ativado).

### Fail-closed do laboratório

- `backend.command`: `alembic upgrade head && uvicorn ... --workers 1`
  — a migração roda no banco descartável `gasflow_lab`, com `DATABASE_URL`
  **fixada** no overlay para impedir que uma variável herdada aponte para banco
  externo/SQLite.
- `whatsapp`: `WA_SEND_MODE=dry-run`, `WA_BROADCAST_ENABLED=false`,
  `WA_CRITICAL_WEBHOOK_URL=` — nenhuma mensagem externa é possível.
- `restart: "no"` em todos os serviços: um teste não deixa loop de restart.

## 5. Limites explícitos (o que NÃO foi provado)

- **Nenhum container foi iniciado.** Sem daemon, `up -d` não roda; portanto
  *healthcheck*, tempo de subida, `/health` e login real **não** foram
  exercitados nesta rodada.
- **Não há `.env.lab`** com segredos reais na worktree. A validação usa os
  valores fictícios de `.env.lab.example`.
- **Não há migração aplicada em PostgreSQL** nesta rodada. O `alembic upgrade head`
  foi validado em SQLite descartável (ver relatório B16: head único `d2_002`,
  77 tabelas).

## 6. Passo a passo para quando houver autorização

```powershell
cd <worktree>
Copy-Item deploy/home-server/.env.lab.example deploy/home-server/.env.lab
# editar .env.lab: POSTGRES_PASSWORD, ADMIN_PASSWORD e TUNNEL_TOKEN (só se for expor)

docker compose -p gasflow-m2-lab `
  -f docker-compose.prod.yml `
  -f docker-compose.homeserver.yml `
  -f docker-compose.homeserver.lab.yml `
  --env-file deploy/home-server/.env.lab up -d

# verificar isolamento antes do smoke test
docker compose -p gasflow-m2-lab ps
docker port gasflow-hs-lab-frontend      # esperado: 127.0.0.1:8088
```

Rollback (nunca `prune`, nunca `down` de projeto alheio):

```powershell
docker compose -p gasflow-m2-lab `
  -f docker-compose.prod.yml `
  -f docker-compose.homeserver.yml `
  -f docker-compose.homeserver.lab.yml `
  --env-file deploy/home-server/.env.lab down
```

Os volumes `gasflow-m2-lab_*` **permanecem** (o `down` sem `-v` não apaga
dados). Remoção definitiva é decisão manual e fora do escopo da campanha.

## 7. Classificação do marco

| Critério | Estado |
|---|---|
| Configuração válida e isolada | ✅ comprovado (`config -q` exit 0) |
| Subida real e healthcheck | ❌ não executado (Docker parado) |
| Migração em PostgreSQL | ❌ não executado |

Estado honesto do marco de Home Server da campanha M2: **PARCIAL**, limitado
por dependência externa (daemon Docker / autorização de execução).
