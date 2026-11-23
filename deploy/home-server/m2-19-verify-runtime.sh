#!/usr/bin/env bash
# M2.19 — verificação de runtime do Home Server (sem imprimir segredos).
# Uso: bash /mnt/c/.../GasFlow-m2-global/deploy/home-server/m2-19-verify-runtime.sh
set -uo pipefail

PROJECT="gasflow-m2-lab"
fail=0
warn_count=0
ok()   { printf 'PASS  %s\n' "$*"; }
bad()  { printf 'FAIL  %s\n' "$*"; fail=$((fail+1)); }
warn() { printf 'WARN  %s\n' "$*"; warn_count=$((warn_count+1)); }

echo "== containers =="
total=$(docker ps -a --filter "label=com.docker.compose.project=$PROJECT" -q | wc -l)
healthy=$(docker ps --filter "label=com.docker.compose.project=$PROJECT" --filter health=healthy -q | wc -l)
running=$(docker ps --filter "label=com.docker.compose.project=$PROJECT" -q | wc -l)
echo "total=$total running=$running healthy=$healthy"
[[ "$running" -ge 11 ]] && ok "11+ containers em execução" || bad "containers em execução: $running"
[[ "$healthy" -ge 9 ]] && ok "$healthy containers com healthcheck saudável" || bad "healthy: $healthy"

echo "== banco =="
tables=$(docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select count(*) from information_schema.tables where table_schema='public'" 2>/dev/null | tr -d '[:space:]')
rev=$(docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d gasflow_lab -tAc \
  "select version_num from alembic_version" 2>/dev/null | tr -d '[:space:]')
echo "tables=$tables alembic=$rev"
[[ "$tables" == "77" ]] && ok "77 tabelas preservadas" || bad "tabelas=$tables (esperado 77)"
[[ "$rev" == "d2_002" ]] && ok "alembic d2_002" || bad "alembic=$rev"

echo "== borda HTTPS =="
code=$(curl -sk -o /dev/null -w '%{http_code}' https://127.0.0.1:8443/ || echo 000)
echo "GET / -> $code"
[[ "$code" == "200" ]] && ok "HTTPS 200 na borda Caddy" || bad "HTTPS $code"
hsts=$(curl -sk -D - -o /dev/null https://127.0.0.1:8443/ | tr -d '\r' | awk -F': ' 'tolower($1)=="strict-transport-security"{print $2}')
[[ -n "$hsts" ]] && ok "header HSTS presente" || bad "HSTS ausente"

echo "== portas públicas =="
pub=$(docker ps --format '{{.Ports}}' | grep -E '0\.0\.0\.0:[0-9]+->' | wc -l)
echo "mapeamentos 0.0.0.0=$pub"
[[ "$pub" -eq 0 ]] && ok "nenhum serviço publicado em 0.0.0.0" || bad "há portas expostas em 0.0.0.0"

echo "== prometheus =="
up=$(docker exec gasflow-hs-lab-prometheus wget -qO- http://localhost:9090/api/v1/targets 2>/dev/null \
  | grep -o '"health":"up"' | wc -l)
echo "targets up=$up"
[[ "$up" -ge 4 ]] && ok "4+ targets up" || bad "targets up=$up"

echo "== seguranca =="
edge_metrics=$(curl -sk -o /dev/null -w '%{http_code}' https://127.0.0.1:8443/metrics || echo 000)
echo "GET /metrics pela borda -> $edge_metrics"
[[ "$edge_metrics" == "404" ]] && ok "/metrics nao exposto na borda (404)" \
  || bad "/metrics na borda=$edge_metrics (esperado 404)"

be_metrics=$(docker exec gasflow-hs-lab-prometheus sh -c \
  'wget -qS -O /dev/null http://backend:8000/metrics 2>&1 | head -1' | tr -d '\r')
echo "GET /metrics direto no backend -> $be_metrics"
grep -qE ' (401|403) ' <<<"$be_metrics" && ok "/metrics exige credencial (401/403)" \
  || bad "/metrics sem credencial: $be_metrics"

for svc in backend frontend whatsapp; do
  u=$(docker inspect --format '{{.Config.User}}' "gasflow-hs-lab-$svc" 2>/dev/null)
  if [[ -n "$u" && "$u" != "root" && "$u" != "0" && "$u" != "0:0" ]]; then
    ok "$svc roda sem root declarado (user=$u)"
  else
    # Frontend (nginx) e WhatsApp (Node) ainda sobem como root: é dívida de
    # hardening, não regressão. Fica WARN para não mascarar nem inflar.
    warn "$svc sobe como root (hardening pendente: user: no compose)"
  fi
done

pid1_uid() { docker exec "gasflow-hs-lab-$1" sh -c 'grep -m1 "^Uid:" /proc/1/status' 2>/dev/null | awk '{print $2}'; }
for svc in postgres redis caddy grafana prometheus alertmanager; do
  uid=$(pid1_uid "$svc")
  if [[ -z "$uid" ]]; then
    warn "$svc: não foi possível ler o uid do PID 1"
  elif [[ "$uid" == "0" ]]; then
    case "$svc" in
      postgres) warn "postgres PID1 root, mas o servidor roda como 'postgres' (drop interno do entrypoint oficial)" ;;
      redis)    warn "redis PID1 root (imagem oficial sem USER; volumes são efêmeros por desenho)" ;;
      *)        warn "$svc PID1 root" ;;
    esac
  else
    ok "$svc PID1 uid=$uid (não-root)"
  fi
done

nnp=$(docker inspect --format '{{json .HostConfig.SecurityOpt}}' gasflow-hs-lab-caddy 2>/dev/null)
grep -q 'no-new-privileges' <<<"$nnp" && ok "caddy com no-new-privileges" \
  || bad "caddy sem no-new-privileges ($nnp)"

echo "== backup =="
systemctl is-active gasflow-lab-backup.timer >/dev/null 2>&1 \
  && ok "gasflow-lab-backup.timer ativo" || bad "timer de backup inativo"

echo
[[ "$fail" -eq 0 ]] && echo "RESULTADO: OK" || echo "RESULTADO: $fail falha(s)"
[[ "$warn_count" -gt 0 ]] && echo "AVISOS: $warn_count (hardening pendente, ver linhas WARN)"
exit "$fail"
