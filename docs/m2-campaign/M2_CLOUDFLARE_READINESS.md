# M2 — Cloudflare: prontidão de código e bloqueio externo

> **Documento histórico (11/11/2026).** Cloudflare foi removido do projeto e
> não deve ser reintroduzido; este arquivo preserva apenas o contexto da
> campanha daquela data.

Data: 11/11/2026
Worktree: `GasFlow-m2-global` (branch `campaign/m2-global-50pct`)

## 1. Resultado da trilha nesta rodada

**0% — inalterado.** A trilha Cloudflare continua bloqueada por dependência
externa, não por falta de código:

| Requisito externo | Estado |
|---|---|
| Conta Cloudflare | ❌ não existe |
| Domínio próprio no Cloudflare | ❌ não existe |
| Tunnel criado + `TUNNEL_TOKEN` | ❌ não existe |
| Autorização do dono do projeto para expor o Home Server | ❌ não concedida |

Sem token, o desenho atual **falha antes de abrir qualquer conexão** — que é o
comportamento desejado. Nada foi publicado, nenhum DNS foi criado, nenhum
roteador/firewall foi tocado.

## 2. O que já está pronto no repositório (evidência)

### 2.1 Overlay do túnel — `docker-compose.homeserver.tunnel.yml`

- Serviço `cloudflared`, `profiles: ["tunnel"]` → **nunca** sobe junto do
  `up -d` padrão; exige `--profile tunnel`.
- `--token ${TUNNEL_TOKEN:?Defina TUNNEL_TOKEN no --env-file}` → o Compose
  aborta com mensagem clara quando o token não existe (**fail-closed**).
- `--no-autoupdate` → atualização é decisão de deploy, não efeito colateral.
- **Não publica porta alguma**: só conexões de saída (QUIC/HTTPS).
- Vive apenas na rede `edge`; não alcança `postgres`, `redis`, `backend` nem
  `whatsapp`. O único destino possível é `caddy:443`.
- `--origin-ca-pool /caddy-data/.../root.crt` + volume `caddy_data:ro` →
  valida o certificado de origem contra a CA interna do Caddy. Não há
  "No TLS Verify" ligado.
- Limites: `memory: 128M`, `cpus: "0.5"`, `no-new-privileges:true`,
  `stop_grace_period: 15s`, log rotacionado (3 × 10 MB).

### 2.2 Borda — `deploy/home-server/Caddyfile`

- `local_certs` (linha 30): CA interna, custo zero.
- `@tunnel remote_ip {$GASFLOW_EDGE_CIDR:172.30.0.0/24}` (linha 74): o
  cabeçalho `CF-Connecting-IP` **só** é aceito quando o peer é o
  `cloudflared` na rede `edge`.
- `header_up X-GasFlow-Client-IP {http.request.header.CF-Connecting-IP}`
  (linha 77): o IP real do cliente chega ao backend apenas pelo caminho
  do túnel.
- Header vindo de qualquer outro peer é ignorado — não há spoofing de IP.

### 2.3 Requisito de acesso

O cabeçalho do overlay documenta que **Access (login no Cloudflare Zero
Trust) é obrigatório antes de expor o hostname**, e que o serviço no dashboard
deve ser `https://caddy:443` com **No TLS Verify = OFF**.

## 3. Procedimento de ativação (quando houver conta + domínio + autorização)

Pré-requisitos no dashboard (fora do repositório):

1. Criar o tunnel em Zero Trust → Tunnels.
2. Criar o hostname público (ex.: `driver.<dominio>`).
3. Serviço do hostname: `https://caddy:443`, **No TLS Verify = OFF**.
4. Criar política de **Access** na frente do hostname (e-mail/SSO).
5. Copiar o token do tunnel para `deploy/home-server/.env.lab` (`TUNNEL_TOKEN=...`).

No host:

```powershell
docker compose -p gasflow-m2-lab `
  -f docker-compose.prod.yml `
  -f docker-compose.homeserver.yml `
  -f docker-compose.homeserver.lab.yml `
  -f docker-compose.homeserver.lan.yml `
  -f docker-compose.homeserver.tunnel.yml `
  --env-file deploy/home-server/.env.lab `
  --profile tunnel up -d cloudflared

# o Caddy precisa ter subido antes: é ele que gera a CA em caddy_data.
# Se o root.crt não existir, o cloudflared falha ao subir (fail-closed).
```

Verificação mínima:

```powershell
docker compose -p gasflow-m2-lab logs --tail 50 cloudflared
# esperado: "Registered tunnel connection"
docker port gasflow-hs-lab-cloudflared
# esperado: vazio — o túnel não publica porta
```

## 4. Rollback

```powershell
docker compose -p gasflow-m2-lab `
  -f docker-compose.prod.yml `
  -f docker-compose.homeserver.yml `
  -f docker-compose.homeserver.lab.yml `
  -f docker-compose.homeserver.lan.yml `
  -f docker-compose.homeserver.tunnel.yml `
  --env-file deploy/home-server/.env.lab `
  --profile tunnel stop cloudflared
```

O `stop` derruba a conexão de saída imediatamente; nenhuma regra de rede do
host precisa ser revertida porque nenhuma foi criada. No dashboard, apagar o
hostname (ou a política de Access) encerra a exposição do lado do Cloudflare.

## 5. Riscos residuais (registrados, não resolvidos)

| Risco | Mitigação atual |
|---|---|
| Token vazar em log/arquivo | token só via `--env-file` fora do git; `:?` aborta sem ele |
| Origem spoofada na rede `edge` | validação TLS com CA interna (`--origin-ca-pool`) |
| IP do cliente forjado | `CF-Connecting-IP` aceito só do peer `edge` |
| Exposição sem autenticação | Access obrigatório documentado no overlay e no Caddyfile |
| Atualização automática inesperada | `--no-autoupdate` |

## 5.1 Preflight reproduzível (M2.20, 14/11/2026)

`deploy/home-server/cloudflare-preflight.sh` prova, sem conta/domínio/token, que
o desenho continua seguro e pronto:

```bash
wsl -d GasFlow-HS -u root -- bash /opt/gasflow/deploy/home-server/cloudflare-preflight.sh
```

Resultado real (log em `evidence-m2-20-20261114/cloudflare_preflight.log`):

| Verificação | Resultado |
|---|---|
| Sem `TUNNEL_TOKEN`, o Compose aborta citando a variável | PASS |
| Com token fictício, o config resolve | PASS |
| `cloudflared` sem `ports:` e sem `network_mode` | PASS |
| `cloudflared` apenas na rede `edge` | PASS |
| `--origin-ca-pool` aponta para a CA interna do Caddy | PASS |
| `caddy_data` montado `read_only: true` | PASS |
| `no-new-privileges` no `cloudflared` | PASS |
| Caddyfile limita `CF-Connecting-IP` ao CIDR da borda | PASS |
| Nenhum `cloudflared` rodando / nenhuma porta em `0.0.0.0` | PASS |

O script usa um `.env.lab` **sem** o token e um valor fictício
(`preflight-fake-token-nao-e-segredo`) em arquivo temporário fora do repositório;
nunca imprime segredo real.

## 6. ClassificaçãoComando executado (sem daemon, sem segredo real):

```bash
# token fictício em arquivo temporário FORA do repositório
docker compose -p gasflow-m2-lab \
  -f docker-compose.prod.yml -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml -f docker-compose.homeserver.lan.yml \
  -f docker-compose.homeserver.tunnel.yml \
  --env-file <tmp com TUNNEL_TOKEN=fake> --profile tunnel config -q
# exit 0
```

Sem `TUNNEL_TOKEN`, o mesmo comando retorna **exit 1** com
`required variable TUNNEL_TOKEN is missing a value: Defina TUNNEL_TOKEN no --env-file`.

| Critério | Estado |
|---|---|
| Código/infra do túnel pronto e fail-closed | ✅ comprovado por leitura do overlay/Caddyfile |
| Config do perfil `tunnel` resolvida pelo Compose | ✅ **`config -q` exit 0** com token fictício (`29_tunnel_compose_resolved.yml`) |
| Fail-closed sem `TUNNEL_TOKEN` | ✅ **exit 1**: `required variable TUNNEL_TOKEN is missing a value` |
| `cloudflared` sem porta publicada | ✅ confirmado no config resolvido (só rede `edge`, volume `caddy_data:ro`) |
| Túnel ativo e hostname acessível | ❌ bloqueado (conta/domínio/token) |

Estado da trilha: **BLOQUEADO (0%)** por dependência externa. O trabalho desta
campanha foi garantir que, no dia da ativação, não exista código faltando —
apenas o token e a decisão de expor.

## 3. M2.31 — execução real do conector (17/11/2026)

O texto acima descreve a prontidão **de código**, com a trilha ainda em 0%. Nesta
missão o conector foi executado de verdade no Home Server, e o resultado mantém
a trilha em **0%**, agora com motivo medido e não presumido:

| Item | Medido |
|---|---|
| Conector | `cloudflare/cloudflared:2026.11.0`, `restarts=0`, 4 conexões QUIC, sem portas publicadas |
| Rede | só `edge` (172.30.0.3) + `tunnel_egress`; alcança apenas `caddy:443` |
| Token | arquivo `440 root:65532` (185 B), fora do ambiente do container |
| Ingress | **ausente** — `WRN No ingress rules were defined … will return 503` |
| Rota DNS | nenhuma |
| Cloudflare Access | nenhuma política criada |

Dois defeitos locais impedem publicar mesmo quando houver domínio:

1. **CA ilegível pelo conector.** `cloudflared` roda como `65532:65532`, mas
   `caddy/pki/authorities/local/root.crt` é `-rw------- 1000:1000` → teste com
   uid 65532 devolve `READ_DENIED`. O `--origin-ca-pool` não funciona assim.
2. **SNI sem cobertura.** O conector usa `https://caddy:443` (SNI `caddy`), mas o
   certificado tem SAN apenas `IP:192.168.0.156` → `SNI=caddy` resulta em
   `TLSV1_ALERT_INTERNAL_ERROR`; `SNI=192.168.0.156` valida. A rota precisa de
   `Origin Server Name=192.168.0.156` (ou cert com SAN `caddy`).

Evidências: `evidence-m2-31-home-server-cloudflare-20261116/05-cloudflare-tunnel/`
e `.../06-acesso-remoto/`.

A trilha só sai de 0% quando existir acesso externo **protegido e testado de
fora** — o que exige hostname e e-mail aprovados pelo dono do projeto.
