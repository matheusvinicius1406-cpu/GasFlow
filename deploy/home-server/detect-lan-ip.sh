#!/usr/bin/env bash
# =====================================================================
# GasFlow Home Server — detecta o IPv4 atual da LAN (sem IP fixo)
#
# Por que existe: o `/etc/environment` não sabe o IP do dia seguinte. O
# `.env.lab` precisa apontar para o endereço que o TELEFONE alcança, e esse
# endereço muda com DHCP, troca de Wi-Fi e reinício do Windows.
#
# Estratégia (nesta ordem):
#   1. `detect-lan-ip.ps1` no Windows: interface física com rota default,
#      ignorando adaptadores virtuais (VirtualBox, VMware, Hyper-V, WSL…).
#   2. `ip -4 route get 1.1.1.1` dentro da distro: com WSL em modo mirrored
#      a interface da rota default é a mesma do Windows.
#
# Nunca inventa endereço: sem candidato válido, sai com código 1 e o valor
# atual do `.env.lab` é mantido pelo chamador.
#
# Uso:
#   detect-lan-ip.sh            # imprime só o IP
#   detect-lan-ip.sh --explain  # IP<TAB>interface<TAB>descrição<TAB>origem
#   detect-lan-ip.sh --json     # {"ip":…,"interface":…,"source":…}
# =====================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="ip"

valid_ipv4() {
  local raw="$1" a b c d
  [[ "$raw" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
  a=${BASH_REMATCH[1]}; b=${BASH_REMATCH[2]}
  c=${BASH_REMATCH[3]}; d=${BASH_REMATCH[4]}
  for octet in "$a" "$b" "$c" "$d"; do
    (( octet >= 0 && octet <= 255 )) || return 1
  done
  (( a == 127 )) && return 1        # loopback
  (( a == 0 )) && return 1          # 0.0.0.0/8
  (( a == 169 && b == 254 )) && return 1  # APIPA
  (( a >= 224 )) && return 1        # multicast/reservado
  return 0
}

# Interfaces que não são a LAN física: bridges do Docker, túneis, loopback.
valid_iface() {
  local dev="$1"
  [[ -z "$dev" ]] && return 1
  [[ "$dev" =~ ^(lo|docker|br-|veth|virbr|vmnet|vboxnet|tun|tap|wg|zt|tailscale) ]] && return 1
  return 0
}

# Lê a saída de `ip -4 route get <destino>` e imprime "ip<TAB>dev".
# Testável com entrada simulada (tests/test-lan-ip-detection.sh).
parse_route_get() {
  local line src dev
  line="$(grep -m1 -E ' src [0-9]' || true)"
  [[ -z "$line" ]] && return 1
  src="$(sed -nE 's/.* src ([0-9.]+).*/\1/p' <<<"$line")"
  dev="$(sed -nE 's/.* dev ([^ ]+).*/\1/p' <<<"$line")"
  valid_iface "$dev" || return 1
  valid_ipv4 "$src" || return 1
  printf '%s\t%s\n' "$src" "$dev"
}

powershell_bin() {
  local candidate
  for candidate in \
    "${GASFLOW_POWERSHELL:-}" \
    "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe" \
    "powershell.exe"; do
    [[ -n "$candidate" ]] || continue
    if command -v "$candidate" >/dev/null 2>&1; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

try_powershell() {
  local ps1 winpath ps out ip alias description origin
  # Nome do repositório ou o nome instalado em /usr/local/sbin.
  for ps1 in "$SCRIPT_DIR/detect-lan-ip.ps1" "$SCRIPT_DIR/gasflow-detect-lan-ip.ps1"; do
    [[ -f "$ps1" ]] && break
  done
  [[ -f "$ps1" ]] || return 1
  ps="$(powershell_bin)" || return 1
  winpath="$(wslpath -w "$(readlink -f "$ps1")" 2>/dev/null || true)"
  [[ -n "$winpath" ]] || return 1
  out="$(timeout 25 "$ps" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$winpath" 2>/dev/null | tr -d '\r')"
  [[ -n "$out" ]] || return 1
  IFS=$'\t' read -r ip alias description origin <<<"$out"
  valid_ipv4 "$ip" || return 1
  printf '%s\t%s\t%s\t%s\n' "$ip" "${alias:-desconhecida}" "${description:-powershell}" "${origin:-dhcp}"
}

try_route() {
  local out ip dev
  command -v ip >/dev/null 2>&1 || return 1
  for target in 1.1.1.1 8.8.8.8; do
    out="$(ip -4 route get "$target" 2>/dev/null || true)"
    [[ -n "$out" ]] || continue
    if IFS=$'\t' read -r ip dev <<<"$(parse_route_get <<<"$out")"; then
      printf '%s\t%s\t%s\t%s\n' "$ip" "$dev" "ip route get $target" "route"
      return 0
    fi
  done
  return 1
}

main() {
  while (($#)); do
    case "$1" in
      --explain) MODE="explain"; shift ;;
      --json) MODE="json"; shift ;;
      --help|-h)
        sed -n '2,30p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 0 ;;
      *) echo "argumento desconhecido: $1" >&2; exit 2 ;;
    esac
  done

  local result ip interface description source
  if result="$(try_powershell)"; then
    :
  elif result="$(try_route)"; then
    :
  else
    echo "nenhum IPv4 de LAN encontrado" >&2
    exit 1
  fi

  IFS=$'\t' read -r ip interface description source <<<"$result"
  case "$MODE" in
    ip) printf '%s\n' "$ip" ;;
    explain) printf '%s\t%s\t%s\t%s\n' "$ip" "$interface" "$description" "$source" ;;
    json)
      # JSON montado à mão: sem dependência de jq/python no boot.
      printf '{"ip":"%s","interface":"%s","description":"%s","source":"%s"}\n' \
        "$ip" "${interface//\"/}" "${description//\"/}" "${source//\"/}" ;;
  esac
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
