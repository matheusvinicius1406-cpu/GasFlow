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

REPO_GLOB="/mnt/c/Users/mathe/OneDrive/Desktop/automa*/GasFlow-m2-global"
REPO="$(ls -d $REPO_GLOB 2>/dev/null | head -1 || true)"
if [[ -z "$REPO" || ! -f "$REPO/docker-compose.prod.yml" ]]; then
  echo "ERRO: repositório não encontrado em $REPO_GLOB" >&2
  exit 2
fi

ln -sfn "$REPO" /opt/gasflow
install -m 755 "$REPO/deploy/home-server/start-lab-stack.sh" /usr/local/sbin/gasflow-start-lab-stack.sh
install -m 755 "$REPO/deploy/home-server/stop-lab-stack.sh" /usr/local/sbin/gasflow-stop-lab-stack.sh
install -m 755 "$REPO/deploy/home-server/keepalive-lab-stack.sh" /usr/local/sbin/gasflow-keepalive.sh
install -m 644 "$REPO/deploy/home-server/systemd/gasflow-lab-stack.service" /etc/systemd/system/gasflow-lab-stack.service

systemctl daemon-reload
systemctl enable gasflow-lab-stack.service >/dev/null 2>&1 || true

echo "OK: /opt/gasflow -> $REPO"
echo "OK: gasflow-lab-stack.service instalada (TimeoutStartSec=$(systemctl show gasflow-lab-stack -p TimeoutStartUSec --value))"
