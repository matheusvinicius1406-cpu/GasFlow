#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow — gravação segura do token do Cloudflare Tunnel (M2.22)
#
# O token NUNCA passa por chat, argumento de processo, variável de ambiente
# exportada ou histórico do shell: é lido com `read -s` direto do terminal
# interativo e escrito por stdin no arquivo protegido.
#
# Uso (terminal visível, como root):
#   wsl -d GasFlow-HS -u root -- bash /usr/local/sbin/gasflow-set-tunnel-token.sh
#
# Destino: /etc/gasflow/tunnel-token
#   - diretório 0700 root
#   - arquivo 0640 root:65532 — o cloudflared roda como 65532 na imagem
#     oficial, então o grupo é o GID do processo, e "outros" não lê nada.
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail
umask 077

TARGET="${TARGET:-/etc/gasflow/tunnel-token}"
CF_UID="${CF_UID:-65532}"
CF_GID="${CF_GID:-65532}"

command -v read >/dev/null || true
if [[ ! -t 0 ]]; then
  echo "ERRO: este script precisa de um terminal interativo (stdin não é TTY)." >&2
  echo "Abra um terminal e rode: wsl -d GasFlow-HS -u root -- bash $0" >&2
  exit 2
fi

install -d -m 700 /etc/gasflow

printf 'Cole o token do tunel e pressione Enter (a digitacao NAO aparece): '
IFS= read -rs token
printf '\n'

if [[ -z "${token:-}" ]]; then
  echo "ERRO: nada foi lido. Nada foi gravado." >&2
  exit 3
fi

# Sanitiza apenas espaços/quebras acidentais de copiar-e-colar.
token="${token//[$'\r\n\t ']/}"

# O token de conector é base64url de um JSON com as chaves a/t/s (~150-200
# caracteres). Recusar aqui evita gravar um UUID, um ID de túnel ou qualquer
# outra credencial e só descobrir no boot com o container em crash-loop.
# O valor vai por stdin: nunca como argumento de processo.
if ! printf '%s' "$token" | python3 -c '
import base64, json, sys
raw = sys.stdin.read().strip()
try:
    data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
except Exception:
    sys.exit(1)
sys.exit(0 if set(data) == {"a", "t", "s"} else 1)
'; then
  echo "ERRO: valor recusado — nao tem a forma de token de conector do Cloudflare Tunnel." >&2
  echo "      Esperado: base64url (~150-200 chars) que decodifica em JSON com a, t, s." >&2
  echo "      Nada foi gravado." >&2
  unset token
  exit 4
fi

# Destampa o arquivo imutável antes de trocar (rotação normal).
if [[ -f "$TARGET" ]] && command -v chattr >/dev/null 2>&1; then
  chattr -i "$TARGET" 2>/dev/null || true
fi

tmp="$(mktemp /etc/gasflow/.tunnel-token.XXXXXX)"
printf '%s\n' "$token" > "$tmp"
unset token

chown "root:${CF_GID}" "$tmp"
# Já nasce sem permissão de escrita para ninguém (nem root sem passar pelo
# script). O imutável é aplicado logo abaixo, depois do mv.
chmod 0440 "$tmp"
mv -f "$tmp" "$TARGET"

if command -v chattr >/dev/null 2>&1; then
  chattr +i "$TARGET" 2>/dev/null && sealed="imutavel=sim" || sealed="imutavel=nao-suportado"
else
  sealed="imutavel=sem-chattr"
fi

echo "OK: token gravado em $TARGET"
stat -c '   dono=%U:%G modo=%a bytes=%s' "$TARGET"
echo "   $sealed"
echo "   (conteudo nunca e impresso)"
