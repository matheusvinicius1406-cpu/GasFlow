import sqlite3

LAB = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
conn = sqlite3.connect("file:" + LAB + "/gasflow_lab.db?mode=ro", uri=True)
print("cols:", [r[1] for r in conn.execute("PRAGMA table_info(delivery_drivers)")])
for row in conn.execute(
    "select id, username, status, substr(password_hash, 1, 12), tenant_id from delivery_drivers"
):
    print(row)
