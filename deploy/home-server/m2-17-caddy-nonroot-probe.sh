#!/usr/bin/env bash
# M2.17-C - prova de viabilidade: Caddy rodando como usuario nao-root.
#
# Sobe um container DESCARTAVEL (--rm) com a MESMA Caddyfile do LAB, em
# 127.0.0.1:9443, com /data e /config em tmpfs, usuario 1000:1000,
# cap-drop ALL, no-new-privileges e a porta 443 liberada para nao-root via
# sysctl de namespace (sem file capability, que seria anulada pelo NNP).
#
# Nao toca no container gasflow-hs-lab-caddy, nao altera volumes e nao
# publica nada alem do loopback.
set -uo pipefail

NET="${NET:-gasflow-m2-lab_internal}"
CF="./deploy/home-server/Caddyfile"
[[ -f "$CF" ]] || { echo "Caddyfile ausente"; exit 1; }
docker network inspect "$NET" >/dev/null 2>&1 || { echo "rede $NET ausente"; exit 1; }

docker rm -f gasflow-caddy-nonroot-probe >/dev/null 2>&1 || true

echo "== subindo probe (user 1000:1000, cap-drop ALL, NNP, unprivileged 443) =="
docker run -d --rm --name gasflow-caddy-nonroot-probe \
  --network "$NET" \
  --user 1000:1000 \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --sysctl net.ipv4.ip_unprivileged_port_start=0 \
  --tmpfs /data:uid=1000,gid=1000,mode=0755 \
  --tmpfs /config:uid=1000,gid=1000,mode=0755 \
  -e GASFLOW_LAN_IP=127.0.0.1 \
  -e GASFLOW_EDGE_CIDR=172.30.0.0/24 \
  -v "$(cd "$(dirname "$CF")" && pwd)/Caddyfile:/etc/caddy/Caddyfile:ro" \
  -p 127.0.0.1:9443:443 \
  caddy:2-alpine >/dev/null || { echo "FALHA ao iniciar probe"; exit 2; }

ok=0
code=""
for i in $(seq 1 40); do
  code=$(curl -sk -o /dev/null -w '%{http_code}' https://127.0.0.1:9443/ 2>/dev/null || true)
  if [ "$code" = "200" ]; then ok=1; break; fi
  sleep 3
done

echo "== identidade do processo =="
docker exec gasflow-caddy-nonroot-probe sh -c 'id; ps -o user,pid,args -e 2>/dev/null | head -5' || true
echo "== logs (ultimas linhas, sem segredos) =="
docker logs --tail 12 gasflow-caddy-nonroot-probe 2>&1 | sed -E 's/(token|secret|password)=[^ ]+/\1=<redacted>/Ig' || true

echo "== resultado =="
if [ "$ok" = "1" ]; then
  echo "PROBE_PASS https_9443=200 user=1000:1000"
  rc=0
else
  echo "PROBE_FAIL https_9443=${code:-sem_resposta}"
  rc=3
fi

docker rm -f gasflow-caddy-nonroot-probe >/dev/null 2>&1 || true
exit "$rc"
