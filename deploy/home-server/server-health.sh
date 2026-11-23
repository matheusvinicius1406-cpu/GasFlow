#!/usr/bin/env bash
# =====================================================================
# GasFlow Home Server — health check real dos servicos (P09.5/P09.9)
#
# Instalado em /usr/local/sbin/gasflow-health.sh e chamado pela tarefa
# 'GasFlow Home Server Health' (Windows, a cada 5 min) via wsl.exe.
#
# Responde uma pergunta so: "o servidor esta realmente operacional?"
# Nao basta processo existir — usa o health check do proprio container e,
# onde nao existe healthcheck, faz uma prova funcional (pg_isready,
# redis-cli ping, curl no endpoint de saude).
#
# Saida: 0 saudavel | 2 recuperado nesta execucao | 3 ainda degradado
#        4 timeout/erro interno (o chamador tambem usa 4)
#
# Uso: gasflow-health.sh [--no-recover]
# =====================================================================
set -uo pipefail

STACK_UNIT="${GASFLOW_STACK_UNIT:-gasflow-lab-stack.service}"
KEEPALIVE_STATE="${GASFLOW_KEEPALIVE_STATE:-/var/lib/gasflow-keepalive}"
HEARTBEAT_FILE="$KEEPALIVE_STATE/heartbeat"
HEARTBEAT_MAX_AGE="${GASFLOW_HEARTBEAT_MAX_AGE:-180}"
LOG_FILE="${GASFLOW_HEALTH_LOG:-/var/log/gasflow-health.log}"
RECOVER=1
[[ "${1:-}" = "--no-recover" ]] && RECOVER=0

START_EPOCH="$(date +%s)"
FAILS=()

log() {
  local line
  line="$(printf '[gasflow-health] %s %s' "$(date -Is)" "$*")"
  printf '%s\n' "$line"
  printf '%s\n' "$line" >> "$LOG_FILE" 2>/dev/null || true
}
ok()   { printf 'OK    %s\n' "$1"; }
fail() { printf 'FALHA %s\n' "$1"; FAILS+=("$1"); }

finish() { # <mensagem> <exit>
  local dur=$(( $(date +%s) - START_EPOCH ))
  log "RESULTADO $1 | falhas=${#FAILS[@]} | duracao=${dur}s | exit=$2"
  printf 'RESULTADO %s\n' "$1"
  exit "$2"
}

log "inicio (no-recover=$((1-RECOVER)))"

# ── 1. systemd ───────────────────────────────────────────────────────
systemd_state="$(timeout 10 systemctl is-system-running 2>/dev/null || true)"
case "$systemd_state" in
  running|degraded) ok "systemd=$systemd_state" ;;
  *) fail "systemd=${systemd_state:-desconhecido}" ;;
esac

# ── 2. engine docker ─────────────────────────────────────────────────
if timeout 15 systemctl is-active --quiet docker && timeout 20 docker info >/dev/null 2>&1; then
  ok "docker=ativo"
else
  fail "docker=inativo"
fi

# ── 3. keep-alive vivo (heartbeat, nao apenas tarefa Running) ────────
if [[ -r "$HEARTBEAT_FILE" ]]; then
  hb="$(cat "$HEARTBEAT_FILE" 2>/dev/null || true)"
  hb_epoch="${hb%% *}"
  hb_state="${hb#* }"
  now="$(date +%s)"
  if [[ "$hb_epoch" =~ ^[0-9]+$ ]] && (( now - hb_epoch <= HEARTBEAT_MAX_AGE )); then
    ok "keepalive=heartbeat ($hb_state, $((now - hb_epoch))s)"
  else
    fail "keepalive=heartbeat parado/antigo (${hb_state:-?})"
  fi
else
  fail "keepalive=heartbeat ausente"
fi

# ── 4. containers obrigatorios + health ──────────────────────────────
check_container() { # <nome> <obrigatorio:1|0>
  local c="$1" req="$2" st h
  st="$(timeout 20 docker inspect -f '{{.State.Status}}' "$c" 2>/dev/null || true)"
  if [[ -z "$st" ]]; then
    (( req == 1 )) && fail "$c=ausente"
    return
  fi
  h="$(timeout 20 docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$c" 2>/dev/null || echo none)"
  if [[ "$st" != "running" ]]; then
    fail "$c=$st"
  elif [[ "$h" != "healthy" && "$h" != "none" ]]; then
    fail "$c health=$h"
  else
    ok "$c=$st${h:+ health=$h}"
  fi
}

check_container gasflow-hs-lab-postgres 1
check_container gasflow-hs-lab-redis 1
check_container gasflow-hs-lab-backend 1
check_container gasflow-hs-lab-frontend 1
check_container gasflow-hs-lab-whatsapp 1
check_container gasflow-hs-lab-caddy 1
check_container gasflow-hs-lab-prometheus 0
check_container gasflow-hs-lab-grafana 0
check_container gasflow-hs-lab-alertmanager 0
check_container gasflow-hs-lab-cloudflared 0

# ── 5. provas funcionais (independentes do healthcheck) ──────────────
if timeout 20 docker exec gasflow-hs-lab-postgres pg_isready -q -U gasflow_lab -d gasflow_lab 2>/dev/null; then
  ok "postgres=pg_isready"
else
  fail "postgres=sem resposta (pg_isready)"
fi

if [[ "$(timeout 15 docker exec gasflow-hs-lab-redis redis-cli ping 2>/dev/null | tr -d '\r')" = "PONG" ]]; then
  ok "redis=PONG"
else
  fail "redis=sem PONG"
fi

# Roda o healthcheck DECLARADO no proprio container, em vez de inventar
# endpoints (o frontend, por exemplo, responde em 127.0.0.1:80 e nao em
# :3000/api/health). Assim o criterio e o do compose, nao o do script.
run_declared_healthcheck() { # <nome>
  local c="$1" test_json kind cmd part
  test_json="$(timeout 20 docker inspect -f '{{json .Config.Healthcheck.Test}}' "$c" 2>/dev/null || echo null)"
  case "$test_json" in
    null|""|"[]") ok "$c=healthcheck nao declarado"; return ;;
  esac
  kind="$(printf '%s' "$test_json" | sed -n 's/^\["\([^"]*\)".*/\1/p')"
  case "$kind" in
    CMD-SHELL)
      cmd="$(printf '%s' "$test_json" | sed -n 's/^\["CMD-SHELL","\(.*\)"\]$/\1/p')"
      if timeout 30 docker exec "$c" sh -c "$cmd" >/dev/null 2>&1; then ok "$c=healthcheck declarado"; else fail "$c=healthcheck declarado"; fi ;;
    CMD|NONE)
      if timeout 15 docker exec "$c" sh -c 'true' >/dev/null 2>&1; then ok "$c=healthcheck CMD (verificado pelo docker)"; else fail "$c=inacessivel a exec"; fi ;;
    *) ok "$c=healthcheck formato desconhecido" ;;
  esac
}

for c in gasflow-hs-lab-backend gasflow-hs-lab-frontend gasflow-hs-lab-caddy; do
  run_declared_healthcheck "$c"
done

if timeout 15 curl -sfk --max-time 5 -o /dev/null "https://127.0.0.1:${GASFLOW_HTTPS_PORT:-443}/"; then
  ok "caddy=HTTPS local"
else
  fail "caddy=HTTPS local"
fi

# ── 6. resultado ─────────────────────────────────────────────────────
if (( ${#FAILS[@]} == 0 )); then
  finish "saudavel (0 falhas)" 0
fi

log "degradado: ${FAILS[*]}"

if (( RECOVER == 0 )); then
  # --no-recover: a recuperacao e responsabilidade UNICA do keep-alive.
  finish "degradado: ${FAILS[*]}" 3
fi

# Uma unica tentativa de recuperacao; quem controla a frequencia e o
# cooldown do keep-alive, nao este script.
#
# O unit e oneshot + RemainAfterExit: se ja esta 'active' com containers
# mortos, `systemctl start` nao faz nada. Nesse caso roda-se o script de
# convergencia (`up -d`) sob lock, que e idempotente.
if timeout 15 systemctl is-active --quiet "$STACK_UNIT"; then
  printf 'tentando recuperacao: up -d (unit ja ativo)\n'
  GASFLOW_REPO_ROOT=/opt/gasflow timeout 900 flock -w 600 /run/gasflow-stack-up.lock \
    /usr/local/sbin/gasflow-start-lab-stack.sh 2>/dev/null
  recover_rc=$?
else
  printf 'tentando recuperacao: systemctl start %s\n' "$STACK_UNIT"
  timeout 900 systemctl start "$STACK_UNIT" 2>/dev/null
  recover_rc=$?
fi
if (( recover_rc == 0 )); then
  for _ in $(seq 1 30); do
    sleep 5
    fails=0
    timeout 15 docker inspect -f '{{.State.Health.Status}}' gasflow-hs-lab-postgres 2>/dev/null | grep -qx healthy || fails=1
    timeout 15 docker inspect -f '{{.State.Health.Status}}' gasflow-hs-lab-backend 2>/dev/null | grep -qx healthy || fails=1
    timeout 15 docker inspect -f '{{.State.Health.Status}}' gasflow-hs-lab-frontend 2>/dev/null | grep -qx healthy || fails=1
    (( fails == 0 )) && finish "recuperado" 2
  done
fi

finish "nao recuperado" 3
