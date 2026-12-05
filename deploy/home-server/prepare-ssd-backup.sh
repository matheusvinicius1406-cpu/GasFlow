#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow LAB — prepara o SSD USB como destino externo de backup
#
# Idempotente. Monta o SSD (drvfs), confere escrita/espaço e grava a
# identidade do volume:
#   - /etc/gasflow/ssd-id        (no servidor, 600)
#   - <SSD>/.gasflow-ssd-id      (no SSD)
# A réplica do backup só acontece quando os dois marcadores coincidem,
# impedindo que uma pasta comum do VHDX seja confundida com o SSD.
#
# Uso: prepare-ssd-backup.sh
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

SSD_MOUNT="${SSD_MOUNT:-/mnt/z}"
SSD_DRIVE_LETTER="${SSD_DRIVE_LETTER:-Z:}"
SSD_ID_FILE="${SSD_ID_FILE:-/etc/gasflow/ssd-id}"
SSD_MARKER_NAME="${SSD_MARKER_NAME:-.gasflow-ssd-id}"
REPLICA_ROOT="$SSD_MOUNT/GasFlowBackups/lab"

die() { echo "ERRO: $*" >&2; exit 1; }
say() { echo "[ssd] $*"; }

[[ "${EUID:-$(id -u)}" -eq 0 ]] || die "execute como root"

if ! mountpoint -q "$SSD_MOUNT"; then
  mkdir -p "$SSD_MOUNT"
  say "montando $SSD_DRIVE_LETTER em $SSD_MOUNT"
  mount -t drvfs "$SSD_DRIVE_LETTER" "$SSD_MOUNT" \
    || die "não foi possível montar $SSD_DRIVE_LETTER (SSD conectado e com letra Z:?)"
fi
mountpoint -q "$SSD_MOUNT" || die "$SSD_MOUNT não é ponto de montagem"

probe="$SSD_MOUNT/.gasflow-write-probe"
printf 'probe' > "$probe" 2>/dev/null || die "SSD sem permissão de escrita"
rm -f "$probe"

avail_kb="$(df -Pk "$SSD_MOUNT" | awk 'NR==2{print $4}')"
(( avail_kb > 5*1024*1024 )) || die "SSD com menos de 5 GiB livres (${avail_kb} KiB)"

mkdir -p "$REPLICA_ROOT/daily" "$REPLICA_ROOT/weekly"

if [[ ! -s "$SSD_ID_FILE" ]]; then
  install -d -m 700 /etc/gasflow
  umask 077
  head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$SSD_ID_FILE"
  chmod 600 "$SSD_ID_FILE"
  say "identidade do SSD criada em $SSD_ID_FILE"
fi

if [[ ! -f "$SSD_MOUNT/$SSD_MARKER_NAME" ]]; then
  cp -f "$SSD_ID_FILE" "$SSD_MOUNT/$SSD_MARKER_NAME"
  say "marcador gravado no SSD"
fi

cmp -s "$SSD_MOUNT/$SSD_MARKER_NAME" "$SSD_ID_FILE" \
  || die "marcador no SSD não confere com $SSD_ID_FILE (SSD trocado?). Remova o marcador e rode de novo."

cat > "$SSD_MOUNT/LEIA-ME-backup.txt" <<'TXT'
GasFlow — destino de backup externo
===================================
Este volume guarda as réplicas cifradas (AES-256) do backup do PostgreSQL
em GasFlowBackups/lab/{daily,weekly}, e a cópia cifrada da chave de
recuperação em GasFlowRecovery/ (quando gerada).

Não renomeie a pasta GasFlowBackups nem apague o arquivo .gasflow-ssd-id:
eles são usados para comprovar que este é o SSD correto.

A senha da cópia de recuperação da chave NÃO está aqui. Guarde-a fora
deste SSD. Sem ela, a chave não pode ser restaurada.
TXT

say "OK. Destino pronto: $REPLICA_ROOT"
df -h "$SSD_MOUNT" | tail -1
