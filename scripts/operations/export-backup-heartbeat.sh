#!/usr/bin/env sh
# Exporta um heartbeat Prometheus (textfile collector) após um backup
# verificado. Use somente DEPOIS de validar o dump/restauração em ambiente
# isolado; um arquivo de heartbeat sem backup válido é pior que nenhum alerta.
#
# Uso:
#   ./scripts/operations/export-backup-heartbeat.sh \
#     [diretorio_textfile] [success|failure] [epoch_seconds]
#
# Exemplo (systemd timer / Task Scheduler):
#   ./scripts/operations/export-backup-heartbeat.sh \
#     /var/lib/node_exporter/textfile_collector success
#
# O node-exporter precisa ser iniciado com
#   --collector.textfile.directory=/var/lib/node_exporter/textfile_collector
# e o Prometheus precisa fazer scrape do job `node` (ver
# docs/operations/PRODUCTION_RUNBOOK.md).
set -eu

OUT_DIR="${1:-/var/lib/node_exporter/textfile_collector}"
STATUS="${2:-success}"
NOW="${3:-$(date +%s)}"

case "$STATUS" in
  success|failure) ;;
  *)
    echo "status invalido: $STATUS (use success ou failure)" >&2
    exit 2
    ;;
esac

case "$NOW" in
  ''|*[!0-9]*)
    echo "epoch invalido: $NOW" >&2
    exit 2
    ;;
esac

mkdir -p "$OUT_DIR"
TMP="$OUT_DIR/gasflow_backup.prom.$$"
FILE="$OUT_DIR/gasflow_backup.prom"
SUCCESS_TS="$(date +%s)"
if [ "$STATUS" != "success" ]; then
  # Em falha preserva o último sucesso conhecido, se existir.
  PREV="$(sed -n 's/^gasflow_backup_last_success_timestamp_seconds //p' "$FILE" 2>/dev/null || true)"
  if [ -n "$PREV" ]; then SUCCESS_TS="$PREV"; else SUCCESS_TS="0"; fi
fi

SUCCESS_VALUE="0"
if [ "$STATUS" = "success" ]; then SUCCESS_VALUE=1; fi

{
  echo "# HELP gasflow_backup_last_attempt_timestamp_seconds Ultima tentativa de backup verificada (epoch)."
  echo "# TYPE gasflow_backup_last_attempt_timestamp_seconds gauge"
  echo "gasflow_backup_last_attempt_timestamp_seconds $NOW"
  echo "# HELP gasflow_backup_last_attempt_success 1 se a ultima tentativa foi bem-sucedida."
  echo "# TYPE gasflow_backup_last_attempt_success gauge"
  echo "gasflow_backup_last_attempt_success $SUCCESS_VALUE"
  echo "# HELP gasflow_backup_last_success_timestamp_seconds Ultimo backup verificado com sucesso (epoch)."
  echo "# TYPE gasflow_backup_last_success_timestamp_seconds gauge"
  echo "gasflow_backup_last_success_timestamp_seconds $SUCCESS_TS"
} > "$TMP"
mv -f "$TMP" "$FILE"
echo "heartbeat de backup gravado em $FILE (status=$STATUS epoch=$NOW)"
