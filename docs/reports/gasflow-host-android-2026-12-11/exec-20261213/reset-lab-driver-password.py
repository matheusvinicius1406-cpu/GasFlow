"""Redefine a senha do motorista do laboratorio USB (banco descartavel).

- Faz backup do gasflow_lab.db antes de escrever.
- Usa o mesmo formato de hash do backend (`bcrypt:<hash>`).
- Grava a nova senha em driver-credentials.txt, fora do repositorio.
- Nao imprime a senha (padrao de verificacao sem declarar o calculo).
"""

import os
import secrets
import shutil
import sqlite3
import string
import sys
from datetime import datetime

import bcrypt

LAB_DIR = r"C:/Users/mathe/AppData/Local/Temp/opencode/gasflow-lab"
DB = os.path.join(LAB_DIR, "gasflow_lab.db")
CRED = os.path.join(LAB_DIR, "driver-credentials.txt")
USERNAME = "motorista-lab-001"
mode = sys.argv[1] if len(sys.argv) > 1 else "reset"


def new_password() -> str:
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(14))
    return "Lab7" + core  # maiuscula, minuscula e digito garantidos


def main() -> int:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    row = conn.execute(
        "select id, username, status from auth_users where username = ?", (USERNAME,)
    ).fetchone()
    conn.close()
    if not row:
        print("driver_not_found")
        return 1
    user_id, username, status = row
    print(f"driver_found: {username} status={status}")

    if mode == "check":
        return 0

    # Backup antes de qualquer escrita.
    backup_dir = os.path.join(LAB_DIR, "gasflow_lab.db.backups")
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(backup_dir, f"gasflow_lab-{stamp}.db")
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("PRAGMA wal_checkpoint(FULL)")
    conn.close()
    shutil.copy2(DB, backup)
    print(f"backup: {os.path.basename(backup)}")

    password = new_password()
    hashed = "bcrypt:" + bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute(
        "update auth_users set password_hash = ?, must_change_password = 0 where id = ?",
        (hashed, user_id),
    )
    conn.commit()
    conn.close()

    with open(CRED, "w", encoding="utf-8") as fh:
        fh.write("Laboratorio USB - motorista do app\n")
        fh.write(f"Usuario  : {username}\n")
        fh.write(f"Senha    : {password}\n")
    print("password_updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
