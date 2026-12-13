import sqlite3

LAB = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
conn = sqlite3.connect("file:" + LAB + "/gasflow_lab.db?mode=ro", uri=True)

tables = [
    r[0] for r in conn.execute("select name from sqlite_master where type='table'")
]
targets = [
    t
    for t in tables
    if "deliver" in t or t in ("orders", "stock_movements", "inventory")
]
print("tables:", targets)

print(
    "delivery_records cols:",
    [r[1] for r in conn.execute("PRAGMA table_info(delivery_records)")],
)
for row in conn.execute(
    "select id, order_id, status, driver_id, version, created_at from delivery_records order by created_at"
):
    print(row)
