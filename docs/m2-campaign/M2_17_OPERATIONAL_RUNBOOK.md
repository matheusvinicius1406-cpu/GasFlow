# M2.17 — Runbook operacional do Home Server (LAB validado)

**Ambiente de referência:** distro WSL2 `GasFlow-HS` (Ubuntu 24.04, systemd),
Docker Engine 29.9.3, projeto Compose `gasflow-m2-lab`.
**Worktree:** `GasFlow-m2-global` · branch `campaign/m2-global-50pct`.
**Escopo:** comandos executáveis no ambiente real; nada aqui usa credencial de
produção nem porta exposta fora do loopback.

> Convenção: os comandos assumem o diretório do worktree como CWD e o ambiente
> `deploy/home-server/.env.lab` (sintético, fora do Git).

---

## 0. Subir o motor Docker (Windows → WSL)

A pilha do LAB roda no Docker Engine da distro, **não** no Docker Desktop.

```powershell
wsl -d GasFlow-HS -u root -e sh -lc "systemctl start docker; docker version --format '{{.Server.Version}}'"
```

Se o daemon não responder, verificar:

```powershell
wsl -d GasFlow-HS -u root -e sh -lc "systemctl status docker --no-pager; journalctl -u docker -n 50 --no-pager"
```

> A distro WSL encerra quando não há processo interativo. Para um servidor de
> produção, mantenha o Docker Desktop/WSL configurado para iniciar com o
> Windows (`wsl --set-default` + tarefa de logon) — a pilha de produção usa
> `restart: unless-stopped`, então os containers voltam quando o daemon sobe.

## 1. Subir a pilha

```bash
docker compose -p gasflow-m2-lab \
  -f docker-compose.prod.yml \
  -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml \
  -f docker-compose.homeserver.lab.tls.yml \
  --env-file deploy/home-server/.env.lab up -d
```

Ordem efetiva imposta pelo Compose: `postgres`/`redis` (healthcheck) →
`backend` (healthcheck, roda `alembic upgrade head` no LAB) → `frontend` →
`caddy`. Observabilidade é opcional (`--profile observability`).

Subir **somente** o core (sem observabilidade) é o padrão do comando acima.

## 2. Verificar containers

```bash
docker ps -a --filter name=gasflow-hs-lab- \
  --format '{{.Names}}\t{{.Status}}\t{{.Ports}}'
```

Esperado: `Up ... (healthy)` em postgres, redis, backend, frontend, whatsapp,
prometheus, alertmanager, grafana, caddy. `restart: "no"` é intencional no
LAB (não volta sozinho após o daemon cair).

## 3. Verificar o banco

```bash
docker exec gasflow-hs-lab-postgres pg_isready -U gasflow_lab -d gasflow_lab
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select count(*) from information_schema.tables where table_schema='public';"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select version_num from alembic_version;"
docker exec gasflow-hs-lab-backend alembic heads
docker exec gasflow-hs-lab-backend alembic current
```

Esperado: `accepting connections`, 77 tabelas, `d2_002`, **uma única head**.

## 4. Verificar HTTPS e proxy

```bash
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/
curl -skI https://127.0.0.1:8443/ | grep -Ei '^(HTTP|strict-transport|x-frame|x-content)'
curl -s  -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8088/
docker exec gasflow-hs-lab-caddy caddy validate --config /etc/caddy/Caddyfile
```

WebSocket (handshake deve retornar 101 quando autenticado; 403/401 sem token):

```bash
curl -sk -o /dev/null -w '%{http_code}\n' \
  -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" \
  -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
  "https://127.0.0.1:8443/ws?token=<TOKEN>"
```

## 5. Verificar WhatsApp

```bash
docker inspect -f '{{.State.Health.Status}}' gasflow-hs-lab-whatsapp
docker exec gasflow-hs-lab-whatsapp wget -qO- http://127.0.0.1:3000/api/health
```

Nunca imprime QR/sessão nos logs; `WA_SEND_MODE=dry-run` no LAB.

## 6. Verificar monitoramento

```bash
docker exec gasflow-hs-lab-prometheus wget -qO- http://127.0.0.1:9090/api/v1/targets \
  | grep -o '"health":"up"' | wc -l
docker exec gasflow-hs-lab-grafana wget -qO- http://127.0.0.1:3000/api/health
```

Esperado: 4 targets `up` (backend, whatsapp, postgres, node) e Grafana
`database: ok`. A senha do Grafana vem de `GRAFANA_ADMIN_PASSWORD` no env.

## 7. Backup

### 7.1 Dump verificado no host (volume do LAB)

```bash
bash deploy/home-server/backup-lab.sh
```

Gera `pg_dump -Fc` + `.sha256` em `/var/backups/gasflow-lab/daily`, valida o
TOC e aplica retenção 7 diários / 4 semanais com guarda de hash.

### 7.2 Cópia externa no SSD `D:` (M2.17-B)

```bash
bash deploy/home-server/backup-external-d.sh --dry-run   # confere destino/espaço
bash deploy/home-server/backup-external-d.sh             # grava o bundle
```

Bundle em `/mnt/d/GasFlow-Backups/<timestamp>` com dump, configs, runbooks,
`MANIFEST.sha256` e marcador `OK`. `KEEP=0` por padrão: **nada é apagado**
sem política aprovada.

> O SSD `D:` tem mal contato físico. Se o script abortar com "D: não está
> montado" ou "hash não confere", **não repetir em loop**: registrar e
> continuar sem o SSD.

## 8. Restauração (teste isolado)

```bash
bash deploy/home-server/restore-verify-lab.sh /mnt/d/GasFlow-Backups/<ts>/dump/gasflow_lab_<ts>.dump
```

Restaura em banco descartável `gasflow_restore_verify_<ts>`, compara tabelas,
constraints e Alembic com a origem e **derruba o banco ao final**. Exit 0 só
quando tudo confere.

## 9. Recuperação após falha

1. `docker ps -a` — identificar o que caiu.
2. Postgres: `pg_isready`. Após desligamento sujo o cluster pode levar vários
   minutos no fsync; **não** recriar volume.
3. Backend: `docker logs --tail 100 gasflow-hs-lab-backend` e `/health`.
4. Caddy: `docker logs gasflow-hs-lab-caddy`; validar Caddyfile.
5. Restart específico (um serviço por vez):

```bash
docker restart gasflow-hs-lab-postgres      # só depois de pg_isready
docker restart gasflow-hs-lab-backend
docker restart gasflow-hs-lab-frontend gasflow-hs-lab-caddy
```

Nunca `docker compose down -v`, nunca `docker volume prune`.

## 10. Rede e IP

Estado medido em 12/11/2026: Wi-Fi, MAC `B0-7D-64-51-49-9C`,
`192.168.0.156/24`, gateway `192.168.0.1`, DHCP habilitado.
Procedimento de reserva DHCP e diagnóstico completo:
`docs/home-server/HOME_SERVER_NETWORK.md` §1.

```powershell
Get-NetIPAddress -InterfaceAlias "Wi-Fi" -AddressFamily IPv4 |
  Select-Object IPAddress,PrefixLength
Get-NetRoute -DestinationPrefix "0.0.0.0/0" | Select-Object NextHop
```

## 11. Atualizar a aplicação com segurança

1. Backup verificado (`backup-lab.sh` + `backup-external-d.sh`).
2. Conferir worktree/branch e que não há alteração alheia.
3. Build da imagem alterada: `docker compose ... build backend` (ou frontend).
4. Migração: revisar `alembic heads`/`history` e a migration proposta; em
   produção só pelo `pg_deploy_gate.py` (após backup verificado).
5. Recriar **apenas** o serviço: `docker compose ... up -d --no-deps backend`.
6. Validar `/health`, HTTPS 200, `alembic current`, targets Prometheus.

## 12. Evidências

- Auditoria runtime: `deploy/home-server/m2-17-runtime-check.sh`.
- Rodada consolidada (uma sessão WSL): `deploy/home-server/m2-17-run-all.sh`.
- Relatório da missão: `docs/m2-campaign/M2_17_FINAL_REPORT.md`.
- Testes automatizados: `backend/tests/test_order_status_patch.py`,
  `backend/tests/test_delivery_authorization.py`.

## 13. Grafana lento no boot (HDD)

Medido em 12/11/2026: com o SQLite em volume no disco lento, o Grafana levava
**minutos** para abrir `:3000` (o `HTTP Server Listen` só aparecia depois de
repetidas tentativas com `database is locked` nas migrations internas). O
healthcheck original (`start_period: 30s`) marcava o container como
`unhealthy` sem que houvesse falha real.

| Onde | Ajuste | Motivo |
|---|---|---|
| `docker-compose.homeserver.yml` | `start_period: 300s`, `timeout: 10s` | o boot real passa de minutos |
| `docker-compose.prod.yml` | `GF_DATABASE_WAL=true` | reduz contenção do SQLite |
| `docker-compose.prod.yml` | `GF_ANALYTICS_CHECK_FOR_UPDATES=false` e `..._PLUGIN_UPDATES=false` | sem internet o update check travava ~54 s o boot (medido no log) |

Depois de mudar `environment`, o container precisa ser **recriado** (não basta
`docker start`):

```bash
docker compose -p gasflow-m2-lab -f docker-compose.prod.yml \
  -f docker-compose.homeserver.yml -f docker-compose.homeserver.lab.yml \
  -f docker-compose.homeserver.lab.tls.yml --env-file deploy/home-server/.env.lab \
  --profile observability up -d --no-deps --force-recreate grafana
```

O volume `grafana_data` é preservado. Se ainda assim demorar, verifique
`docker logs gasflow-hs-lab-grafana` por `database is locked` e aguarde — não
recrie o volume.

## 14. Bancos de restauração residuais (limpeza NÃO executada)

Estado medido em 12/11/2026 (nenhuma conexão aberta):

| Banco | Tamanho | Origem |
|---|---:|---|
| `gasflow_restore_test` | 12 MB | teste de restauração do marco 7 (M2.16) |
| `gasflow_restore_verify_20261112_092728` | 13 MB | execução anterior do `restore-verify-lab.sh` que não chegou ao `trap cleanup` |

O `restore-verify-lab.sh` atual derruba o próprio banco no `trap EXIT`. Os dois
acima são sobras históricas. **Não foram removidos nesta missão** — exigem
autorização explícita, porque um deles é a evidência do marco 7.

Se autorizado, o comando (dentro do container, sem tocar em `gasflow_lab`):

```bash
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d postgres -c \
  "select datname, count(*) from pg_stat_activity where datname is not null group by 1;"
docker exec gasflow-hs-lab-postgres dropdb -U gasflow_lab --if-exists gasflow_restore_test
docker exec gasflow-hs-lab-postgres dropdb -U gasflow_lab --if-exists gasflow_restore_verify_20261112_092728
```

Antes de dropar, copie o registro de evidência (`tabelas/constraints/alembic`)
para o relatório da campanha.


