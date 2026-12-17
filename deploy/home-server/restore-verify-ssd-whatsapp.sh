#!/usr/bin/env bash
# =====================================================================
# GasFlow — P0.9 restore REAL do SQLite do WhatsApp a partir do SSD
#
# Copia whatsapp/app.db do bundle no SSD para um diretorio temporario,
# confere SHA-256 contra o manifesto, valida quick_check, tabelas e
# contagens, e compara com o banco vivo (somente leitura). Nao sobrescreve
# o volume original nem reinicia o gateway.
#
# Uso: bash restore-verify-ssd-whatsapp.sh [<bundle>]
# Exit: 0 PASS, 1 FAIL, 3 preflight
# =====================================================================
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT" || exit 1

case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) PLATFORM=windows ;; *) PLATFORM=linux ;; esac
IDENTITY_FILE="${GASFLOW_BACKUP_IDENTITY:-deploy/home-server/backup-ssd.identity}"
# shellcheck disable=SC1090
source "$IDENTITY_FILE" 2>/dev/null || true
if [[ "$PLATFORM" = windows ]]; then
  DEFAULT_ROOT="/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/${GASFLOW_BACKUP_RELATIVE_ROOT:-GasFlow-Backups}"
else
  DEFAULT_ROOT="/mnt/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/${GASFLOW_BACKUP_RELATIVE_ROOT:-GasFlow-Backups}"
fi
DEST_ROOT="${GASFLOW_BACKUP_DEST:-$DEFAULT_ROOT}"
WA_CONTAINER="${WHATSAPP_CONTAINER:-gasflow-hs-lab-whatsapp}"

say() { printf '%s %s\n' "$(date -Is)" "$*"; }
fail() { say "FAIL: $*"; exit 1; }
preflight_fail() { say "PREFLIGHT: $*"; exit 3; }

BUNDLE="${1:-}"
if [[ -z "$BUNDLE" ]]; then
  [[ -d "$DEST_ROOT" ]] || preflight_fail "destino $DEST_ROOT indisponivel"
  BUNDLE="$(ls -1dt "$DEST_ROOT"/*/ 2>/dev/null | while read -r b; do
      [[ -f "$b/STATUS" ]] && grep -q '^COMPLETO' "$b/STATUS" && echo "$b" && break
    done)"
  BUNDLE="${BUNDLE%/}"
fi
[[ -n "$BUNDLE" && -d "$BUNDLE" ]] || preflight_fail "nenhum bundle COMPLETO encontrado"
[[ -f "$BUNDLE/manifest.json" ]] || preflight_fail "manifest.json ausente"

say "bundle=$(basename "$BUNDLE")"

DB_REL="$(python - "$BUNDLE/manifest.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for c in m.get("components", []):
    if c.get("name") == "whatsapp_db" and c.get("status") == "ok":
        print(c["file"]); break
PY
)"
[[ -n "$DB_REL" ]] || fail "manifesto nao declara whatsapp_db valido"
SRC="$BUNDLE/$DB_REL"
[[ -f "$SRC" ]] || fail "artefato ausente no SSD: $DB_REL"

EXPECTED="$(python - "$BUNDLE/manifest.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for c in m.get("components", []):
    if c.get("name") == "whatsapp_db":
        print(c.get("sha256", "")); break
PY
)"
ACTUAL="$(sha256sum "$SRC" | awk '{print $1}')"
[[ -n "$EXPECTED" && "$EXPECTED" = "$ACTUAL" ]] || fail "SHA-256 do app.db no SSD diverge do manifesto"
say "PASS sha256 do app.db no SSD confere ($ACTUAL)"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
if [[ "$DB_REL" == *.gpg ]]; then
  # Bundle cifrado: decifra direto no diretorio temporario 0700 e confere o
  # hash do texto claro registrado no manifesto antes de qualquer leitura.
  command -v gpg >/dev/null 2>&1 || fail "app.db cifrado e gpg indisponivel nesta maquina"
  gpg --batch --with-colons --list-secret-keys 2>/dev/null | grep -q '^sec:' \
    || fail "app.db cifrado e o chaveiro nao tem chave privada (importe a chave de recuperacao)"
  chmod 700 "$TMP" 2>/dev/null || true
  gpg --batch --quiet --decrypt "$SRC" > "$TMP/app.db" 2>"$TMP/gpg.err" \
    || fail "descriptografia falhou (chave privada ausente/incorreta): $(tail -1 "$TMP/gpg.err" 2>/dev/null)"
  PLAIN_SHA="$(sha256sum "$TMP/app.db" | awk '{print $1}')"
  WANT_PLAIN="$(python - "$BUNDLE/manifest.json" "$DB_REL" <<'PY'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
print((m.get("encryption") or {}).get("plaintext_sha256", {}).get(sys.argv[2], ""))
PY
)"
  [[ -n "$WANT_PLAIN" && "$WANT_PLAIN" = "$PLAIN_SHA" ]] \
    || fail "texto claro decifrado nao corresponde ao manifest.encryption.plaintext_sha256"
  say "PASS app.db cifrado decifrado em diretorio 0700; sha256 do texto claro confere"
else
  cp -f "$SRC" "$TMP/app.db" || fail "falha ao copiar para diretorio temporario"
fi
say "PASS copia isolada para diretorio temporario ($(stat -c %s "$TMP/app.db") bytes)"

python - "$TMP/app.db" <<'PY'
import sqlite3, sys

REQUIRED = ["contacts", "lists", "list_contacts", "customers", "contact_preferences",
            "campaigns", "campaign_recipients", "send_history", "send_counters"]
db = sys.argv[1]
conn = sqlite3.connect(db)
try:
    check = conn.execute("PRAGMA quick_check").fetchone()[0]
    print(f"quick_check={check}")
    if check != "ok":
        raise SystemExit("FAIL quick_check != ok")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    print(f"tabelas={len(tables)}")
    missing = [t for t in REQUIRED if t not in tables]
    if missing:
        raise SystemExit("FAIL tabelas ausentes: " + ", ".join(missing))
    for t in ("lists", "contacts", "list_contacts", "customers", "campaigns", "send_history"):
        print(f"{t}={conn.execute(f'select count(*) from {t}').fetchone()[0]}")
    print("PASS estrutura e leitura do SQLite restaurado")
finally:
    conn.close()
PY
PY_RC=$?
(( PY_RC == 0 )) || fail "validacao do SQLite restaurado falhou"

# Comparacao com o banco vivo (somente leitura, sem tocar no volume)
if docker inspect "$WA_CONTAINER" >/dev/null 2>&1; then
  LIVE="$(docker exec "$WA_CONTAINER" node --input-type=module -e '
import { DatabaseSync } from "node:sqlite";
import { existsSync } from "node:fs";
const legacy = "/app/data/app.db";
const canonical = "/app/data/gasflow_whatsapp.sqlite3";
const configured = (process.env.WA_DB_PATH || "").trim();
const src = configured || (existsSync("/app/data/app.db") ? (existsSync(canonical) ? canonical : legacy) : canonical);
const db = new DatabaseSync(src, { readOnly: true });
const out = {};
for (const t of ["lists","contacts","campaigns","send_history"]) {
  try { out[t] = db.prepare(`select count(*) as n from ${t}`).get().n; } catch { out[t] = null; }
}
db.close();
console.log(JSON.stringify(out));
' 2>/dev/null | tr -d '\r' | tail -n1)"
  if [[ -n "$LIVE" ]]; then
    say "vivo=$LIVE"
    cmp_rc=0
    for t in lists contacts campaigns send_history; do
      live_n="$(printf '%s' "$LIVE" | python -c "import json,sys; print(json.load(sys.stdin).get('$t'))" 2>/dev/null)"
      rest_n="$(python - "$TMP/app.db" "$t" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
print(c.execute(f"select count(*) from {sys.argv[2]}").fetchone()[0])
c.close()
PY
)"
      if [[ "$live_n" = "$rest_n" ]]; then
        say "PASS contagem $t restaurado=$rest_n vivo=$live_n"
      else
        say "FAIL contagem $t restaurado=$rest_n vivo=$live_n"; cmp_rc=1
      fi
    done
    (( cmp_rc == 0 )) || fail "contagens divergem do banco vivo"
  else
    say "AVISO: nao foi possivel ler contagens do banco vivo para comparar"
  fi
else
  say "AVISO: container $WA_CONTAINER ausente — comparacao com vivo nao executada"
fi

say "PASS restore WhatsApp verificado a partir do SSD"
exit 0
