#!/usr/bin/env bash
# M2.17 — auditoria runtime do Home Server LAB (somente leitura + start controlado)
#
# Uso:
#   bash deploy/home-server/m2-17-runtime-check.sh            # inventário
#   bash deploy/home-server/m2-17-runtime-check.sh --start    # sobe a pilha e valida
#
# Não remove volumes, não recria containers, não publica portas novas e não
# toca em projetos Docker alheios. A pilha do LAB só é iniciada; paradas são
# responsabilidade do operador.

set -u

START=0
[ "${1:-}" = "--start" ] && START=1

PROJECT=gasflow-m2-lab
COMPOSE=(docker compose -p "$PROJECT"
  -f docker-compose.prod.yml
  -f docker-compose.homeserver.yml
  -f docker-compose.homeserver.lab.yml
  -f docker-compose.homeserver.lab.tls.yml
  --env-file deploy/home-server/.env.lab)

sec() { printf '\n===== %s =====\n' "$1"; }

wait_healthy() { # container, timeout_s
  local c=$1 t=${2:-120} i=0
  while [ $i -lt "$t" ]; do
    st=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$c" 2>/dev/null || echo missing)
    [ "$st" = "healthy" ] || [ "$st" = "running" ] && { echo "$c=$st (${i}s)"; return 0; }
    sleep 3; i=$((i+3))
  done
  echo "$c=TIMEOUT(${t}s) last=$st"; return 1
}

wait_pg() {
  local t=${1:-600} i=0
  while [ $i -lt "$t" ]; do
    if docker exec gasflow-hs-lab-postgres pg_isready -U gasflow_lab -d gasflow_lab >/dev/null 2>&1; then
      echo "postgres=ready (${i}s)"; return 0
    fi
    sleep 5; i=$((i+5))
  done
  echo "postgres=NOT_READY(${t}s)"; return 1
}

sec "1. INVENTARIO DOCKER"
docker version --format 'engine={{.Server.Version}}' 2>/dev/null || echo "engine=DOWN"
echo "--- ps -a ---"
docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' | head -40
echo "--- compose projects ---"
docker compose ls -a 2>/dev/null | head -20
echo "--- volumes ---"
docker volume ls --format '{{.Name}}' | grep -Ei 'gasflow|grafana|prometheus|postgres|redis' || true
echo "--- volumes dangling ---"
docker volume ls -f dangling=true --format '{{.Name}}' || true
echo "--- networks ---"
docker network ls --format '{{.Name}}\t{{.Driver}}' | grep -Ei 'gasflow|m2' || true
echo "--- restart policies ---"
for c in $(docker ps -a --format '{{.Names}}' | grep '^gasflow-hs-lab-'); do
  printf '%s=%s\n' "$c" "$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$c")"
done

if [ "$START" = "1" ]; then
  sec "2. START CONTROLADO (postgres -> redis -> backend -> resto)"
  docker start gasflow-hs-lab-postgres gasflow-hs-lab-redis >/dev/null 2>&1 || true
  wait_pg 600 || { echo "ABORT: postgres nao subiu"; exit 2; }
  wait_healthy gasflow-hs-lab-redis 60
  docker start gasflow-hs-lab-backend >/dev/null 2>&1 || true
  wait_healthy gasflow-hs-lab-backend 240
  for c in gasflow-hs-lab-frontend gasflow-hs-lab-whatsapp gasflow-hs-lab-postgres-exporter \
           gasflow-hs-lab-node-exporter gasflow-hs-lab-prometheus gasflow-hs-lab-alertmanager \
           gasflow-hs-lab-grafana gasflow-hs-lab-caddy; do
    docker start "$c" >/dev/null 2>&1 || true
  done
  for c in gasflow-hs-lab-frontend gasflow-hs-lab-whatsapp gasflow-hs-lab-prometheus \
           gasflow-hs-lab-alertmanager gasflow-hs-lab-grafana gasflow-hs-lab-caddy; do
    wait_healthy "$c" 180
  done
fi

sec "3. ESTADO FINAL DOS CONTAINERS"
docker ps -a --filter "name=gasflow-hs-lab-" --format '{{.Names}}\t{{.Status}}'
echo "--- portas publicadas ---"
docker ps --filter "name=gasflow-hs-lab-" --format '{{.Names}}\t{{.Ports}}' | grep -v '\t$' || echo "(nenhuma)"

sec "4. POSTGRES"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select 'tables='||count(*) from information_schema.tables where table_schema='public';" 2>/dev/null || echo "pg=OFFLINE"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select 'alembic='||version_num from alembic_version;" 2>/dev/null || true
echo "--- databases ---"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d postgres -tAc \
  "select datname, pg_size_pretty(pg_database_size(datname)) from pg_database where datistemplate=false order by 1;" 2>/dev/null || true
echo "--- conexoes por base ---"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d postgres -tAc \
  "select datname, count(*) from pg_stat_activity where datname is not null group by 1 order by 1;" 2>/dev/null || true
echo "--- integridade rapida (constraints/tabelas) ---"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select 'constraints='||count(*) from pg_constraint;" 2>/dev/null || true
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select 'duplicidade_alembic='||count(*) from alembic_version;" 2>/dev/null || true

sec "5. BACKEND / HTTPS / API"
docker exec gasflow-hs-lab-backend alembic heads 2>/dev/null || echo "alembic=FAIL"
docker exec gasflow-hs-lab-backend alembic current 2>/dev/null || true
echo -n "health_direto="; docker exec gasflow-hs-lab-backend wget -qO- http://127.0.0.1:8000/health 2>/dev/null | head -c 200; echo
echo -n "https_root="; curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/ || echo FAIL
echo -n "https_health="; curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/health || echo FAIL
echo "--- headers HTTPS ---"
curl -skI https://127.0.0.1:8443/ 2>/dev/null | tr -d '\r' | grep -Ei '^(HTTP|strict-transport|x-frame|x-content|referrer|server)' || true
echo "--- frontend direto ---"
curl -s -o /dev/null -w 'frontend_8088=%{http_code}\n' http://127.0.0.1:8088/ || echo FAIL
echo "--- websocket upgrade (handshake via caddy) ---"
curl -sk -o /dev/null -w 'ws_status=%{http_code}\n' \
  -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
  "https://127.0.0.1:8443/ws" || echo "ws=FAIL"

sec "6. CADDY / NGINX — USUARIOS E PERMISSOES"
echo "--- caddy: id e processos ---"
docker exec gasflow-hs-lab-caddy sh -c 'id; ps -o user,pid,ppid,args -e | head -10' 2>/dev/null || echo "caddy=OFFLINE"
echo "--- caddy: capabilities do processo 1 ---"
docker exec gasflow-hs-lab-caddy sh -c 'grep -E "Cap(Eff|Prm|Bnd)" /proc/1/status' 2>/dev/null || true
echo "--- caddy: dono de /data e /config ---"
docker exec gasflow-hs-lab-caddy sh -c 'ls -ld /data /config /data/caddy /data/caddy/certificates 2>/dev/null' 2>/dev/null || true
echo "--- nginx (frontend): master/workers ---"
docker exec gasflow-hs-lab-frontend sh -c 'ps -o user,pid,ppid,args -e | head -8' 2>/dev/null || echo "frontend=OFFLINE"
docker exec gasflow-hs-lab-frontend sh -c 'ls -ld /var/cache/nginx /var/run 2>/dev/null' 2>/dev/null || true
echo "--- security_opt / cap_add efetivos ---"
for c in gasflow-hs-lab-caddy gasflow-hs-lab-frontend; do
  echo "$c: $(docker inspect -f 'secopt={{.HostConfig.SecurityOpt}} capadd={{.HostConfig.CapAdd}} user={{.Config.User}} read_only={{.HostConfig.ReadonlyRootfs}}' $c 2>/dev/null)"
done

sec "7. MONITORAMENTO"
echo -n "prometheus_ready="; curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9090/-/ready 2>/dev/null || echo "no-host-port"
docker exec gasflow-hs-lab-prometheus wget -qO- http://127.0.0.1:9090/api/v1/targets 2>/dev/null \
  | tr ',' '\n' | grep -E '"health"|"job"' | paste - - 2>/dev/null | head -20 || echo "prom=OFFLINE"
echo "--- alertmanager ---"
docker exec gasflow-hs-lab-prometheus wget -qO- http://alertmanager:9093/-/ready 2>/dev/null || echo "am=unreachable"
echo "--- grafana health ---"
docker exec gasflow-hs-lab-grafana wget -qO- http://127.0.0.1:3000/api/health 2>/dev/null || echo "grafana=OFFLINE"
echo "--- grafana datasources (admin) ---"
docker exec gasflow-hs-lab-grafana sh -c \
  'wget -qO- --header="Authorization: Basic $(printf "%s" "admin:${GF_SECURITY_ADMIN_PASSWORD}" | base64)" http://127.0.0.1:3000/api/datasources 2>/dev/null' \
  | head -c 600; echo
echo "--- grafana dashboards provisionados (arquivos) ---"
docker exec gasflow-hs-lab-grafana sh -c 'ls -l /etc/grafana/provisioning/dashboards /var/lib/grafana/dashboards 2>/dev/null' || true
echo "--- grafana volume / sqlite ---"
docker inspect -f '{{range .Mounts}}{{.Type}} {{.Name}} -> {{.Destination}}{{"\n"}}{{end}}' gasflow-hs-lab-grafana 2>/dev/null
docker exec gasflow-hs-lab-grafana sh -c 'ls -l /var/lib/grafana/grafana.db 2>/dev/null; du -sh /var/lib/grafana 2>/dev/null' || true

sec "8. WHATSAPP"
docker inspect -f 'status={{.State.Status}} health={{if .State.Health}}{{.State.Health.Status}}{{else}}n/a{{end}}' gasflow-hs-lab-whatsapp 2>/dev/null
docker logs --tail 15 gasflow-hs-lab-whatsapp 2>&1 | grep -Eiv 'token|secret|qr|password' | tail -10 || true

sec "9. BACKUP (artefatos existentes)"
docker exec gasflow-hs-lab-postgres sh -c 'ls -l /backups 2>/dev/null | tail -10' || true
docker volume ls --format '{{.Name}}' | grep -E 'backups' || true

sec "FIM"
