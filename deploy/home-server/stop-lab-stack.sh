#!/usr/bin/env bash
# Para a stack do Home Server de forma ORDEIRA (shutdown do systemd/Windows).
#
# Por que existe: o `start-lab-stack.sh` sobe a stack, mas sem um ExecStop o
# systemd matava os containers no shutdown. O PostgreSQL então subia no boot
# seguinte em *crash recovery* — lento no HDD de 5400 rpm. Parar com
# `docker compose stop` dá ao Postgres o SIGTERM que ele precisa para fazer
# checkpoint e encerrar limpo.
#
# Regras:
# - `stop` apenas: NUNCA `down`, `down -v` ou remoção de volume;
# - usa o mesmo --env-file da subida (interpolação do compose);
# - nunca imprime o `.env.lab`.

set -uo pipefail

REPO_ROOT="${GASFLOW_REPO_ROOT:-/opt/gasflow}"
ENV_FILE="$REPO_ROOT/deploy/home-server/.env.lab"
PROJECT="gasflow-m2-lab"

log() { printf '[gasflow-lab-stack:stop] %s\n' "$*"; }

if [[ ! -f "$ENV_FILE" ]]; then
  log "ERRO: $ENV_FILE ausente — nada a parar com segurança"
  exit 2
fi

# `-t 120`: checkpoint de shutdown no HDD lento cabe com folga. `stop` para os
# containers mas preserva volumes, redes e definições.
if docker compose \
  -p "$PROJECT" \
  --profile observability \
  -f "$REPO_ROOT/docker-compose.prod.yml" \
  -f "$REPO_ROOT/docker-compose.homeserver.yml" \
  -f "$REPO_ROOT/docker-compose.homeserver.lab.yml" \
  -f "$REPO_ROOT/docker-compose.homeserver.lan.yml" \
  --env-file "$ENV_FILE" \
  stop -t 120; then
  log "stack parada de forma ordeira (volumes preservados)"
else
  log "AVISO: 'compose stop' retornou erro; nada foi removido"
  exit 1
fi
