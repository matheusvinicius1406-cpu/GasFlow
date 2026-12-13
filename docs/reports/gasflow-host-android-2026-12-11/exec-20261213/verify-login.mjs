// Verifica o caminho que o S10 usa: http://<IP-LAN>:8090 (relay -> lab 8010).
// Nao imprime senha nem token. Credenciais lidas do arquivo do laboratorio.
import fs from "node:fs";

const CRED = "C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab/driver-credentials.txt";
const text = fs.readFileSync(CRED, "utf8");
const user = (text.match(/Usuario\s*:\s*(\S+)/i) ?? [])[1];
const pass = (text.match(/Senha\s*:\s*(\S+)/i) ?? [])[1];
if (!user || !pass) {
  console.log("credential_parse=FAIL");
  process.exit(1);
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

put("base", BASE);
const health = await req("GET", "/health");
put("health_http", health.status);

const login = await req("POST", "/auth/login", { body: { username: user, password: pass, platform: "mobile" } });
put("login_http", login.status);
put("tenant", login.json?.tenant_id ?? login.json?.user?.tenant_id ?? null);
put("role", login.json?.role ?? login.json?.user?.role ?? null);
const token = login.json?.access_token ?? login.json?.token;
put("token_present", Boolean(token));

if (token) {
  const list = await req("GET", "/driver/deliveries", { token });
  const ds = Array.isArray(list.json) ? list.json : (list.json?.deliveries ?? list.json?.items ?? []);
  put("deliveries_http", list.status);
  put("deliveries_count", ds.length);
  put("statuses", ds.map((d) => String(d.status)));
}

console.log(out.join("\n"));
fs.writeFileSync(process.argv[3] || "/tmp/verify-login.txt", out.join("\n") + "\n");
