#!/usr/bin/env bash
# Sobe a stack do Home Server (LAB) depois do boot, sem intervenção manual.
#
# Por que existe: o Docker do Home Server é um daemon do systemd dentro da
# distro WSL2 `GasFlow-HS`. Os containers do LAB usam `restart: "no"` de
# propósito (um teste não deve ressuscitar dados sozinho), então o daemon
# subir NÃO é suficiente: alguém precisa executar o `compose up`. Este script é
# esse alguém, chamado por `gasflow-lab-stack.service`.
#
# Regras:
# - espera o repositório (drvfs /mnt/c) e o socket do Docker ficarem prontos,
#   porque no boot o systemd pode disparar antes do mount/daemon;
# - não remove nada: só `up -d`, que preserva volumes, redes e containers;
# - log sem segredos (o `.env.lab` nunca é impresso);
# - falha alto e claro (exit != 0) para o operador ver no journal.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# O script é instalado em /usr/local/sbin, então a raiz do repositório vem de
# `GASFLOW_REPO_ROOT` (definido em `gasflow-lab-stack.service`). Rodando de
# dentro do repositório, ela é deduzida — útil para executar à mão.
if [[ -n "${GASFLOW_REPO_ROOT:-}" ]]; then
  REPO_ROOT="$GASFLOW_REPO_ROOT"
else
  candidate="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  if [[ -f "$candidate/docker-compose.prod.yml" ]]; then
    REPO_ROOT="$candidate"
  else
    echo "[gasflow-lab-stack] ERRO: GASFLOW_REPO_ROOT não definido e o script não está no repositório" >&2
    exit 2
  fi
fi
ENV_FILE="$REPO_ROOT/deploy/home-server/.env.lab"
# Bordas possíveis para o Caddy:
#   .lab.tls.yml → só 127.0.0.1:8443 (validação local; SAN = GASFLOW_LAN_IP)
#   .lan.yml     → ${GASFLOW_LAN_IP}:443 + 127.0.0.1:443 (acesso pela LAN)
# M2.24-D: o servidor passou a atender a LAN, então o overlay é o `.lan.yml`.
# Para voltar ao laboratório puro, troque aqui e em stop-lab-stack.sh.
COMPOSE_FILES=(
  "$REPO_ROOT/docker-compose.prod.yml"
  "$REPO_ROOT/docker-compose.homeserver.yml"
  "$REPO_ROOT/docker-compose.homeserver.lab.yml"
  "$REPO_ROOT/docker-compose.homeserver.lan.yml"
)
PROJECT="gasflow-m2-lab"
# Sem TTY no boot: o compose não pode tentar animação/terminal.
export COMPOSE_INTERACTIVE_NO_CLI=1
# 600s cobre recuperação de crash do PostgreSQL em disco lento (WSL/ext4).
WAIT_TIMEOUT="${GASFLOW_STACK_WAIT_TIMEOUT:-600}"

log() { printf '[gasflow-lab-stack] %s\n' "$*"; }

if [[ ! -f "$ENV_FILE" ]]; then
  log "ERRO: $ENV_FILE ausente — a stack não sobe sem os segredos do LAB"
  exit 2
fi

# 1. Repositório montado (drvfs pode demorar alguns segundos no boot).
for attempt in $(seq 1 60); do
  [[ -f "${COMPOSE_FILES[0]}" ]] && break
  (( attempt % 10 == 0 )) && log "aguardando o repositório montar em $REPO_ROOT ($attempt/60)"
  sleep 2
done
if [[ ! -f "${COMPOSE_FILES[0]}" ]]; then
  log "ERRO: repositório não apareceu em $REPO_ROOT"
  exit 3
fi

# 2. Daemon pronto (o systemd do Docker pode ainda estar subindo).
for attempt in $(seq 1 90); do
  if docker info >/dev/null 2>&1; then break; fi
  (( attempt % 15 == 0 )) && log "aguardando o Docker daemon ($attempt/90)"
  sleep 2
done
if ! docker info >/dev/null 2>&1; then
  log "ERRO: Docker daemon indisponível"
  exit 4
fi

# 2.5 IPv4 atual da LAN (DHCP/troca de Wi-Fi/reinício podem mudar o endereço).
# O `.env.lab` é atualizado antes do compose, então o bind da porta e o
# documento de descoberta saem sempre com o IP do momento. Se a detecção
# falhar, mantém o valor anterior e segue: melhor um IP possivelmente velho
# do que nenhuma stack.
# Os helpers têm nome do repositório e nome instalado (/usr/local/sbin/gasflow-*).
resolve_helper() {
  local name="$1" found
  for found in "$SCRIPT_DIR/$name" "/usr/local/sbin/gasflow-${name%.sh}.sh"; do
    [[ -f "$found" ]] && { printf '%s\n' "$found"; return 0; }
  done
  return 1
}
DETECT_SCRIPT="$(resolve_helper detect-lan-ip.sh || true)"
UPDATE_SCRIPT="$(resolve_helper update-lan-config.sh || true)"
if [[ -n "$DETECT_SCRIPT" && -n "$UPDATE_SCRIPT" ]]; then
  if detected="$("$DETECT_SCRIPT" --explain 2>/dev/null)" && [[ -n "$detected" ]]; then
    IFS=$'\t' read -r lan_ip lan_iface lan_desc lan_source <<<"$detected"
    if "$UPDATE_SCRIPT" --env-file "$ENV_FILE" --ip "$lan_ip" --port "${GASFLOW_LAN_PORT:-8090}" >/dev/null 2>&1; then
      log "IPv4 da LAN: $lan_ip ($lan_iface, $lan_source)"
    else
      log "AVISO: não consegui atualizar o IP $lan_ip no .env.lab; sigo com o valor atual"
    fi
  else
    log "AVISO: detecção de IPv4 falhou; sigo com o valor atual do .env.lab"
  fi
fi

# 3. Sobe a pilha inteira e espera os healthchecks.
# `observability` é obrigatório: Prometheus/Grafana/Alertmanager vivem nesse
# profile (docker-compose.prod.yml) e ficariam parados sem ele.
compose_up() {
  docker compose \
    -p "$PROJECT" \
    --profile observability \
    -f "${COMPOSE_FILES[0]}" \
    -f "${COMPOSE_FILES[1]}" \
    -f "${COMPOSE_FILES[2]}" \
    -f "${COMPOSE_FILES[3]}" \
    --env-file "$ENV_FILE" \
    up -d --wait --wait-timeout "$WAIT_TIMEOUT" "$@"
}

compose_up_d() {
  docker compose \
    -p "$PROJECT" \
    --profile observability \
    -f "${COMPOSE_FILES[0]}" \
    -f "${COMPOSE_FILES[1]}" \
    -f "${COMPOSE_FILES[2]}" \
    -f "${COMPOSE_FILES[3]}" \
    --env-file "$ENV_FILE" \
    up -d "$@"
}

# Conta containers do projeto em cada estado que importa para a convergência.
stack_running()   { docker ps    --filter "label=com.docker.compose.project=$PROJECT" -q | wc -l; }
stack_unhealthy() { docker ps    --filter "label=com.docker.compose.project=$PROJECT" --filter health=unhealthy -q | wc -l; }
stack_starting()  { docker ps    --filter "label=com.docker.compose.project=$PROJECT" --filter health=starting  -q | wc -l; }
stack_created()   { docker ps -a --filter "label=com.docker.compose.project=$PROJECT" --filter status=created -q | wc -l; }

log "subindo o projeto $PROJECT"
if ! out=$(compose_up 2>&1); then
  printf '%s\n' "$out"
  if grep -qiE 'network .* not found|networks have same bridge name' <<<"$out"; then
    # Store de redes perdido (desligamento sujo): os containers ficam presos a
    # IDs de rede inexistentes. Só neste caso vale recriar para reconectar.
    # Volumes e dados NÃO são tocados (nada de `down -v`).
    log "rede ausente detectada; recriando containers para reconectar (dados intactos)"
    compose_up --force-recreate || {
      log "ERRO: a stack não subiu; veja 'docker compose ps' e o journal do Docker"
      exit 5
    }
  else
    # Caso comum no boot: PostgreSQL em crash recovery. O `up --wait` aborta
    # assim que encontra um container "unhealthy" e deixa os dependentes
    # parados. Um único `start` não basta: ele também falha enquanto o Postgres
    # não está saudável e não é repetido. Então reaplicamos `up -d` (sem
    # `--wait`, idempotente, sem recriar nada) até a stack convergir.
    log "up não convergiu (recuperação/migração); reaplicando 'up -d' até convergir"
    for attempt in $(seq 1 240); do
      running=$(stack_running)
      unhealthy=$(stack_unhealthy)
      starting=$(stack_starting)
      created=$(stack_created)
      if [[ "$running" -ge 11 && "$unhealthy" -eq 0 && "$starting" -eq 0 && "$created" -eq 0 ]]; then
        break
      fi
      (( attempt % 6 == 1 )) && log "aguardando convergência (running=$running unhealthy=$unhealthy starting=$starting created=$created; tentativa $attempt/240)"
      # Enquanto o PostgreSQL está em recuperação nada mais sobe (o compose
      # aborta na dependência). Não vale gastar I/O chamando o compose a cada
      # 10 s: só reaplicamos o `up` quando ele pode de fato progredir.
      pg_health=$(docker inspect --format '{{.State.Health.Status}}' gasflow-hs-lab-postgres 2>/dev/null || echo missing)
      if [[ "$pg_health" != "unhealthy" ]]; then
        compose_up_d >/dev/null 2>&1 || true
      fi
      sleep 10
    done
    if [[ "$running" -lt 11 || "$unhealthy" -ne 0 || "$starting" -ne 0 || "$created" -ne 0 ]]; then
      log "ERRO: a stack não convergiu (running=$running unhealthy=$unhealthy starting=$starting created=$created)"
      exit 5
    fi
  fi
fi

running=$(docker compose -p "$PROJECT" ps --status running --format '{{.Name}}' 2>/dev/null | wc -l)
total=$(docker compose -p "$PROJECT" ps --all --format '{{.Name}}' 2>/dev/null | wc -l)
log "stack pronta: $running/$total containers em execucao"

# 4. Conector do Cloudflare Tunnel (opcional e fail-closed).
#
# Só entra quando o token existe no arquivo protegido; assim o Home Server que
# nunca recebeu token continua subindo exatamente como antes. Este passo NÃO
# publica hostname algum: a rota pública é definida no dashboard, atrás do
# Cloudflare Access. Nada é publicado em porta local.
TUNNEL_TOKEN_FILE="${GASFLOW_TUNNEL_TOKEN_FILE:-/etc/gasflow/tunnel-token}"
TUNNEL_OVERLAY="$REPO_ROOT/docker-compose.homeserver.tunnel.yml"

# Guarda de forma: um arquivo com valor errado (UUID, ID de túnel, token de
# API) faria o container entrar em crash-loop a cada boot. Melhor não subir.
tunnel_token_looks_valid() {
  python3 - "$1" <<'PY' 2>/dev/null
import base64, json, sys
try:
    raw = open(sys.argv[1]).read().strip()
    data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
except Exception:
    raise SystemExit(1)
raise SystemExit(0 if set(data) == {"a", "t", "s"} else 1)
PY
}

if [[ -r "$TUNNEL_TOKEN_FILE" && -f "$TUNNEL_OVERLAY" ]] && tunnel_token_looks_valid "$TUNNEL_TOKEN_FILE"; then
  log "subindo o conector do tunel (cloudflared)"
  if docker compose \
      -p "$PROJECT" \
      --profile tunnel \
      -f "${COMPOSE_FILES[0]}" \
      -f "${COMPOSE_FILES[1]}" \
      -f "${COMPOSE_FILES[2]}" \
      -f "${COMPOSE_FILES[3]}" \
      -f "$TUNNEL_OVERLAY" \
      --env-file "$ENV_FILE" \
      up -d cloudflared >/dev/null 2>&1; then
    log "cloudflared iniciado (nenhuma porta publicada)"
  else
    # O conector é acessório: se ele falhar, a operação local continua.
    log "AVISO: cloudflared nao subiu; stack local segue no ar (ver 'docker logs gasflow-hs-lab-cloudflared')"
  fi
elif [[ -e "$TUNNEL_TOKEN_FILE" ]]; then
  log "tunel nao iniciado: $TUNNEL_TOKEN_FILE existe mas nao tem forma de token de tunel"
else
  log "tunel nao iniciado: token ausente em $TUNNEL_TOKEN_FILE"
fi
