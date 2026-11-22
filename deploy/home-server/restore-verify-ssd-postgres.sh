#!/usr/bin/env bash
# =====================================================================
# GasFlow — P0.9 restore REAL do PostgreSQL a partir do dump do SSD
#
# Usa o artefato efetivamente gravado em <SSD>/GasFlow-Backups/<id>/,
# restaura em um container PostgreSQL descartavel (tmpfs, sem volume),
# compara esquema e contagens com o banco de origem e derruba o container
# ao final. Nunca toca no PostgreSQL do LAB nem em banco operacional.
#
# Uso: bash restore-verify-ssd-postgres.sh [<bundle>]
#      (sem argumento usa o bundle mais recente com STATUS=COMPLETO)
#
# Exit: 0 PASS, 1 FAIL, 3 preflight (bundle invalido/ausente)
# =====================================================================
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT" || exit 1

case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) PLATFORM=windows ;; *) PLATFORM=linux ;; esac
IDENTITY_FILE="${GASFLOW_BACKUP_IDENTITY:-deploy/home-server/backup-ssd.identity}"
# shellcheck disable=SC1090
source "$IDENTITY_FILE" 2>/dev/null || true
if [[ "$PLATFORM" = windows ]]; then
  DEFAULT_ROOT="/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/${GASFLOW_BACKUP_RELATIVE_ROOT:-GasFlow-Backups}"
else
  DEFAULT_ROOT="/mnt/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/${GASFLOW_BACKUP_RELATIVE_ROOT:-GasFlow-Backups}"
fi
DEST_ROOT="${GASFLOW_BACKUP_DEST:-$DEFAULT_ROOT}"

CONTAINER="gasflow-p09-restore-pg"
PORT="${RESTORE_PORT:-55433}"
SRC_PG="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
SOURCE_DB="${SOURCE_DB:-gasflow_lab}"

say() { printf '%s %s\n' "$(date -Is)" "$*"; }
fail() { say "FAIL: $*"; exit 1; }
preflight_fail() { say "PREFLIGHT: $*"; exit 3; }

# Diretorio protegido para o texto claro durante a validacao (apagado no exit).
WORK_DIR=""
cleanup() {
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  [[ -n "$WORK_DIR" && -d "$WORK_DIR" ]] && rm -rf "$WORK_DIR"
  return 0
}
trap cleanup EXIT

BUNDLE="${1:-}"
if [[ -z "$BUNDLE" ]]; then
  [[ -d "$DEST_ROOT" ]] || preflight_fail "destino $DEST_ROOT indisponivel (SSD desconectado?)"
  BUNDLE="$(ls -1dt "$DEST_ROOT"/*/ 2>/dev/null | while read -r b; do
      [[ -f "$b/STATUS" ]] && grep -q '^COMPLETO' "$b/STATUS" && echo "$b" && break
    done)"
  BUNDLE="${BUNDLE%/}"
fi
[[ -n "$BUNDLE" && -d "$BUNDLE" ]] || preflight_fail "nenhum bundle COMPLETO encontrado"
[[ -f "$BUNDLE/manifest.json" ]] || preflight_fail "manifest.json ausente em $BUNDLE"
[[ -f "$BUNDLE/MANIFEST.sha256" ]] || preflight_fail "MANIFEST.sha256 ausente"

say "bundle=$(basename "$BUNDLE")"

# 1) integridade do bundle inteiro, lendo do SSD
(cd "$BUNDLE" && sha256sum -c MANIFEST.sha256 >/dev/null 2>&1) \
  || fail "MANIFEST.sha256 nao confere (artefato corrompido no SSD)"
say "PASS manifesto do bundle confere ($(wc -l < "$BUNDLE/MANIFEST.sha256") arquivos)"

DUMP_REL="$(python - "$BUNDLE/manifest.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for c in m.get("components", []):
    if c.get("name") == "postgres_dump" and c.get("status") == "ok":
        print(c["file"]); break
PY
)"
[[ -n "$DUMP_REL" ]] || fail "manifesto nao declara dump do PostgreSQL valido"
DUMP="$BUNDLE/$DUMP_REL"
[[ -f "$DUMP" ]] || fail "dump ausente: $DUMP_REL"

EXPECTED_SHA="$(sha256sum "$DUMP" | awk '{print $1}')"
MANIFEST_SHA="$(python - "$BUNDLE/manifest.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for c in m.get("components", []):
    if c.get("name") == "postgres_dump":
        print(c.get("sha256", "")); break
PY
)"
[[ "$EXPECTED_SHA" = "$MANIFEST_SHA" ]] || fail "SHA-256 do dump no SSD diverge do manifesto"
say "PASS sha256 do dump no SSD confere ($EXPECTED_SHA)"

# ── bundle cifrado: decifra em diretorio protegido e confere o texto claro ──
if [[ "$DUMP_REL" == *.gpg ]]; then
  command -v gpg >/dev/null 2>&1 || fail "dump cifrado e gpg indisponivel nesta maquina"
  if ! gpg --batch --with-colons --list-secret-keys 2>/dev/null | grep -q '^sec:'; then
    fail "dump cifrado e o chaveiro nao tem chave privada (importe a chave de recuperacao)"
  fi
  WORK_DIR="$(mktemp -d)"
  chmod 700 "$WORK_DIR" 2>/dev/null || true
  PLAIN="$WORK_DIR/$(basename "${DUMP_REL%.gpg}")"
  if ! gpg --batch --quiet --decrypt "$DUMP" > "$PLAIN" 2>"$WORK_DIR/gpg.err"; then
    fail "descriptografia falhou (chave privada ausente/incorreta): $(tail -1 "$WORK_DIR/gpg.err" 2>/dev/null)"
  fi
  PLAIN_SHA="$(sha256sum "$PLAIN" | awk '{print $1}')"
  WANT_PLAIN="$(python - "$BUNDLE/manifest.json" "$DUMP_REL" <<'PY'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
print((m.get("encryption") or {}).get("plaintext_sha256", {}).get(sys.argv[2], ""))
PY
)"
  [[ -n "$WANT_PLAIN" && "$WANT_PLAIN" = "$PLAIN_SHA" ]] \
    || fail "texto claro decifrado nao corresponde ao manifest.encryption.plaintext_sha256"
  say "PASS dump cifrado decifrado em diretorio 0700; sha256 do texto claro confere"
  DUMP="$PLAIN"
fi

docker inspect "$CONTAINER" >/dev/null 2>&1 && fail "container $CONTAINER ja existe — remova/inspecione antes"
docker volume inspect gasflow-hs-lab_postgres_data >/dev/null 2>&1 \
  || say "AVISO: volume do LAB nao encontrado (nao sera tocado de qualquer forma)"

# 2) container descartavel (tmpfs: nada persiste, nenhum volume criado)
PW="p09$(date +%s)$RANDOM"
# Git Bash reescreveria "/var/lib/..." dentro de --mount; o Docker precisa do
# caminho POSIX do container (por isso o prefixo vale so para este comando).
MSYS_NO_PATHCONV=1 docker run --rm -d --name "$CONTAINER" \
  --mount type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-mode=1777 \
  -e POSTGRES_PASSWORD="$PW" -e POSTGRES_DB=gasflow_restore \
  -p "127.0.0.1:${PORT}:5432" postgres:16-alpine >/dev/null 2>&1 \
  || fail "nao foi possivel iniciar o PostgreSQL descartavel"

for _ in $(seq 1 60); do
  docker exec "$CONTAINER" pg_isready -U postgres -d gasflow_restore >/dev/null 2>&1 && break
  sleep 1
done
docker exec "$CONTAINER" pg_isready -U postgres -d gasflow_restore >/dev/null 2>&1 \
  || fail "PostgreSQL descartavel nao ficou pronto"
say "PASS PostgreSQL descartavel pronto (porta local $PORT)"

RESTORE_VERSION="$(docker exec "$CONTAINER" psql -U postgres -d gasflow_restore -tAc 'show server_version' | tr -d '\r')"
say "info versao do destino=$RESTORE_VERSION (origem=$(python - "$BUNDLE/manifest.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1],encoding="utf-8"))["source"].get("postgres_version","?"))
PY
))"

# 3) restauracao real
RESTORE_LOG="$(mktemp)"
if docker exec -i "$CONTAINER" pg_restore -U postgres -d gasflow_restore --no-owner --no-privileges \
     < "$DUMP" > "$RESTORE_LOG" 2>&1; then
  say "PASS pg_restore concluiu sem erro fatal"
else
  say "pg_restore retornou erros (verificando se foram fatais):"
  head -20 "$RESTORE_LOG" >&2
fi
rm -f "$RESTORE_LOG"

count() { docker exec "$CONTAINER" psql -U postgres -d gasflow_restore -tAc "$1" 2>/dev/null | tr -d '\r '; }
src_count() { docker exec "$SRC_PG" sh -lc "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc \"$1\"" 2>/dev/null | tr -d '\r '; }

TABLES="$(count "select count(*) from pg_tables where schemaname='public'")"
INDEXES="$(count "select count(*) from pg_indexes where schemaname='public'")"
CONSTRAINTS="$(count "select count(*) from pg_constraint where connamespace='public'::regnamespace")"
SEQUENCES="$(count "select count(*) from pg_sequences where schemaname='public'")"

say "esquema restaurado: tabelas=$TABLES indices=$INDEXES constraints=$CONSTRAINTS sequences=$SEQUENCES"

RC=0
check_eq() {
  local label="$1" got="$2" want="$3"
  if [[ "$got" = "$want" ]]; then say "PASS $label=$got"; else say "FAIL $label restaurado=$got origem=$want"; RC=1; fi
}

check_eq "tabelas" "$TABLES" "$(src_count "select count(*) from pg_tables where schemaname='public'")"
check_eq "indices" "$INDEXES" "$(src_count "select count(*) from pg_indexes where schemaname='public'")"
check_eq "constraints" "$CONSTRAINTS" "$(src_count "select count(*) from pg_constraint where connamespace='public'::regnamespace")"
check_eq "sequences" "$SEQUENCES" "$(src_count "select count(*) from pg_sequences where schemaname='public'")"

# 4) tabelas de negocio: contagens identicas + consulta real de leitura
for t in auth_users auth_tenants orders order_items products clients payments receivables \
         expenses cash_movements financial_ledger inventory delivery_records \
         coupons whatsapp_conversations whatsapp_messages; do
  if [[ "$(count "select to_regclass('public.$t') is not null")" != "t" ]]; then
    say "FAIL tabela de negocio ausente: $t"; RC=1; continue
  fi
  got="$(count "select count(*) from $t")"
  want="$(src_count "select count(*) from $t")"
  if [[ "$got" = "$want" ]]; then
    say "PASS linhas $t=$got"
  else
    say "FAIL linhas $t restaurado=$got origem=$want"; RC=1
  fi
done

BUSINESS_QUERY="select count(*) from orders o join order_items i on i.order_codigo = o.codigo"
QUERY_OK="$(docker exec "$CONTAINER" psql -U postgres -d gasflow_restore -tAc \
  "$BUSINESS_QUERY" 2>/dev/null | tr -d '\r ')"
QUERY_SRC="$(src_count "$BUSINESS_QUERY")"
if [[ -n "$QUERY_OK" && "$QUERY_OK" =~ ^[0-9]+$ && "$QUERY_OK" = "$QUERY_SRC" ]]; then
  say "PASS consulta real (join orders x order_items por codigo) linhas=$QUERY_OK"
else
  say "FAIL consulta real: restaurado='$QUERY_OK' origem='$QUERY_SRC'"; RC=1
fi

# 5) versao do schema (alembic) precisa existir apos restore
ALEMBIC="$(count "select version_num from alembic_version" 2>/dev/null)"
[[ -n "$ALEMBIC" ]] && say "PASS alembic_version=$ALEMBIC" || { say "FAIL alembic_version ausente"; RC=1; }

if (( RC == 0 )); then
  say "PASS restore PostgreSQL verificado a partir do SSD"
else
  say "FAIL restore PostgreSQL com divergencias"
fi
exit "$RC"
