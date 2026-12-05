#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow LAB — verificação de restauração em ambiente ISOLADO
#
# Restaura o dump em uma instância PostgreSQL DESCARTÁVEL (container
# próprio, --network none, sem portas publicadas, dados em tmpfs) e compara
# tabelas, constraints, revisão do alembic e leitura de dados de negócio
# com o banco do LAB. Nunca escreve no banco de produção: sobre a origem
# roda apenas SELECTs.
#
# Uso:  restore-verify-lab.sh [arquivo.dump|arquivo.dump.gpg]
#       (sem argumento usa o dump mais recente de $BACKUP_ROOT/daily)
# Exit: 0 somente quando contagens, constraints e alembic conferem.
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

PG_CONTAINER="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
BACKUP_KEY_FILE="${BACKUP_KEY_FILE:-/etc/gasflow/backup.key}"
ISO_IMAGE="${ISO_IMAGE:-postgres:16-alpine}"
RUN_ID="$(date +%Y%m%d_%H%M%S)"
ISO_NAME="gasflow-restore-verify-${RUN_ID}"

[[ "$PG_CONTAINER" == *-lab-* ]] || { echo "container fora do LAB" >&2; exit 1; }

DUMP="${1:-}"
if [[ -z "$DUMP" ]]; then
  DUMP="$(ls -1t "$BACKUP_ROOT"/daily/gasflow_lab_*.dump 2>/dev/null | head -1 || true)"
fi
[[ -n "$DUMP" && -f "$DUMP" ]] || { echo "dump não encontrado" >&2; exit 1; }

TMP_WORK="$(mktemp -d)"
cleanup() {
  docker rm -f "$ISO_NAME" >/dev/null 2>&1 || true
  rm -rf "$TMP_WORK"
}
trap cleanup EXIT

# Hash do artefato antes de qualquer coisa: evita "restaurar" arquivo corrompido.
if [[ -f "${DUMP}.sha256" ]]; then
  (cd "$(dirname "$DUMP")" && sha256sum -c "$(basename "${DUMP}.sha256")" >/dev/null) \
    || { echo "hash do artefato inválido: $DUMP" >&2; exit 1; }
fi

# Artefato cifrado -> plaintext temporário (apagado no trap).
SRC_DUMP="$DUMP"
case "$DUMP" in
  *.gpg)
    [[ -s "$BACKUP_KEY_FILE" ]] || { echo "chave de cifra ausente: $BACKUP_KEY_FILE" >&2; exit 1; }
    SRC_DUMP="$TMP_WORK/restore.dump"
    gpg --batch --yes --quiet --decrypt --passphrase-file "$BACKUP_KEY_FILE" \
        -o "$SRC_DUMP" "$DUMP" 2>/dev/null \
      || { echo "falha ao decifrar $DUMP" >&2; exit 1; }
    ;;
esac

psql_src() { docker exec "$PG_CONTAINER" sh -lc "PGPASSWORD=\"\$POSTGRES_PASSWORD\" psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc \"$1\""; }
psql_iso() { docker exec "$ISO_NAME" psql -U gasflow_lab -d restore_verify -tAc "$1"; }

SRC_TABLES="$(psql_src "select count(*) from information_schema.tables where table_schema='public'")"
SRC_CONSTRAINTS="$(psql_src "select count(*) from information_schema.table_constraints where constraint_schema='public'")"
SRC_ALEMBIC="$(psql_src "select version_num from alembic_version")"
SRC_CLIENTS="$(psql_src "select count(*) from clients")"
SRC_ORDERS="$(psql_src "select count(*) from orders")"

echo "origem: tabelas=$SRC_TABLES constraints=$SRC_CONSTRAINTS alembic=$SRC_ALEMBIC clients=$SRC_CLIENTS orders=$SRC_ORDERS"

# Instância isolada: sem rede, sem porta publicada, dados em tmpfs.
docker run -d --name "$ISO_NAME" --network none \
  --mount type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-size=1g \
  -e POSTGRES_HOST_AUTH_METHOD=trust \
  -e POSTGRES_USER=gasflow_lab \
  -e POSTGRES_DB=restore_verify \
  "$ISO_IMAGE" >/dev/null

ready=0
for _ in $(seq 1 60); do
  if docker exec "$ISO_NAME" pg_isready -U gasflow_lab -d restore_verify >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 2
done
(( ready == 1 )) || { echo "FAIL instância isolada não ficou pronta" >&2; exit 1; }

docker cp "$SRC_DUMP" "$ISO_NAME:/tmp/restore.dump" >/dev/null
docker exec "$ISO_NAME" pg_restore --no-owner --no-privileges --exit-on-error \
  -U gasflow_lab -d restore_verify /tmp/restore.dump >/dev/null

DST_TABLES="$(psql_iso "select count(*) from information_schema.tables where table_schema='public'")"
DST_CONSTRAINTS="$(psql_iso "select count(*) from information_schema.table_constraints where constraint_schema='public'")"
DST_ALEMBIC="$(psql_iso "select version_num from alembic_version")"
DST_CLIENTS="$(psql_iso "select count(*) from clients")"
DST_ORDERS="$(psql_iso "select count(*) from orders")"

echo "dump=$(basename "$DUMP") ambiente=isolado($ISO_NAME)"
echo "tabelas: origem=$SRC_TABLES restore=$DST_TABLES"
echo "constraints: origem=$SRC_CONSTRAINTS restore=$DST_CONSTRAINTS"
echo "alembic: origem=$SRC_ALEMBIC restore=$DST_ALEMBIC"
echo "leitura: clients=$DST_CLIENTS orders=$DST_ORDERS"

[[ "$SRC_TABLES" == "$DST_TABLES" ]] || { echo "FAIL tabelas divergentes" >&2; exit 1; }
[[ "$SRC_CONSTRAINTS" == "$DST_CONSTRAINTS" ]] || { echo "FAIL constraints divergentes" >&2; exit 1; }
[[ "$SRC_ALEMBIC" == "$DST_ALEMBIC" ]] || { echo "FAIL alembic divergente" >&2; exit 1; }
[[ "$SRC_CLIENTS" == "$DST_CLIENTS" ]] || { echo "FAIL contagem de clients divergente" >&2; exit 1; }
[[ "$SRC_ORDERS" == "$DST_ORDERS" ]] || { echo "FAIL contagem de orders divergente" >&2; exit 1; }

echo "PASS restauração isolada verificada (instância descartada ao final)"
