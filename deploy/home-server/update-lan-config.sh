#!/usr/bin/env bash
# =====================================================================
# GasFlow Home Server — atualiza o IPv4 da LAN no `.env.lab`
#
# Troca SOMENTE `GASFLOW_LAN_IP` e `GASFLOW_LAN_ENDPOINTS`. As demais
# variáveis, comentários e a ordem do arquivo ficam intactos. Grava de
# forma atômica (tmp + rename) e preserva as terminações de linha
# originais (LF ou CRLF).
#
# Idempotente: com o valor já correto, não reescreve e informa
# `changed=no` (o chamador evita recriar containers sem necessidade).
#
# Uso:
#   update-lan-config.sh --env-file deploy/home-server/.env.lab --ip 192.168.0.50
#   update-lan-config.sh --env-file ... --ip ... --port 8090 --check
# =====================================================================
set -euo pipefail

ENV_FILE=""
IP=""
PORT="${GASFLOW_LAN_PORT:-8090}"
CHECK_ONLY=0

usage() {
  sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

while (($#)); do
  case "$1" in
    --env-file) ENV_FILE="${2:-}"; shift 2 ;;
    --ip) IP="${2:-}"; shift 2 ;;
    --port) PORT="${2:-}"; shift 2 ;;
    --check) CHECK_ONLY=1; shift ;;
    --help|-h) usage; exit 0 ;;
    *) echo "argumento desconhecido: $1" >&2; exit 2 ;;
  esac
done

[[ -n "$ENV_FILE" ]] || { echo "ERRO: --env-file é obrigatório" >&2; exit 2; }
[[ -f "$ENV_FILE" ]] || { echo "ERRO: $ENV_FILE não existe" >&2; exit 2; }
[[ -n "$IP" ]] || { echo "ERRO: --ip é obrigatório" >&2; exit 2; }
[[ "$PORT" =~ ^[0-9]{1,5}$ ]] || { echo "ERRO: porta inválida: $PORT" >&2; exit 2; }

python3 - "$ENV_FILE" "$IP" "$PORT" "$CHECK_ONLY" <<'PY'
import os
import re
import sys

path, ip, port, check_only = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"

# Validação: IPv4 unicast, sem loopback/APIPA/multicast. Não restringe a
# faixas privadas: uma LAN corporativa legítima pode usar 100.64/10 etc.
parts = ip.split(".")
if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
    sys.exit("ERRO: IPv4 inválido: %s" % ip)
a, b = int(parts[0]), int(parts[1])
if a in (0, 127) or (a == 169 and b == 254) or a >= 224:
    sys.exit("ERRO: IPv4 não é de LAN: %s" % ip)

with open(path, "r", encoding="utf-8", newline="") as fh:
    original = fh.read()

endpoint = "http://%s:%s" % (ip, port)
newline = "\r\n" if "\r\n" in original else "\n"


def set_key(data, key, value):
    pattern = re.compile(r"(?m)^%s=[^\r\n]*(\r?)$" % re.escape(key))
    line = "%s=%s" % (key, value)
    if pattern.search(data):
        return pattern.sub(lambda m: line + m.group(1), data, count=1)
    if data and not data.endswith(("\n", "\r")):
        data += newline
    return data + line + newline


updated = set_key(original, "GASFLOW_LAN_IP", ip)
updated = set_key(updated, "GASFLOW_LAN_ENDPOINTS", endpoint)

changed = updated != original
print("GASFLOW_LAN_IP=%s" % ip)
print("GASFLOW_LAN_ENDPOINTS=%s" % endpoint)
print("changed=%s" % ("yes" if changed else "no"))

if not changed or check_only:
    sys.exit(0)

mode = os.stat(path).st_mode & 0o777
tmp = "%s.%d.tmp" % (path, os.getpid())
with open(tmp, "w", encoding="utf-8", newline="") as fh:
    fh.write(updated)
os.chmod(tmp, mode)
os.replace(tmp, path)
PY
