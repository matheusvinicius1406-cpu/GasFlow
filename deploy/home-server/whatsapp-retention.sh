#!/usr/bin/env bash
# =====================================================================
# GasFlow — retenção de conversas do WhatsApp (política de 7 dias)
#
# Roda o job DENTRO do backend (onde vivem o engine e o schema), via
# `docker exec`, e publica o relatório em `retention.json` para a API.
#
# Segurança:
#   - simulação por padrão; só apaga com --apply --confirm PRUNE;
#   - lock: duas execuções nunca se sobrepõem;
#   - o banco SQLite do gateway (app.db) NÃO é aberto nem copiado aqui;
#     histórico consistente do SQLite continua sendo o snapshot VACUUM INTO
#     do backup;
#   - toda remoção é arquivada em whatsapp_message_archive (reversível).
#
# Uso:
#   bash whatsapp-retention.sh                     # simulação
#   bash whatsapp-retention.sh --apply             # executa (exige confirmação)
#   bash whatsapp-retention.sh --apply --confirm PRUNE
#
# Env:
#   WHATSAPP_RETENTION_DAYS      default 7
#   WHATSAPP_BACKEND_CONTAINER   default gasflow-hs-lab-backend
#   GASFLOW_TENANT_ID            default default
#   GASFLOW_BACKUP_STATE         default /var/lib/gasflow/backup
# =====================================================================
set -uo pipefail

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_CONTAINER="${WHATSAPP_BACKEND_CONTAINER:-gasflow-hs-lab-backend}"
DAYS="${WHATSAPP_RETENTION_DAYS:-7}"
TENANT="${GASFLOW_TENANT_ID:-default}"
STATE_DIR="${GASFLOW_BACKUP_STATE:-/var/lib/gasflow/backup}"
REPORT="$STATE_DIR/retention.json"

APPLY=0
CONFIRM=""
while (( $# )); do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --confirm) CONFIRM="${2:-}"; shift 2 ;;
    --days=*) DAYS="${1#--days=}"; shift ;;
    *) echo "arg desconhecido: $1" >&2; exit 1 ;;
  esac
done
[[ "$APPLY" = "1" && "$CONFIRM" != "PRUNE" ]] && { echo "confirmação obrigatória: --confirm PRUNE" >&2; exit 2; }
[[ "$DAYS" =~ ^[0-9]+$ ]] && (( DAYS >= 1 )) || { echo "dias inválidos: $DAYS" >&2; exit 1; }

mkdir -p "$STATE_DIR" 2>/dev/null || { echo "sem acesso a $STATE_DIR" >&2; exit 1; }
chmod 700 "$STATE_DIR" 2>/dev/null || true
LOG="$STATE_DIR/whatsapp-retention.log"
say() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG"; }

# ── lock ────────────────────────────────────────────────────────────
LOCK="$STATE_DIR/whatsapp-retention.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  other="$(cat "$LOCK/pid" 2>/dev/null || echo 0)"
  if [[ "$other" =~ ^[0-9]+$ ]] && kill -0 "$other" 2>/dev/null; then
    say "outra execução em andamento (pid=$other) — saindo"
    exit 3
  fi
  say "lock abandonado (pid=$other) — recuperando"
  rm -rf "$LOCK"; mkdir "$LOCK" || exit 3
fi
printf '%s\n' "$$" > "$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT INT TERM

command -v docker >/dev/null 2>&1 || { say "ERRO: docker ausente"; exit 1; }
docker inspect "$BACKEND_CONTAINER" >/dev/null 2>&1 \
  || { say "ERRO: container $BACKEND_CONTAINER inexistente — retenção não executada"; exit 1; }

ARGS=(--days "$DAYS" --tenant "$TENANT" --json)
if [[ "$APPLY" = "1" ]]; then
  ARGS+=(--apply --confirm PRUNE --actor "system:whatsapp-retention")
  say "=== retenção WhatsApp: APLICANDO (dias=$DAYS tenant=$TENANT) ==="
else
  say "=== retenção WhatsApp: SIMULAÇÃO (dias=$DAYS tenant=$TENANT) ==="
fi

OUTPUT="$(docker exec -e "GASFLOW_TENANT_ID=$TENANT" -e "WHATSAPP_RETENTION_DAYS=$DAYS" \
  "$BACKEND_CONTAINER" python /app/scripts/whatsapp_retention.py "${ARGS[@]}" 2>>"$LOG")"
RC=$?
printf '%s\n' "$OUTPUT" >> "$LOG"

if (( RC != 0 )); then
  say "ERRO: job terminou exit=$RC (nada foi apagado se exit=2)"
  printf '{"status":"failed","exit_code":%d,"days":%d,"generated_at":"%s"}\n' \
    "$RC" "$DAYS" "$(date -Is)" > "$REPORT.tmp.$$" && mv -f "$REPORT.tmp.$$" "$REPORT"
  exit "$RC"
fi

# Extrai o último objeto JSON da saída e enriquece com modo/execução.
export WR_OUTPUT="$OUTPUT" WR_APPLY="$APPLY" WR_DAYS="$DAYS" WR_REPORT="$REPORT"
python3 - <<'PY' || printf '{"status":"unknown","days":%s}\n' "$DAYS" > "$REPORT"
import json, os
raw = os.environ.get("WR_OUTPUT", "")
obj = None
for line in reversed(raw.splitlines()):
    line = line.strip()
    if line.startswith("{"):
        try:
            obj = json.loads(line); break
        except json.JSONDecodeError:
            continue
if obj is None:
    obj = {"status": "unknown", "reason": "saída do job não contém JSON"}
obj["applied"] = os.environ.get("WR_APPLY") == "1"
obj["days"] = int(os.environ.get("WR_DAYS") or 7)
path = os.environ["WR_REPORT"]
with open(path + ".tmp", "w", encoding="utf-8") as fh:
    json.dump(obj, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
os.replace(path + ".tmp", path)
PY
chmod 600 "$REPORT" 2>/dev/null || true

say "=== retenção concluída (relatório: $REPORT) ==="
