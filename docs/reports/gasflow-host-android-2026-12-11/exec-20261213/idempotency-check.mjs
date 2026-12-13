// Replay controlado da conclusao da entrega 000004 (laboratorio).
// Espera: servidor recusa/normaliza o replay e NAO cria segundo movimento.
import fs from "node:fs";
import { execFileSync } from "node:child_process";

const LAB = "C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab";
const BASE = process.argv[2] || "http://192.168.0.218:8090";
const DELIVERY = "340bad56-0212-407d-b518-ebe6acd9b331";
const out = [];
const put = (k, v) => out.push(`${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`);

const creds = {};
for (const line of fs.readFileSync(`${LAB}/driver-credentials.txt`, "utf8").split(/\r?\n/)) {
  if (line.includes(":")) {
    const [k, v] = line.split(":");
    creds[k.trim().toLowerCase()] = v.trim();
  }
}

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

const login = await req("POST", "/auth/login", {
  body: { username: creds.usuario, password: creds.senha, platform: "mobile" },
});
const token = login.json?.access_token ?? login.json?.token;
put("login_http", login.status);

const countMovements = () => {
  const py = `
import sqlite3
c = sqlite3.connect("file:${LAB}/gasflow_lab.db?mode=ro", uri=True)
print(c.execute("select count(*) from stock_movements where reference_id='${DELIVERY}'").fetchone()[0])
`;
  fs.writeFileSync("C:/Users/mathe/AppData/Local/Temp/gf-mov.py", py);
  return execFileSync("C:/Python314/python", ["C:/Users/mathe/AppData/Local/Temp/gf-mov.py"]).toString().trim();
};

put("movements_before_replay", countMovements());

const key = "replay-check-" + Date.now();
const first = await req("POST", `/driver/deliveries/${DELIVERY}/complete`, {
  token,
  body: { client_action_id: key },
});
put("replay1_http", first.status);
put("replay1_body", first.json);

const second = await req("POST", `/driver/deliveries/${DELIVERY}/complete`, {
  token,
  body: { client_action_id: key },
});
put("replay2_http", second.status);
put("replay2_body", second.json);

put("movements_after_replay", countMovements());
console.log(out.join("\n"));
fs.writeFileSync(
  "GasFlow/docs/reports/gasflow-host-android-2026-12-11/exec-20261213/idempotency-check.txt",
  out.join("\n") + "\n",
);
