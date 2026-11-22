#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow LAB — verificação de restauração (Marco 6 / M2.16)
#
# Restaura um dump em banco DESCARTÁVEL (`gasflow_restore_verify_<ts>`),
# compara tabelas/constraints/migração com a origem, executa consultas
# básicas de leitura e derruba o banco ao final. Nunca toca no banco do
# LAB: usa `createdb`/`dropdb` dentro do mesmo container.
#
# Uso:  restore-verify-lab.sh [arquivo.dump]
#       (sem argumento usa o dump mais recente de $BACKUP_ROOT/daily)
# Exit: 0 somente quando contagens, constraints e alembic conferem.
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

PG_CONTAINER="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
RUN_ID="$(date +%Y%m%d_%H%M%S)"
DEST_DB="gasflow_restore_verify_${RUN_ID}"

[[ "$PG_CONTAINER" == *-lab-* ]] || { echo "container fora do LAB" >&2; exit 1; }

DUMP="${1:-}"
if [[ -z "$DUMP" ]]; then
  DUMP="$(ls -1t "$BACKUP_ROOT"/daily/gasflow_lab_*.dump 2>/dev/null | head -1 || true)"
fi
[[ -n "$DUMP" && -f "$DUMP" ]] || { echo "dump não encontrado" >&2; exit 1; }

# Hash conferido antes de restaurar: evita "restaurar" arquivo corrompido.
if [[ -f "${DUMP}.sha256" ]]; then
  (cd "$(dirname "$DUMP")" && sha256sum -c "$(basename "${DUMP}.sha256")" >/dev/null) \
    || { echo "hash do dump inválido: $DUMP" >&2; exit 1; }
fi

psql_src() { docker exec "$PG_CONTAINER" sh -lc "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc \"$1\""; }
psql_dst() { docker exec "$PG_CONTAINER" sh -lc "psql -U \"\$POSTGRES_USER\" -d \"$DEST_DB\" -tAc \"$1\""; }

SRC_TABLES="$(psql_src "select count(*) from information_schema.tables where table_schema='public'")"
SRC_CONSTRAINTS="$(psql_src "select count(*) from information_schema.table_constraints where constraint_schema='public'")"
SRC_ALEMBIC="$(psql_src "select version_num from alembic_version")"

cleanup() {
  docker exec "$PG_CONTAINER" sh -lc "dropdb -U \"\$POSTGRES_USER\" --if-exists \"$DEST_DB\"" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker exec "$PG_CONTAINER" sh -lc "createdb -U \"\$POSTGRES_USER\" \"$DEST_DB\"" >/dev/null
docker exec -i "$PG_CONTAINER" sh -lc "pg_restore --no-owner --no-privileges -U \"\$POSTGRES_USER\" -d \"$DEST_DB\" --exit-on-error" < "$DUMP" >/dev/null

DST_TABLES="$(psql_dst "select count(*) from information_schema.tables where table_schema='public'")"
DST_CONSTRAINTS="$(psql_dst "select count(*) from information_schema.table_constraints where constraint_schema='public'")"
DST_ALEMBIC="$(psql_dst "select version_num from alembic_version")"
DST_CLIENTS="$(psql_dst "select count(*) from clients")"
DST_ORDERS="$(psql_dst "select count(*) from orders")"

echo "dump=$(basename "$DUMP")"
echo "tabelas: origem=$SRC_TABLES restore=$DST_TABLES"
echo "constraints: origem=$SRC_CONSTRAINTS restore=$DST_CONSTRAINTS"
echo "alembic: origem=$SRC_ALEMBIC restore=$DST_ALEMBIC"
echo "leitura: clients=$DST_CLIENTS orders=$DST_ORDERS"

[[ "$SRC_TABLES" == "$DST_TABLES" ]] || { echo "FAIL tabelas divergentes" >&2; exit 1; }
[[ "$SRC_CONSTRAINTS" == "$DST_CONSTRAINTS" ]] || { echo "FAIL constraints divergentes" >&2; exit 1; }
[[ "$SRC_ALEMBIC" == "$DST_ALEMBIC" ]] || { echo "FAIL alembic divergente" >&2; exit 1; }

echo "PASS restauração verificada em $DEST_DB (descartado ao final)"
