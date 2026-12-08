#!/usr/bin/env bash
# =====================================================================
# GasFlow — verificação de integridade dos backups (P0-A)
#
# Percorre os diretórios de backup, confere o SHA-256 de cada artefato
# contra o sidecar e publica um relatório JSON consumido pelo backend.
#
# Compatibilidade com backups antigos:
#   - sidecars cujo nome interno diverge do arquivo (defeito dos backups
#     semanais) são aceitos pelo HASH e podem ter o nome corrigido;
#   - sidecar ausente/inválido não invalida o arquivo de imediato: fica
#     como "reparável" (nunca é apagado);
#   - hash divergente é sempre reportado como corrupção.
#
# Reparo é SIMULAÇÃO por padrão:
#   --repair-sidecars           mostra o que faria
#   --repair-sidecars --apply   grava sidecars (nunca altera o artefato)
#
# Nunca remove arquivo. Exit: 0 tudo íntegro · 1 há problema · 2 sem diretório.
#
# Uso:
#   bash verify-backup-integrity.sh [--repair-sidecars] [--apply] [DIR...]
# =====================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB_DIR=""
for _lib in "${GASFLOW_BACKUP_LIB_DIR:-}" "$SCRIPT_DIR/lib" "/usr/local/lib/gasflow/backup"; do
  [[ -n "$_lib" && -f "$_lib/backup-common.sh" ]] || continue
  LIB_DIR="$_lib"; break
done
[[ -n "$LIB_DIR" ]] || { echo "ERRO: backup-common.sh ausente" >&2; exit 2; }
# shellcheck source=lib/backup-common.sh
source "$LIB_DIR/backup-common.sh"

BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
STATE_DIR="${GASFLOW_BACKUP_STATE:-/var/lib/gasflow/backup}"
REPAIR=0; APPLY=0
DIRS=()
for arg in "$@"; do
  case "$arg" in
    --repair-sidecars) REPAIR=1 ;;
    --apply) APPLY=1 ;;
    -h|--help) sed -n '1,30p' "$0"; exit 0 ;;
    *) DIRS+=("$arg") ;;
  esac
done
mkdir -p "$STATE_DIR" 2>/dev/null || true
export BK_LOG="$STATE_DIR/integrity.log"
[[ "$REPAIR" = "1" && "$APPLY" = "1" ]] && BK_REPAIR_APPLY=1

if (( ${#DIRS[@]} == 0 )); then
  DIRS=("$BACKUP_ROOT/daily" "$BACKUP_ROOT/weekly")
fi

bk_log "=== verificação de integridade (repair=$REPAIR apply=$APPLY) ==="

TMP_REPORT="$(mktemp)"
trap 'rm -f "$TMP_REPORT"' EXIT
: > "$TMP_REPORT"
HAVE_DIR=0; PROBLEMS=0

for dir in "${DIRS[@]}"; do
  if [[ ! -d "$dir" ]]; then
    bk_log "diretório inexistente: $dir"
    continue
  fi
  HAVE_DIR=1
  total=0; ok=0; repaired=0
  while IFS= read -r f; do
    total=$((total + 1))
    state="$(bk_artifact_state "$f")"
    case "$state" in
      ok)
        ok=$((ok + 1))
        if [[ "$REPAIR" = "1" ]]; then
          # Sidecar válido mas com nome divergente (legado semanal).
          if [[ "$(bk_sidecar_name "$(bk_sidecar_path "$f")")" != "$(basename -- "$f")" ]]; then
            bk_repair_sidecar "$f" "$([[ "$APPLY" = 1 ]] && echo 1 || echo 0)" || true
            repaired=$((repaired + 1))
          fi
        fi
        ;;
      hash-mismatch|unreadable)
        PROBLEMS=$((PROBLEMS + 1))
        printf '%s\t%s\t%s\n' "$dir" "$(basename -- "$f")" "$state" >> "$TMP_REPORT"
        bk_log "CORROMPIDO: $dir/$(basename -- "$f") ($state)"
        ;;
      *)
        if [[ "$REPAIR" = "1" ]]; then
          bk_repair_sidecar "$f" "$([[ "$APPLY" = 1 ]] && echo 1 || echo 0)" || true
          if [[ "$(bk_artifact_state "$f")" == "ok" ]]; then
            repaired=$((repaired + 1))
          else
            PROBLEMS=$((PROBLEMS + 1))
          fi
        else
          bk_log "PENDENTE: $dir/$(basename -- "$f") ($state)"
          PROBLEMS=$((PROBLEMS + 1))
        fi
        ;;
    esac
  done < <(find "$dir" -maxdepth 1 -type f \( -name '*.dump' -o -name '*.tar.gz' \) -print0 2>/dev/null \
             | xargs -0 -r -n1 printf '%s\n')

  bk_log "$dir: total=$total integros=$ok reparados=$repaired"
done

STATUS="ok"
[[ "$PROBLEMS" -gt 0 ]] && STATUS="degraded"
(( HAVE_DIR == 0 )) && STATUS="unavailable"

export VI_STATUS="$STATUS" VI_PROBLEMS="$PROBLEMS" VI_REPAIR="$REPAIR" VI_APPLY="$APPLY" \
       VI_DIRS="$(printf '%s\n' "${DIRS[@]}")" VI_TMP="$TMP_REPORT"
REPORT="$(python3 - <<'PY'
import json, os
e = os.environ
issues = []
for line in open(e["VI_TMP"], encoding="utf-8"):
    parts = line.rstrip("\n").split("\t")
    if len(parts) == 3:
        issues.append({"directory": parts[0], "artifact": parts[1], "state": parts[2]})
print(json.dumps({
    "schema_version": "gasflow-backup-integrity/1",
    "checked_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
    "status": e.get("VI_STATUS"),
    "problem_count": int(e.get("VI_PROBLEMS") or 0),
    "repair_mode": {"enabled": e.get("VI_REPAIR") == "1", "applied": e.get("VI_APPLY") == "1"},
    "directories": [d for d in (e.get("VI_DIRS") or "").splitlines() if d],
    "issues": issues,
}, ensure_ascii=False, indent=2))
PY
)"
printf '%s\n' "$REPORT" > "$STATE_DIR/integrity.json.tmp.$$" && mv -f "$STATE_DIR/integrity.json.tmp.$$" "$STATE_DIR/integrity.json"
chmod 600 "$STATE_DIR/integrity.json" 2>/dev/null || true

bk_log "resultado: status=$STATUS problemas=$PROBLEMS"
case "$STATUS" in
  ok) exit 0 ;;
  unavailable) exit 2 ;;
  *) exit 1 ;;
esac
