#!/usr/bin/env bash
# Testes locais da descoberta dinâmica de IPv4.
#
# Roda sem Docker, sem rede e sem Windows: exercita as funções puras de
# `detect-lan-ip.sh` e o editor de `.env.lab`. Cenários que dependem de
# hardware (trocar de Wi-Fi, DHCP novo, reiniciar o Windows) NÃO são
# testáveis aqui — ver docs/reports/.../RELATORIO-FINAL-DE-ENCERRAMENTO.md.
#
# Uso: bash deploy/home-server/tests/test-lan-ip-detection.sh
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
DETECT="$ROOT/deploy/home-server/detect-lan-ip.sh"
UPDATE="$ROOT/deploy/home-server/update-lan-config.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

PASS=0
FAIL=0

ok() { PASS=$((PASS + 1)); printf 'ok   - %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf 'FAIL - %s\n' "$1"; }

assert_eq() { # <rótulo> <esperado> <obtido>
  if [[ "$2" == "$3" ]]; then ok "$1"; else bad "$1 (esperado='$2' obtido='$3')"; fi
}

# shellcheck disable=SC1090
source "$DETECT"

# ── parse_route_get ──────────────────────────────────────────────────
out="$(parse_route_get <<<'1.1.1.1 via 192.168.0.1 dev eth2 src 192.168.0.218 uid 0')"
assert_eq "aceita interface física da rota default" $'192.168.0.218\teth2' "$out"

if parse_route_get <<<'1.1.1.1 dev docker0 src 172.17.0.1 uid 0' >/dev/null; then
  bad "rejeita docker0"; else ok "rejeita docker0"; fi

if parse_route_get <<<'1.1.1.1 dev lo src 127.0.0.1 uid 0' >/dev/null; then
  bad "rejeita loopback"; else ok "rejeita loopback"; fi

if parse_route_get <<<'1.1.1.1 dev eth0 src 169.254.10.20 uid 0' >/dev/null; then
  bad "rejeita APIPA"; else ok "rejeita APIPA"; fi

if parse_route_get <<<'sem rota' >/dev/null; then
  bad "rejeita saída sem src"; else ok "rejeita saída sem src"; fi

out="$(parse_route_get <<<'1.1.1.1 dev br-abc src 172.18.0.1 uid 0')"
[[ -z "$out" ]] && ok "rejeita bridge do Docker" || bad "rejeita bridge do Docker ($out)"

out="$(parse_route_get <<<'1.1.1.1 dev eth2 src 10.10.20.30 uid 0')"
assert_eq "aceita 10/8 legítimo" $'10.10.20.30\teth2' "$out"

out="$(parse_route_get <<<'1.1.1.1 dev eth2 src 100.64.0.9 uid 0')"
assert_eq "aceita 100.64/10 (CGNAT de LAN)" $'100.64.0.9\teth2' "$out"

# ── update-lan-config ────────────────────────────────────────────────
ENV="$TMP/.env.lab"
cat >"$ENV" <<'EOF'
# cabeçalho
POSTGRES_PASSWORD=s3cr3t
GASFLOW_LAN_IP=192.168.0.218
GASFLOW_HTTPS_PORT=443
EOF
chmod 600 "$ENV"

out="$("$UPDATE" --env-file "$ENV" --ip 192.168.0.55)"
[[ "$out" == *"changed=yes"* ]] && ok "primeira troca marca changed=yes" || bad "primeira troca marca changed=yes"
assert_eq "GASFLOW_LAN_IP trocado" "GASFLOW_LAN_IP=192.168.0.55" "$(grep '^GASFLOW_LAN_IP=' "$ENV")"
assert_eq "GASFLOW_LAN_ENDPOINTS criado" "GASFLOW_LAN_ENDPOINTS=http://192.168.0.55:8090" "$(grep '^GASFLOW_LAN_ENDPOINTS=' "$ENV")"
assert_eq "variável alheia preservada" "POSTGRES_PASSWORD=s3cr3t" "$(grep '^POSTGRES_PASSWORD=' "$ENV")"
assert_eq "comentário preservado" "# cabeçalho" "$(head -1 "$ENV")"
# NTFS via MSYS não guarda modo POSIX: a checagem só vale no Linux/WSL.
if [[ "$(uname -s)" == MINGW* || "$(uname -s)" == MSYS* ]]; then
  ok "permissão preservada (ignorada no Windows/MSYS)"
else
  assert_eq "permissão preservada" "600" "$(stat -c '%a' "$ENV")"
fi
[[ -z "$(find "$TMP" -name '*.tmp' -print -quit)" ]] && ok "gravação atômica sem arquivo tmp" || bad "gravação atômica sem arquivo tmp"

out="$("$UPDATE" --env-file "$ENV" --ip 192.168.0.55)"
[[ "$out" == *"changed=no"* ]] && ok "repetição é idempotente (changed=no)" || bad "repetição é idempotente"

before="$(md5sum "$ENV" | cut -d' ' -f1)"
"$UPDATE" --env-file "$ENV" --ip 192.168.0.99 --check >/dev/null
after="$(md5sum "$ENV" | cut -d' ' -f1)"
assert_eq "--check não grava" "$before" "$after"

# CRLF
ENV_CRLF="$TMP/.env.crlf"
printf 'A=1\r\nGASFLOW_LAN_IP=1.2.3.4\r\n' >"$ENV_CRLF"
"$UPDATE" --env-file "$ENV_CRLF" --ip 1.2.3.5 >/dev/null
assert_eq "CRLF preservado" "A=1" "$(head -1 "$ENV_CRLF" | tr -d '\r')"
[[ "$(head -1 "$ENV_CRLF" | od -An -c | tr -d ' ')" == *'\r\n'* ]] && ok "terminador CRLF mantido" || bad "terminador CRLF mantido"

# IPv4 inválido
if "$UPDATE" --env-file "$ENV" --ip 999.1.1.1 >/dev/null 2>&1; then
  bad "rejeita IPv4 inválido"; else ok "rejeita IPv4 inválido"; fi
if "$UPDATE" --env-file "$ENV" --ip 127.0.0.1 >/dev/null 2>&1; then
  bad "rejeita loopback no --ip"; else ok "rejeita loopback no --ip"; fi

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
(( FAIL == 0 ))
