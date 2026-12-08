#!/usr/bin/env bash
# =====================================================================
# GasFlow — orquestrador de backup (P0-C)
#
# Fluxo único, com estado final VERDADEIRO:
#   1. backup local (PostgreSQL + WhatsApp) e validação do artefato;
#   2. réplica no SSD externo (quando disponível e validada);
#   3. réplica na segunda cópia (quando disponível e validada);
#   4. conferência de checksums em CADA destino;
#   5. estado final: complete | partial | failed.
#
# Regras invioláveis:
#   - nenhuma falha externa impede o backup local;
#   - "ssd=0" e "secundaria=0" NUNCA resultam em "complete";
#   - "complete" exige todas as réplicas configuradas como obrigatórias;
#   - "partial" exige backup local válido;
#   - "failed" quando não há backup local válido.
#
# Uso:
#   bash deploy/home-server/backup-orchestrator.sh [--dry-run] [--local-only]
#
# Exit: 0 complete · 2 partial · 1 failed
#
# Env principais:
#   BACKUP_ROOT              default /var/backups/gasflow-lab
#   BACKUP_LOCAL_CMD         default deploy/home-server/backup-lab.sh
#   BACKUP_SSD_CMD           default deploy/home-server/backup-ssd.sh
#   BACKUP_SECONDARY_CMD     default deploy/home-server/backup-external-d.sh
#   GASFLOW_REQUIRED_REPLICAS  default "ssd,secondary"
#   GASFLOW_BACKUP_STATE     default /var/lib/gasflow/backup
#   DEST_ROOT / SECONDARY_DEST_ROOT / SECONDARY_IDENTITY
# =====================================================================
set -uo pipefail

_candidate_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ -f "$_candidate_root/docker-compose.homeserver.lab.yml" ]]; then
  REPO_ROOT="$_candidate_root"
else
  REPO_ROOT="${GASFLOW_REPO_ROOT:-/opt/gasflow}"
fi
cd "$REPO_ROOT" 2>/dev/null || true

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Biblioteca ao lado do script (repo) ou no diretório de instalação.
# Um script instalado sem a biblioteca aborta aqui, em vez de rodar degradado.
LIB_DIR=""
for _lib in "${GASFLOW_BACKUP_LIB_DIR:-}" "$SCRIPT_DIR/lib" "/usr/local/lib/gasflow/backup"; do
  [[ -n "$_lib" && -f "$_lib/backup-common.sh" ]] || continue
  LIB_DIR="$_lib"; break
done
[[ -n "$LIB_DIR" ]] || { echo "ERRO: backup-common.sh ausente (instale com install-lab-backup-timer.sh)" >&2; exit 1; }
# shellcheck source=lib/backup-common.sh
source "$LIB_DIR/backup-common.sh"
# shellcheck source=lib/external-disk.sh
source "$LIB_DIR/external-disk.sh"

BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
STATE_DIR="${GASFLOW_BACKUP_STATE:-/var/lib/gasflow/backup}"
# Repo (nomes originais) ou instalação (nomes em /usr/local/sbin).
_default_cmd() { local repo="$1" inst="$2"; [[ -f "$SCRIPT_DIR/$repo" ]] && printf '%s' "$SCRIPT_DIR/$repo" || printf '%s' "$inst"; }
LOCAL_CMD="${BACKUP_LOCAL_CMD:-$(_default_cmd backup-lab.sh /usr/local/sbin/gasflow-lab-backup.sh)}"
SSD_CMD="${BACKUP_SSD_CMD:-$(_default_cmd backup-ssd.sh /usr/local/sbin/gasflow-backup-ssd.sh)}"
SECONDARY_CMD="${BACKUP_SECONDARY_CMD:-$(_default_cmd backup-external-d.sh /usr/local/sbin/gasflow-backup-external.sh)}"
REQUIRED_REPLICAS="${GASFLOW_REQUIRED_REPLICAS:-ssd,secondary}"
# Identidades: no repo quando existirem; senão o arquivo instalado em
# /etc/gasflow (nunca criado automaticamente).
_default_identity() {
  local rel="deploy/home-server/$1" inst="/etc/gasflow/$2"
  if [[ -f "$REPO_ROOT/$rel" ]]; then printf '%s' "$REPO_ROOT/$rel"; else printf '%s' "$inst"; fi
}
SSD_IDENTITY="${GASFLOW_BACKUP_IDENTITY:-$(_default_identity backup-ssd.identity backup-ssd.identity)}"
SECONDARY_IDENTITY="${SECONDARY_IDENTITY:-$(_default_identity backup-secondary.identity backup-secondary.identity)}"
SECONDARY_DEST="${SECONDARY_DEST_ROOT:-/mnt/e/GasFlow-Backups}"

DRY_RUN=0
LOCAL_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --local-only) LOCAL_ONLY=1 ;;
    *) echo "arg desconhecido: $arg" >&2; exit 1 ;;
  esac
done

mkdir -p "$STATE_DIR" || { echo "não foi possível criar $STATE_DIR" >&2; exit 1; }
chmod 700 "$STATE_DIR" 2>/dev/null || true
export BK_LOG="$STATE_DIR/orchestrator.log"
STATUS_FILE="$STATE_DIR/status.json"
RUNS_FILE="$STATE_DIR/runs.jsonl"
LOCK_DIR="$STATE_DIR/orchestrator.lock"
MIN_LOCAL_DUMPS="${MIN_LOCAL_DUMPS:-1}"

bk_lock_acquire "$LOCK_DIR" || exit 2
trap 'bk_lock_release' EXIT INT TERM

STARTED_AT="$(bk_now)"
bk_log "=== orquestrador iniciado (dry_run=$DRY_RUN local_only=$LOCAL_ONLY) ==="

# ── helpers de réplica ──────────────────────────────────────────────
is_required() { case ",$REQUIRED_REPLICAS," in *",$1,"*) return 0 ;; *) return 1 ;; esac; }

# Verifica o bundle mais recente de um diretório de destino.
# Preenche REPLY_* e retorna 0 quando há prova de integridade.
BUNDLE_DIR=""; BUNDLE_STATUS=""; BUNDLE_FILES=0
verify_latest_bundle() {
  local root="$1"
  BUNDLE_DIR=""; BUNDLE_STATUS=""; BUNDLE_FILES=0
  [[ -d "$root" ]] || return 1
  local newest
  newest="$(find "$root" -maxdepth 1 -mindepth 1 -type d -printf '%T@ %p\n' 2>/dev/null \
    | LC_ALL=C sort -rn | head -1 | cut -d' ' -f2-)"
  [[ -n "$newest" ]] || return 1
  BUNDLE_DIR="$newest"
  BUNDLE_STATUS="$(head -1 "$newest/STATUS" 2>/dev/null | tr -d '\r')"
  # backup-external-d.sh publica OK sem STATUS; o marcador é a prova dele.
  if [[ -f "$newest/OK" ]]; then
    BUNDLE_STATUS="OK"
  fi
  if [[ -f "$newest/MANIFEST.sha256" ]]; then
    BUNDLE_FILES="$(wc -l < "$newest/MANIFEST.sha256" | tr -d ' ')"
    bk_verify_manifest "$newest" || return 1
    return 0
  fi
  [[ "$BUNDLE_STATUS" == "OK" ]] && return 0
  return 1
}

# ── 1. backup local (obrigatório) ───────────────────────────────────
LOCAL_OK=false; LOCAL_DETAIL=""; LOCAL_EXIT=1
LOCAL_DUMP=""; LOCAL_DUMP_BYTES=0; LOCAL_DUMP_SHA=""; LOCAL_WA_STATUS="unknown"
run_local() {
  if [[ ! -x "$LOCAL_CMD" && ! -f "$LOCAL_CMD" ]]; then
    LOCAL_DETAIL="comando local ausente: $LOCAL_CMD"; return 1
  fi
  if [[ "$DRY_RUN" = "1" ]]; then
    LOCAL_DETAIL="dry-run"; return 0
  fi
  local rc=0
  bash "$LOCAL_CMD" >> "$BK_LOG" 2>&1 || rc=$?
  LOCAL_EXIT="$rc"
  # 0 = completo · 2 = PostgreSQL ok, WhatsApp falhou · outro = falha
  if (( rc != 0 && rc != 2 )); then
    LOCAL_DETAIL="backup local falhou (exit=$rc)"; return 1
  fi
  LOCAL_DUMP="$(find "$BACKUP_ROOT/daily" -maxdepth 1 -type f -name 'gasflow_lab_*.dump' -printf '%T@ %p\n' 2>/dev/null \
    | LC_ALL=C sort -rn | head -1 | cut -d' ' -f2-)"
  [[ -n "$LOCAL_DUMP" && -s "$LOCAL_DUMP" ]] || { LOCAL_DETAIL="nenhum dump local produzido"; return 1; }
  if [[ "$(bk_artifact_state "$LOCAL_DUMP")" != "ok" ]]; then
    LOCAL_DETAIL="dump local sem hash válido ($(bk_artifact_state "$LOCAL_DUMP"))"; return 1
  fi
  LOCAL_DUMP_BYTES="$(stat -c %s -- "$LOCAL_DUMP")"
  LOCAL_DUMP_SHA="$(bk_sha256 "$LOCAL_DUMP")"
  if (( rc == 0 )); then LOCAL_WA_STATUS="ok"; else LOCAL_WA_STATUS="failed"; fi
  LOCAL_DETAIL="dump=$(basename -- "$LOCAL_DUMP") bytes=$LOCAL_DUMP_BYTES whatsapp=$LOCAL_WA_STATUS"
  return 0
}

if run_local; then LOCAL_OK=true; bk_log "LOCAL ok: $LOCAL_DETAIL"; else bk_log "LOCAL FALHOU: $LOCAL_DETAIL"; fi

# Sem backup local válido, nenhum destino externo é declarado.
SSD_STATUS="skipped"; SSD_DETAIL="backup local inválido"
SEC_STATUS="skipped"; SEC_DETAIL="backup local inválido"
SSD_JSON='{}'; SEC_JSON='{}'

# ── 2. SSD externo ──────────────────────────────────────────────────
run_ssd() {
  local dest="${DEST_ROOT:-${GASFLOW_BACKUP_DEST:-}}"
  is_required ssd && SSD_REQUIRED=true || SSD_REQUIRED=false

  if [[ "$LOCAL_ONLY" = "1" ]]; then SSD_STATUS="skipped"; SSD_DETAIL="--local-only"; return 0; fi
  if [[ "$DRY_RUN" = "1" ]]; then SSD_STATUS="dry-run"; SSD_DETAIL="nada foi escrito"; return 0; fi

  if [[ -z "$dest" ]]; then
    SSD_STATUS="unavailable"; SSD_DETAIL="destino SSD não configurado (DEST_ROOT/GASFLOW_BACKUP_DEST)"; return 1
  fi
  if [[ ! -f "$SSD_IDENTITY" && "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" != "1" ]]; then
    SSD_STATUS="unavailable"; SSD_DETAIL="identidade do SSD ausente ($SSD_IDENTITY) — não inventada"; return 1
  fi
  if [[ ! -d "$dest" ]]; then
    SSD_STATUS="unavailable"; SSD_DETAIL="SSD não montado em $dest"; return 1
  fi

  # Preflight próprio: mount/device/escrita antes de delegar a cópia.
  if ! ed_validate_target "$dest" "$SSD_IDENTITY"; then
    SSD_STATUS="rejected"; SSD_DETAIL="preflight: [$ED_STATUS] $ED_REASON"
    SSD_JSON="$(ed_status_json)"
    return 1
  fi
  SSD_JSON="$(ed_status_json)"

  local rc=0
  GASFLOW_BACKUP_DEST="$dest" bash "$SSD_CMD" >> "$BK_LOG" 2>&1 || rc=$?
  if (( rc != 0 )); then
    SSD_STATUS="failed"; SSD_DETAIL="backup-ssd.sh exit=$rc"; return 1
  fi
  if ! verify_latest_bundle "$dest"; then
    SSD_STATUS="failed"; SSD_DETAIL="bundle no SSD sem manifesto verificável"; return 1
  fi
  if [[ "$BUNDLE_STATUS" != "COMPLETO" ]]; then
    SSD_STATUS="partial"; SSD_DETAIL="bundle $(basename -- "$BUNDLE_DIR") STATUS=${BUNDLE_STATUS:-ausente}"; return 1
  fi
  SSD_STATUS="ok"; SSD_DETAIL="bundle=$(basename -- "$BUNDLE_DIR") arquivos=$BUNDLE_FILES"
  return 0
}

# ── 3. segunda cópia ────────────────────────────────────────────────
run_secondary() {
  is_required secondary && SEC_REQUIRED=true || SEC_REQUIRED=false
  if [[ "$LOCAL_ONLY" = "1" ]]; then SEC_STATUS="skipped"; SEC_DETAIL="--local-only"; return 0; fi
  if [[ "$DRY_RUN" = "1" ]]; then SEC_STATUS="dry-run"; SEC_DETAIL="nada foi escrito"; return 0; fi
  if [[ -z "$SECONDARY_DEST" ]]; then
    SEC_STATUS="unavailable"; SEC_DETAIL="segunda cópia não configurada"; return 1
  fi
  if [[ ! -d "$SECONDARY_DEST" ]]; then
    SEC_STATUS="unavailable"; SEC_DETAIL="segunda cópia não montada em $SECONDARY_DEST"; return 1
  fi

  local ident_arg=""
  [[ -f "$SECONDARY_IDENTITY" ]] && ident_arg="$SECONDARY_IDENTITY"
  if ! ed_validate_target "$SECONDARY_DEST" "$ident_arg"; then
    SEC_STATUS="rejected"; SEC_DETAIL="preflight: [$ED_STATUS] $ED_REASON"
    SEC_JSON="$(ed_status_json)"
    return 1
  fi
  SEC_JSON="$(ed_status_json)"

  local rc=0
  DEST_ROOT="$SECONDARY_DEST" \
  ENV_FILE="${ENV_FILE:-deploy/home-server/.env.lab}" \
  SKIP_LOCAL_BACKUP=1 \
  LATEST_DUMP_OVERRIDE="$LOCAL_DUMP" \
  bash "$SECONDARY_CMD" >> "$BK_LOG" 2>&1 || rc=$?
  if (( rc != 0 )); then
    SEC_STATUS="failed"; SEC_DETAIL="backup externo exit=$rc"; return 1
  fi
  if ! verify_latest_bundle "$SECONDARY_DEST"; then
    SEC_STATUS="failed"; SEC_DETAIL="bundle da segunda cópia sem manifesto verificável"; return 1
  fi
  if [[ "$BUNDLE_STATUS" != "OK" && "$BUNDLE_STATUS" != "COMPLETO" ]]; then
    SEC_STATUS="partial"; SEC_DETAIL="bundle $(basename -- "$BUNDLE_DIR") STATUS=${BUNDLE_STATUS:-ausente}"; return 1
  fi
  SEC_STATUS="ok"; SEC_DETAIL="bundle=$(basename -- "$BUNDLE_DIR") arquivos=$BUNDLE_FILES"
  return 0
}

if [[ "$LOCAL_OK" = true ]]; then
  run_ssd || true
  run_secondary || true
fi

bk_log "SSD: $SSD_STATUS — $SSD_DETAIL"
bk_log "SECUNDARIA: $SEC_STATUS — $SEC_DETAIL"

# ── 4. estado final verdadeiro ──────────────────────────────────────
FINISHED_AT="$(bk_now)"
FINAL="failed"; REASON=""
if [[ "$LOCAL_OK" = true ]]; then
  missing=()
  if is_required ssd && [[ "$SSD_STATUS" != "ok" ]]; then missing+=("ssd:$SSD_STATUS"); fi
  if is_required secondary && [[ "$SEC_STATUS" != "ok" ]]; then missing+=("secondary:$SEC_STATUS"); fi
  if (( ${#missing[@]} == 0 )); then
    FINAL="complete"
  else
    FINAL="partial"; REASON="réplicas obrigatórias não concluídas: ${missing[*]}"
  fi
else
  FINAL="failed"; REASON="$LOCAL_DETAIL"
fi

export ORCH_FINAL="$FINAL" ORCH_STARTED="$STARTED_AT" ORCH_FINISHED="$FINISHED_AT" \
       ORCH_REASON="$REASON" ORCH_LOCAL_OK="$LOCAL_OK" ORCH_LOCAL_EXIT="$LOCAL_EXIT" \
       ORCH_LOCAL_DETAIL="$LOCAL_DETAIL" ORCH_DUMP="$LOCAL_DUMP" ORCH_DUMP_BYTES="$LOCAL_DUMP_BYTES" \
       ORCH_DUMP_SHA="$LOCAL_DUMP_SHA" ORCH_WA="$LOCAL_WA_STATUS" \
       ORCH_SSD_STATUS="$SSD_STATUS" ORCH_SSD_DETAIL="$SSD_DETAIL" ORCH_SSD_JSON="$SSD_JSON" \
       ORCH_SEC_STATUS="$SEC_STATUS" ORCH_SEC_DETAIL="$SEC_DETAIL" ORCH_SEC_JSON="$SEC_JSON" \
       ORCH_REQ="$REQUIRED_REPLICAS" ORCH_SSD_DEST="${DEST_ROOT:-${GASFLOW_BACKUP_DEST:-}}" \
       ORCH_SEC_DEST="$SECONDARY_DEST" ORCH_ROOT="$BACKUP_ROOT" ORCH_DRY="$DRY_RUN"

JSON="$(python3 - <<'PY'
import json, os, shutil
e = os.environ

def jload(raw):
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {}

def disk(path):
    try:
        u = shutil.disk_usage(path)
        pct = int(round(u.used * 100 / u.total)) if u.total else None
        return {"total_mb": u.total // 1048576, "free_mb": u.free // 1048576, "used_percent": pct}
    except Exception:
        return {}

local = {
    "status": "ok" if e.get("ORCH_LOCAL_OK") == "true" else "failed",
    "exit_code": int(e.get("ORCH_LOCAL_EXIT") or 1),
    "detail": e.get("ORCH_LOCAL_DETAIL", ""),
    "whatsapp": e.get("ORCH_WA", "unknown"),
    "dump": os.path.basename(e["ORCH_DUMP"]) if e.get("ORCH_DUMP") else None,
    "dump_bytes": int(e.get("ORCH_DUMP_BYTES") or 0),
    "dump_sha256": e.get("ORCH_DUMP_SHA") or None,
    "root": e.get("ORCH_ROOT", ""),
}

def dest(name, status, detail, raw):
    d = {"name": name, "status": status, "detail": detail}
    d.update(jload(raw))
    return d

payload = {
    "schema_version": "gasflow-backup-orchestrator/1",
    "status": e.get("ORCH_FINAL"),
    "reason": e.get("ORCH_REASON") or None,
    "started_at": e.get("ORCH_STARTED"),
    "finished_at": e.get("ORCH_FINISHED"),
    "dry_run": e.get("ORCH_DRY") == "1",
    "required_replicas": [r for r in (e.get("ORCH_REQ") or "").split(",") if r],
    "local": local,
    "destinations": [
        dest("ssd", e.get("ORCH_SSD_STATUS"), e.get("ORCH_SSD_DETAIL"), e.get("ORCH_SSD_JSON")),
        dest("secondary", e.get("ORCH_SEC_STATUS"), e.get("ORCH_SEC_DETAIL"), e.get("ORCH_SEC_JSON")),
    ],
    "storage": {
        "local_root": disk(e.get("ORCH_ROOT") or "/"),
        "ssd": disk(e.get("ORCH_SSD_DEST") or "") if e.get("ORCH_SSD_DEST") else {},
        "secondary": disk(e.get("ORCH_SEC_DEST") or "") if e.get("ORCH_SEC_DEST") else {},
    },
}
print(json.dumps(payload, ensure_ascii=False, indent=2))
PY
)"
JSON_RC=$?
if (( JSON_RC != 0 )); then
  bk_warn "montagem do status.json falhou; publicando estado mínimo"
  JSON="$(printf '{"schema_version":"gasflow-backup-orchestrator/1","status":"%s","reason":"%s"}' \
    "$FINAL" "${REASON//\"/\'}")"
fi

bk_write_json "$STATUS_FILE" "$JSON"
# Histórico append-only: uma linha JSON por execução.
printf '%s\n' "$(printf '%s' "$JSON" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin), ensure_ascii=False))' 2>/dev/null || printf '{"status":"%s"}' "$FINAL")" >> "$RUNS_FILE"
chmod 600 "$STATUS_FILE" "$RUNS_FILE" 2>/dev/null || true

# Rotação do histórico (mantém as últimas 500 execuções) sem quebrar escrita.
if [[ -f "$RUNS_FILE" ]] && (( $(wc -l < "$RUNS_FILE") > 500 )); then
  tail -n 500 "$RUNS_FILE" > "$RUNS_FILE.tmp.$$" && mv -f "$RUNS_FILE.tmp.$$" "$RUNS_FILE"
fi

case "$FINAL" in
  complete) bk_log "=== backup COMPLETE (local + réplicas verificadas) ==="; exit 0 ;;
  partial)  bk_log "=== backup PARTIAL: $REASON ==="; exit 2 ;;
  *)        bk_log "=== backup FAILED: $REASON ==="; exit 1 ;;
esac
