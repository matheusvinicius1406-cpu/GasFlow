// Retrato do laboratorio para conferir o ciclo feito na UI do S10.
// Le a API pelo endereco que o aparelho usa (8090) e o banco SQLite do lab.
// Nao imprime senha/token.
import fs from "node:fs";
import { execFileSync } from "node:child_process";

const LAB = "C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab";
const BASE = process.argv[2] || "http://192.168.0.218:8090";
const tag = process.argv[3] || "snapshot";
const outFile = `GasFlow/docs/reports/gasflow-host-android-2026-12-11/exec-20261213/lab-${tag}.txt`;

const creds = {};
for (const line of fs.readFileSync(`${LAB}/driver-credentials.txt`, "utf8").split(/\r?\n/)) {
  if (line.includes(":")) {
    const [k, v] = line.split(":");
    creds[k.trim().toLowerCase()] = v.trim();
  }
}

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
  try { json = JSON.parse(raw); } catch { json = raw.slice(0, 160); }
  return { status: res.status, json };
}

const login = await req("POST", "/auth/login", {
  body: { username: creds.usuario, password: creds.senha, platform: "mobile" },
});
put("login_http", login.status);
const token = login.json?.access_token ?? login.json?.token;

if (token) {
  const list = await req("GET", "/driver/deliveries", { token });
  const ds = Array.isArray(list.json) ? list.json : (list.json?.deliveries ?? []);
  put("deliveries_http", list.status);
  for (const d of ds) {
    put(
      `delivery_${d.order_id ?? d.order_reference}`,
      { status: d.status, version: d.version, id: String(d.delivery_id ?? d.id ?? "").slice(0, 8) },
    );
  }
}

// Estoque e movimentos do banco do laboratorio.
const py = `
import json, sqlite3
c = sqlite3.connect("file:${LAB}/gasflow_lab.db?mode=ro", uri=True)
inv = {}
for cod, full, empty in c.execute("SELECT product_codigo, quantity_full, quantity_empty FROM inventory ORDER BY product_codigo"):
    inv[cod] = {"cheios": full, "vazios": empty}
movs = [
    {"id": r[0], "product": r[1], "type": r[2], "delta_full": r[3], "delta_empty": r[4], "ref_type": r[5], "ref_id": r[6], "at": str(r[7])}
    for r in c.execute("SELECT id, product_codigo, type, quantity_full_delta, quantity_empty_delta, reference_type, reference_id, created_at FROM stock_movements ORDER BY id DESC LIMIT 6")
]
print(json.dumps({"inventory": inv, "recent_movements": movs}, default=str))
`;
fs.writeFileSync("C:/Users/mathe/AppData/Local/Temp/gf-snap.py", py);
const db = JSON.parse(execFileSync("C:/Python314/python", ["C:/Users/mathe/AppData/Local/Temp/gf-snap.py"]).toString());
put("inventory", db.inventory);
put("recent_movements", db.recent_movements);

console.log(out.join("\n"));
fs.writeFileSync(outFile, out.join("\n") + "\n");
