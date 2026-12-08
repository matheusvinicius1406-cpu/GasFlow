#!/usr/bin/env bash
# =====================================================================
# Instala a automação de backup/proteção de dados do GasFlow (WSL2/systemd)
#
# Reproduzível e independente do diretório de trabalho:
#   - bibliotecas auxiliares vão para /usr/local/lib/gasflow/backup;
#   - scripts vão para /usr/local/sbin (nomes SEM caminho relativo);
#   - units/timers para /etc/systemd/system;
#   - diretórios de estado/backup com permissão restrita.
#
# Nenhum script principal é instalado sem sua biblioteca: o backup-lab.sh
# aborta na inicialização se backup-common.sh não estiver disponível.
#
# Uso: sudo bash install-lab-backup-timer.sh
# =====================================================================
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB_DST="/usr/local/lib/gasflow/backup"

[[ "$(id -u)" == "0" ]] || { echo "execute como root (sudo)" >&2; exit 1; }

require() { [[ -f "$SRC_DIR/$1" ]] || { echo "ERRO: arquivo obrigatório ausente: $1" >&2; exit 1; }; }

for f in lib/backup-common.sh lib/external-disk.sh \
         backup-lab.sh backup-ssd.sh backup-external-d.sh backup-orchestrator.sh \
         verify-backup-integrity.sh whatsapp-retention.sh \
         restore-verify-lab.sh restore-verify-whatsapp.sh \
         systemd/gasflow-lab-backup.service systemd/gasflow-lab-backup.timer \
         systemd/gasflow-backup-integrity.service systemd/gasflow-backup-integrity.timer \
         systemd/gasflow-whatsapp-retention.service systemd/gasflow-whatsapp-retention.timer; do
  require "$f"
done

# ── bibliotecas (0644: código, sem segredo) ─────────────────────────
install -d -m 0755 "$LIB_DST"
install -m 0644 "$SRC_DIR/lib/backup-common.sh" "$LIB_DST/backup-common.sh"
install -m 0644 "$SRC_DIR/lib/external-disk.sh" "$LIB_DST/external-disk.sh"

# ── scripts ─────────────────────────────────────────────────────────
install -m 0755 "$SRC_DIR/backup-lab.sh" /usr/local/sbin/gasflow-lab-backup.sh
install -m 0755 "$SRC_DIR/backup-ssd.sh" /usr/local/sbin/gasflow-backup-ssd.sh
install -m 0755 "$SRC_DIR/backup-external-d.sh" /usr/local/sbin/gasflow-backup-external.sh
install -m 0755 "$SRC_DIR/backup-orchestrator.sh" /usr/local/sbin/gasflow-backup.sh
install -m 0755 "$SRC_DIR/verify-backup-integrity.sh" /usr/local/sbin/gasflow-backup-verify.sh
install -m 0755 "$SRC_DIR/whatsapp-retention.sh" /usr/local/sbin/gasflow-whatsapp-retention.sh
install -m 0755 "$SRC_DIR/restore-verify-lab.sh" /usr/local/sbin/gasflow-lab-restore-verify.sh
install -m 0755 "$SRC_DIR/restore-verify-whatsapp.sh" /usr/local/sbin/gasflow-lab-restore-verify-whatsapp.sh

# ── units ───────────────────────────────────────────────────────────
install -m 0644 "$SRC_DIR/systemd/gasflow-lab-backup.service" /etc/systemd/system/
install -m 0644 "$SRC_DIR/systemd/gasflow-lab-backup.timer" /etc/systemd/system/
install -m 0644 "$SRC_DIR/systemd/gasflow-backup-integrity.service" /etc/systemd/system/
install -m 0644 "$SRC_DIR/systemd/gasflow-backup-integrity.timer" /etc/systemd/system/
install -m 0644 "$SRC_DIR/systemd/gasflow-whatsapp-retention.service" /etc/systemd/system/
install -m 0644 "$SRC_DIR/systemd/gasflow-whatsapp-retention.timer" /etc/systemd/system/

# ── diretórios e logs (dado de negócio = 0700/0600) ─────────────────
install -d -m 0700 /var/backups/gasflow-lab \
  /var/backups/gasflow-lab/daily /var/backups/gasflow-lab/weekly \
  /var/lib/gasflow /var/lib/gasflow/backup
for log in /var/log/gasflow-lab-backup.log /var/log/gasflow-external-backup.log; do
  touch "$log"
  chmod 0600 "$log"
done

systemctl daemon-reload
systemctl enable --now gasflow-lab-backup.timer
systemctl enable --now gasflow-backup-integrity.timer
systemctl enable --now gasflow-whatsapp-retention.timer
systemctl list-timers 'gasflow-*' --no-pager || true
echo "instalado: backup (03:15), integridade (04:15) e retenção WhatsApp (02:45)"
