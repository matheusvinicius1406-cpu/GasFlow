#!/usr/bin/env bash
# Validação local reproduzível — executa frontend e backend separadamente,
# grava um log e um arquivo .exit por etapa e só imprime o resumo depois que
# o processo realmente termina.
#
# Uso:
#   ./scripts/validate-local.sh frontend|backend|all
#   ./scripts/validate-local.sh frontend:test    # só uma etapa
#   ./scripts/validate-local.sh backend:static   # ruff + mypy + vulture
#
# Variáveis:
#   GASFLOW_VALIDATION_DIR  diretório dos logs (padrão: ${TMPDIR:-/tmp}/gasflow-validation)
#   GASFLOW_STEP_TIMEOUT    segundos por etapa; usa `timeout` (grupo de processos
#                           só da etapa). Vazio = sem timeout.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${GASFLOW_VALIDATION_DIR:-${TMPDIR:-/tmp}/gasflow-validation}"
STEP_TIMEOUT="${GASFLOW_STEP_TIMEOUT:-}"
mkdir -p "$LOG_DIR"

if [[ $# -lt 1 ]]; then
  echo "Uso: $0 frontend|backend|all|frontend:<etapa>|backend:<etapa>" >&2
  exit 2
fi

TARGET="$1"
FAILED=0
SUM_LINES=()

run_step() {
  local name="$1" dir="$2"
  shift 2
  local log="$LOG_DIR/$name.log"
  local exit_file="$LOG_DIR/$name.exit"
  local code

  rm -f "$exit_file" "$log"
  echo "==> [$name] $*"
  if [[ -n "$STEP_TIMEOUT" && -n "$(command -v timeout || true)" ]]; then
    (cd "$dir" && timeout --kill-after=5s "$STEP_TIMEOUT" "$@") >"$log" 2>&1
  else
    (cd "$dir" && "$@") >"$log" 2>&1
  fi
  code=$?
  printf '%s\n' "$code" >"$exit_file"

  if [[ $code -eq 0 ]]; then
    SUM_LINES+=("PASS $name (exit 0) -> $log")
  else
    SUM_LINES+=("FAIL $name (exit $code) -> $log")
    FAILED=1
  fi
  return $code
}

run_frontend() {
  local only="${1:-}"
  if [[ -z "$only" || "$only" == "build" ]]; then
    run_step "frontend-build" "$ROOT/frontend" npm run build || return 1
  fi
  if [[ -z "$only" || "$only" == "lint" ]]; then
    run_step "frontend-lint" "$ROOT/frontend" npm run lint || return 1
  fi
  if [[ -z "$only" || "$only" == "test" ]]; then
    run_step "frontend-test" "$ROOT/frontend" npm test || return 1
  fi
}

run_backend() {
  local only="${1:-}"
  if [[ -z "$only" || "$only" == "static" || "$only" == "ruff" ]]; then
    run_step "backend-ruff" "$ROOT/backend" python -m ruff check app tests || return 1
  fi
  if [[ -z "$only" || "$only" == "static" || "$only" == "mypy" ]]; then
    run_step "backend-mypy" "$ROOT/backend" python -m mypy app || return 1
  fi
  if [[ -z "$only" || "$only" == "static" || "$only" == "vulture" ]]; then
    run_step "backend-vulture" "$ROOT/backend" python -m vulture app --min-confidence 80 || return 1
  fi
  if [[ -z "$only" || "$only" == "test" ]]; then
    run_step "backend-test" "$ROOT/backend" python -m pytest tests/ -q || return 1
  fi
}

case "$TARGET" in
  frontend) run_frontend "" || true ;;
  backend) run_backend "" || true ;;
  all)
    run_frontend "" || true
    [[ $FAILED -eq 0 ]] && { run_backend "" || true; }
    ;;
  frontend:*) run_frontend "${TARGET#frontend:}" || true ;;
  backend:*) run_backend "${TARGET#backend:}" || true ;;
  *)
    echo "Alvo inválido: $TARGET" >&2
    exit 2
    ;;
esac

echo
echo "Resumo ($LOG_DIR):"
for line in "${SUM_LINES[@]}"; do
  echo "  $line"
done
exit "$FAILED"
