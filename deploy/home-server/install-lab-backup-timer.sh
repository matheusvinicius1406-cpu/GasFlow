#!/usr/bin/env bash
# Instala o backup agendado do LAB na distribuição WSL2 (systemd).
# Uso: sudo bash install-lab-backup-timer.sh
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ "$(id -u)" == "0" ]] || { echo "execute como root (sudo)" >&2; exit 1; }

install -m 0755 "$SRC_DIR/backup-lab.sh" /usr/local/sbin/gasflow-lab-backup.sh
install -m 0755 "$SRC_DIR/restore-verify-lab.sh" /usr/local/sbin/gasflow-lab-restore-verify.sh
install -m 0755 "$SRC_DIR/restore-verify-whatsapp.sh" /usr/local/sbin/gasflow-lab-restore-verify-whatsapp.sh
install -m 0644 "$SRC_DIR/systemd/gasflow-lab-backup.service" /etc/systemd/system/gasflow-lab-backup.service
install -m 0644 "$SRC_DIR/systemd/gasflow-lab-backup.timer" /etc/systemd/system/gasflow-lab-backup.timer

# Diretórios com permissão restrita (backup contém dados de negócio).
install -d -m 0700 /var/backups/gasflow-lab /var/backups/gasflow-lab/daily /var/backups/gasflow-lab/weekly
touch /var/log/gasflow-lab-backup.log
chmod 0600 /var/log/gasflow-lab-backup.log

systemctl daemon-reload
systemctl enable --now gasflow-lab-backup.timer
systemctl list-timers gasflow-lab-backup.timer --no-pager || true
echo "instalado: gasflow-lab-backup.timer"
