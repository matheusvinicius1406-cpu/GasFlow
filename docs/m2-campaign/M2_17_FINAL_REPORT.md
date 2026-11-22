# M2.17 — Auditoria, correções e homologação do GasFlow Home Server

**Data:** 12/11/2026
**Worktree:** `GasFlow-m2-global` · **Branch:** `campaign/m2-global-50pct` · **HEAD:** `599e2d3`
**Regra da missão:** nada foi commitado, enviado, mergeado ou tagueado. Nenhum
volume, banco ou branch foi removido. Todo número abaixo tem evidência
executada nesta missão (comando + saída), não inferência.

---

## A. Escopo, método e limites

O trabalho foi feito em quatro frentes, todas verificadas no runtime isolado
(`gasflow-m2-lab`, distro WSL2 `GasFlow-HS`, Docker Engine 29.9.3):

1. **Correção de contrato da API** — `PATCH /orders/{codigo}/status` e
   autorização de `GET /delivery/deliveries`.
2. **Segurança da borda** — Caddy/nginx, tentativa de executar a borda sem
   privilégio de root.
3. **Backup off-host e restauração** — cópia verificável no SSD `D:` e restore
   a partir dessa cópia.
4. **Operação contínua** — IP estável, observabilidade, inicialização e
   recuperação, suíte de testes completa e documentação.

**Limites respeitados:** sem `git reset/clean/stash/checkout` destrutivo, sem
`docker compose down -v`, sem `docker volume prune`, sem apagar bancos, sem
publicar portas novas, sem mexer em roteador/firewall. O SSD `D:` tem mal
contato físico; nenhuma escrita foi repetida em loop após falha.

> **Transparência sobre o ambiente:** a pilha do LAB só vive dentro de uma
> chamada WSL (`restart: "no"`). Cada sessão nova reinicia a distro; por isso
> toda validação é feita em **uma única sessão** (`deploy/home-server/m2-17-run-all.sh`).

---

## B. Correções de código (todas com teste)

### B.1 `PATCH /orders/{codigo}/status` devolvia 422 no lugar de 404

**Causa:** o endpoint tinha `except Exception` genérico que convertia o
`HTTPException(404)` do use case em `422` com o texto `"404: Pedido não
encontrado"`. O cliente via erro de validação onde o correto era recurso
ausente.

**Correção:** `except HTTPException: raise` antes do catch genérico, nos três
endpoints de pedido (`create`, `update_order_status`, `assign_driver`).

**Achado adicional:** `UpdateOrderStatusUseCase` chamava `atualizar_status`
direto e **pulava** `_transicionar_para`, então `PENDING → DELIVERED` era
aceito pela API apesar da regra de domínio. Passou a validar
`VALID_TRANSITIONS` e a tratar repetição do status atual como no-op `200`
(idempotência exigida pelos retries de clientes).

Testes: `backend/tests/test_order_status_patch.py` — **8/8**

| Teste | Garante |
|---|---|
| `test_valid_transition_persists` | transição válida persiste |
| `test_repeat_is_idempotent` | repetir status atual → 200 |
| `test_missing_order_returns_404_not_422` | **404 preservado** |
| `test_invalid_transition_rejected` | salto inválido → 422 |
| `test_unknown_status_rejected` | status desconhecido → 422 |
| `test_missing_status_field_rejected` | payload sem `status` → 422 |
| `test_empty_status_rejected` | `status` vazio → 422 |
| `test_requires_authentication` | sem token → 401 |

### B.2 `GET /delivery/deliveries` não tinha autorização

**Causa:** qualquer token válido listava todas as entregas do tenant e o
`driver_id` da query era aceito sem checar identidade — um entregador podia
pedir as entregas de outro passando `?driver_id=...`.

**Correção:** `_scoped_driver_id()` deriva o escopo do **token**, nunca da
query. Aplicado também em `GET /delivery/deliveries/{id}` (entrega de terceiro
→ 404, para não revelar existência).

| Papel | Listagem | Filtro `driver_id` |
|---|---|---|
| ADMIN / MANAGER / OPERATOR / VIEWER | todas do tenant | respeitado |
| DRIVER | só as próprias | **ignorado** |
| CUSTOMER / SERVICE | 403 | — |
| sem token | 401 | — |

Testes: `backend/tests/test_delivery_authorization.py` — **16/16**

### B.3 Bateria relacionada

`pytest` dos módulos de pedido, entrega, segurança e persistência:
**122/122** antes da suíte completa.

---

## C. Segurança da borda (Caddy / nginx)

### C.1 Estado anterior (auditado)

| Componente | Situação |
|---|---|
| Caddy (`gasflow-hs-lab-caddy`) | PID 1 como **root**, sem `cap_add`, com `no-new-privileges:true` |
| nginx (dentro do `frontend`) | master **root**, workers `nginx`, porta 80 só na rede interna |
| Portas publicadas | **apenas** `127.0.0.1:8443` (Caddy) — backend, postgres, redis e whatsapp sem porta |
| Cabeçalhos na borda | HSTS 1 ano, `X-Content-Type-Options`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: no-referrer`, `-Server` |
| Log do Caddy | query string, `Authorization`, `Cookie` e `Location` filtrados (token de `/ws` não vai para o disco) |

### C.2 Prova de viabilidade (antes de mudar produção)

`deploy/home-server/m2-17-caddy-nonroot-probe.sh` sobe um container
**descartável** com o mesmo Caddyfile, em `127.0.0.1:9443`, com
`--user 1000:1000`, `--cap-drop ALL`, `no-new-privileges` e
`sysctl net.ipv4.ip_unprivileged_port_start=0` (file capability não serve:
o NNP a anula). Resultado real:

```
uid=1000 gid=1000 groups=1000
1000  1  caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
PROBE_PASS https_9443=200 user=1000:1000
probe_exit=0
```

### C.3 Aplicação

Com o probe verde, a borda passou a rodar sem privilégio nos dois overlays
que definem o Caddy (`.lab.tls.yml` e `.lan.yml`):

- `user: "1000:1000"`, `cap_drop: [ALL]`, `sysctls: [net.ipv4.ip_unprivileged_port_start=0]`;
- serviço `caddy-init` (root, efêmero) que faz **`chown -R 1000:1000 /data /config`**
  e encerra — sem isso o Caddy não escreveria a CA interna no volume;
- `depends_on: caddy-init: service_completed_successfully`.

> **Nota de compatibilidade:** o Docker Compose v5.7.1 instalado **rejeita**
> `sysctl:` no schema (`services.caddy.sysctl false schema`). A chave aceita é
> **`sysctls:`**. O erro apareceu no `config -q` antes de qualquer container
> ser recriado — nenhuma mudança quebrada chegou ao runtime.

### C.4 Resultado no container real (não no probe)

```
gasflow-hs-lab-caddy-init   Exited (0)
gasflow-hs-lab-caddy        Up (healthy)
uid=1000 gid=1000 groups=1000
1000  1  caddy run --config /etc/caddy/Caddyfile --adapter caddyfile

https://127.0.0.1:8443/       -> 200
https://127.0.0.1:8443/health -> 200
WS com token                  -> 101
WS sem token                  -> 403
```

O log do Caddy registra `failed to install root certificate ... tee: exit
status 1`: **esperado e benigno** — a CA interna é instalada nos clientes
(Android/desktop) pelo procedimento de `HOME_SERVER_NETWORK.md`, não dentro do
container sem root.

nginx permanece com master root e workers `nginx`, atrás do Caddy e sem porta
publicada. Não há caminho para trocar o master do nginx sem trocar a imagem
oficial; o risco é aceito e documentado (o processo só escuta na rede interna).

---

## D. Backup off-host e restauração (Marco 6)

### D.1 Defeito encontrado na primeira execução

A primeira rodada gerou o dump corretamente — **265.263 bytes**,
`sha256=2923f6ba…`, **77 TABLE DATA** no TOC — e então abortou:

```
deploy/home-server/backup-external-d.sh: line 69: BACKUP_ROOT: unbound variable
backup_exit=1
```

**Causa:** `BACKUP_ROOT=x  bash backup-lab.sh` é atribuição **inline** (vale só
para aquele comando). Nas linhas seguintes `$BACKUP_ROOT` não existia e o
`set -u` derrubou o script **antes de copiar o dump para o SSD**.

**Correção:** `BACKUP_ROOT` passou a ser variável do próprio script e é
`export`ada para o filho. Também foi corrigido o script consolidado, que
terminava com `exit 0` mesmo com backup/restore falhando — agora ele agrega
`probe/backup/restore` e retorna o número de falhas.

### D.2 Resultado após a correção (execução real)

```
destino=/mnt/d/GasFlow-Backups/20261112_131612 livre=113148MB
ok dump=gasflow_lab_20261112_131615.dump size=265456 tables_com_dados=77
gasflow_lab_20261112_131615.dump: OK          <- sha256 conferido no destino
OK bundle=20261112_131612 ... sha256=dfb4de51…
retencao=desativada (KEEP=0): nenhum bundle antigo foi removido
backup_exit=0
```

Bundle em `/mnt/d/GasFlow-Backups/20261112_131612` (412 KB no total) com
`dump/`, `config/`, `docs/`, `MANIFEST.sha256` e marcador `OK`.

### D.3 Restauração a partir da cópia externa

```
dump_externo=gasflow_lab_20261112_131615.dump
tabelas: origem=77 restore=77
constraints: origem=602 restore=602
alembic: origem=d2_002 restore=d2_002
leitura: clients=19 orders=9
PASS restauração verificada em gasflow_restore_verify_20261112_131635 (descartado ao final)
restore_exit=0
```

Ou seja: o arquivo **no SSD** restaura em banco descartável com a mesma
contagem de tabelas/constraints e a mesma migração. O marco 6 passa a ter
destino off-host **demonstrado**, não apenas automatizado.

> **Risco registrado:** o SSD `D:` tem mal contato físico (solda). O script
> falha fechado (`D: não está montado`, `hash não confere`) e não tenta
> "consertar" a unidade. Um backup off-host depende de hardware confiável —
> isso continua sendo um risco do ambiente, não do código.

---

## E. Observabilidade

### E.1 Grafana: causa raiz e correção

O container aparecia `Up (unhealthy)`. O diagnóstico mostrou que **não era**
ferramenta ausente (`/usr/bin/wget` e `/usr/bin/curl` existem na imagem) e sim
o boot lento do SQLite em HDD:

```
level=info msg="HTTP Server Listen" address=[::]:3000 ...
level=info msg="Database locked, sleeping then retrying" error="database is locked"
level=error msg="Update check failed" ... context deadline exceeded ... duration=53.58s
```

Correções: `start_period: 300s` + `timeout: 10s` no healthcheck,
`GF_DATABASE_WAL=true` e update checks desligados. Resultado na rodada final:

```
gasflow-hs-lab-grafana   Up 5 minutes (healthy)
{"database": "ok", "version": "11.2.0"}
datasource: Prometheus (default) -> http://prometheus:9090
```

### E.2 Prometheus

Primeira rodada mostrou `targets_up=2`: `node-exporter` e
`postgres-exporter` estavam `Exited (255)` (parados desde o fim da sessão
WSL anterior) e o script de start não os incluía — era falha de **script de
operação**, não de configuração. Incluídos no start; rodada final:

```
gasflow-hs-lab-postgres-exporter=running
gasflow-hs-lab-node-exporter=running
targets_up=4
```

Regras ativas: `BackendDown`, `WhatsappDisconnected`,
`WhatsappHighSendFailureRate`, `HighHttpErrorRate`, `HighHttpLatency`.

---

## F. Inicialização, recuperação e rede

### F.1 Tempos de recuperação medidos (WSL + HDD lento)

| Serviço | Tempo até ficar pronto | Observação |
|---|---:|---|
| PostgreSQL | **220 s** (última) / 580 s (pior caso) | fsync do cluster após desligamento sujo; volume **não** foi recriado |
| backend | **130 s** (última) / 234 s (pior) | depende do Postgres e roda `alembic upgrade head` no boot |
| WhatsApp | **35 s** (última) / 111 s (pior) | Baileys inicializa sessão |
| Grafana | minutos | SQLite + migrations (`database is locked` transitório) |
| frontend, Caddy, Prometheus, Alertmanager, exporters | segundos | — |

Consequência prática: **qualquer validação tem que ser feita numa única sessão
WSL**; encerrar a sessão derruba os containers (`restart: "no"` no LAB).

### F.2 Rede

Estado medido (detalhes em `docs/home-server/HOME_SERVER_NETWORK.md` §1):

- Wi-Fi, MAC `B0-7D-64-51-49-9C`, IPv4 `192.168.0.156/24`, gateway `192.168.0.1`, DHCP ativo;
- Ethernet cabeada presente, desconectada (MAC `8C-B0-E9-2A-5A-E0`);
- `GASFLOW_LAN_IP` documentado como `.211` **não corresponde** ao IP real `.156`;
- por isso o overlay usado é o `.lab.tls.yml` (Caddy só em `127.0.0.1:8443`).

**Marco 8 continua bloqueado**: publicar na LAN exige (a) reserva DHCP no
roteador para o MAC acima e (b) uso do `docker-compose.homeserver.lan.yml`
com `GASFLOW_LAN_IP` correto. Nenhum dos dois foi feito — o primeiro exige
acesso ao roteador (autorização do usuário), o segundo depende do primeiro
para não repetir o problema de IP oscilando.




