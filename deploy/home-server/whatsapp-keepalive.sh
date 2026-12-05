#!/usr/bin/env bash
# Retoma a sessão WhatsApp pareada após boot/reinício do container.
# Só age quando o estado é "disconnected": não interfere em "qr_pending"
# (pareamento em andamento) nem em "connected". Nunca imprime segredos.
set -uo pipefail
CONTAINER="${WA_CONTAINER:-gasflow-hs-lab-whatsapp}"
log() { logger -t gasflow-wa-keepalive -- "$*"; echo "$*"; }

# Espera o container ficar healthy (após restart/boot o healthcheck demora).
for _ in $(seq 1 20); do
  st="$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo missing)"
  [[ "$st" == "healthy" ]] && break
  sleep 3
done
if [[ "${st:-missing}" != "healthy" ]]; then
  log "container $CONTAINER não ficou healthy; nova tentativa no próximo ciclo"
  exit 0
fi

out="$(docker exec -i "$CONTAINER" node - <<'JS' 2>&1
const k = process.env.GASFLOW_SERVICE_KEY;
const base = "http://127.0.0.1:3000";
const sleep = ms => new Promise(r => setTimeout(r, ms));
const get = async () => {
  const r = await fetch(base + "/api/whatsapp/status", { headers: { Authorization: "Bearer " + k } });
  const j = await r.json();
  const a = j.accounts || j;
  const p = a.find(x => x.id === "primary");
  return (p && p.status) || {};
};
(async () => {
  let s = await get();
  // "connecting" pode ser uma retomada em curso; dá tempo antes de agir.
  for (let i = 0; i < 5 && s.state === "connecting"; i++) { await sleep(3000); s = await get(); }
  if (s.state === "connected") { console.log("connected (nada a fazer)"); return; }
  if (s.state === "qr_pending") { console.log("qr_pending (aguardando leitura; não interfiro)"); return; }
  const r = await fetch(base + "/api/whatsapp/start", {
    method: "POST",
    headers: { Authorization: "Bearer " + k, "Content-Type": "application/json" },
    body: JSON.stringify({ account: "primary" })
  });
  console.log("start -> " + r.status);
  for (let i = 0; i < 10; i++) {
    await sleep(3000);
    s = await get();
    if (s.state === "connected") { console.log("reconectado"); return; }
    if (s.hasQr) { console.log("credenciais inválidas: novo QR necessário"); return; }
  }
  console.log("sem reconexão: " + (s.state || "?"));
})().catch(e => { console.log("ERR " + e.message); process.exit(1); });
JS
)"
rc=$?
log "resultado: ${out:-<vazio>} (rc=$rc)"
exit 0
