#!/usr/bin/env bash
# Teste das guardas de token (usa valores falsos, sem segredo real).
set -u

TMP=$(mktemp)
FUNC=$(mktemp)

# Extrai a função real do script instalado, para testar o que está em produção.
sed -n '/^tunnel_token_looks_valid()/,/^}/p' /usr/local/sbin/gasflow-start-lab-stack.sh > "$FUNC"
test -s "$FUNC" || { echo "FALHA: funcao guarda nao encontrada no script instalado"; exit 1; }
# shellcheck disable=SC1090
. "$FUNC"

printf '%s\n' "11111111-2222-3333-4444-555555555555" > "$TMP"
if tunnel_token_looks_valid "$TMP"; then
  echo "FALHA: UUID falso passou pela guarda"
  rc=1
else
  echo "ok: UUID falso recusado"
  rc=0
fi

# Token sintaticamente valido (conteudo inventado, nao e credencial real).
VALID=$(python3 -c 'import base64,json;print(base64.urlsafe_b64encode(json.dumps({"a":"x"*40,"t":"11111111-2222-3333-4444-555555555555","s":"y"*60}).encode()).decode())')
printf '%s\n' "$VALID" > "$TMP"
if tunnel_token_looks_valid "$TMP"; then
  echo "ok: token bem formado aceito"
else
  echo "FALHA: token bem formado recusado"
  rc=1
fi

echo "== helper sem TTY =="
bash /usr/local/sbin/gasflow-set-tunnel-token.sh < /dev/null >/dev/null 2>&1
echo "helper rc=$? (esperado 2)"

rm -f "$TMP" "$FUNC"
exit "$rc"
