import json
import sqlite3
import urllib.request

LAB = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
secret = {}
for line in open(LAB + "/secrets.env", encoding="utf-8"):
    if "=" in line:
        k, v = line.strip().split("=", 1)
        secret[k] = v.strip().strip('"')


def login(user, password):
    body = json.dumps(
        {"username": user, "password": password, "platform": "desktop"}
    ).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:8010/auth/login",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        res = urllib.request.urlopen(req, timeout=20)
        return res.status, json.loads(res.read()).get("role")
    except Exception as exc:  # noqa: BLE001
        detail = b""
        try:
            detail = exc.read()[:120]
        except Exception:
            pass
        return getattr(exc, "code", "ERR"), detail.decode("utf-8", "replace")


for name, user, password in [
    ("admin_lab", "admin_lab", secret.get("LAB_TENANT_ADMIN_PW", "")),
    ("admin", "admin", secret.get("ADMIN_PASSWORD", "")),
]:
    if password:
        print(name, login(user, password))
    else:
        print(name, "missing_secret")

conn = sqlite3.connect("file:" + LAB + "/gasflow_lab.db?mode=ro", uri=True)
cols = [r[1] for r in conn.execute("PRAGMA table_info(delivery_drivers)")]
print("driver_cols:", [c for c in cols if "pass" in c or "user" in c or "code" in c])
print(
    list(conn.execute("select username, status, failed_login_attempts from auth_users"))
)
print(
    list(
        conn.execute("select tenant_id, user_id, role_id from auth_memberships limit 6")
    )
)
