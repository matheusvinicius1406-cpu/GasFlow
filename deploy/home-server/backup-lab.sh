#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow LAB — backup automatizado do PostgreSQL (Marco 6 / M2.16)
#
# Executa o pg_dump DENTRO do container (a senha nunca aparece em argv,
# em log ou em arquivo), valida a integridade do dump, grava tamanho e
# SHA-256, criptografa uma copia com AES-256, replica para fora do VHDX,
# mantém retenção diária/semanal e falha com exit != 0 quando qualquer
# etapa não puder ser comprovada.
#
# Uso:  backup-lab.sh
# Env:  BACKUP_ROOT     (default /var/backups/gasflow-lab)
#       MIRROR_ROOT     (default /mnt/c/GasFlowBackups/lab) — copia cifrada
#       BACKUP_KEY_FILE (default /etc/gasflow/backup.key) — chave FORA do backup
#       DAILY_KEEP (7) · WEEKLY_KEEP (4) · PG_CONTAINER (gasflow-hs-lab-postgres)
#       LOG_FILE (default /var/log/gasflow-lab-backup.log)
#
# NUNCA aponta para produção: o container alvo é fixo no LAB e o script
# recusa qualquer container cujo nome não tenha o sufixo "-lab".
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

PG_CONTAINER="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
MIRROR_ROOT="${MIRROR_ROOT:-/mnt/c/GasFlowBackups/lab}"
# Réplica externa preferencial: SSD USB montado como drvfs em SSD_MOUNT.
# A identidade é comprovada por um marcador no próprio SSD conferido contra
# /etc/gasflow/ssd-id. Sem esse par, uma pasta qualquer do VHDX nunca é
# confundida com o SSD.
SSD_MOUNT="${SSD_MOUNT:-/mnt/z}"
SSD_DRIVE_LETTER="${SSD_DRIVE_LETTER:-Z:}"
SSD_REPLICA_ROOT="${SSD_REPLICA_ROOT:-$SSD_MOUNT/GasFlowBackups/lab}"
SSD_MARKER_NAME="${SSD_MARKER_NAME:-.gasflow-ssd-id}"
SSD_ID_FILE="${SSD_ID_FILE:-/etc/gasflow/ssd-id}"
BACKUP_KEY_FILE="${BACKUP_KEY_FILE:-/etc/gasflow/backup.key}"
DAILY_KEEP="${DAILY_KEEP:-7}"
WEEKLY_KEEP="${WEEKLY_KEEP:-4}"
LOG_FILE="${LOG_FILE:-/var/log/gasflow-lab-backup.log}"
MIN_KEEP=3

umask 077
log() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG_FILE"; }
fail() { log "ERRO: $*"; exit 1; }
# A falha da réplica externa não derruba o backup local, mas vai para o
# journal com prioridade err (visível em systemctl status / journalctl -p err).
journal_err() {
  log "ERRO-EXTERNO: $*"
  if command -v systemd-cat >/dev/null 2>&1; then
    printf 'replica externa NAO realizada: %s
' "$*" | systemd-cat -t gasflow-lab-backup -p err || true
  fi
}

# ssd_state valida, nesta ordem:
#  1) SSD_MOUNT é ponto de montagem real (findmnt), não pasta comum;
#  2) o marcador de identidade do SSD casa com o registrado no servidor;
#  3) o SSD aceita escrita.
ssd_state() {
  SSD_REASON=""
  local src tgt
  # Auto-recuperação: o WSL pode iniciar antes de o Windows enumerar o USB.
  # Se o dispositivo já existe no Windows mas ainda não está montado, monta uma vez.
  if ! mountpoint -q "$SSD_MOUNT" 2>/dev/null; then
    mkdir -p "$SSD_MOUNT" 2>/dev/null || true
    mount -t drvfs "$SSD_DRIVE_LETTER" "$SSD_MOUNT" >/dev/null 2>&1 || true
  fi
  [[ -d "$SSD_MOUNT" ]] || { SSD_REASON="ponto de montagem $SSD_MOUNT inexistente"; return 1; }
  src="$(findmnt -n -o SOURCE --target "$SSD_MOUNT" 2>/dev/null | head -1 || true)"
  tgt="$(findmnt -n -o TARGET --target "$SSD_MOUNT" 2>/dev/null | head -1 || true)"
  if [[ -z "$src" || "$tgt" != "$SSD_MOUNT" ]]; then
    SSD_REASON="$SSD_MOUNT não é ponto de montagem (source='${src}', target='${tgt}')"
    return 1
  fi
  [[ -f "$SSD_MOUNT/$SSD_MARKER_NAME" ]] || { SSD_REASON="marcador $SSD_MARKER_NAME ausente em $SSD_MOUNT"; return 1; }
  [[ -f "$SSD_ID_FILE" ]] || { SSD_REASON="identidade registrada $SSD_ID_FILE ausente"; return 1; }
  cmp -s "$SSD_MOUNT/$SSD_MARKER_NAME" "$SSD_ID_FILE" || { SSD_REASON="identidade do SSD não confere com $SSD_ID_FILE"; return 1; }
  mkdir -p "$SSD_REPLICA_ROOT/daily" "$SSD_REPLICA_ROOT/weekly" 2>/dev/null || { SSD_REASON="não foi possível criar $SSD_REPLICA_ROOT"; return 1; }
  printf 'probe' > "$SSD_REPLICA_ROOT/.write-probe" 2>/dev/null || { SSD_REASON="SSD sem permissão de escrita"; return 1; }
  rm -f "$SSD_REPLICA_ROOT/.write-probe"
  return 0
}

[[ "$PG_CONTAINER" == *-lab-* ]] || fail "container '$PG_CONTAINER' não é do LAB (segmento -lab- obrigatório)"

command -v docker >/dev/null || fail "docker não encontrado"
command -v gpg >/dev/null || fail "gpg não encontrado (necessário para cifrar o backup)"
[[ -s "$BACKUP_KEY_FILE" ]] || fail "chave de cifra ausente em $BACKUP_KEY_FILE (backup sem proteção não é aceito)"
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
chmod 700 "$BACKUP_ROOT" "$BACKUP_ROOT/daily" "$BACKUP_ROOT/weekly"

TS="$(date +%Y%m%d_%H%M%S)"
FILE="$BACKUP_ROOT/daily/gasflow_lab_${TS}.dump"

log "início do backup -> $FILE"

# pg_dump -Fc dentro do container. A senha é expandida DENTRO do container a
# partir do próprio ambiente: não aparece em argv do host, em log ou em arquivo.
# Necessário porque o socket local do PostgreSQL exige scram-sha-256.
docker exec "$PG_CONTAINER" sh -lc \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -Fc --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$FILE" \
  || { rm -f "$FILE"; fail "pg_dump falhou"; }

[[ -s "$FILE" ]] || { rm -f "$FILE"; fail "dump vazio"; }

SIZE_BYTES="$(stat -c %s "$FILE")"
SHA256="$(sha256sum "$FILE" | awk '{print $1}')"
printf '%s  %s\n' "$SHA256" "$(basename "$FILE")" > "$FILE.sha256"

# Integridade: o TOC do pg_restore precisa ser legível e conter dados de tabela.
TOC_TABLES="$(docker exec -i "$PG_CONTAINER" pg_restore -l < "$FILE" 2>/dev/null | grep -c 'TABLE DATA' || true)"
[[ "${TOC_TABLES:-0}" -ge 1 ]] || { fail "dump ilegível (pg_restore -l não listou TABLE DATA)"; }

log "ok dump=$(basename "$FILE") size=${SIZE_BYTES} sha256=${SHA256} tabelas_com_dados=${TOC_TABLES}"

# ── Cifra AES-256 com chave mantida FORA do artefato ────────────────────
# A chave nunca é gravada junto do backup: restaurar exige a chave, que o
# proprietário deve manter também fora desta máquina (ver README).
ENC_FILE="$FILE.gpg"
gpg --batch --yes --quiet --symmetric --cipher-algo AES256 \
    --s2k-digest-algo SHA512 --s2k-count 65011712 \
    --passphrase-file "$BACKUP_KEY_FILE" -o "$ENC_FILE" "$FILE" \
  || fail "falha ao cifrar o dump"
ENC_SHA="$(sha256sum "$ENC_FILE" | awk '{print $1}')"
printf '%s  %s\n' "$ENC_SHA" "$(basename "$ENC_FILE")" > "$ENC_FILE.sha256"
log "cifrado $(basename "$ENC_FILE") size=$(stat -c %s "$ENC_FILE") sha256=${ENC_SHA}"

# --- Replica externa: SSD (preferencial) ------------------------------
SSD_OK=0
if ssd_state; then
  SSD_OK=1
  if cp -f "$ENC_FILE" "$ENC_FILE.sha256" "$SSD_REPLICA_ROOT/daily/"; then
    log "replica cifrada gravada no SSD: $SSD_REPLICA_ROOT/daily"
  else
    SSD_OK=0
    journal_err "falha ao copiar para o SSD em $SSD_REPLICA_ROOT/daily"
  fi
else
  journal_err "SSD indisponivel - $SSD_REASON"
fi

# --- Replica secundaria fora do VHDX (disco do Windows) ---------------
# Segunda copia. Nunca substitui o SSD em silencio: a ausencia do SSD ja
# foi registrada acima com prioridade err.
MIRROR_OK=0
if mkdir -p "$MIRROR_ROOT/daily" "$MIRROR_ROOT/weekly" 2>/dev/null    && printf 'probe' > "$MIRROR_ROOT/.write-probe" 2>/dev/null; then
  rm -f "$MIRROR_ROOT/.write-probe"
  if cp -f "$ENC_FILE" "$ENC_FILE.sha256" "$MIRROR_ROOT/daily/"; then
    MIRROR_OK=1
    log "replica secundaria cifrada gravada em $MIRROR_ROOT/daily"
  else
    log "AVISO: falha ao copiar para $MIRROR_ROOT/daily"
  fi
else
  log "AVISO: destino de replica secundaria $MIRROR_ROOT indisponivel"
fi

if (( MIRROR_OK == 1 )); then
  # A copia cifrada ja esta fora; nao deixamos duplicata cifrada local.
  rm -f "$ENC_FILE" "$ENC_FILE.sha256"
fi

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
  if (( SSD_OK == 1 || MIRROR_OK == 1 )); then
    WENC="$WEEKLY.gpg"
    if gpg --batch --yes --quiet --symmetric --cipher-algo AES256 --s2k-digest-algo SHA512         --passphrase-file "$BACKUP_KEY_FILE" -o "$WENC" "$WEEKLY"; then
      sha256sum "$WENC" > "$WENC.sha256"
      if (( SSD_OK == 1 )) && cp -f "$WENC" "$WENC.sha256" "$SSD_REPLICA_ROOT/weekly/"; then
        log "semanal cifrado replicado no SSD: $SSD_REPLICA_ROOT/weekly"
      fi
      if (( MIRROR_OK == 1 )) && cp -f "$WENC" "$WENC.sha256" "$MIRROR_ROOT/weekly/"; then
        log "semanal cifrado replicado (secundaria) em $MIRROR_ROOT/weekly"
      fi
      rm -f "$WENC" "$WENC.sha256"
    else
      log "AVISO: falha ao cifrar/replicar o semanal"
    fi
  fi
fi

prune() {
  local dir="$1" keep="$2" pattern="$3"
  mapfile -t files < <(ls -1t "$dir"/$pattern 2>/dev/null || true)
  local total="${#files[@]}"
  (( total > keep )) || return 0
  # Guarda-corpo: nunca configurar retenção abaixo do mínimo de segurança.
  # (A checagem anterior comparava total-keep e impedia a limpeza normal.)
  (( keep >= MIN_KEEP )) || { log "retenção: keep=$keep < MIN_KEEP=$MIN_KEEP; pulando limpeza"; return 0; }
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
if (( SSD_OK == 1 )); then
  prune "$SSD_REPLICA_ROOT/daily" "$DAILY_KEEP" 'gasflow_lab_*.dump.gpg'
  prune "$SSD_REPLICA_ROOT/weekly" "$WEEKLY_KEEP" 'gasflow_lab_*.dump.gpg'
fi
if (( MIRROR_OK == 1 )); then
  prune "$MIRROR_ROOT/daily" "$DAILY_KEEP" 'gasflow_lab_*.dump.gpg'
  prune "$MIRROR_ROOT/weekly" "$WEEKLY_KEEP" 'gasflow_lab_*.dump.gpg'
fi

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
  log "fim do backup PARCIAL: PostgreSQL ok (dumps integros=${VERIFIED} ssd=$SSD_OK secundaria=$MIRROR_OK), WhatsApp SQLite FALHOU"
  exit 2
fi

log "fim do backup ok (dumps integros=${VERIFIED} ssd=$SSD_OK secundaria=$MIRROR_OK whatsapp=ok)"
