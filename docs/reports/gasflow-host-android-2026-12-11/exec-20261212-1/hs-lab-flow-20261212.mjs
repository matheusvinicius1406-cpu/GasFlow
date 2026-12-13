import fs from "node:fs";

const BASE = "http://127.0.0.1:8090";
const out = [];
const log = (k, v) => out.push(`${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`);

// Senha temporaria do laboratorio fornecida em tempo de execucao.
// NAO versionar: exporte GASFLOW_LAB_PW antes de rodar.
const PW = process.env.GASFLOW_LAB_PW || "";

async function req(method, path, { token, body } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const text = await res.text();
  let json = null;
  try { json = JSON.parse(text); } catch { json = text; }
  return { status: res.status, json };
}

const finish = (code = 0) => {
  fs.writeFileSync("C:/Users/mathe/AppData/Local/Temp/opencode/gf-exec/flow-hs-result.txt", out.join("\n") + "\n");
  console.log(out.join("\n"));
  process.exitCode = code;
};

const login = await req("POST", "/auth/login", { body: { username: "lab_entregador", password: PW, platform: "mobile" } });
log("driver_login_http", login.status);
log("driver_tenant", login.json?.tenant_id ?? login.json?.user?.tenant_id ?? null);
log("driver_role", login.json?.role ?? login.json?.user?.role ?? null);
const tok = login.json?.access_token ?? login.json?.token;
if (!tok) { log("driver_login_error", login.json); finish(1); } else {
  const list = await req("GET", "/driver/deliveries", { token: tok });
  log("deliveries_http", list.status);
  const ds = Array.isArray(list.json) ? list.json : list.json?.deliveries ?? list.json?.items ?? [];
  log("deliveries_count", ds.length);
  const target = ds.find((d) => String(d.order_id ?? d.order_reference ?? "").includes("000002")) ?? ds.find((d) => String(d.status) === "ASSIGNED");
  if (!target) {
    log("deliveries_sample", ds.map((d) => [d.delivery_id, d.status]));
    finish(1);
  } else {
    const id = target.delivery_id ?? target.id;
    log("delivery_id", id);
    log("status_before", target.status);

    const key = (s) => `hs-${s}-${Date.now()}`;
    const act = async (kind, extra = {}) => {
      const r = await req("POST", `/driver/deliveries/${id}/${kind}`, { token: tok, body: { idempotency_key: key(kind), ...extra } });
      log(`${kind}_http`, r.status);
      log(`${kind}_body`, r.json);
    };

    await act("start");
    await act("arrive");
    const completeKey = key("complete");
    const comp = await req("POST", `/driver/deliveries/${id}/complete`, {
      token: tok,
      body: { idempotency_key: completeKey, proof_type: "MANUAL_CONFIRMATION", notes: "homologacao hs-lab" },
    });
    log("complete_http", comp.status);
    log("complete_body", comp.json);

    const replay = await req("POST", `/driver/deliveries/${id}/complete`, {
      token: tok,
      body: { idempotency_key: completeKey, proof_type: "MANUAL_CONFIRMATION", notes: "homologacao hs-lab" },
    });
    log("replay_http", replay.status);
    log("replay_body", replay.json);

    const list2 = await req("GET", "/driver/deliveries", { token: tok });
    const ds2 = Array.isArray(list2.json) ? list2.json : list2.json?.deliveries ?? [];
    const after = ds2.find((d) => (d.delivery_id ?? d.id) === id);
    log("status_after", after?.status ?? null);
    log("can_complete_after", after?.can_complete ?? after?.actions?.can_complete ?? null);
    finish(0);
  }
}
