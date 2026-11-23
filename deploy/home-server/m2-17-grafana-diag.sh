#!/usr/bin/env bash
# M2.17-G - diagnostico do Grafana do LAB (somente leitura; so inicia o container)
set -u
systemctl start docker 2>/dev/null || service docker start
docker start gasflow-hs-lab-grafana >/dev/null 2>&1 || true
sleep 20

echo "== status =="
docker ps -a --filter name=gasflow-hs-lab-grafana --format '{{.Names}} {{.Status}}'
echo "== health state =="
docker inspect -f '{{json .State.Health}}' gasflow-hs-lab-grafana
echo "== ferramentas na imagem =="
docker exec gasflow-hs-lab-grafana sh -c 'command -v wget || echo no-wget; command -v curl || echo no-curl; command -v busybox || echo no-busybox'
echo "== /api/health via wget =="
docker exec gasflow-hs-lab-grafana sh -c 'wget -q -O- http://127.0.0.1:3000/api/health 2>&1 || echo WGET_FAIL'
echo "== /api/health via curl =="
docker exec gasflow-hs-lab-grafana sh -c 'curl -s -m 5 http://127.0.0.1:3000/api/health 2>&1 || echo CURL_FAIL'
echo "== volume =="
docker exec gasflow-hs-lab-grafana sh -c 'ls -l /var/lib/grafana; id'
echo "== logs (25 linhas) =="
docker logs --tail 40 gasflow-hs-lab-grafana 2>&1 | tail -25
echo "== erros de banco/lock =="
docker logs gasflow-hs-lab-grafana 2>&1 | grep -Ei 'database is locked|migration|error|panic' | tail -10 || echo none
echo "FIM"
