#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
# GasFlow — lacre do arquivo do token do túnel
#
# Objetivo: a credencial fica legível SOMENTE para root e para o usuário com
# que o cloudflared roda (GID 65532), e sem permissão de escrita para ninguém.
# Quando o filesystem suporta `chattr`, o arquivo também fica imutável
# (nem root sobrescreve sem remover o atributo) — isso impede troca silenciosa
# do token por qualquer processo ou usuário.
#
# Uso:
#   seal-tunnel-token.sh seal     # 0440 root:65532 + chattr +i (se suportado)
#   seal-tunnel-token.sh unseal   # remove o imutável e libera escrita p/ rotação
#   seal-tunnel-token.sh status   # só metadados, nunca o conteúdo
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail

TARGET="${TARGET:-/etc/gasflow/tunnel-token}"
CF_GID="${CF_GID:-65532}"
MODE="${1:-status}"

[[ -f "$TARGET" ]] || { echo "ERRO: $TARGET nao existe" >&2; exit 2; }

immutable_state() {
  if command -v lsattr >/dev/null 2>&1; then
    lsattr "$TARGET" 2>/dev/null | awk '{print $1}'
  else
    echo "-"
  fi
}

case "$MODE" in
  seal)
    if command -v chattr >/dev/null 2>&1; then chattr -i "$TARGET" 2>/dev/null || true; fi
    chown "root:${CF_GID}" "$TARGET"
    chmod 0440 "$TARGET"
    if command -v chattr >/dev/null 2>&1; then
      chattr +i "$TARGET" 2>/dev/null && immu="sim" || immu="nao-suportado"
    else
      immu="sem-chattr"
    fi
    echo "selado: imutavel=$immu"
    ;;
  unseal)
    if command -v chattr >/dev/null 2>&1; then chattr -i "$TARGET" 2>/dev/null || true; fi
    chown "root:${CF_GID}" "$TARGET"
    chmod 0640 "$TARGET"
    echo "destravado para rotacao"
    ;;
  status)
    ;;
  *)
    echo "uso: $0 {seal|unseal|status}" >&2
    exit 2
    ;;
esac

stat -c 'arquivo=%n dono=%U:%G modo=%a bytes=%s' "$TARGET"
echo "atributos=$(immutable_state)   (i = imutavel)"
echo "conteudo nunca e impresso"
