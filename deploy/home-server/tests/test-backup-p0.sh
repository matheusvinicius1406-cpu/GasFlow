#!/usr/bin/env bash
# =====================================================================
# Testes P0-A / P0-B / P0-C — executáveis SEM Docker e SEM disco externo
#
# Nada aqui toca /var/backups, /mnt/*, o app.db do WhatsApp ou o banco
# real: tudo roda em mktemp -d. O "docker" é um shim local e o destino
# externo é um diretório temporário em modo sandbox.
#
# Uso: bash deploy/home-server/tests/test-backup-p0.sh
# Exit: 0 todos passaram · 1 alguma falha
# =====================================================================
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(cd "$HERE/.." && pwd)"
TEST_TMP="$(mktemp -d)"
trap 'rm -rf "$TEST_TMP"' EXIT

PASS=0
FAIL=0
ok()   { PASS=$((PASS + 1)); printf 'ok   %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); printf 'FAIL %s\n' "$1"; }
check() { # check <descrição> <comando...>
  local desc="$1"; shift
  if "$@" >/dev/null 2>&1; then ok "$desc"; else bad "$desc"; fi
}
check_fail() { # check_fail <descrição> <comando...> (espera exit != 0)
  local desc="$1"; shift
  if "$@" >/dev/null 2>&1; then bad "$desc (deveria falhar)"; else ok "$desc"; fi
}
check_eq() { # check_eq <desc> <esperado> <atual>
  if [[ "$2" == "$3" ]]; then ok "$1"; else bad "$1 (esperado='$2' atual='$3')"; fi
}

# shellcheck source=../lib/backup-common.sh
source "$DEPLOY_DIR/lib/backup-common.sh"
# shellcheck source=../lib/external-disk.sh
source "$DEPLOY_DIR/lib/external-disk.sh"
export BK_LOG="$TEST_TMP/test.log"

printf '\n== P0-A: sidecars e integridade ==\n'

ART="$TEST_TMP/dir com espaco/backup_20260101_030000.dump"
mkdir -p "$(dirname "$ART")"
printf 'conteudo-do-dump\n' > "$ART"

HASH="$(bk_write_sidecar "$ART")"
check_eq "sidecar grava hash de 64 hex" "64" "${#HASH}"
check "sidecar gerado verifica" bk_verify_sidecar "$ART"
check "sha256sum -c aceita o sidecar" bash -c "cd '$(dirname "$ART")' && sha256sum -c '$(basename "$ART").sha256'"

# Sidecar legado com o nome do diário (defeito do backup semanal)
LEGACY="$TEST_TMP/weekly/gasflow_lab_2026W49.dump"
mkdir -p "$(dirname "$LEGACY")"
cp "$ART" "$LEGACY"
printf '%s  %s\n' "$(bk_sha256 "$LEGACY")" "gasflow_lab_20260101_030000.dump" > "$LEGACY.sha256"
check_eq "sidecar legado (nome divergente) ainda valida pelo hash" "ok" "$(bk_artifact_state "$LEGACY")"
check "sha256sum -c falharia no legado" bash -c "! (cd '$(dirname "$LEGACY")' && sha256sum -c '$(basename "$LEGACY").sha256')"

BK_REPAIR_APPLY=0 bk_repair_sidecar "$LEGACY" 0 >/dev/null 2>&1
check_eq "reparo em simulação NÃO altera o sidecar" "gasflow_lab_20260101_030000.dump" "$(bk_sidecar_name "$LEGACY.sha256")"
bk_repair_sidecar "$LEGACY" 1 >/dev/null 2>&1
check_eq "reparo aplicado corrige o nome do sidecar" "gasflow_lab_2026W49.dump" "$(bk_sidecar_name "$LEGACY.sha256")"

CORRUPT="$TEST_TMP/corrupt.dump"
printf 'original\n' > "$CORRUPT"
bk_write_sidecar "$CORRUPT" >/dev/null
printf 'adulterado\n' > "$CORRUPT"
check_eq "adulteração detectada" "hash-mismatch" "$(bk_artifact_state "$CORRUPT")"
check_fail "reparo não 'conserta' hash divergente" env GASFLOW_BACKUP_STATE="$TEST_TMP/state-corrupt" \
  bash "$DEPLOY_DIR/verify-backup-integrity.sh" "$TEST_TMP"

printf '\n== P0-A: retenção conservadora ==\n'
RET="$TEST_TMP/ret/daily"
mkdir -p "$RET"
for i in 1 2 3 4 5 6; do
  f="$RET/gasflow_lab_2026010${i}_030000.dump"
  printf 'dump-%s\n' "$i" > "$f"
  bk_write_sidecar "$f" >/dev/null
  touch -d "2026-01-0${i} 03:00:00" "$f"
done
# Um arquivo antigo SEM hash válido deve sobreviver à retenção.
INVALID="$RET/gasflow_lab_20251231_030000.dump"
printf 'sem-hash\n' > "$INVALID"
touch -d "2025-12-31 03:00:00" "$INVALID"

bk_retention "$RET" 4 'gasflow_lab_*.dump' 3
COUNT="$(find "$RET" -name 'gasflow_lab_*.dump' | wc -l | tr -d ' ')"
check_eq "retenção keep=4 removeu 2 válidos e preservou o sem hash" "5" "$COUNT"
check "arquivo sem hash preservado" test -f "$INVALID"
check "mais novo preservado" test -f "$RET/gasflow_lab_20260106_030000.dump"

printf '\n== P0-B: destino externo ==\n'
TARGET="$TEST_TMP/target dir"
mkdir -p "$TARGET"
export GASFLOW_BACKUP_TEST_SANDBOX=1
check "sandbox: diretório normal é aceito" ed_validate_target "$TARGET" ""
check_eq "sandbox: destino ok" "ok" "$ED_STATUS"

LINK="$TEST_TMP/link-target"
ln -s "$TARGET" "$LINK"
check_fail "destino symlink é recusado" ed_validate_target "$LINK" ""
check_eq "motivo do symlink" "symlink-destination" "$ED_STATUS"

check_fail "destino ausente é recusado" ed_validate_target "$TEST_TMP/missing" ""
check_eq "motivo do ausente" "not-mounted" "$ED_STATUS"

# Mesmo device do sistema nunca conta como externo (fora do sandbox).
ED_DEVICE_ID="$ED_SYSTEM_DEVICE_ID"
check_fail "mesmo device do sistema é recusado" ed_check_not_system_device "$TARGET"
check_eq "motivo do mesmo device" "same-device-as-system" "$ED_STATUS"

check_fail "revalidação detecta destino removido" ed_revalidate "$TEST_TMP/missing" ""
unset GASFLOW_BACKUP_TEST_SANDBOX

printf '\n== P0-C: orquestrador ==\n'
ORCH="$DEPLOY_DIR/backup-orchestrator.sh"
ST="$TEST_TMP/state"
export GASFLOW_BACKUP_STATE="$ST"
export BACKUP_ROOT="$TEST_TMP/local-backups"
mkdir -p "$BACKUP_ROOT/daily"

make_local_ok() {
  local root="$1"
  mkdir -p "$root/daily"
  local f="$root/daily/gasflow_lab_$(date +%Y%m%d_%H%M%S).dump"
  printf 'fake dump\n' > "$f"
  bk_write_sidecar "$f" >/dev/null
}

# 1) local falha → failed, nada externo
FAKE_FAIL="$TEST_TMP/fake-local-fail.sh"
printf '#!/usr/bin/env bash\nexit 1\n' > "$FAKE_FAIL"
OUT="$(BACKUP_LOCAL_CMD="$FAKE_FAIL" bash "$ORCH" 2>&1)"; RC=$?
check_eq "local falho → exit 1 (failed)" "1" "$RC"
check_eq "status publicado é failed" "failed" "$(python3 -c 'import json;print(json.load(open("'"$ST"'/status.json"))["status"])')"
check_eq "SSD não é tentado sem backup local" "skipped" "$(python3 -c 'import json;print(json.load(open("'"$ST"'/status.json"))["destinations"][0]["status"])')"

# 2) local ok, réplicas indisponíveis → partial (nunca complete)
FAKE_OK="$TEST_TMP/fake-local-ok.sh"
cat > "$FAKE_OK" <<EOF
#!/usr/bin/env bash
set -e
root="\${BACKUP_ROOT:?}"
mkdir -p "\$root/daily"
f="\$root/daily/gasflow_lab_\$(date +%Y%m%d_%H%M%S).dump"
printf 'fake dump %s\n' "\$(date +%s%N)" > "\$f"
sha256sum -- "\$f" | sed "s| .*/|  |" > "\$f.sha256"
EOF
chmod +x "$FAKE_OK" "$FAKE_FAIL"

OUT="$(BACKUP_LOCAL_CMD="$FAKE_OK" DEST_ROOT="$TEST_TMP/nao-montado" SECONDARY_DEST_ROOT="$TEST_TMP/nao-montado-2" bash "$ORCH" 2>&1)"; RC=$?
check_eq "local ok + réplicas ausentes → exit 2 (partial)" "2" "$RC"
check_eq "status é partial" "partial" "$(python3 -c 'import json;print(json.load(open("'"$ST"'/status.json"))["status"])')"
check_eq "ssd=0 não vira complete" "unavailable" "$(python3 -c 'import json;print(json.load(open("'"$ST"'/status.json"))["destinations"][0]["status"])')"

# 3) réplica SSD simulada (bundle COMPLETO + manifesto) → complete
SSD_DIR="$TEST_TMP/ssd"
SEC_DIR="$TEST_TMP/secondary"
mkdir -p "$SSD_DIR" "$SEC_DIR"
FAKE_SSD="$TEST_TMP/fake-ssd.sh"
cat > "$FAKE_SSD" <<'EOF'
#!/usr/bin/env bash
set -e
dest="${GASFLOW_BACKUP_DEST:?}"
bundle="$dest/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$bundle/postgres"
printf 'dump\n' > "$bundle/postgres/gasflow_lab.dump"
printf 'COMPLETO\nexit_code=0\n' > "$bundle/STATUS"
( cd "$bundle" && find . -type f ! -name MANIFEST.sha256 -print0 | sort -z | xargs -0 sha256sum > MANIFEST.sha256 )
EOF
FAKE_SEC="$TEST_TMP/fake-secondary.sh"
cat > "$FAKE_SEC" <<'EOF'
#!/usr/bin/env bash
set -e
dest="${DEST_ROOT:?}"
bundle="$dest/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$bundle/dump"
printf 'dump\n' > "$bundle/dump/gasflow_lab.dump"
printf 'bundle=test\n' > "$bundle/OK"
( cd "$bundle" && find . -type f ! -name MANIFEST.sha256 -print0 | sort -z | xargs -0 sha256sum > MANIFEST.sha256 )
EOF

OUT="$(GASFLOW_BACKUP_TEST_SANDBOX=1 BACKUP_LOCAL_CMD="$FAKE_OK" BACKUP_SSD_CMD="$FAKE_SSD" \
  BACKUP_SECONDARY_CMD="$FAKE_SEC" DEST_ROOT="$SSD_DIR" SECONDARY_DEST_ROOT="$SEC_DIR" \
  bash "$ORCH" 2>&1)"; RC=$?
check_eq "local + 2 réplicas verificadas → exit 0 (complete)" "0" "$RC"
check_eq "status é complete" "complete" "$(python3 -c 'import json;print(json.load(open("'"$ST"'/status.json"))["status"])')"

# 4) réplica obrigatória falha → partial, mesmo com local válido
OUT="$(GASFLOW_BACKUP_TEST_SANDBOX=1 BACKUP_LOCAL_CMD="$FAKE_OK" BACKUP_SSD_CMD="$FAKE_SSD" \
  BACKUP_SECONDARY_CMD="$FAKE_SEC" DEST_ROOT="$SSD_DIR" SECONDARY_DEST_ROOT="$TEST_TMP/ausente" \
  bash "$ORCH" 2>&1)"; RC=$?
check_eq "segunda cópia ausente → exit 2 (partial)" "2" "$RC"
check_eq "SSD permanece ok no relatório" "ok" "$(python3 -c 'import json;print(json.load(open("'"$ST"'/status.json"))["destinations"][0]["status"])')"
check_eq "segunda cópia registrada como indisponível" "unavailable" "$(python3 -c 'import json;print(json.load(open("'"$ST"'/status.json"))["destinations"][1]["status"])')"
check "histórico append-only existe" test -s "$ST/runs.jsonl"

printf '\n== backup-lab.sh real (docker simulado) ==\n'
LAB="$TEST_TMP/lab"
mkdir -p "$LAB/bin" "$LAB/backups"
cat > "$LAB/bin/docker" <<'EOF'
#!/usr/bin/env bash
case "$1" in
  inspect)
    if [[ "$*" == *"Health.Status"* ]]; then echo healthy; exit 0; fi
    if [[ "$*" == *"gasflow-hs-lab-whatsapp"* ]]; then exit 1; fi
    exit 0 ;;
  exec)
    if [[ "$*" == *"pg_dump"* ]]; then printf 'PGDUMP-FAKE-CONTENT\n'; exit 0; fi
    if [[ "$*" == *"pg_restore -l"* ]]; then printf '1; 0 0 TABLE DATA public orders postgres\n'; exit 0; fi
    exit 0 ;;
  *) exit 0 ;;
esac
EOF
chmod +x "$LAB/bin/docker"

# date falso: domingo (ISO day 7) para exercitar o caminho semanal
cat > "$LAB/bin/date" <<'EOF'
#!/usr/bin/env bash
for a in "$@"; do
  if [[ "$a" == "+%u" ]]; then echo 7; exit 0; fi
done
exec /bin/date "$@"
EOF
chmod +x "$LAB/bin/date"

# 6 dumps antigos válidos + 1 inválido para checar retenção no script real
for i in 1 2 3 4 5 6; do
  f="$LAB/backups/daily/gasflow_lab_2026010${i}_030000.dump"
  mkdir -p "$LAB/backups/daily"
  printf 'old-%s\n' "$i" > "$f"
  bk_write_sidecar "$f" >/dev/null
  touch -d "2026-01-0${i} 03:00:00" "$f"
done
printf 'sem-hash\n' > "$LAB/backups/daily/gasflow_lab_20251231_030000.dump"
touch -d "2025-12-31 03:00:00" "$LAB/backups/daily/gasflow_lab_20251231_030000.dump"

PATH="$LAB/bin:$PATH" BACKUP_ROOT="$LAB/backups" LOG_FILE="$LAB/backup.log" \
  DAILY_KEEP=4 WEEKLY_KEEP=4 bash "$DEPLOY_DIR/backup-lab.sh" >/dev/null 2>&1
LAB_RC=$?
check_eq "backup-lab sem WhatsApp → exit 2 (parcial)" "2" "$LAB_RC"

NEWEST="$(find "$LAB/backups/daily" -name 'gasflow_lab_*.dump' -printf '%T@ %p\n' | sort -rn | head -1 | cut -d' ' -f2-)"
check_eq "dump mais novo tem sidecar válido" "ok" "$(bk_artifact_state "$NEWEST")"
check "dump sem hash antigo preservado pela retenção" test -f "$LAB/backups/daily/gasflow_lab_20251231_030000.dump"

WEEKLY_COUNT="$(find "$LAB/backups/weekly" -name '*.dump' 2>/dev/null | wc -l | tr -d ' ')"
check_eq "backup semanal criado no domingo" "1" "$WEEKLY_COUNT"
WEEKLY_FILE="$(find "$LAB/backups/weekly" -name '*.dump' | head -1)"
check_eq "sidecar semanal referencia o próprio arquivo" "$(basename "$WEEKLY_FILE")" "$(bk_sidecar_name "$WEEKLY_FILE.sha256")"
check "sha256sum -c funciona no diretório semanal (regressão P0-A)" \
  bash -c "cd '$LAB/backups/weekly' && sha256sum -c '$(basename "$WEEKLY_FILE").sha256'"

printf '\n== verificação de integridade ==\n'
GASFLOW_BACKUP_STATE="$TEST_TMP/int-state" bash "$DEPLOY_DIR/verify-backup-integrity.sh" "$LAB/backups/weekly" >/dev/null 2>&1
check_eq "verificador: diretório semanal íntegro" "0" "$?"

printf '\n----------------------------------------\n'
printf 'passaram: %d · falharam: %d\n' "$PASS" "$FAIL"
(( FAIL == 0 )) || exit 1
exit 0
