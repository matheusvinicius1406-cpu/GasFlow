#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow LAB — cópia de recuperação da chave de backup no SSD
#
# Gera /mnt/z/GasFlowRecovery/backup.key.gpg, cifrado com AES-256 e uma
# senha INDEPENDENTE digitada pelo proprietário no prompt do GPG (nunca
# aparece em argv, log ou arquivo). Em seguida recupera a cópia para
# /dev/shm, compara com a chave original e apaga o temporário.
#
# Uso (em terminal interativo):  gasflow-backup-key-export.sh
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

KEY_FILE="${BACKUP_KEY_FILE:-/etc/gasflow/backup.key}"
SSD_MOUNT="${SSD_MOUNT:-/mnt/z}"
SSD_ID_FILE="${SSD_ID_FILE:-/etc/gasflow/ssd-id}"
SSD_MARKER_NAME="${SSD_MARKER_NAME:-.gasflow-ssd-id}"
DEST_DIR="$SSD_MOUNT/GasFlowRecovery"
DEST="$DEST_DIR/backup.key.gpg"

die() { echo "ERRO: $*" >&2; exit 1; }
say() { echo "[chave] $*"; }

[[ "${EUID:-$(id -u)}" -eq 0 ]] || die "execute como root (a chave é 600 root)"
command -v gpg >/dev/null || die "gpg ausente"
[[ -s "$KEY_FILE" ]] || die "chave não encontrada em $KEY_FILE"
mountpoint -q "$SSD_MOUNT" || die "$SSD_MOUNT não é ponto de montagem (SSD desconectado?)"
[[ -f "$SSD_MOUNT/$SSD_MARKER_NAME" && -f "$SSD_ID_FILE" ]] || die "identidade do SSD não registrada (rode prepare-ssd-backup.sh)"
cmp -s "$SSD_MOUNT/$SSD_MARKER_NAME" "$SSD_ID_FILE" || die "identidade do SSD não confere"

umask 077
install -d -m 700 "$DEST_DIR"

echo
echo "A cópia da chave será cifrada com uma senha NOVA, só sua."
echo "Use uma senha forte, diferente de qualquer outra, e guarde-a FORA deste SSD."
echo

[[ -t 0 ]] || die "execute em terminal interativo: a senha é pedida pelo GPG"
gpg --yes --symmetric --cipher-algo AES256 \
    --s2k-digest-algo SHA512 --s2k-count 65011712 \
    --output "$DEST" "$KEY_FILE"
chmod 600 "$DEST"
sha256sum "$DEST" > "$DEST.sha256"
chmod 600 "$DEST.sha256"

TMP="$(mktemp /dev/shm/gasflow-key-XXXXXX)"
trap 'shred -u "$TMP" 2>/dev/null || rm -f "$TMP"' EXIT
say "verificando recuperação da cópia (informe a MESMA senha)..."
gpg --quiet --decrypt --output "$TMP" "$DEST"
cmp -s "$TMP" "$KEY_FILE" || die "a chave recuperada NÃO confere com a original"

say "OK: cópia cifrada em $DEST"
say "OK: recuperação validada (chave recuperada idêntica à original)"
say "sha256 da chave (para conferência): $(sha256sum "$KEY_FILE" | cut -c1-16)…"
echo
echo "Guarde a senha em local independente deste SSD. Sem ela a chave não volta."
