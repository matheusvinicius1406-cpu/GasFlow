#!/usr/bin/env bash
# =====================================================================
# GasFlow Home Server — keep-alive do WSL2 + supervisao da stack (P09.5/P09.9)
#
# Instalado em /usr/local/sbin/gasflow-keepalive.sh e executado por
#   wsl.exe -d GasFlow-HS -u root -e /usr/local/sbin/gasflow-keepalive.sh
# a partir da tarefa agendada 'GasFlow Home Server'.
#
# Responsabilidades (unico dono da recuperacao):
#   - manter a sessao WSL viva enquanto o processo existir;
#   - detectar containers ausentes/parados/unhealthy;
#   - uma unica tentativa de convergencia (`up -d`), com cooldown;
#   - publicar um heartbeat observavel para o health check, para que
#     "tarefa Running" nunca seja confundido com "keep-alive vivo".
#
# O health check NAO recupera (`--no-recover`): ele apenas observa.
# =====================================================================
set -uo pipefail

STACK_UNIT="${GASFLOW_STACK_UNIT:-gasflow-lab-stack.service}"
CHECK_INTERVAL="${GASFLOW_KEEPALIVE_INTERVAL:-60}"
COOLDOWN="${GASFLOW_KEEPALIVE_COOLDOWN:-600}"
STATE_DIR="${GASFLOW_KEEPALIVE_STATE:-/var/lib/gasflow-keepalive}"
LOCK_FILE="/run/gasflow-keepalive.lock"
PID_FILE="/run/gasflow-keepalive.pid"
LAST_RECOVERY="$STATE_DIR/last-recovery"
HEARTBEAT_FILE="$STATE_DIR/heartbeat"
STATUS_FILE="$STATE_DIR/last-status"
LOG_FILE="${GASFLOW_KEEPALIVE_LOG:-/var/log/gasflow-keepalive.log}"

# Containers que precisam existir e estar em execucao. Os que tem
# healthcheck no compose tambem precisam estar 'healthy'.
EXPECTED_CONTAINERS=(
  gasflow-hs-lab-postgres
  gasflow-hs-lab-redis
  gasflow-hs-lab-backend
  gasflow-hs-lab-frontend
  gasflow-hs-lab-whatsapp
  gasflow-hs-lab-caddy
)

log() {
  local msg
  msg="$(printf '[gasflow-keepalive] %s %s' "$(date -Is)" "$*")"
  printf '%s\n' "$msg"
  printf '%s\n' "$msg" >> "$LOG_FILE" 2>/dev/null || true
}

mkdir -p "$STATE_DIR" 2>/dev/null || true

# Heartbeat: epoch + estado. O health recusa heartbeat mais antigo que
# 3x CHECK_INTERVAL. Se o processo morrer, o arquivo envelhece e denuncia.
heartbeat() { # <estado>
  printf '%s %s\n' "$(date +%s)" "$1" > "$HEARTBEAT_FILE" 2>/dev/null || true
}

# ── lock: nunca dois keep-alives ─────────────────────────────────────
exec 9>"$LOCK_FILE" 2>/dev/null || { log "ERRO: nao foi possivel abrir $LOCK_FILE"; exit 1; }
if ! flock -n 9; then
  log "outra sessao de keep-alive ja esta ativa — saindo sem duplicar (exit 0)"
  exit 0
fi
printf '%s\n' "$$" > "$PID_FILE" 2>/dev/null || true
trap 'log "sessao encerrada (pid=$$)"; heartbeat "stopped"' EXIT

log "sessao iniciada (pid=$$)"
heartbeat "starting"

# ── verificacao real da stack ────────────────────────────────────────
container_state() { # <nome> -> "status|health"
  timeout 20 docker inspect -f '{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$1" 2>/dev/null
}

stack_status() { # 0 = saudavel; imprime o primeiro problema encontrado
  if ! timeout 15 systemctl is-active --quiet docker; then
    echo "docker.service inativo"; return 1
  fi
  if ! timeout 20 docker info >/dev/null 2>&1; then
    echo "docker daemon sem resposta"; return 1
  fi
  local c st h
  for c in "${EXPECTED_CONTAINERS[@]}"; do
    st="$(container_state "$c")"
    if [[ -z "$st" ]]; then echo "$c ausente/timeout"; return 1; fi
    if [[ "${st%%|*}" != "running" ]]; then echo "$c ${st%%|*}"; return 1; fi
    h="${st##*|}"
    if [[ "$h" != "healthy" && "$h" != "none" ]]; then echo "$c health=$h"; return 1; fi
  done
  return 0
}

cooldown_ok() {
  [[ -f "$LAST_RECOVERY" ]] || return 0
  local last now
  last="$(cat "$LAST_RECOVERY" 2>/dev/null || echo 0)"
  [[ "$last" =~ ^[0-9]+$ ]] || return 0
  now="$(date +%s)"
  (( now - last >= COOLDOWN ))
}

# O unit e oneshot + RemainAfterExit: quando ele ja esta 'active' com
# containers mortos, `systemctl start` e no-op. Nesse caso a recuperacao
# precisa rodar o script de convergencia (`up -d`) diretamente.
stack_up() {
  local lock=/run/gasflow-stack-up.lock rc
  if timeout 15 systemctl is-active --quiet "$STACK_UNIT"; then
    GASFLOW_REPO_ROOT="${GASFLOW_REPO_ROOT:-/opt/gasflow}" \
      timeout 900 flock -w 600 "$lock" /usr/local/sbin/gasflow-start-lab-stack.sh
    rc=$?
  else
    timeout 900 systemctl start "$STACK_UNIT"
    rc=$?
  fi
  if (( rc == 124 )); then
    log "recuperacao excedeu 900s e foi interrompida"
  fi
  return "$rc"
}

recover() { # <motivo>
  local motivo="$1"
  if ! cooldown_ok; then
    log "degradada ($motivo) — recuperacao em cooldown, aguardando"
    heartbeat "degraded-cooldown"
    return 1
  fi
  date +%s > "$LAST_RECOVERY" 2>/dev/null || true
  log "degradada ($motivo) — reaplicando up -d"
  heartbeat "recovering"
  if stack_up; then
    log "recuperacao executada sem erro"
    return 0
  else
    log "AVISO: recuperacao falhou (ver journalctl -u $STACK_UNIT)"
    heartbeat "recovery-failed"
    return 1
  fi
}

# ── tentativa inicial (bloqueante) ──────────────────────────────────
if motivo="$(stack_status)"; then
  log "stack saudavel na entrada"
  heartbeat "healthy"
else
  recover "$motivo" || true
fi

# ── supervisao ──────────────────────────────────────────────────────
# Este laco e o que mantem a VM viva (junto com a sessao do wsl.exe).
while true; do
  sleep "$CHECK_INTERVAL"
  if motivo="$(stack_status)"; then
    printf '%s\n' "healthy" > "$STATUS_FILE" 2>/dev/null || true
    heartbeat "healthy"
    continue
  fi
  printf '%s\n' "$motivo" > "$STATUS_FILE" 2>/dev/null || true
  log "stack degradada: $motivo"
  heartbeat "degraded"
  recover "$motivo" || true
done
