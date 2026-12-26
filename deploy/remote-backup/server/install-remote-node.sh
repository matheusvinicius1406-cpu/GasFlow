#!/usr/bin/env bash
# =====================================================================
# GasFlow — preparacao do servidor remoto (Debian/Ubuntu LTS)
# WireGuard + Rest Server (append-only, private-repos) + systemd
#
# NAO EXECUTADO no Home Server: requer um segundo equipamento fisico.
# Revisar antes de rodar. O script NAO formata discos, NAO mexe em
# firewall (SSH pode cair) e NAO contem chaves nem senhas.
#
# Uso (como root, no servidor remoto):
#   bash install-remote-node.sh
#
# Depois (manual, ver docs/home-server/RESTIC-REMOTE-BACKUP-2026-12.md):
#   1) gerar chaves WireGuard e preencher /etc/wireguard/wg0.conf
#   2) wg-quick up wg0 && systemctl enable wg-quick@wg0
#   3) criar /etc/gasflow-backup/htpasswd (htpasswd -B, interativo)
#   4) aplicar as regras de deploy/remote-backup/server/nftables-gasflow-backup.conf
# =====================================================================
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "ERRO: rode como root." >&2
  exit 1
fi

if [ ! -r /etc/os-release ]; then
  echo "ERRO: /etc/os-release ausente; sistema nao suportado." >&2
  exit 1
fi
# shellcheck disable=SC1091
. /etc/os-release
case "${ID:-}" in
  debian|ubuntu) ;;
  *) echo "ERRO: distribuidora '${ID:-?}' nao suportada (use Debian ou Ubuntu LTS)." >&2; exit 1 ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_SRC="${SCRIPT_DIR}/gasflow-rest-server.service"
if [ ! -f "${SERVICE_SRC}" ]; then
  echo "ERRO: unit file ausente: ${SERVICE_SRC}" >&2
  exit 1
fi

echo "== 1/6 pacotes =="
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  wireguard wireguard-tools rest-server nftables apache2-utils logrotate ca-certificates

echo "== 2/6 usuario de sistema =="
if ! id -u gasflow-backup >/dev/null 2>&1; then
  useradd --system --home-dir /srv/gasflow-backups --no-create-home \
    --shell /usr/sbin/nologin --comment 'GasFlow remote backup (rest-server)' gasflow-backup
fi

echo "== 3/6 diretorios e permissoes =="
install -d -m 0750 -o gasflow-backup -g gasflow-backup /srv/gasflow-backups
install -d -m 0700 -o gasflow-backup -g gasflow-backup /srv/gasflow-backups/repositories
install -d -m 0700 -o root -g root /etc/gasflow-backup
install -d -m 0750 -o gasflow-backup -g gasflow-backup /var/log/gasflow-backup
install -d -m 0700 -o root -g root /etc/wireguard

echo "== 4/6 unit do Rest Server =="
install -m 0644 -o root -g root "${SERVICE_SRC}" /etc/systemd/system/gasflow-rest-server.service

echo "== 5/6 rotacao de logs =="
cat >/etc/logrotate.d/gasflow-backup <<'EOF'
/var/log/gasflow-backup/*.log {
    weekly
    rotate 12
    compress
    delaycompress
    missingok
    notifempty
    copytruncate
    create 0640 gasflow-backup gasflow-backup
}
EOF

echo "== 6/6 systemd (sem iniciar ainda sem wg0 e htpasswd) =="
systemctl daemon-reload
systemctl enable gasflow-rest-server.service >/dev/null

cat <<'EOF'
OK: base instalada. Proximos passos manuais:
  1) /etc/wireguard/wg0.conf (modelo wg0-server.conf.example; chaves proprias)
     wg-quick up wg0 && systemctl enable wg-quick@wg0
  2) htpasswd -B /etc/gasflow-backup/htpasswd gasflow-upload   (digitado na sessao)
     chown root:gasflow-backup /etc/gasflow-backup/htpasswd && chmod 0640 /etc/gasflow-backup/htpasswd
  3) firewall: aplicar nftables-gasflow-backup.conf (mantendo SSH)
  4) systemctl start gasflow-rest-server && systemctl status gasflow-rest-server
O Rest Server ainda NAO esta operacional ate os passos 1-4.
EOF
