#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow LAB — verificação de restauração do SQLite do WhatsApp
#
# Extrai o arquivo gerado por backup-lab.sh em diretório temporário e valida
# o banco SEM tocar no volume original nem no serviço em execução:
#   - SHA-256 do arquivo confere com o .sha256 ao lado;
#   - tar contém app.db;
#   - PRAGMA quick_check = ok;
#   - tabelas essenciais existem;
#   - contagens são legíveis (contacts, lists, campaigns, send_history).
#
# Uso: restore-verify-whatsapp.sh [arquivo.tar.gz]
#      (sem argumento usa o backup mais recente de $BACKUP_ROOT/daily)
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
ARCHIVE="${1:-}"

if [[ -z "$ARCHIVE" ]]; then
  ARCHIVE="$(ls -1t "$BACKUP_ROOT"/daily/gasflow_whatsapp_data_*.tar.gz 2>/dev/null | head -1 || true)"
fi
[[ -n "$ARCHIVE" && -f "$ARCHIVE" ]] || { echo "arquivo não encontrado" >&2; exit 1; }
[[ -f "${ARCHIVE}.sha256" ]] || { echo "hash ausente: ${ARCHIVE}.sha256" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 é necessário para validar o SQLite" >&2; exit 1; }

(cd "$(dirname "$ARCHIVE")" && sha256sum -c "$(basename "${ARCHIVE}.sha256")" >/dev/null) \
  || { echo "hash inválido: $ARCHIVE" >&2; exit 1; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
tar -xzf "$ARCHIVE" -C "$TMP"
[[ -f "$TMP/app.db" ]] || { echo "FAIL app.db ausente no arquivo" >&2; exit 1; }

echo "arquivo=$(basename "$ARCHIVE")"
echo "sha256=ok"
python3 - "$TMP/app.db" <<'PY'
import sqlite3
import sys

REQUIRED = [
    "contacts",
    "lists",
    "list_contacts",
    "customers",
    "contact_preferences",
    "campaigns",
    "campaign_recipients",
    "send_history",
    "send_counters",
]

conn = sqlite3.connect(sys.argv[1])
try:
    check = conn.execute("PRAGMA quick_check").fetchone()[0]
    print(f"quick_check={check}")
    if check != "ok":
        raise SystemExit("FAIL quick_check != ok")

    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    missing = [t for t in REQUIRED if t not in tables]
    print(f"tabelas={len(tables)}")
    if missing:
        raise SystemExit(f"FAIL tabelas ausentes: {', '.join(missing)}")

    for table in ("contacts", "lists", "campaigns", "send_history"):
        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table}={count}")
finally:
    conn.close()

print("PASS restauração isolada do SQLite verificada")
PY
