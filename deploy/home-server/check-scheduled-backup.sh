#!/usr/bin/env bash
# =====================================================================
# GasFlow — P0.9 verificacao pos-horario do backup agendado
#
# Motivo: em 19/11/2026 a tarefa agendada morreu com 0xC000013A
# (STATUS_CONTROL_C_EXIT) sem gravar nenhuma linha no log e sem bundle,
# e nada avisou. Este script responde uma pergunta unica por dia:
# "a execucao agendada de hoje aconteceu, terminou bem e produziu um
#  bundle COMPLETO no SSD?"
#
# Ele NAO faz backup, NAO apaga nada e NAO reinicia a tarefa. Apenas
# verifica e alarme. E barato (segundos), entao roda depois do horario
# do backup, quando a sessao interativa pode ja estar diferente.
#
# Uso:
#   bash deploy/home-server/check-scheduled-backup.sh
#
# Saida: 0 = backup do dia comprovado; 2 = ausente/falhou/incompleto.
#
# Env:
#   GASFLOW_BACKUP_STATE       default ~/.gasflow/backup-state
#   GASFLOW_BACKUP_IDENTITY    default deploy/home-server/backup-ssd.identity
#   GASFLOW_BACKUP_DEST        override do destino
#   GASFLOW_WATCHDOG_GRACE_MIN default 90 (margem apos 03:15)
#   GASFLOW_ALERT_WEBHOOK      opcional; nada e enviado se vazio
# =====================================================================
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT" || exit 1

IDENTITY_FILE="${GASFLOW_BACKUP_IDENTITY:-deploy/home-server/backup-ssd.identity}"
MIN_FREE_MB="${MIN_FREE_MB:-0}"
STATE_DIR="${GASFLOW_BACKUP_STATE:-$HOME/.gasflow/backup-state}"
GRACE_MIN="${GASFLOW_WATCHDOG_GRACE_MIN:-90}"
WAIT_MIN="${GASFLOW_WATCHDOG_WAIT_MIN:-10}"
MAX_RUN_MIN="${GASFLOW_BACKUP_MAX_RUN_MIN:-150}"
RUN_LOG="$STATE_DIR/logs/scheduled-run.log"
CHECK_LOG="$STATE_DIR/logs/watchdog-$(date +%Y%m).log"

mkdir -p "$STATE_DIR/logs" 2>/dev/null || exit 1
chmod 700 "$STATE_DIR" 2>/dev/null || true

say() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$CHECK_LOG"; }

alert() {
  local level="$1"; shift
  local msg="$*"
  local ts; ts="$(date -Is)"
  printf '{"ts":"%s","level":"%s","source":"backup-watchdog","message":"%s"}\n' \
    "$ts" "$level" "${msg//\"/\'}" >> "$STATE_DIR/alerts.jsonl"
  printf '%s %s %s\n' "$ts" "$level" "$msg" >> "$STATE_DIR/alerts.log"
  chmod 600 "$STATE_DIR/alerts.jsonl" "$STATE_DIR/alerts.log" 2>/dev/null || true
  if [[ -n "${GASFLOW_ALERT_WEBHOOK:-}" ]] && command -v curl >/dev/null 2>&1; then
    curl -sS -m 10 -X POST -H 'Content-Type: application/json' \
      --data "{\"text\":\"[GasFlow backup] $level: ${msg//\"/\'}\"}" \
      "$GASFLOW_ALERT_WEBHOOK" >/dev/null 2>&1 || say "AVISO: webhook de alerta falhou"
  fi
}

# ── destino (mesma regra do backup) ──────────────────────────────────
[[ -f "$IDENTITY_FILE" ]] || { say "ERRO: identidade ausente ($IDENTITY_FILE)"; exit 2; }
# shellcheck disable=SC1090
source "$IDENTITY_FILE"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) PLATFORM=windows ;;
  *) PLATFORM=linux ;;
esac
if [[ "$PLATFORM" = windows ]]; then
  DEFAULT_DEST="/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/$GASFLOW_BACKUP_RELATIVE_ROOT"
else
  DEFAULT_DEST="/mnt/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/$GASFLOW_BACKUP_RELATIVE_ROOT"
fi
# Espelha a regra do backup-ssd.sh: a identidade pode fixar um caminho
# absoluto (destino no HD interno, fora da raiz do volume).
DEST_ROOT="${GASFLOW_BACKUP_DEST:-${GASFLOW_BACKUP_ABS_ROOT:-$DEFAULT_DEST}}"

# ── dia esperado: ultimo 03:15 + margem que ja passou ────────────────
now_epoch="$(date +%s)"
sched_epoch="$(date -d "$(date +%Y-%m-%d) 03:15" +%s 2>/dev/null || echo 0)"
if (( sched_epoch == 0 )); then
  say "ERRO: nao foi possivel calcular o horario agendado (date -d indisponivel)"
  exit 2
fi
if (( now_epoch < sched_epoch + GRACE_MIN * 60 )); then
  expected="$(date -d 'yesterday' +%Y-%m-%d)"
else
  expected="$(date +%Y-%m-%d)"
fi

# ── ultima execucao agendada registrada ──────────────────────────────
last_date=""; last_exit=""
if [[ -f "$RUN_LOG" ]]; then
  last_date="$(grep -oE '^=== [0-9]{4}-[0-9]{2}-[0-9]{2}T' "$RUN_LOG" | tail -1 | sed 's/^=== //; s/T$//')"
  last_exit="$(grep -oE 'fim exit=[0-9]+ ===' "$RUN_LOG" | tail -1 | grep -oE '[0-9]+')"
fi

say "verificacao: esperado=$expected ultima_execucao=${last_date:-nenhuma} ultimo_exit=${last_exit:-?} destino=$DEST_ROOT"

fail() { alert CRITICAL "$*"; say "FALHA: $*"; exit 2; }

# Em 21/11/2026 o backup atrasado (03:15 perdido com o PC desligado) e o
# watchdog (06:00 tambem perdido) dispararam juntos as 08:29 via
# StartWhenAvailable. O watchdog viu "execucao iniciada, bundle ainda nao
# existe" e gerou CRITICAL falso. O backup-ssd.sh so publica LAST_STATUS no
# fim, entao a deteccao usa o proprio RUN_LOG: uma linha "execucao agendada"
# sem o correspondente "fim exit=" significa execucao em andamento.
backup_in_progress() {
  [[ -f "$RUN_LOG" ]] || return 1
  local starts ends
  starts="$(grep -cE '^=== .*execucao agendada' "$RUN_LOG" 2>/dev/null)"
  ends="$(grep -cE 'fim exit=[0-9]+ ===' "$RUN_LOG" 2>/dev/null)"
  starts="${starts:-0}"; ends="${ends:-0}"
  (( starts > ends ))
}

backup_in_progress_recent() {
  backup_in_progress || return 1
  local last age
  last="$(grep -E '^=== .*execucao agendada' "$RUN_LOG" 2>/dev/null | tail -1 | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:+-]+' || true)"
  [[ -n "$last" ]] || return 1
  age=$(( now_epoch - $(date -d "$last" +%s 2>/dev/null || echo 0) ))
  (( age >= 0 && age <= MAX_RUN_MIN * 60 ))
}

if [[ -z "$last_date" ]]; then
  fail "nenhuma execucao agendada registrada em $RUN_LOG (backup diario nao esta rodando)"
fi
if [[ "$last_date" < "$expected" ]]; then
  fail "execucao agendada de $expected nao aconteceu (ultima registrada: $last_date)"
fi

# ── estado publicado nao pode ter ficado travado em RUNNING ──────────
if [[ -f "$STATE_DIR/LAST_STATUS" ]]; then
  st="$(head -1 "$STATE_DIR/LAST_STATUS" 2>/dev/null | tr -d '\r')"
  started="$(grep -oE 'started_at=[^ ]+' "$STATE_DIR/LAST_STATUS" 2>/dev/null | sed 's/started_at=//')"
  if [[ "$st" = RUNNING && -n "$started" ]]; then
    started_epoch="$(date -d "$started" +%s 2>/dev/null || echo 0)"
    if (( started_epoch > 0 && now_epoch - started_epoch > GRACE_MIN * 60 )); then
      fail "execucao iniciada em $started continua marcada RUNNING ha mais de ${GRACE_MIN}min (processo morto no meio)"
    fi
  fi
  if [[ "$st" = ABORTADO ]]; then
    fail "ultimo estado publicado foi ABORTADO (ver $STATE_DIR/alerts.log)"
  fi
fi

# ── a execucao do dia produziu bundle COMPLETO no SSD? ──────────────
if [[ -n "$last_exit" && "$last_exit" != "0" ]]; then
  fail "execucao agendada de $last_date terminou exit=$last_exit (nao e COMPLETO)"
fi

stamp="$(printf '%s' "$expected" | tr -d '-')"
bundle=""
if [[ -d "$DEST_ROOT" ]]; then
  bundle="$(ls -1d "$DEST_ROOT/${stamp}"_* 2>/dev/null | sort | tail -1)"
fi
if [[ -z "$bundle" ]] && backup_in_progress_recent; then
  say "backup de $expected em andamento; aguardando conclusao (ate ${WAIT_MIN}min)"
  for _ in $(seq 1 $((WAIT_MIN * 2))); do
    sleep 30
    bundle="$(ls -1d "$DEST_ROOT/${stamp}"_* 2>/dev/null | sort | tail -1)"
    [[ -n "$bundle" ]] && break
    backup_in_progress_recent || break
  done
fi
if [[ -z "$bundle" ]]; then
  if backup_in_progress_recent; then
    say "backup ainda em andamento apos ${WAIT_MIN}min; watchdog NAO falha por concorrencia com a execucao agendada"
    exit 0
  fi
  fail "execucao de $expected registrada, mas nenhum bundle $stamp* existe em $DEST_ROOT"
fi
bstatus="$(head -1 "$bundle/STATUS" 2>/dev/null | tr -d '\r')"
if [[ "$bstatus" != "COMPLETO" ]]; then
  fail "bundle $(basename "$bundle") esta com STATUS='${bstatus:-ausente}' (esperado COMPLETO)"
fi

# ── integridade: o bundle do dia fecha em hash? ─────────────────────
if [[ ! -f "$bundle/MANIFEST.sha256" ]]; then
  fail "bundle $(basename "$bundle") nao tem MANIFEST.sha256 (integridade nao comprovavel)"
fi
if ! ( cd "$bundle" && sha256sum -c MANIFEST.sha256 >/dev/null 2>&1 ); then
  fail "MANIFEST.sha256 do bundle $(basename "$bundle") nao confere (artefato corrompido/alterado)"
fi
say "OK: MANIFEST.sha256 do bundle confere ($(wc -l < "$bundle/MANIFEST.sha256") arquivos)"

# ── cifragem declarada no manifesto precisa existir de fato ─────────
ENC_EVAL="$(python - "$bundle/manifest.json" <<'PY' 2>/dev/null || echo "skip|"
import json, sys
try:
    m = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    print("skip|"); raise SystemExit(0)
e = m.get("encryption") or {}
if not e.get("enabled"):
    print("off|"); raise SystemExit(0)
bad = []
for c in m.get("components", []):
    f = c.get("file") or ""
    if c.get("required") and not f.endswith(".gpg"):
        bad.append(c.get("name"))
print(("fail" if bad else "on") + "|" + (",".join(bad) if bad else str(e.get("recipient_fingerprint", ""))))
PY
)"
ENC_STATE="${ENC_EVAL%%|*}"; ENC_DETAIL="${ENC_EVAL#*|}"
case "$ENC_STATE" in
  off)  say "cifragem: desativada neste bundle (formato em texto claro)" ;;
  fail) fail "manifesto declara cifragem mas componente obrigatorio sem .gpg (${ENC_DETAIL})" ;;
  on)   command -v gpg >/dev/null 2>&1 || fail "bundle cifrado e gpg ausente no PATH"
        gpg --batch --list-keys "$ENC_DETAIL" >/dev/null 2>&1 \
          || fail "chave publica de backup ($ENC_DETAIL) ausente no chaveiro — proxima execucao nao conseguira cifrar"
        say "OK: bundle cifrado (recipient=$ENC_DETAIL) e chave publica presente" ;;
  *)    say "AVISO: nao foi possivel avaliar a cifragem do manifesto" ;;
esac

printf 'OK\ndate=%s\nbundle=%s\nexit=%s\n' "$expected" "$(basename "$bundle")" "$last_exit" \
  > "$STATE_DIR/LAST_WATCHDOG" 2>/dev/null || true
say "OK: backup de $expected comprovado (bundle $(basename "$bundle"), exit=$last_exit)"
exit 0
