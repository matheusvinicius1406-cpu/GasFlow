"""Prepara o cenario do ciclo completo no laboratorio (banco descartavel).

Coloca a entrega de pedido 000004 (delivery id 4) em ASSIGNED/versao 2, com
driver 000001, para o teste start -> arrive -> complete no S10.
Faz backup do banco antes. Nao toca em nenhum dado de producao.
"""

import os
import shutil
import sqlite3
from datetime import datetime

LAB = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
DB = os.path.join(LAB, "gasflow_lab.db")

backup_dir = os.path.join(LAB, "gasflow_lab.db.backups")
os.makedirs(backup_dir, exist_ok=True)
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
backup = os.path.join(backup_dir, f"gasflow_lab-before-assigned-{stamp}.db")
conn = sqlite3.connect(DB, timeout=10)
conn.execute("PRAGMA wal_checkpoint(FULL)")
conn.close()
shutil.copy2(DB, backup)
print("backup:", os.path.basename(backup))

now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")
conn = sqlite3.connect(DB, timeout=10)
conn.execute("PRAGMA busy_timeout = 10000")
conn.execute(
    "update delivery_records set status='ASSIGNED', version=2, assigned_at=?, updated_at=? where id=4",
    (now, now),
)
conn.commit()
for row in conn.execute(
    "select id, order_id, status, version, driver_id from delivery_records order by id"
):
    print(row)
conn.close()
