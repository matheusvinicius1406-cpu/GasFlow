#!/usr/bin/env bash
# =====================================================================
# M2.17 - rodada consolidada (uma unica sessao WSL)
#
# 1) sobe o motor Docker e o PostgreSQL do LAB;
# 2) recria SOMENTE o Grafana para aplicar healthcheck/GF_* corrigidos
#    (volume nomeado preservado; nada e apagado);
# 3) executa m2-17-final-runtime.sh (containers, HTTPS, WS, Prometheus,
#    probe Caddy nao-root, backup externo em D: e restore-verify).
#
# Nao executa `down`, nao remove volumes/redes, nao publica portas novas.
# =====================================================================
set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 1
ENV_FILE="deploy/home-server/.env.lab"

COMPOSE=(docker compose -p gasflow-m2-lab
  -f docker-compose.prod.yml
  -f docker-compose.homeserver.yml
  -f docker-compose.homeserver.lab.yml
  -f docker-compose.homeserver.lab.tls.yml
  --env-file "$ENV_FILE")

sec() { printf '\n===== %s =====\n' "$1"; }

sec "A. MOTOR"
systemctl start docker 2>/dev/null || service docker start
docker version --format 'engine={{.Server.Version}}' || exit 2

sec "B. POSTGRES ANTES DO GRAFANA"
docker start gasflow-hs-lab-postgres >/dev/null 2>&1 || true
i=0
while [ $i -lt 900 ]; do
  docker exec gasflow-hs-lab-postgres pg_isready -U gasflow_lab -d gasflow_lab >/dev/null 2>&1 \
    && { echo "postgres=ready (${i}s)"; break; }
  sleep 10; i=$((i+10))
done
[ $i -lt 900 ] || { echo "ABORT: postgres nao subiu"; exit 3; }

sec "C. GRAFANA (recriar apenas este servico)"
"${COMPOSE[@]}" --profile observability up -d --no-deps --force-recreate grafana \
  && echo "grafana_recriado=ok" || echo "grafana_recriado=FAIL"

sec "C2. CADDY (recriar com hardening nao-root)"
"${COMPOSE[@]}" up -d --no-deps --force-recreate caddy-init caddy \
  && echo "caddy_recriado=ok" || echo "caddy_recriado=FAIL"

sec "D. RODADA CONSOLIDADA"
bash deploy/home-server/m2-17-final-runtime.sh
echo "final_runtime_exit=$?"
