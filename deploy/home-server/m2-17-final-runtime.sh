#!/usr/bin/env bash
# M2.17 - execucao consolidada no LAB: sobe a pilha, valida e produz backup.
# Nao remove volumes, nao recria servicos sem necessidade, nao imprime segredos.
set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 1
ENV_FILE="deploy/home-server/.env.lab"
CURL="curl -sk --http1.1"

sec() { printf '\n===== %s =====\n' "$1"; }
wait_state() { # container timeout
  local c=$1 t=${2:-240} i=0 st
  while [ $i -lt "$t" ]; do
    st=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$c" 2>/dev/null || echo missing)
    case "$st" in healthy|running) echo "$c=$st (${i}s)"; return 0;; esac
    sleep 5; i=$((i+5))
  done
  echo "$c=TIMEOUT(${t}s) last=$st"; return 1
}
wait_pg() {
  local t=${1:-900} i=0
  while [ $i -lt "$t" ]; do
    docker exec gasflow-hs-lab-postgres pg_isready -U gasflow_lab -d gasflow_lab >/dev/null 2>&1 \
      && { echo "postgres=ready (${i}s)"; return 0; }
    sleep 10; i=$((i+10))
  done
  echo "postgres=NOT_READY(${t}s)"; return 1
}

sec "0. MOTOR"
systemctl start docker 2>/dev/null || service docker start
docker version --format 'engine={{.Server.Version}}' || exit 2

sec "1. START"
docker start gasflow-hs-lab-postgres gasflow-hs-lab-redis >/dev/null 2>&1 || true
wait_pg 900 || { echo "ABORT: postgres nao subiu"; exit 3; }
wait_state gasflow-hs-lab-redis 90
docker start gasflow-hs-lab-backend >/dev/null 2>&1 || true
wait_state gasflow-hs-lab-backend 300
for c in gasflow-hs-lab-frontend gasflow-hs-lab-whatsapp gasflow-hs-lab-prometheus \
         gasflow-hs-lab-alertmanager gasflow-hs-lab-grafana gasflow-hs-lab-caddy \
         gasflow-hs-lab-postgres-exporter gasflow-hs-lab-node-exporter; do
  docker start "$c" >/dev/null 2>&1 || true
done
for c in gasflow-hs-lab-frontend gasflow-hs-lab-whatsapp gasflow-hs-lab-prometheus \
         gasflow-hs-lab-alertmanager gasflow-hs-lab-caddy; do
  wait_state "$c" 240
done
# Exporters nao tem healthcheck: basta estarem em execucao (sem eles o
# Prometheus mostra 2 targets up em vez de 4).
for c in gasflow-hs-lab-postgres-exporter gasflow-hs-lab-node-exporter; do
  st=$(docker inspect -f '{{.State.Status}}' "$c" 2>/dev/null || echo missing)
  echo "$c=$st"
done
# Grafana no HDD leva minutos (SQLite/migrations); start_period do healthcheck
# e 300s, entao a espera aqui precisa ser maior que a dos demais.
wait_state gasflow-hs-lab-grafana 480

sec "2. CONTAINERS"
docker ps -a --filter name=gasflow-hs-lab- --format '{{.Names}}\t{{.Status}}'

sec "3. BANCO"
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select 'tables='||count(*) from information_schema.tables where table_schema='public';" 2>/dev/null
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select 'alembic='||version_num from alembic_version;" 2>/dev/null
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select 'constraints='||count(*) from pg_constraint;" 2>/dev/null
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d postgres -tAc \
  "select datname||'|'||pg_size_pretty(pg_database_size(datname)) from pg_database where datistemplate=false order by 1;" 2>/dev/null
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d postgres -tAc \
  "select datname||'|conns='||count(*) from pg_stat_activity where datname is not null group by 1 order by 1;" 2>/dev/null
docker exec gasflow-hs-lab-backend alembic heads 2>/dev/null

sec "4. HTTPS"
echo -n "root="; $CURL -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/
echo -n "health="; $CURL -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/health
echo -n "frontend="; curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8088/
$CURL -I https://127.0.0.1:8443/ | tr -d '\r' | grep -Ei '^(HTTP|strict-transport|x-frame|x-content|referrer)'

sec "5. WEBSOCKET (handshake com token real, sem imprimir o token)"
ADMIN_PASSWORD="$(grep -E '^ADMIN_PASSWORD=' "$ENV_FILE" | cut -d= -f2-)"
TOKEN="$($CURL -X POST -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"$ADMIN_PASSWORD\"}" \
  https://127.0.0.1:8443/auth/login 2>/dev/null \
  | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d.get("access_token") or d.get("token") or "")' 2>/dev/null)"
if [ -n "${TOKEN:-}" ]; then
  echo -n "login=200 token_len=${#TOKEN} "
  WS=$($CURL --max-time 6 -o /dev/null -w '%{http_code}' \
    -H "Connection: Upgrade" -H "Upgrade: websocket" \
    -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
    "https://127.0.0.1:8443/ws?token=$TOKEN")
  echo "ws_handshake=$WS"
  echo -n "ws_sem_token="; $CURL --max-time 6 -o /dev/null -w '%{http_code}\n' \
    -H "Connection: Upgrade" -H "Upgrade: websocket" \
    -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
    "https://127.0.0.1:8443/ws"
else
  echo "login=FAIL (token vazio)"
fi

sec "6. PROMETHEUS"
docker exec gasflow-hs-lab-prometheus wget -qO- http://127.0.0.1:9090/api/v1/targets 2>/dev/null \
  | grep -o '"health":"up"' | wc -l | sed 's/^/targets_up=/'
docker exec gasflow-hs-lab-prometheus wget -qO- http://127.0.0.1:9090/api/v1/rules 2>/dev/null \
  | grep -o '"name":"[^"]*"' | head -8

sec "7. GRAFANA"
docker exec gasflow-hs-lab-grafana sh -c 'command -v wget || echo no-wget' 2>/dev/null
GRAFANA_PASSWORD="$(grep -E '^GRAFANA_ADMIN_PASSWORD=' "$ENV_FILE" | cut -d= -f2-)"
docker exec gasflow-hs-lab-grafana sh -c \
  "wget -qO- --header=\"Authorization: Basic \$(printf '%s' 'admin:$GRAFANA_PASSWORD' | base64)\" http://127.0.0.1:3000/api/health 2>&1" 2>/dev/null | head -c 300
echo
docker exec gasflow-hs-lab-grafana sh -c \
  "wget -qO- --header=\"Authorization: Basic \$(printf '%s' 'admin:$GRAFANA_PASSWORD' | base64)\" http://127.0.0.1:3000/api/datasources 2>&1" 2>/dev/null | head -c 400
echo
docker inspect -f '{{range .Mounts}}{{.Type}} {{.Name}} -> {{.Destination}}{{"\n"}}{{end}}' gasflow-hs-lab-grafana 2>/dev/null
docker exec gasflow-hs-lab-grafana sh -c 'ls -l /var/lib/grafana/grafana.db 2>/dev/null; du -sh /var/lib/grafana' 2>/dev/null

sec "8. CADDY (usuario e permissoes)"
docker exec gasflow-hs-lab-caddy sh -c 'id; ps -o user,pid,args -e | head -4' 2>/dev/null

sec "9. PROBE CADDY NAO-ROOT"
bash deploy/home-server/m2-17-caddy-nonroot-probe.sh; PROBE_RC=$?; echo "probe_exit=$PROBE_RC"

sec "10. BACKUP EXTERNO D:"
bash deploy/home-server/backup-external-d.sh; BACKUP_RC=$?; echo "backup_exit=$BACKUP_RC"

sec "11. RESTORE VERIFY (a partir da copia externa)"
RESTORE_RC=1
LATEST_DUMP="$(ls -1t /mnt/d/GasFlow-Backups/*/dump/gasflow_lab_*.dump 2>/dev/null | head -1 || true)"
if [ -n "$LATEST_DUMP" ]; then
  echo "dump_externo=$(basename "$LATEST_DUMP")"
  bash deploy/home-server/restore-verify-lab.sh "$LATEST_DUMP"; RESTORE_RC=$?; echo "restore_exit=$RESTORE_RC"
else
  echo "sem dump externo para restaurar"
fi

sec "12. ARTEFATOS"
ls -l /var/backups/gasflow-lab/daily 2>/dev/null | tail -5
du -sh /mnt/d/GasFlow-Backups 2>/dev/null

sec "FIM"
FAILS=0
[ "$PROBE_RC" = "0" ] || FAILS=$((FAILS+1))
[ "$BACKUP_RC" = "0" ] || FAILS=$((FAILS+1))
[ "$RESTORE_RC" = "0" ] || FAILS=$((FAILS+1))
echo "resumo: probe=$PROBE_RC backup=$BACKUP_RC restore=$RESTORE_RC falhas=$FAILS"
exit "$FAILS"
