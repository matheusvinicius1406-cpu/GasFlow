#!/usr/bin/env bash
# =====================================================================
# GasFlow Home Server — aplica a troca de IPv4 sem recriar a stack
#
# Uso normal: chamado pelo timer `gasflow-lan-ip-refresh.timer` a cada
# 2 minutos, e à mão depois de trocar de Wi-Fi ou de o DHCP entregar um
# endereço novo.
#
# O que faz:
#   1. detecta o IPv4 atual (detect-lan-ip.sh);
#   2. atualiza `GASFLOW_LAN_IP`/`GASFLOW_LAN_ENDPOINTS` no `.env.lab`;
#   3. se o IP NÃO mudou, sai sem tocar em container algum;
#   4. se mudou, recria APENAS `backend` e `caddy` (`--no-deps --no-build`)
#      e espera o healthcheck;
#   5. confere que a descoberta anuncia o IP novo e que o `server_id`
#      continua o mesmo (identidade e fingerprint preservados).
#
# Nunca remove volume, nunca recria banco, nunca faz `down`.
# =====================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Instalado em /usr/local/sbin, a raiz não vem do caminho do script: usa a
# variável da unit, depois o symlink documentado, depois o próprio script.
if [[ -n "${GASFLOW_REPO_ROOT:-}" && -f "${GASFLOW_REPO_ROOT}/docker-compose.prod.yml" ]]; then
  REPO_ROOT="$GASFLOW_REPO_ROOT"
elif [[ -f /opt/gasflow/docker-compose.prod.yml ]]; then
  REPO_ROOT=/opt/gasflow
else
  REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
fi
ENV_FILE="${GASFLOW_ENV_FILE:-$REPO_ROOT/deploy/home-server/.env.lab}"
PROJECT="${GASFLOW_PROJECT:-gasflow-hs-lab}"
PORT="${GASFLOW_LAN_PORT:-8090}"
LOCK_FILE="${GASFLOW_LAN_LOCK:-/run/gasflow-lan-ip.lock}"
STATE_DIR="${GASFLOW_LAN_STATE:-/var/lib/gasflow-lan}"
LAST_IP_FILE="$STATE_DIR/last-ip"
LOG_FILE="${GASFLOW_LAN_LOG:-/var/log/gasflow-lan-ip.log}"
TIMEOUT="${GASFLOW_LAN_APPLY_TIMEOUT:-300}"

COMPOSE_FILES=(
  "$REPO_ROOT/docker-compose.prod.yml"
  "$REPO_ROOT/docker-compose.homeserver.yml"
  "$REPO_ROOT/docker-compose.homeserver.lab.yml"
  "$REPO_ROOT/docker-compose.homeserver.lan.yml"
)

log() {
  local msg
  msg="$(printf '[gasflow-lan-ip] %s %s' "$(date -Is)" "$*")"
  printf '%s\n' "$msg"
  printf '%s\n' "$msg" >>"$LOG_FILE" 2>/dev/null || true
}

mkdir -p "$STATE_DIR" 2>/dev/null || true

command -v flock >/dev/null 2>&1 && {
  exec 9>"$LOCK_FILE" 2>/dev/null || true
  flock -n 9 || { log "outra execução em andamento — saindo"; exit 0; }
}

[[ -f "$ENV_FILE" ]] || { log "ERRO: $ENV_FILE ausente"; exit 2; }

# Repositório (detect-lan-ip.sh) ou instalação (/usr/local/sbin/gasflow-*).
resolve_helper() {
  local name="$1" found
  for found in "$SCRIPT_DIR/$name" "/usr/local/sbin/gasflow-${name%.sh}.sh"; do
    [[ -f "$found" ]] && { printf '%s\n' "$found"; return 0; }
  done
  return 1
}
DETECT_SCRIPT="$(resolve_helper detect-lan-ip.sh || true)"
UPDATE_SCRIPT="$(resolve_helper update-lan-config.sh || true)"
[[ -n "$DETECT_SCRIPT" && -n "$UPDATE_SCRIPT" ]] || {
  log "ERRO: helpers de detecção não encontrados"
  exit 2
}

detected="$("$DETECT_SCRIPT" --explain 2>/dev/null)" || {
  log "AVISO: não detectei IPv4 de LAN; mantenho o valor atual do .env.lab"
  exit 0
}
[[ -n "$detected" ]] || { log "AVISO: detecção vazia; mantendo valor atual"; exit 0; }

IFS=$'\t' read -r ip interface description source <<<"$detected"
[[ -n "$ip" ]] || { log "AVISO: IP vazio; mantendo valor atual"; exit 0; }

log "IPv4 detectado: $ip ($interface — $source)"

previous="$(grep -E '^GASFLOW_LAN_IP=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\r')"

result="$("$UPDATE_SCRIPT" --env-file "$ENV_FILE" --ip "$ip" --port "$PORT" 2>&1)" || {
  log "ERRO: falha ao atualizar $ENV_FILE: $result"
  exit 3
}

if [[ "$result" != *"changed=yes"* ]]; then
  printf '%s\n' "$ip" >"$LAST_IP_FILE" 2>/dev/null || true
  log "sem mudança (IP atual $ip) — nenhum container recriado"
  exit 0
fi

log "IP mudou: ${previous:-desconhecido} -> $ip; recriando apenas backend e caddy"

compose() {
  timeout "$TIMEOUT" docker compose \
    -p "$PROJECT" \
    -f "${COMPOSE_FILES[0]}" \
    -f "${COMPOSE_FILES[1]}" \
    -f "${COMPOSE_FILES[2]}" \
    -f "${COMPOSE_FILES[3]}" \
    --env-file "$ENV_FILE" "$@"
}

if ! out="$(compose up -d --no-deps --no-build backend caddy 2>&1)"; then
  log "ERRO: compose up falhou: $out"
  exit 4
fi

# Espera o backend responder no endereço novo (porta publicada só no IP).
healthy=0
for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 "http://$ip:$PORT/health" >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 2
done
if (( healthy == 0 )); then
  log "ERRO: backend não respondeu em http://$ip:$PORT/health após recriação"
  exit 5
fi

document="$(curl -fsS --max-time 5 "http://$ip:$PORT/.well-known/gasflow-server.json" 2>/dev/null || true)"
if [[ "$document" != *"http://$ip:$PORT"* ]]; then
  log "ERRO: a descoberta não anuncia http://$ip:$PORT"
  exit 6
fi

new_server_id="$(printf '%s' "$document" | sed -nE 's/.*"server_id"[[:space:]]*:[[:space:]]*"([^"]+)".*/\1/p')"
old_server_id="$(cat "$STATE_DIR/server-id" 2>/dev/null || true)"
if [[ -n "$old_server_id" && -n "$new_server_id" && "$old_server_id" != "$new_server_id" ]]; then
  log "ERRO: server_id mudou ($old_server_id -> $new_server_id)"
  exit 7
fi
[[ -n "$new_server_id" ]] && printf '%s\n' "$new_server_id" >"$STATE_DIR/server-id" 2>/dev/null || true

printf '%s\n' "$ip" >"$LAST_IP_FILE" 2>/dev/null || true
log "OK: descoberta anuncia $ip; server_id ${new_server_id:-?} preservado"
