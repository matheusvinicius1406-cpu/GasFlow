# M2.16 — Checkpoints A/B/C (Home Server)

**Data:** 12/11/2026 · **Worktree:** `GasFlow-m2-global` · **Branch:** `campaign/m2-global-50pct`
**HEAD:** `599e2d3` (inalterado, sem commits) · **Runtime:** WSL2 `GasFlow-HS`, Docker Engine 29.9.3, projeto Compose `gasflow-m2-lab`

Todas as evidências abaixo foram produzidas **nesta sessão**, contra o PostgreSQL 16 real do LAB
(`gasflow_lab`, 77 tabelas, Alembic `d2_002`). Nenhum banco de produção, worktree original ou
serviço de terceiro foi tocado.

---

## Checkpoint A — revalidação

| Item | Resultado |
|---|---|
| Branch / HEAD | `campaign/m2-global-50pct` / `599e2d3` — confere |
| Alterações D2/QR preservadas | 12 modificados (+798/−89) + 15 untracked — intactos |
| Docker Engine no `GasFlow-HS` | 29.9.3, `docker=active` |
| Containers do LAB | existentes; estavam `Exited (255)` após reinício do daemon |
| PostgreSQL pós-crash | recuperação automática (fsync) — `healthy` em ~95s, **sem** recriar volume |
| Alembic | `d2_002` (head único) |
| Tabelas | 77 |
| HTTPS local | `https://127.0.0.1:8443/health` → **200** |
| `/health` direto | 200 |
| B15/B16 | seguem resolvidos (sem novo 2º head; suíte QR não regrediu) |

> Incidente controlado: `docker compose up` abortou porque o healthcheck do Postgres falhou
> durante a recuperação. Nenhum volume foi removido; a segunda subida (após `pg_isready`)
> trouxe backend/frontend/Caddy e todos ficaram `healthy`.

---

## Checkpoint B — Marco 5 (isolamento, integridade e persistência) — **CONCLUÍDO**

Ferramenta criada: `backend/scripts/lab_m2_isolation_probe.py` (stdlib, roda dentro do backend
do LAB, sem mocks; lê `ADMIN_PASSWORD` do ambiente do container e nunca imprime segredo).

**Resultado: 52 checks, 52 PASS, 0 FAIL.**

Cobertura exercitada na API real:

- dois tenants sintéticos (`iso-a-*`, `iso-b-*`) com admin próprio;
- mesmo telefone de cliente permitido em tenants diferentes e recusado (409) no mesmo tenant;
- **IDs locais colidem** (A e B têm `000001`) e a leitura devolve o registro do próprio tenant;
- IDOR por código: código existente só em B → **404** em A; `PATCH /clients/{codigo}/disable` cross-tenant → **404** e registro de B intacto;
- injeção de `tenant_id` de B no corpo do POST → registro nasce no tenant A (campo ignorado);
- catálogo, pedidos e entregadores listados por A não contêm os de B;
- IDOR em pedido: pedido só de B → **404** em A; `PATCH status` bloqueado;
- entregador A listando `/delivery/deliveries` só vê entregas com `tenant_id` = A;
- `/driver/deliveries` do entregador A não inclui entrega de outro tenant;
- `GET /admin/users` de A não lista admin de B; `POST /admin/users/{id-de-B}/deactivate` → **404**;
- logout revoga o token (401 depois) e a sessão de B continua válida (200).

Persistência (§4.3): contagens por tenant em `clients`, `orders`, `products`, `delivery_drivers`
e `delivery_records` foram conferidas **antes e depois** de `docker restart` em PostgreSQL e
backend — idênticas; `alembic_version = d2_002`; HTTPS 200.

**Observações (não bloqueiam o marco):**
- `PATCH /orders/{codigo}/status` para pedido inexistente responde **422** com `detail` contendo
  `"404: Pedido não encontrado"` — o acesso cruzado é bloqueado, mas o mapeamento de erro é
  inconsistente (defeito pré-existente, fora do escopo do marco 5).
- `GET /delivery/deliveries` é tenant-scoped, mas acessível a qualquer membro do tenant
  (não só admin). Não há vazamento entre tenants; é escopo de privilégio a revisar.

---

## Checkpoint B — Marco 6 (backup) — **PARCIAL (bloqueio externo)**

Artefatos novos:

| Arquivo | Função |
|---|---|
| `deploy/home-server/backup-lab.sh` | dump `-Fc` dentro do container, tamanho, SHA-256, verificação de TOC, retenção 7 diários + 4 semanais com guarda de integridade mínima |
| `deploy/home-server/restore-verify-lab.sh` | restaura em banco descartável e compara tabelas/constraints/Alembic |
| `deploy/home-server/systemd/gasflow-lab-backup.{service,timer}` | execução diária 03:15, `Persistent=true` |
| `deploy/home-server/install-lab-backup-timer.sh` | instalação e `enable --now` |

Execuções reais:

```
dump: gasflow_lab_20261112_092700.dump
size: 265063 bytes
sha256: 2b656a4b31101454702c05cba476973c18508709c75b0d69e69ae3d6d7fe52fb
TOC: 77 TABLE DATA
timer: enabled (próxima execução 13/11 03:16)
```

```
restore-verify: tabelas 77=77 · constraints 602=602 · alembic d2_002=d2_002
                clients=19 orders=9 (leitura) · PASS
duração: 4m34s (I/O do volume no WSL)
```

**Por que não fecha:** não existe destino off-host real nesta máquina — `/mnt` só tem `C:`
(mesmo disco físico do host), sem segundo disco, unidade externa ou compartilhamento de rede
autorizado. Pela regra da missão (§5.5), o marco permanece PARCIAL até existir destino externo.
O script já aceita `BACKUP_ROOT` para apontar ao destino quando ele existir.

---

## Checkpoint C — Marco 9 (reinício, monitoramento e segurança) — **CONCLUÍDO**

Observabilidade subiu no LAB **sem tocar na configuração de produção**:

- `monitoring/prometheus.lab.yml` + overlay `docker-compose.homeserver.lab.yml` (prometheus com
  config própria, `postgres-exporter`, `node-exporter`).
- Prometheus: 4 targets `up` — `gasflow-backend`, `gasflow-whatsapp`, `postgres`, `node`.
- Regras: 1 grupo `gasflow_alerts` com **5 regras** carregadas; Alertmanager `healthy`.
- Grafana 11.2.0: `healthy`, datasource `Prometheus` (default) e dashboard
  `GasFlow — Visão Geral` provisionados.
  - Incidente: o volume `grafana_data` antigo entrou em `database is locked`; foi recriado
    **apenas** esse volume de estado do LAB (dashboards vêm de arquivos) — passou a `healthy`.

Healthchecks e função (não só `running`):

| Serviço | Estado | Prova funcional |
|---|---|---|
| postgres | healthy | `pg_isready` |
| redis | healthy | `PING` → PONG |
| backend | healthy | `/health` 200 |
| frontend | healthy | HTTP 200 |
| caddy | healthy | HTTPS 200 |
| whatsapp | healthy | scrape `up` |
| prometheus | healthy | `/api/v1/targets` |
| alertmanager | healthy | scrape/orçamento |
| grafana | healthy | `/api/health` database ok |

Segurança operacional auditada:

- `/metrics` do backend **401 sem token** (fail-closed);
- apenas o Caddy publica porta (loopback `127.0.0.1:8443`); demais só `EXPOSE` interno;
- backend roda como `gasflow`, Grafana como `472`, Prometheus como `nobody`;
- resíduo documentado: Caddy e nginx (master) rodam como root; Postgres usa entrypoint root e
  cai para `postgres`. Troca de usuário exigiria testar permissões de volume — não feita nesta
  sessão (registrada como risco residual, não bloqueante).

Recuperação: `docker restart` em postgres + backend + frontend + caddy → todos `healthy` em
**20s**, HTTPS 200, 77 tabelas, `d2_002`.

---

## Estado das worktrees e arquivos alterados nesta sessão

- Nenhum commit, push, tag ou deploy.
- Nenhuma worktree original alterada.
- Novos arquivos (untracked, preservados para revisão):
  `backend/scripts/lab_m2_isolation_probe.py`,
  `deploy/home-server/{backup-lab.sh,restore-verify-lab.sh,install-lab-backup-timer.sh}`,
  `deploy/home-server/systemd/gasflow-lab-backup.{service,timer}`,
  `monitoring/prometheus.lab.yml`,
  `docs/m2-campaign/M2_16_CHECKPOINT_REPORT.md`.
- Alterado: `docker-compose.homeserver.lab.yml` (overlay do LAB: config do Prometheus +
  exporters), `GASFLOW_PROGRESS.md`.

## Próxima atividade

1. Marco 6: definir destino off-host autorizado (disco externo ou host de backup) e apontar
   `BACKUP_ROOT`; comprovar uma execução do timer e a retenção em 7 diários.
2. Marco 8: reserva DHCP no roteador (MAC → IP) e publicação de Caddy na LAN — exige
   autorização e acesso administrativo.
3. Marco 10: homologação completa (suíte integral + roteiro de falha controlada).
4. Driver App: E2E físico do QR (S10/ADB) e implementação dos marcos 3–9.
