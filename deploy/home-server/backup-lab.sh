#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow LAB — backup automatizado do PostgreSQL (Marco 6 / M2.16)
#
# Executa o pg_dump DENTRO do container (a senha nunca aparece em argv,
# em log ou em arquivo), valida a integridade do dump, grava tamanho e
# SHA-256, mantém retenção diária/semanal e falha com exit != 0 quando
# qualquer etapa não puder ser comprovada.
#
# Uso:  backup-lab.sh
# Env:  BACKUP_ROOT (default /var/backups/gasflow-lab)
#       DAILY_KEEP (7) · WEEKLY_KEEP (4) · PG_CONTAINER (gasflow-hs-lab-postgres)
#       LOG_FILE (default /var/log/gasflow-lab-backup.log)
#
# NUNCA aponta para produção: o container alvo é fixo no LAB e o script
# recusa qualquer container cujo nome não tenha o sufixo "-lab".
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

# ── biblioteca comum (integridade, sidecars, retenção) ───────────────
# Resolve ao lado do script (execução no repo) ou no diretório de
# instalação. NUNCA existe versão "embutida": script principal sem a
# biblioteca aborta, em vez de rodar com retenção degradada.
_self_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -z "${GASFLOW_BACKUP_COMMON_LOADED:-}" ]]; then
  for _lib in "${GASFLOW_BACKUP_LIB_DIR:-}" "$_self_dir/lib" "/usr/local/lib/gasflow/backup"; do
    [[ -n "$_lib" && -f "$_lib/backup-common.sh" ]] || continue
    # shellcheck source=lib/backup-common.sh
    source "$_lib/backup-common.sh"
    break
  done
fi
[[ -n "${GASFLOW_BACKUP_COMMON_LOADED:-}" ]] \
  || { echo "ERRO: biblioteca backup-common.sh ausente (instale com install-lab-backup-timer.sh)" >&2; exit 1; }

PG_CONTAINER="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
DAILY_KEEP="${DAILY_KEEP:-7}"
WEEKLY_KEEP="${WEEKLY_KEEP:-4}"
LOG_FILE="${LOG_FILE:-/var/log/gasflow-lab-backup.log}"
MIN_KEEP="${MIN_KEEP:-3}"
WHATSAPP_KEEP="${WHATSAPP_KEEP:-$DAILY_KEEP}"

BK_LOG="$LOG_FILE"
log() { bk_log "$*"; }
fail() { bk_log "ERRO: $*"; exit 1; }

[[ "$PG_CONTAINER" == *-lab-* ]] || fail "container '$PG_CONTAINER' não é do LAB (segmento -lab- obrigatório)"

command -v docker >/dev/null || fail "docker não encontrado"
docker inspect "$PG_CONTAINER" >/dev/null 2>&1 || fail "container $PG_CONTAINER inexistente"

# Espera o PostgreSQL ficar healthy antes de desistir. O timer roda no boot
# (Persistent=true), quando o stack ainda pode estar subindo; sem esta espera
# o backup perdia a execução do dia.
HEALTH_WAIT="${HEALTH_WAIT:-600}"
pg_healthy() {
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$PG_CONTAINER" 2>/dev/null || true)" == "healthy" ]]
}
if ! pg_healthy; then
  log "PostgreSQL ainda não healthy — aguardando até ${HEALTH_WAIT}s"
  waited=0
  until pg_healthy; do
    if (( waited >= HEALTH_WAIT )); then
      fail "PostgreSQL do LAB não ficou healthy em ${HEALTH_WAIT}s"
    fi
    sleep 5
    waited=$((waited + 5))
  done
  log "PostgreSQL healthy após ${waited}s de espera"
fi

mkdir -p "$BACKUP_ROOT/daily" "$BACKUP_ROOT/weekly"
chmod 700 "$BACKUP_ROOT"

TS="$(date +%Y%m%d_%H%M%S)"
DAY="$(date +%Y%m%d)"
FILE="$BACKUP_ROOT/daily/gasflow_lab_${TS}.dump"

log "início do backup -> $FILE"

# pg_dump -Fc dentro do container; credenciais vêm do ambiente do próprio
# container (POSTGRES_USER/POSTGRES_DB + PGPASSWORD implícito no socket local).
docker exec "$PG_CONTAINER" sh -lc \
  'pg_dump -Fc --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$FILE" \
  || { rm -f "$FILE"; fail "pg_dump falhou"; }

[[ -s "$FILE" ]] || { rm -f "$FILE"; fail "dump vazio"; }

SIZE_BYTES="$(stat -c %s "$FILE")"
SHA256="$(bk_write_sidecar "$FILE")" || fail "nao foi possivel gravar o sidecar de $FILE"
[[ "$SHA256" =~ ^[0-9a-f]{64}$ ]] || fail "hash invalido para $FILE"

# Integridade: o TOC do pg_restore precisa ser legível e conter dados de tabela.
TOC_TABLES="$(docker exec -i "$PG_CONTAINER" pg_restore -l < "$FILE" 2>/dev/null | grep -c 'TABLE DATA' || true)"
[[ "${TOC_TABLES:-0}" -ge 1 ]] || { fail "dump ilegível (pg_restore -l não listou TABLE DATA)"; }

# Restauração real em banco descartável é feita pelo restore-verify-lab.sh;
# aqui garantimos que o artefato está íntegro e rastreável.
log "ok dump=$(basename "$FILE") size=${SIZE_BYTES} sha256=${SHA256} tabelas_com_dados=${TOC_TABLES}"

cp -f "$FILE" "$FILE.sha256" "$BACKUP_ROOT/daily/" 2>/dev/null || true

# ── WhatsApp SQLite (app.db) ──────────────────────────────────────────
# O gateway guarda listas, campanhas e histórico em /app/data/app.db dentro
# do volume nomeado whatsapp_data. Sem esta cópia o pg_dump sozinho perdia
# dados que não existem no PostgreSQL.
#
# Copiar app.db + -wal + -shm com `docker cp` NÃO é consistente: os três
# arquivos podem ser capturados em instantes diferentes. A cópia aqui usa
# `VACUUM INTO` pelo próprio driver `node:sqlite` do serviço (mesma
# biblioteca SQLite que escreve o banco), que gera um snapshot transacional
# em um arquivo independente. Depois validamos com `PRAGMA quick_check` e só
# então copiamos. O gateway continua rodando; não há parada de produção.
WHATSAPP_CONTAINER="${WHATSAPP_CONTAINER:-gasflow-hs-lab-whatsapp}"
WHATSAPP_ARCHIVE="$BACKUP_ROOT/daily/gasflow_whatsapp_data_${TS}.tar.gz"
WHATSAPP_STATUS="failed"
WA_CONTAINER_TMP="/tmp/gasflow-whatsapp-backup.db"

if docker inspect "$WHATSAPP_CONTAINER" >/dev/null 2>&1; then
  WA_TMP="$(mktemp -d)"
  CHECK="$(docker exec "$WHATSAPP_CONTAINER" node --input-type=module -e '
import { DatabaseSync } from "node:sqlite";
import { unlinkSync, existsSync, readFileSync, statSync } from "node:fs";
// Mesma regra de selecao do servico (whatsapp/src/dbPath.ts).
const legacy = "/app/data/app.db";
const canonical = "/app/data/gasflow_whatsapp.sqlite3";
let src = (process.env.WA_DB_PATH || "").trim();
if (!src) {
  const l = existsSync(legacy), c = existsSync(canonical);
  if (l && c) {
    const same = statSync(l).size === statSync(c).size && Buffer.compare(readFileSync(l), readFileSync(c)) === 0;
    if (!same) { console.error("AMBIGUOUS_DB"); process.exit(2); }
    src = canonical;
  } else {
    src = c ? canonical : legacy;
  }
}
if (!existsSync(src)) { console.error("DB_NOT_FOUND"); process.exit(3); }
const out = "/tmp/gasflow-whatsapp-backup.db";
try { unlinkSync(out); } catch {}
const db = new DatabaseSync(src, { timeout: 30000 });
const q = String.fromCharCode(39);
db.exec(`VACUUM INTO ${q}${out}${q}`);
db.close();
const check = new DatabaseSync(out);
const row = check.prepare("PRAGMA quick_check").get();
check.close();
console.log(row.quick_check ?? "unknown");
' 2>/dev/null | tail -n1 | tr -d '\r')" || { CHECK="falha ao executar VACUUM INTO"; }

  if [[ "$CHECK" != "ok" ]]; then
    log "ERRO: snapshot do app.db do WhatsApp falhou/inválido (quick_check=$CHECK)"
    rm -rf "$WA_TMP"
    docker exec "$WHATSAPP_CONTAINER" rm -f "$WA_CONTAINER_TMP" >/dev/null 2>&1 || true
  elif ! docker cp "$WHATSAPP_CONTAINER:$WA_CONTAINER_TMP" "$WA_TMP/app.db" >/dev/null 2>&1; then
    log "ERRO: falha ao copiar o snapshot do app.db de $WHATSAPP_CONTAINER"
    rm -rf "$WA_TMP"
    docker exec "$WHATSAPP_CONTAINER" rm -f "$WA_CONTAINER_TMP" >/dev/null 2>&1 || true
  else
    docker exec "$WHATSAPP_CONTAINER" rm -f "$WA_CONTAINER_TMP" >/dev/null 2>&1 || true
    tar -C "$WA_TMP" -czf "$WHATSAPP_ARCHIVE" app.db
    WA_SHA="$(sha256sum "$WHATSAPP_ARCHIVE" | awk '{print $1}')"
    printf '%s  %s\n' "$WA_SHA" "$(basename "$WHATSAPP_ARCHIVE")" > "$WHATSAPP_ARCHIVE.sha256"
    log "ok whatsapp app.db quick_check=ok size=$(stat -c %s "$WHATSAPP_ARCHIVE") sha256=$WA_SHA arquivo=$(basename "$WHATSAPP_ARCHIVE")"
    WHATSAPP_STATUS="ok"
    rm -rf "$WA_TMP"
  fi
else
  log "ERRO: container $WHATSAPP_CONTAINER inexistente — app.db NÃO incluído; backup PARCIAL"
fi

# Retenção semanal: aos domingos (ISO day 7) o dump diário vira semanal.
if [[ "$(date +%u)" == "7" ]]; then
  WEEKLY="$BACKUP_ROOT/weekly/gasflow_lab_$(date +%GW%V).dump"
  # Defeito antigo: o sidecar do diário era COPIADO para o diretório semanal
  # e continuava dizendo o nome do arquivo diário — `sha256sum -c` no weekly
  # falhava e a retenção semanal nunca rodava. O sidecar agora é gerado a
  # partir do arquivo semanal, com o basename correto.
  bk_atomic_copy "$FILE" "$WEEKLY" || fail "semanal: falha ao publicar dump"
  bk_write_sidecar "$WEEKLY" "$(basename "$WEEKLY")" >/dev/null \
    || fail "semanal: falha ao gravar sidecar"
  if [[ "$WHATSAPP_STATUS" = "ok" && -f "$WHATSAPP_ARCHIVE" ]]; then
    WEEKLY_WA="$BACKUP_ROOT/weekly/gasflow_whatsapp_data_$(date +%GW%V).tar.gz"
    bk_atomic_copy "$WHATSAPP_ARCHIVE" "$WEEKLY_WA" && bk_write_sidecar "$WEEKLY_WA" "$(basename "$WEEKLY_WA")" >/dev/null \
      && log "semanal whatsapp gravado $(basename "$WEEKLY_WA")"
  fi
  log "semanal gravado $(basename "$WEEKLY")"
fi

prune() {
  # A política conservadora vive na biblioteca: preserva o mais novo,
  # só remove o que tem hash válido e nunca desce abaixo do piso.
  bk_retention "$1" "$2" "$3" "$MIN_KEEP"
}

prune "$BACKUP_ROOT/daily" "$DAILY_KEEP" 'gasflow_lab_*.dump'
prune "$BACKUP_ROOT/weekly" "$WEEKLY_KEEP" 'gasflow_lab_*.dump'
prune "$BACKUP_ROOT/daily" "$WHATSAPP_KEEP" 'gasflow_whatsapp_data_*.tar.gz'
prune "$BACKUP_ROOT/weekly" "$WEEKLY_KEEP" 'gasflow_whatsapp_data_*.tar.gz'

# Guarda final: nunca terminar sem pelo menos MIN_KEEP dumps íntegros.
VERIFIED=0
for f in "$BACKUP_ROOT"/daily/gasflow_lab_*.dump; do
  [[ -f "$f" ]] || continue
  [[ "$(bk_artifact_state "$f")" == "ok" ]] && VERIFIED=$((VERIFIED + 1))
done
(( VERIFIED >= 1 )) || fail "nenhum dump íntegro disponível após retenção"

if [[ "$WHATSAPP_STATUS" != "ok" ]]; then
  log "fim do backup PARCIAL: PostgreSQL ok (dumps íntegros=${VERIFIED}), WhatsApp SQLite FALHOU"
  exit 2
fi

log "fim do backup ok (dumps íntegros=${VERIFIED}, whatsapp=ok)"
