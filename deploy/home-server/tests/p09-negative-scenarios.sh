#!/usr/bin/env bash
# =====================================================================
# GasFlow — P0.9 cenarios negativos (Fase G)
#
# Executa 12 cenarios e exige o comportamento documentado. Os testes que
# gravam usam diretorio sandbox (GASFLOW_BACKUP_TEST_SANDBOX=1); os testes
# de identidade rodam contra o SSD real apenas em modo leitura e provam que
# NADA foi escrito quando o disco e invalido.
#
# Uso: bash deploy/home-server/tests/p09-negative-scenarios.sh
# Exit: 0 todos os cenarios PASS, 1 alguma divergencia
# =====================================================================
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$REPO_ROOT" || exit 1
BACKUP="$REPO_ROOT/deploy/home-server/backup-ssd.sh"
RESTORE_PG="$REPO_ROOT/deploy/home-server/restore-verify-ssd-postgres.sh"
RESTORE_WA="$REPO_ROOT/deploy/home-server/restore-verify-ssd-whatsapp.sh"
SSD="/d/GasFlow-Backups"

SB="$(mktemp -d)"
trap 'rm -rf "$SB"' EXIT
FAILS=0
PASSES=0
report() { # report <id> <PASS|FAIL> <detalhe>
  if [[ "$2" = "PASS" ]]; then PASSES=$((PASSES+1)); else FAILS=$((FAILS+1)); fi
  printf 'SCENARIO %-2s %-4s %s\n' "$1" "$2" "$3"
}

new_dest() { local d="$SB/dest-$1"; mkdir -p "$d"; printf '%s' "$d"; }
run_backup() { # run_backup <dest> [extra env...]
  local dest="$1"; shift
  ( cd "$REPO_ROOT" && env GASFLOW_BACKUP_STATE="$SB/state" GASFLOW_BACKUP_DEST="$dest" \
      GASFLOW_BACKUP_TEST_SANDBOX=1 "$@" bash "$BACKUP" ) >"$SB/last.log" 2>&1
  echo $?
}

# ── 1. SSD desconectado ──────────────────────────────────────────────
out=$SB/nonexistent
( cd "$REPO_ROOT" && env GASFLOW_BACKUP_STATE="$SB/state" GASFLOW_BACKUP_DEST="$out" \
    bash "$BACKUP" ) >"$SB/s1.log" 2>&1
rc=$?
if (( rc == 3 )) && grep -q "destino inexistente\|IDENTIDADE" "$SB/s1.log"; then
  report 1 PASS "exit=3 sem escrever (destino ausente)"
else
  report 1 FAIL "exit=$rc (esperado 3 com destino ausente)"; tail -3 "$SB/s1.log"
fi

# ── 2. SSD com identificador incorreto ───────────────────────────────
before=$(ls -1d "$SSD"/*/ 2>/dev/null | wc -l)
cat > "$SB/wrong.identity" <<'EOF'
GASFLOW_BACKUP_SERIAL=116AC2101219
GASFLOW_BACKUP_VOLUME_GUID=ffffffff-dead-beef-0000-000000000000
GASFLOW_BACKUP_MOUNT_WIN=D
GASFLOW_BACKUP_RELATIVE_ROOT=GasFlow-Backups
EOF
( cd "$REPO_ROOT" && env GASFLOW_BACKUP_STATE="$SB/state" \
    GASFLOW_BACKUP_IDENTITY="$SB/wrong.identity" bash "$BACKUP" ) >"$SB/s2.log" 2>&1
rc=$?
after=$(ls -1d "$SSD"/*/ 2>/dev/null | wc -l)
if (( rc == 3 )) && (( before == after )) && grep -q "GUID do volume" "$SB/s2.log"; then
  report 2 PASS "exit=3, GUID recusado, nenhum bundle novo no SSD ($before->$after)"
else
  report 2 FAIL "exit=$rc bundles $before->$after"
fi

# ── 3. Unidade montada em caminho inesperado ─────────────────────────
# Usa um subdiretorio que existe no SSD: a checagem de identidade passa e o
# que reprova e o caminho nao ser a raiz autorizada (nada e escrito).
EXISTING_SUB="$(ls -1d "$SSD"/*/ 2>/dev/null | head -1)"
EXISTING_SUB="${EXISTING_SUB%/}"
( cd "$REPO_ROOT" && env GASFLOW_BACKUP_STATE="$SB/state" \
    GASFLOW_BACKUP_DEST="$EXISTING_SUB" bash "$BACKUP" ) >"$SB/s3.log" 2>&1
rc=$?
if (( rc == 3 )) && grep -qi "caminho inesperado\|nao esta em" "$SB/s3.log"; then
  report 3 PASS "exit=3, caminho fora de /GasFlow-Backups recusado"
else
  report 3 FAIL "exit=$rc"; tail -3 "$SB/s3.log"
fi

# ── 4. Falta de espaco ───────────────────────────────────────────────
d=$(new_dest 4)
rc=$(run_backup "$d" MIN_FREE_MB=999999999)
if (( rc == 3 )) && grep -q "ESPACO" "$SB/last.log"; then
  report 4 PASS "exit=3, espaco insuficiente detectado (nada gravado)"
else
  report 4 FAIL "exit=$rc"; tail -3 "$SB/last.log"
fi

# ── 5. PostgreSQL indisponivel ───────────────────────────────────────
d=$(new_dest 5)
rc=$(run_backup "$d" PG_CONTAINER=gasflow-hs-lab-postgres-inexistente)
st="$(cat "$d"/*/STATUS 2>/dev/null | head -1 | tr -d '\r')"
if (( rc == 2 )) && [[ "$st" = "PARCIAL" ]]; then
  report 5 PASS "exit=2 PARCIAL (WhatsApp ok, PostgreSQL ausente)"
else
  report 5 FAIL "exit=$rc status='$st'"; tail -3 "$SB/last.log"
fi

# ── 6. WhatsApp indisponivel ─────────────────────────────────────────
d=$(new_dest 6)
rc=$(run_backup "$d" WHATSAPP_CONTAINER=gasflow-hs-lab-whatsapp-inexistente)
st="$(cat "$d"/*/STATUS 2>/dev/null | head -1 | tr -d '\r')"
if (( rc == 2 )) && [[ "$st" = "PARCIAL" ]]; then
  report 6 PASS "exit=2 PARCIAL (PostgreSQL ok, WhatsApp ausente)"
else
  report 6 FAIL "exit=$rc status='$st'"; tail -3 "$SB/last.log"
fi

# ── bundles sinteticos para 7 e 8 ────────────────────────────────────
REF_BUNDLE="$(ls -1dt "$SSD"/*/ 2>/dev/null | while read -r b; do
  [[ -f "$b/STATUS" ]] && grep -q '^COMPLETO' "$b/STATUS" && echo "$b" && break; done)"
REF_BUNDLE="${REF_BUNDLE%/}"

make_bundle() { # make_bundle <dir> <pg_file> <wa_file>
  local dir="$1" pg="$2" wa="$3"
  mkdir -p "$dir/postgres" "$dir/whatsapp"
  [[ -n "$pg" ]] && cp -f "$pg" "$dir/postgres/dump.dump"
  [[ -n "$wa" ]] && cp -f "$wa" "$dir/whatsapp/app.db"
  python - "$dir" <<'PY'
import hashlib, json, os, sys
d = sys.argv[1]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()
comps = []
for name, rel in (("postgres_dump", "postgres/dump.dump"), ("whatsapp_db", "whatsapp/app.db")):
    p = os.path.join(d, rel)
    if os.path.isfile(p):
        comps.append({"name": name, "required": True, "status": "ok", "file": rel,
                      "size_bytes": os.path.getsize(p), "sha256": sha(p)})
json.dump({"schema_version": "gasflow-backup/1", "backup_id": "synthetic", "status": "COMPLETO",
           "components": comps, "source": {"postgres_version": "16.15"}},
          open(os.path.join(d, "manifest.json"), "w", encoding="utf-8", newline="\n"), indent=2)
open(os.path.join(d, "STATUS"), "w", encoding="utf-8", newline="\n").write("COMPLETO\nexit_code=0\n")
PY
  (cd "$dir" && find . -type f ! -name MANIFEST.sha256 ! -name STATUS -print0 \
     | sort -z | xargs -0 sha256sum > MANIFEST.sha256)
}

# ── 7. SQLite inconsistente ──────────────────────────────────────────
if [[ -n "$REF_BUNDLE" && -f "$REF_BUNDLE/whatsapp/app.db" ]]; then
  d=$(new_dest 7)
  cp -f "$REF_BUNDLE/whatsapp/app.db" "$SB/broken.db"
  head -c 20000 "$SB/broken.db" > "$SB/trunc.db" && mv -f "$SB/trunc.db" "$SB/broken.db"
  make_bundle "$d/bundle" "" "$SB/broken.db"
  ( cd "$REPO_ROOT" && env GASFLOW_BACKUP_DEST="$d" \
      bash "$RESTORE_WA" "$d/bundle" ) >"$SB/s7.log" 2>&1
  rc=$?
  if (( rc == 1 )) && grep -q "quick_check\|malformed\|FAIL" "$SB/s7.log"; then
    report 7 PASS "SQLite corrompido rejeitado (exit=1)"
  else
    report 7 FAIL "exit=$rc"; tail -4 "$SB/s7.log"
  fi
else
  report 7 FAIL "sem bundle COMPLETO de referencia para gerar fixture"
fi

# ── 8. Dump PostgreSQL invalido ──────────────────────────────────────
if [[ -n "$REF_BUNDLE" ]]; then
  d=$(new_dest 8)
  PGREF="$(ls -1 "$REF_BUNDLE"/postgres/*.dump 2>/dev/null | head -1)"
  if [[ -n "$PGREF" ]]; then
    head -c 5000 "$PGREF" > "$SB/trunc.dump"
    make_bundle "$d/bundle" "$SB/trunc.dump" ""
    ( cd "$REPO_ROOT" && env GASFLOW_BACKUP_DEST="$d" \
        bash "$RESTORE_PG" "$d/bundle" ) >"$SB/s8.log" 2>&1
    rc=$?
    if (( rc == 1 )) && grep -q "FAIL" "$SB/s8.log"; then
      report 8 PASS "dump truncado nao restaura e e classificado FAIL (exit=1)"
    else
      report 8 FAIL "exit=$rc"; tail -4 "$SB/s8.log"
    fi
  else
    report 8 FAIL "sem dump de referencia"
  fi
else
  report 8 FAIL "sem bundle de referencia"
fi

# ── 9. Falha durante copia ───────────────────────────────────────────
d=$(new_dest 9)
rc=$(run_backup "$d" GASFLOW_BACKUP_FAULT=copy)
st="$(cat "$d"/*/STATUS 2>/dev/null | head -1 | tr -d '\r')"
if (( rc == 2 )) && [[ "$st" != "COMPLETO" ]]; then
  report 9 PASS "falha de copia nao vira sucesso (exit=2 status=$st)"
else
  report 9 FAIL "exit=$rc status='$st'"
fi

# ── 10. SHA-256 divergente ───────────────────────────────────────────
d=$(new_dest 10)
rc=$(run_backup "$d" GASFLOW_BACKUP_FAULT=tamper)
st="$(cat "$d"/*/STATUS 2>/dev/null | head -1 | tr -d '\r')"
if (( rc == 1 )) && [[ "$st" = "FALHOU" ]] && grep -q "HASH: divergencia" "$SB/last.log"; then
  report 10 PASS "divergencia de hash detectada e classificada FALHOU (exit=1)"
else
  report 10 FAIL "exit=$rc status='$st'"; tail -3 "$SB/last.log"
fi

# ── 11. Interrupcao durante a execucao ───────────────────────────────
d=$(new_dest 11)
rc=$(run_backup "$d" GASFLOW_BACKUP_FAULT=kill)
st="$(cat "$d"/*/STATUS 2>/dev/null | head -1 | tr -d '\r')"
if (( rc != 0 )) && [[ "$st" != "COMPLETO" ]] && [[ -d "$d" ]] && \
   ( cd "$REF_BUNDLE" && sha256sum -c MANIFEST.sha256 >/dev/null 2>&1 ); then
  report 11 PASS "interrupcao (exit=$rc) sem COMPLETO e bundle anterior intacto"
else
  report 11 FAIL "exit=$rc status='$st'"
fi

# ── 12. Agendamento executado automaticamente ────────────────────────
# Prova real: a ultima execucao agendada terminou com exit 0, o Task
# Scheduler registrou LastTaskResult=0 e o bundle que ela produziu existe no
# SSD com STATUS=COMPLETO. Apenas existir um arquivo de log NAO e prova:
# um log antigo de sucesso continua la mesmo depois de uma execucao que
# falhou ou foi morta pelo sistema.
SCHED_LOG="$HOME/.gasflow/backup-state/logs/scheduled-run.log"
s12_ok=0
if [[ ! -f "$SCHED_LOG" ]]; then
  s12_detail="log de execucao agendada ausente (rodar install-backup-ssd-task.ps1)"
else
  last_fim="$(grep -o 'fim exit=[0-9]*' "$SCHED_LOG" | tail -1)"
  last_id="$(grep -o 'bundle=.*GasFlow-Backups/[0-9_]*' "$SCHED_LOG" | sed -E 's#.*/##' | tail -1)"
  ltr="$(powershell.exe -NoProfile -NonInteractive -Command "try{(Get-ScheduledTaskInfo -TaskName 'GasFlow Backup SSD' -ErrorAction Stop).LastTaskResult}catch{'ERR'}" 2>/dev/null | tr -d '\r' | tail -1)"
  if [[ "$last_fim" = "fim exit=0" && "$ltr" = "0" && -n "$last_id" && -f "$SSD/$last_id/STATUS" ]] \
     && grep -q '^COMPLETO' "$SSD/$last_id/STATUS"; then
    s12_ok=1
    s12_detail="execucao agendada exit=0, LastTaskResult=0, bundle $last_id COMPLETO"
  else
    s12_detail="fim='${last_fim:-?}' LastTaskResult='${ltr:-?}' bundle='${last_id:-?}'"
  fi
fi
if (( s12_ok == 1 )); then
  report 12 PASS "$s12_detail"
else
  report 12 FAIL "$s12_detail"
fi

echo "-------------------------------------------"
echo "PASS=$PASSES FAIL=$FAILS"
(( FAILS == 0 )) || exit 1
exit 0
