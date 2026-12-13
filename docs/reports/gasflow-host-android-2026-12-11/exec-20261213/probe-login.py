import json
import sqlite3
import urllib.request

LAB = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
creds = {}
for line in open(LAB + "/driver-credentials.txt", encoding="utf-8"):
    if ":" in line:
        k, v = line.split(":", 1)
        creds[k.strip().lower()] = v.strip()

user = creds.get("usuario", "")
password = creds.get("senha", "")
print("user:", user, "password_len:", len(password))

body = json.dumps(
    {"username": user, "password": password, "platform": "mobile"}
).encode()
req = urllib.request.Request(
    "http://127.0.0.1:8090/auth/login",
    data=body,
    headers={"Content-Type": "application/json"},
)
try:
    res = urllib.request.urlopen(req, timeout=20)
    payload = json.loads(res.read())
    print(
        "http:",
        res.status,
        "role:",
        payload.get("role"),
        "tenant:",
        payload.get("tenant_id"),
    )
except Exception as exc:  # noqa: BLE001 - diagnostico
    detail = b""
    try:
        detail = exc.read()[:400]
    except Exception:
        pass
    print("http_error:", getattr(exc, "code", None), detail.decode("utf-8", "replace"))

conn = sqlite3.connect("file:" + LAB + "/gasflow_lab.db?mode=ro", uri=True)
print(
    list(
        conn.execute(
            "select username, status, failed_login_attempts, locked_until, substr(password_hash,1,9) "
            "from auth_users where username = 'motorista-lab-001'"
        )
    )
)
