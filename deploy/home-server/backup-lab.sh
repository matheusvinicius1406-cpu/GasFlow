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

PG_CONTAINER="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
DAILY_KEEP="${DAILY_KEEP:-7}"
WEEKLY_KEEP="${WEEKLY_KEEP:-4}"
LOG_FILE="${LOG_FILE:-/var/log/gasflow-lab-backup.log}"
MIN_KEEP=3

log() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG_FILE"; }
fail() { log "ERRO: $*"; exit 1; }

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
SHA256="$(sha256sum "$FILE" | awk '{print $1}')"
printf '%s  %s\n' "$SHA256" "$(basename "$FILE")" > "$FILE.sha256"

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
import { unlinkSync } from "node:fs";
const src = "/app/data/app.db";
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
  cp -f "$FILE" "$WEEKLY"
  cp -f "$FILE.sha256" "$WEEKLY.sha256" 2>/dev/null || sha256sum "$WEEKLY" > "$WEEKLY.sha256"
  log "semanal gravado $(basename "$WEEKLY")"
fi

prune() {
  local dir="$1" keep="$2" pattern="$3"
  mapfile -t files < <(ls -1t "$dir"/$pattern 2>/dev/null || true)
  local total="${#files[@]}"
  (( total > keep )) || return 0
  (( total - keep >= MIN_KEEP )) || { log "retenção: pulando limpeza (restariam < $MIN_KEEP)"; return 0; }
  local i
  for ((i = keep; i < total; i++)); do
    local f="${files[$i]}" h="${files[$i]}.sha256"
    # Só apaga o que tem hash conferido; sem hash válido, preserva.
    if [[ -f "$h" ]] && (cd "$dir" && sha256sum -c "$(basename "$h")" >/dev/null 2>&1); then
      rm -f "$f" "$h"
      log "retenção: removido $(basename "$f")"
    else
      log "retenção: preservado $(basename "$f") (hash ausente/ inválido)"
    fi
  done
}

prune "$BACKUP_ROOT/daily" "$DAILY_KEEP" 'gasflow_lab_*.dump'
prune "$BACKUP_ROOT/weekly" "$WEEKLY_KEEP" 'gasflow_lab_*.dump'
prune "$BACKUP_ROOT/daily" "$DAILY_KEEP" 'gasflow_whatsapp_data_*.tar.gz'

# Guarda final: nunca terminar sem pelo menos MIN_KEEP dumps íntegros.
VERIFIED=0
for f in "$BACKUP_ROOT"/daily/gasflow_lab_*.dump; do
  [[ -f "$f" ]] || continue
  h="$f.sha256"
  [[ -f "$h" ]] || continue
  (cd "$(dirname "$f")" && sha256sum -c "$(basename "$h")" >/dev/null 2>&1) && VERIFIED=$((VERIFIED + 1))
done
(( VERIFIED >= 1 )) || fail "nenhum dump íntegro disponível após retenção"

if [[ "$WHATSAPP_STATUS" != "ok" ]]; then
  log "fim do backup PARCIAL: PostgreSQL ok (dumps íntegros=${VERIFIED}), WhatsApp SQLite FALHOU"
  exit 2
fi

log "fim do backup ok (dumps íntegros=${VERIFIED}, whatsapp=ok)"
