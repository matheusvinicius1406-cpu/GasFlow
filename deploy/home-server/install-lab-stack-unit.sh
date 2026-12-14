#!/usr/bin/env bash
# Instala/atualiza a unidade de auto-start do Home Server na distro GasFlow-HS.
#
# Por que existe: o repositório vive em um caminho com acento e espaço
# (`.../automação zap/...`). Editar a unit no Windows pode corromper esse
# caminho (mojibake CP1252 x UTF-8) e a stack deixa de achar o `.env.lab`.
# Aqui criamos um symlink ASCII (`/opt/gasflow`) e a unit usa esse caminho.
#
# Uso (root, dentro da distro):
#   bash /mnt/c/.../deploy/home-server/install-lab-stack-unit.sh
set -euo pipefail

# A raiz vem da localização do próprio script: evita apontar /opt/gasflow
# para um worktree antigo quando o repositório é movido ou copiado.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$SCRIPT_DIR/../.." && pwd)"
if [[ ! -f "$REPO/docker-compose.prod.yml" ]]; then
  echo "ERRO: repositório não encontrado a partir de $SCRIPT_DIR" >&2
  exit 2
fi

ln -sfn "$REPO" /opt/gasflow
install -m 755 "$REPO/deploy/home-server/start-lab-stack.sh" /usr/local/sbin/gasflow-start-lab-stack.sh
install -m 755 "$REPO/deploy/home-server/stop-lab-stack.sh" /usr/local/sbin/gasflow-stop-lab-stack.sh
install -m 755 "$REPO/deploy/home-server/keepalive-lab-stack.sh" /usr/local/sbin/gasflow-keepalive.sh
install -m 755 "$REPO/deploy/home-server/detect-lan-ip.sh" /usr/local/sbin/gasflow-detect-lan-ip.sh
install -m 755 "$REPO/deploy/home-server/update-lan-config.sh" /usr/local/sbin/gasflow-update-lan-config.sh
install -m 755 "$REPO/deploy/home-server/refresh-lan-ip.sh" /usr/local/sbin/gasflow-refresh-lan-ip.sh
install -m 644 "$REPO/deploy/home-server/detect-lan-ip.ps1" /usr/local/sbin/gasflow-detect-lan-ip.ps1
install -m 644 "$REPO/deploy/home-server/systemd/gasflow-lab-stack.service" /etc/systemd/system/gasflow-lab-stack.service
install -m 644 "$REPO/deploy/home-server/systemd/gasflow-lan-ip-refresh.service" /etc/systemd/system/gasflow-lan-ip-refresh.service
install -m 644 "$REPO/deploy/home-server/systemd/gasflow-lan-ip-refresh.timer" /etc/systemd/system/gasflow-lan-ip-refresh.timer

# CRLF do checkout Windows quebra o bash no boot ("set: pipefail\r: invalid
# option name"). Os scripts instalados são normalizados para LF aqui.
sed -i 's/\r$//' /usr/local/sbin/gasflow-start-lab-stack.sh \
  /usr/local/sbin/gasflow-stop-lab-stack.sh \
  /usr/local/sbin/gasflow-keepalive.sh \
  /usr/local/sbin/gasflow-detect-lan-ip.sh \
  /usr/local/sbin/gasflow-update-lan-config.sh \
  /usr/local/sbin/gasflow-refresh-lan-ip.sh
sed -i 's/\r$//' /etc/systemd/system/gasflow-lab-stack.service \
  /etc/systemd/system/gasflow-lan-ip-refresh.service \
  /etc/systemd/system/gasflow-lan-ip-refresh.timer

systemctl daemon-reload
systemctl enable gasflow-lab-stack.service >/dev/null 2>&1 || true
systemctl enable --now gasflow-lan-ip-refresh.timer >/dev/null 2>&1 || true

echo "OK: /opt/gasflow -> $REPO"
echo "OK: gasflow-lab-stack.service instalada (TimeoutStartSec=$(systemctl show gasflow-lab-stack -p TimeoutStartUSec --value))"
echo "OK: gasflow-lan-ip-refresh.timer habilitado ($(systemctl is-active gasflow-lan-ip-refresh.timer 2>/dev/null || echo inativo))"
