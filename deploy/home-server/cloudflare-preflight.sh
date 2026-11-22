#!/usr/bin/env bash
# M2.20 — Preflight do Cloudflare Tunnel: tudo que pode ser provado SEM conta,
# domínio ou token. Falha alto se algum invariante de segurança regredir.
#
# O que este script NÃO faz (e não pode fazer sozinho):
#   - criar conta/domínio/túnel (exige credenciais do responsável);
#   - publicar DNS;
#   - provar acesso externo real.
#
# Uso: bash deploy/home-server/cloudflare-preflight.sh
# Saída: PASS/FAIL por invariante; exit != 0 se qualquer FAIL.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

PROJECT="gasflow-m2-lab"
COMPOSE_FILES=(
  docker-compose.prod.yml
  docker-compose.homeserver.yml
  docker-compose.homeserver.lab.yml
  docker-compose.homeserver.lan.yml
  docker-compose.homeserver.tunnel.yml
)
fail=0
ok()  { printf 'PASS  %s\n' "$*"; }
bad() { printf 'FAIL  %s\n' "$*"; fail=$((fail+1)); }

compose_args() {
  local envfile="$1"; shift
  local args=(-p "$PROJECT" --profile tunnel --env-file "$envfile")
  for f in "${COMPOSE_FILES[@]}"; do args+=(-f "$f"); done
  printf '%s\n' "${args[@]}"
}

TMP_ENV="$(mktemp /tmp/gasflow-cf-env.XXXXXX)"
trap 'rm -f "$TMP_ENV"' EXIT

echo "== 1. fail-closed sem TUNNEL_TOKEN =="
# .env.lab sem token (cópia), para não depender do arquivo real. O overlay LAN
# exige GASFLOW_LAN_IP; usamos TEST-NET-3 (não roteável) só para a validação.
grep -v '^TUNNEL_TOKEN=' deploy/home-server/.env.lab > "$TMP_ENV" 2>/dev/null || true
{
  printf 'GASFLOW_LAN_IP=203.0.113.10\n'
  printf 'GASFLOW_HTTPS_PORT=8443\n'
} >> "$TMP_ENV"
mapfile -t args < <(compose_args "$TMP_ENV")
if out=$(docker compose "${args[@]}" config -q 2>&1); then
  bad "compose resolveu SEM token (esperado abortar): $out"
else
  if grep -q 'TUNNEL_TOKEN' <<<"$out"; then
    ok "sem token o Compose aborta citando TUNNEL_TOKEN"
  else
    bad "abortou, mas sem mensagem clara sobre TUNNEL_TOKEN: $out"
  fi
fi

echo "== 2. config do perfil tunnel com token fictício =="
printf 'TUNNEL_TOKEN=preflight-fake-token-nao-e-segredo\n' >> "$TMP_ENV"
if resolved=$(docker compose "${args[@]}" config 2>/dev/null); then
  ok "config resolve com token fictício"
else
  bad "config não resolveu nem com token fictício"
  resolved=""
fi

if [[ -n "$resolved" ]]; then
  echo "== 3. invariantes do cloudflared =="
  # Bloco do serviço (entre 'cloudflared:' e o próximo serviço), sem o token.
  cf_block=$(sed -n '/^  cloudflared:/,/^  [a-z]/p' <<<"$resolved" | grep -v 'preflight-fake-token')
  grep -qE '^  cloudflared:' <<<"$resolved" && ok "serviço cloudflared definido no perfil tunnel" \
    || bad "serviço cloudflared ausente do config"
  grep -qE '^\s+ports:' <<<"$cf_block" \
    && bad "cloudflared tem 'ports:' (não deveria publicar nada)" \
    || ok "cloudflared sem 'ports:'"
  grep -qE 'network_mode' <<<"$cf_block" \
    && bad "cloudflared usa network_mode (não deveria)" \
    || ok "cloudflared sem network_mode"
  grep -qE 'edge' <<<"$cf_block" && ok "cloudflared só na rede edge" \
    || bad "cloudflared fora da rede edge"
  # --origin-ca-pool e o caminho ficam em linhas separadas no config resolvido.
  grep -q -- '--origin-ca-pool' <<<"$cf_block" && grep -q 'caddy/pki/authorities' <<<"$cf_block" \
    && ok "origin-ca-pool aponta para a CA interna do Caddy" \
    || bad "origin-ca-pool ausente ou não aponta para a CA do Caddy"
  grep -q 'source: caddy_data' <<<"$cf_block" && grep -q 'read_only: true' <<<"$cf_block" \
    && ok "caddy_data montado somente leitura" \
    || bad "caddy_data não está read_only"
  grep -q 'no-new-privileges' <<<"$cf_block" && ok "cloudflared com no-new-privileges" \
    || bad "cloudflared sem no-new-privileges"
fi

echo "== 4. borda (Caddyfile) =="
CADDY=deploy/home-server/Caddyfile
grep -q 'GASFLOW_EDGE_CIDR' "$CADDY" && ok "Caddyfile limita CF-Connecting-IP ao CIDR da borda" \
  || bad "Caddyfile sem GASFLOW_EDGE_CIDR"
grep -q 'CF-Connecting-IP' "$CADDY" && ok "Caddyfile encaminha CF-Connecting-IP" \
  || bad "Caddyfile não trata CF-Connecting-IP"
grep -q 'local_certs' "$CADDY" && ok "Caddyfile usa CA interna (local_certs)" \
  || bad "Caddyfile sem local_certs"

echo "== 5. execução atual (sem túnel) =="
if docker ps --format '{{.Names}}' | grep -q cloudflared; then
  bad "existe container cloudflared rodando sem ativação documentada"
else
  ok "nenhum cloudflared rodando (estado atual coerente)"
fi
pub=$(docker ps --format '{{.Ports}}' | grep -c '0\.0\.0\.0:[0-9]*->' || true)
[[ "${pub:-0}" -eq 0 ]] && ok "nenhuma porta em 0.0.0.0" || bad "$pub mapeamento(s) em 0.0.0.0"

echo
echo "== dependências externas (ação do responsável) =="
cat <<'EOF'
- conta Cloudflare + domínio na zona
- tunnel nomeado criado (Zero Trust -> Networks -> Tunnels)
- hostname publico apontando para https://caddy:443 com No TLS Verify = OFF
- politica de Access na frente do hostname (antes de publicar)
- TUNNEL_TOKEN no deploy/home-server/.env.lab (fora do git)
EOF

echo
[[ "$fail" -eq 0 ]] && echo "RESULTADO: PREFLIGHT OK (pronto para receber o token)" \
  || echo "RESULTADO: $fail falha(s) de preflight"
exit "$fail"
