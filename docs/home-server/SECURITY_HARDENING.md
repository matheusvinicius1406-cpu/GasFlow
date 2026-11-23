# Endurecimento da borda: IP confiável, rate limit, logs e segredos

Este documento descreve o que mudou no ciclo `release/home-server-finalization`
(B1, B2, B4, B5 e Fase C) e **como provar cada item**. Nada aqui depende de
memória: todo comando é executável na máquina do Home Server.

Regra que vale para tudo: **o cliente não escolhe a própria identidade nem o
próprio bucket**. O que não é derivável do socket TCP é tratado como texto
não confiável.

---

## 1. Cadeia de IP (B1)

```
cliente LAN ─────────────────────────► Caddy ─► nginx ─► backend
cliente internet ─► Cloudflare ─► cloudflared ─► Caddy ─► nginx ─► backend
```

| Etapa | O que faz |
|---|---|
| Caddy | **sobrescreve** `X-GasFlow-Client-IP` em 100% dos requests. Peer fora da rede `edge` → `{remote_host}` (o próprio socket). Peer dentro da `edge` → `CF-Connecting-IP`. Remove `X-Forwarded-For`. |
| nginx | repassa o header do Caddy (`$http_x_gasflow_client_ip`) e **não** acrescenta `X-Forwarded-For`. |
| backend | `app/core/client_ip.py` aceita o header **somente** se o peer pertencer a `CLIENT_IP_TRUSTED_PROXIES`; senão usa o peer. |

Arquivos: `backend/app/core/client_ip.py`, `deploy/home-server/Caddyfile`,
`frontend/nginx.conf`.

### Por que não confiar em `X-Forwarded-For`

Antes, o Caddy gravava `X-Forwarded-For` e o backend podia lê-lo. Qualquer
cliente podia mandar `X-Forwarded-For: 1.2.3.4` e escolher o bucket de rate
limit e o IP da trilha de auditoria. Agora o header não é lido em nenhum
caminho: nem com `RATE_LIMIT_TRUST_PROXY=1`.

### Configuração

```yaml
# docker-compose.homeserver.yml (backend)
CLIENT_IP_TRUSTED_PROXIES: ${CLIENT_IP_TRUSTED_PROXIES:-172.16.0.0/12}
```

`172.16.0.0/12` é o espaço de bridge do Docker. Deve cobrir a sub-rede real:

```powershell
docker network inspect gasflow-hs-lab_internal --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}'
# 172.21.0.0/16  → coberto pelo default
```

Se a sub-rede mudar para fora de `172.16.0.0/12`, defina a variável no
`--env-file`. **Efeito de errar:** o backend ignora o header e todos os
clientes passam a dividir o bucket do nginx (degradação segura, nunca bypass).

### Verificação

```powershell
# unitários
cd backend; python -m pytest tests/test_client_ip_chain.py -q

# em produção: header forjado não muda o IP (deve aparecer o IP real do peer)
curl -k -H "X-GasFlow-Client-IP: 1.2.3.4" https://192.168.0.211/api/health -v
```

---

## 2. Rate limit (B2)

`backend/app/core/rate_limit.py`

* a política é resolvida **depois** de remover `/api` e `/api/v1`, então
  `/api/auth/login` e `/auth/login` caem na mesma regra;
* a chave é
  `gasflow:{environment}:{policy}:{group}:{identidade}` — grupos diferentes
  (`auth/login` × `auth/me`) **nunca** dividem bucket;
* identidade: `tok:<sha256[:24]>` quando há `Authorization: Bearer`, senão o
  IP resolvido por `client_ip` (nunca o header cru);
* falha do Redis em política sensível (`login`) usa o limiter em memória e,
  se este também falhar, responde **503** — falha de infraestrutura não vira
  desproteção silenciosa.

| Política | Janela | Limite | Onde |
|---|---|---|---|
| `login` | 300 s | 5 | `/auth/login` |
| `mutation` | 60 s | 60 | POST/PUT/PATCH/DELETE |
| `admin` | 60 s | 30 | `/admin`, `/auth/users` |
| `read` | 60 s | 120 | fallback |

### Login do app do entregador

`/auth/mobile/login` (e `/api/v1/driver/auth/login`) usam **dois** baldes:

| Balde | Limite | Motivo |
|---|---|---|
| `mobile-login:acct:{ip}:{sha256(username)[:16]}` | 10 / 300 s | freia brute force sem permitir que um colega no mesmo IP consuma a cota |
| `mobile-login:ip:{ip}` | 40 / 300 s | limita *spray* de várias contas a partir de um IP só |

Por que 40 e não 20: um CGNAT de operadora pode colocar dezenas de
entregadores no mesmo IP público. Com 20/5 min, quatro logins legítimos com
duas tentativas cada já esgotariam o balde. 40 cobre ~10 entregadores por IP
mantendo o teto por conta em 10 — o limite que realmente importa para brute
force. Números medidos nos testes, não estimados.

### Verificação

```powershell
cd backend
python -m pytest tests/test_rate_limit_hardening.py tests/test_rate_limit_redis.py -q
```

---

## 3. Logs sem credenciais (B4)

| Componente | O que é gravado | O que **não** é |
|---|---|---|
| Caddy | método, URI **sem query**, status, duração | query inteira (`?token=`), `Authorization`, `Cookie`, `Set-Cookie` |
| nginx | `$request_method $uri` (sem query), status, bytes, UA | `$request_uri`, referer |
| backend | path **saneado**, status, duração, request-id | query, headers de auth, tokens em `token=`/`key=` |

Implementação:

* `Caddyfile`: `format filter { wrap console; fields { request>uri regexp "\?.*$" "" … } }`.
  Validado com `caddy validate` antes de recriar o container;
* `frontend/nginx.conf`: `log_format gasflow` usando `$uri` (a query não
  entra) — validado com `nginx -t` em container efêmero;
* `backend/app/core/logging.py`:
  * `sanitize_path()` apaga o último segmento de
    `/public/tracking/<token>` e `/public/referral/invite/<token>` e qualquer
    segmento com cara de token (≥20 chars, exceto UUID);
  * `RedactingFilter` reescreve `token=…`, `access_token=…`, `key=…` em
    **qualquer** logger (inclui `uvicorn.error`, que loga o handshake
    `WebSocket /ws?token=…`), inclusive quando o valor vem em `record.args`.

### Teste de canário (obrigatório após subir)

```powershell
$canary = "CANARY7f3a9c2e1b4d"
# 1. token em query HTTP
curl -k "https://192.168.0.211/api/health?token=$canary" -o NUL
# 2. token no handshake WS (101 esperado, sem credencial válida pode dar 403)
curl -k -i "https://192.168.0.211/ws?token=$canary" --max-time 3
# 3. path sensível
curl -k "https://192.168.0.211/public/tracking/$canary" -o NUL

# nenhum dos três pode aparecer no disco:
docker logs gasflow-hs-lab-caddy  --since 5m 2>&1 | Select-String $canary
docker logs gasflow-hs-lab-frontend --since 5m 2>&1 | Select-String $canary
docker logs gasflow-hs-lab-backend --since 5m 2>&1 | Select-String $canary
```

Saída esperada: **nenhuma linha**. Qualquer ocorrência é regressão.

```powershell
cd backend; python -m pytest tests/test_log_redaction.py -q
```

---

## 4. Segredos persistentes (B5)

Antes: sem `*_FILE`, `ensure_file_secret` gravava em `/tmp` **dentro do
container**. Cada `up`/rebuild gerava segredo novo → todos os tokens
(entregador, operador, link público) morriam.

Agora, no backend:

| Variável | Arquivo no volume |
|---|---|
| `MOBILE_JWT_SECRET_FILE` | `/var/lib/gasflow-secrets/mobile_jwt.key` |
| `OPERATOR_JWT_SECRET_FILE` | `/var/lib/gasflow-secrets/operator_jwt.key` |
| `PUBLIC_TRACKING_SECRET_FILE` | `/var/lib/gasflow-secrets/public_tracking.key` |

* volume nomeado `gasflow-hs-lab_gasflow_secrets` (não vai para o Git);
* gerado **uma vez** (`secrets.token_urlsafe(48)`), escrita atômica
  (`tmp` + `replace`), `chmod 600`;
* `strict_if_invalid` em `ENVIRONMENT=production`: arquivo existente porém
  ilegível/curto **derruba o boot** com mensagem clara em vez de regenerar em
  silêncio e invalidar sessões.

### Verificação

```powershell
docker exec gasflow-hs-lab-backend ls -l /var/lib/gasflow-secrets
# 3 arquivos mode -rw------- (ou equivalente no Windows)

# estabilidade: o hash não pode mudar entre recriações
docker exec gasflow-hs-lab-backend sha256sum /var/lib/gasflow-secrets/*.key
docker compose ... up -d --force-recreate backend
docker exec gasflow-hs-lab-backend sha256sum /var/lib/gasflow-secrets/*.key
```

### Rotação

```powershell
# apague SÓ o arquivo do escopo e recrie o backend; o token antigo deixa de valer
docker exec gasflow-hs-lab-backend rm /var/lib/gasflow-secrets/mobile_jwt.key
docker compose ... up -d --force-recreate backend
```

### Backup

O volume **não** entra no `pg_dump` (não é banco). Copie os três arquivos para
o mesmo destino do backup do banco — sem eles, um restore completo ainda
obriga todo mundo a logar de novo:

```powershell
docker run --rm -v gasflow-hs-lab_gasflow_secrets:/s:ro -v "${PWD}\backup:/b" `
  alpine sh -c "cp /s/*.key /b/"
```

---

## 5. Borda e túnel (Fase C)

* rede `edge` (`172.30.0.0/24`): só o `cloudflared` e o `caddy`. O frontend
  não participa; o túnel não alcança banco, redis, backend ou whatsapp;
* `docker-compose.homeserver.tunnel.yml` usa `profiles: ["tunnel"]`: o
  `up -d` normal **não** sobe o túnel;
* validações obrigatórias antes de recriar:

```powershell
docker exec gasflow-hs-lab-caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker run --rm --network gasflow-hs-lab_internal `
  -v "${PWD}\frontend\nginx.conf:/etc/nginx/conf.d/default.conf:ro" `
  gasflow-hs-lab-frontend nginx -t
```

### 5.1 Caddy sem privilégio (M2.17)

O Caddy deixou de rodar como root. Nos overlays `.lab.tls.yml` e `.lan.yml`:

* `user: "1000:1000"` e `cap_drop: [ALL]`;
* `sysctls: [net.ipv4.ip_unprivileged_port_start=0]` — permite o bind da 443
  dentro do network namespace do container. **File capability não serve**: o
  `no-new-privileges` a anula;
* serviço `caddy-init` (root, efêmero) faz `chown -R 1000:1000 /data /config`
  e encerra; o Caddy só inicia depois dele (`service_completed_successfully`).

Atenção ao schema: no Docker Compose v5.7.1 a chave é **`sysctls`**; `sysctl`
é rejeitado no `config -q`.

Prova executada (container real, não só o probe): `uid=1000`, HTTPS `200`,
WebSocket `101` com token e `403` sem token. O aviso
`failed to install root certificate` no log é esperado — a CA é instalada
**nos clientes**, não dentro do container.

---

## 6. Riscos residuais (aceitos e documentados)

| Risco | Impacto | Mitigação |
|---|---|---|
| `127.0.0.1:8088` publica o nginx direto | um processo **local** pode forjar `X-GasFlow-Client-IP` e escolher bucket | loopback apenas; quem já está no host tem acesso equivalente. Remover a porta exige perder o smoke test local |
| Cloudflare/cloudflared fora do ar | acesso externo cai; LAN continua | túnel é opcional (Gate 2) e não é dependência da stack |
| `CF-Connecting-IP` ausente no túnel | todos os externos dividem o bucket do cloudflared | degradação segura; monitorar 429 |
| Um worker | contadores em memória não são compartilhados | Redis é o backend padrão; fallback é por worker |
| Bloqueio de conta de operador (5 falhas) | terceiro pode travar uma conta conhecida por 15 min | risco pré-existente, registrado como P2; a mensagem de resposta deixou de revelar existência da conta |
| Segredos sem backup | restore exige novo login geral | rotina de cópia descrita acima |
| nginx master roda como root (imagem oficial) | compromisso do master daria root **no container**, que só escuta a rede interna atrás do Caddy | sem porta publicada, `no-new-privileges`, workers `nginx`; trocar o master exigiria imagem própria |
| SSD `D:` com mal contato físico | backup off-host pode falhar no meio | scripts falham fechado com hash/manifesto; nunca "consertam" a unidade sozinhos |
