import fs from "node:fs";

const SECRETS = "C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab/secrets.env";
const env = {};
for (const line of fs.readFileSync(SECRETS, "utf8").split(/\r?\n/)) {
  const m = line.match(/^([A-Z_]+)=(.*)$/);
  if (m) env[m[1]] = m[2].trim().replace(/^"(.*)"$/, "$1");
}

const BASE = process.argv[2] || "http://192.168.0.218:8090";
const out = [];
const put = (k, v) => out.push(`${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`);

async function req(method, path, { token, body } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const raw = await res.text();
  let json = null;
  try { json = JSON.parse(raw); } catch { json = raw.slice(0, 200); }
  return { status: res.status, json };
}

const candidates = [
  ["secrets.env", env.LAB_DRIVER_USERNAME, env.LAB_DRIVER_PASSWORD],
];

for (const [origin, username, password] of candidates) {
  if (!username || !password) { put(`${origin}_user`, "missing"); continue; }
  const r = await req("POST", "/auth/login", { body: { username, password, platform: "mobile" } });
  put(`${origin}_login_http`, r.status);
  if (r.status === 200) {
    const token = r.json?.access_token ?? r.json?.token;
    put("username", username);
    put("tenant", r.json?.tenant_id ?? r.json?.user?.tenant_id ?? null);
    put("role", r.json?.role ?? r.json?.user?.role ?? null);
    const list = await req("GET", "/driver/deliveries", { token });
    const ds = Array.isArray(list.json) ? list.json : (list.json?.deliveries ?? []);
    put("deliveries_http", list.status);
    put("deliveries_count", ds.length);
    put("statuses", ds.map((d) => String(d.status)));
    put("ids", ds.map((d) => String(d.delivery_id ?? d.id ?? "")).map((s) => s.slice(0, 8)));
  }
}

console.log(out.join("\n"));
fs.writeFileSync(process.argv[3] || "/tmp/vl2.txt", out.join("\n") + "\n");
