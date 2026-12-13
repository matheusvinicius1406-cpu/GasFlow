import sqlite3

import bcrypt

LAB = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
creds = {}
for line in open(LAB + "/driver-credentials.txt", encoding="utf-8"):
    if ":" in line:
        k, v = line.split(":", 1)
        creds[k.strip().lower()] = v.strip()

conn = sqlite3.connect("file:" + LAB + "/gasflow_lab.db?mode=ro", uri=True)
row = conn.execute(
    "select password_hash, updated_at from auth_users where username='motorista-lab-001'"
).fetchone()
stored = row[0]
print("updated_at:", row[1])
print("prefix_ok:", stored.startswith("bcrypt:"))
ok = bcrypt.checkpw(creds["senha"].encode(), stored[7:].encode())
print("local_verify:", ok)
