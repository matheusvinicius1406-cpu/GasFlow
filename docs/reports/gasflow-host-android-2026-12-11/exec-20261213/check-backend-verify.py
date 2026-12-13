import sqlite3
import sys

sys.path.insert(0, r"C:/Users/mathe/OneDrive/Desktop/automação zap/GasFlow/backend")

from app.domain.security.models import verify_password  # noqa: E402

LAB = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
creds = {}
for line in open(LAB + "/driver-credentials.txt", encoding="utf-8"):
    if ":" in line:
        k, v = line.split(":", 1)
        creds[k.strip().lower()] = v.strip()

conn = sqlite3.connect("file:" + LAB + "/gasflow_lab.db?mode=ro", uri=True)
row = conn.execute(
    "select id, username, status, password_hash from auth_users where username='motorista-lab-001'"
).fetchone()
print("id:", row[0], "status:", row[2], "hash_len:", len(row[3] or ""))
print("backend_verify:", verify_password(creds["senha"], row[3]))
