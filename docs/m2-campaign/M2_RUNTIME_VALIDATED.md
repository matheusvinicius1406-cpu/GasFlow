# M2 — Runtime LAB validado de ponta a ponta (Home Server)

Data: 11/11/2026
Worktree: `GasFlow-m2-global` (branch `campaign/m2-global-50pct`)
Base: `599e2d3`

Este documento substitui a classificação **PARCIAL** de
`M2_HOME_SERVER_LAB.md` para os itens que dependiam de daemon Docker: nesta
rodada o runtime foi **efetivamente executado**, não apenas resolvido pelo
Compose.

## 1. Engine utilizada (sem duplicar a infraestrutura existente)

| Item | Valor |
|---|---|
| Docker Desktop | **não utilizado** — engine parado; nenhum container do host foi tocado |
| Engine usada | **Docker Engine 29.9.3** instalado na distro WSL2 `GasFlow-HS` (Ubuntu 24.04) |
| Compose | plugin **v5.7.1** |
| Init | `systemd=true` em `/etc/wsl.conf`; `docker.service` **enabled + active** |
| Storage driver | `overlayfs` (containerd snapshotter) |
| Containerd | `containerd.io 2.4.2` |

Instalação feita pelo repositório oficial da Docker
(`download.docker.com/linux/ubuntu`, suite `noble`), com chave GPG em
`/etc/apt/keyrings/docker.asc`. Log completo em
`/root/install.log` da distro (`EXIT=0`).

Validação do engine: `docker run --rm hello-world` → `RUN_RC=0`.

## 2. Projeto Compose isolado

```bash
cd "<worktree>"
docker compose -p gasflow-m2-lab \
  -f docker-compose.prod.yml \
  -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml \
  -f docker-compose.homeserver.lab.tls.yml \
  --env-file deploy/home-server/.env.lab up -d
```

> `.env.lab` foi gerado a partir de `.env.lab.example` com senhas sintéticas
> (`secrets.token_hex`), **não versionado** (`.gitignore` já cobre o arquivo).

### 2.1 Containers (todos healthy)

| Container | Imagem | Portas publicadas |
|---|---|---|
| `gasflow-hs-lab-postgres` | postgres:16-alpine | nenhuma |
| `gasflow-hs-lab-redis` | redis:7-alpine | nenhuma |
| `gasflow-hs-lab-backend` | gasflow-m2-lab-backend | nenhuma |
| `gasflow-hs-lab-frontend` | gasflow-m2-lab-frontend | `127.0.0.1:8088→80` |
| `gasflow-hs-lab-whatsapp` | gasflow-m2-lab-whatsapp | nenhuma |
| `gasflow-hs-lab-caddy` | caddy:2-alpine | `127.0.0.1:8443→443` |

`docker ps` → 6/6 com status `Up ... (healthy)`.

### 2.2 Isolamento

| Recurso | Nome |
|---|---|
| projeto Compose | `gasflow-m2-lab` |
| rede | `gasflow-m2-lab_internal` (bridge) |
| rede do túnel | `gasflow-m2-lab_edge` (internal, 172.30.0.0/24) |
| volumes | `gasflow-m2-lab_postgres_data`, `_redis_data`, `_backups_data`, `_gasflow_secrets`, `_caddy_data`, `_caddy_config`, `_whatsapp_*` |

Nenhum recurso de produção foi usado ou alterado. Nenhuma porta foi
publicada em `0.0.0.0`.

### 2.3 Consumo real (docker stats)

| Container | CPU | Memória / limite |
|---|---:|---|
| backend | 0,18% | 133,6 MiB / 768 MiB |
| frontend | 0,00% | 5 MiB / 128 MiB |
| postgres | 0,01% | 25,0 MiB / 640 MiB |
| redis | 1,08% | 7,2 MiB / 128 MiB |
| whatsapp | 1,69% | 78,2 MiB / 1 GiB |
| caddy | 0,00% | 10,7 MiB / 96 MiB |
| **total** | — | **~260 MiB** (orçamento core: 2,7 GB) |

## 3. Alembic e schema (B16 fechado em runtime)

```
alembic heads   → d2_002 (head)
alembic current → d2_002 (head) (mergepoint)
alembic_version (PostgreSQL) → d2_002
tabelas em gasflow_lab → 77
```

O backend sobe com `alembic upgrade head && uvicorn ...`; o healthcheck só
fica verde depois da migração, então **o boot comprova a topologia de head
único** (a migração de merge `d2_002` é a resolução de B16).

## 4. API real

| Checagem | Resultado |
|---|---|
| `GET /health` | **200** `{"status":"healthy","service":"gasflow-backend","uptime_seconds":...}` |
| frontend via nginx | **200** |
| `POST /auth/login` (admin do LAB) | **200**, `access_token` presente (len 375), `tenant_id=default` |
| `POST /auth/challenge/generate` sem token | **401** (fail-closed) |

## 5. Backup e restore (marco 6/7)

```
pg_dump -U gasflow_lab -d gasflow_lab -Fc        → /tmp/gasflow_lab.dump
tamanho  = 251.335 bytes
sha256   = 0aea0cfadc2c6278c0201744b71c4af1fb19fac307bab1017e458318fafe4f11
```

Restore em banco descartável `gasflow_restore_test`:

```
CREATE DATABASE / pg_restore  → OK
tabelas_origem  = 77
tabelas_restore = 77
alembic_restore = d2_002
```

O backup não foi aprovado só pela existência do arquivo: a restauração foi
executada e comparada.

**Limite honesto:** o dump foi gravado dentro do container/volume do LAB.
Ainda **não há destino off-host** nem agendamento — por isso o marco 6 do
painel permanece PARCIAL, e não concluído.

## 6. Reinício e persistência (marco 9)

```
docker restart gasflow-hs-lab-postgres gasflow-hs-lab-backend
→ backend_health_after_restart: healthy
→ health_code_after_restart: 200
→ tabelas_apos_restart: 77
```

Os volumes `gasflow-m2-lab_*` preservaram os dados: o restart não recriou o
cluster nem perdeu schema.

## 7. HTTPS local de laboratório (marco 8 — parte local)

Novo overlay `docker-compose.homeserver.lab.tls.yml` (adicionado nesta
campanha): Caddy publica **somente** `127.0.0.1:8443`, porque o overlay
`.lan.yml` exigiria `GASFLOW_LAN_IP` estável e colidiria os binds quando o IP
usado fosse o próprio loopback.

```
curl -k https://127.0.0.1:8443/           → 200
curl -k -I https://127.0.0.1:8443/        → HTTP/1.1 200 OK
headers: Strict-Transport-Security, X-Frame-Options, X-Content-Type-Options,
         Referrer-Policy, Server removido
POST https://127.0.0.1:8443/auth/login    → 200
```

Caddy emitiu certificados da CA interna (`local_certs`, custo zero):
`certificate obtained successfully identifier=127.0.0.1 issuer=local` e
`identifier=gasflow.home issuer=local`.

**Limite honesto:** o acesso por IP de LAN e a reserva DHCP continuam
pendentes (IP oscilou .152 → .156). O HTTPS foi validado em loopback, o que
prova TLS, proxy reverso e headers — não prova endereço permanente.

## 8. Testes executados nesta rodada

| Suíte | Comando | Resultado |
|---|---|---|
| Núcleo backend (B15/B16) | `pytest tests/test_p0_regression.py tests/test_security.py tests/test_sync_batch_auth.py tests/test_persistence_validation.py tests/test_roles_catalog_consistency.py -q` | **139 passed**, exit 0 (25m06s) |
| QR backend | `pytest tests/test_qr_challenge.py tests/test_qr_challenge_api.py -q` | **31 passed**, exit 0 (2m48s) |
| Mobile | `node --test "tests/**/*.test.ts"` | **182 passed**, 0 fail (8,2s) |

## 9. O que continua bloqueado (fora do escopo desta rodada)

| Bloqueio | Motivo |
|---|---|
| Backup off-host + agendamento | decisão/destino externo; script existe, retenção não |
| LAN permanente | reserva DHCP exige acesso ao roteador (não autorizado) |
| Cloudflare | sem conta/domínio/`TUNNEL_TOKEN` |
| E2E físico do Driver App | sem dispositivo Android/ADB nesta máquina |
| APK de homologação | toolchain Android não instalada |

## 10. Reprodução

```bash
# 1) engine (a distro precisa estar de pé)
wsl -d GasFlow-HS -u root -- systemctl status docker

# 2) env sintético (não versionado)
cp deploy/home-server/.env.lab.example deploy/home-server/.env.lab

# 3) stack core + TLS lab
docker compose -p gasflow-m2-lab \
  -f docker-compose.prod.yml -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml -f docker-compose.homeserver.lab.tls.yml \
  --env-file deploy/home-server/.env.lab up -d

# 4) verificação
docker compose -p gasflow-m2-lab ps
curl -sk https://127.0.0.1:8443/ -o /dev/null -w '%{http_code}\n'
docker exec gasflow-hs-lab-backend alembic current
```

Rollback seguro (não apaga volumes):

```bash
docker compose -p gasflow-m2-lab ... down
```
