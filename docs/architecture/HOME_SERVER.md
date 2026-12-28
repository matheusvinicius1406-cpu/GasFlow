# Arquitetura do Home Server

O Home Server é o computador da empresa que roda a stack completa
(backend + PostgreSQL + frontend + WhatsApp + monitoramento) e é a **fonte de
verdade** dos dados operacionais. Pode ser Windows ou Linux.

## Componentes

| Serviço | Papel |
|---|---|
| `backend` | API FastAPI |
| `postgres` | banco principal |
| `frontend` | SPA servida por Nginx/Caddy |
| `whatsapp` | serviço Baileys |
| `redis` | rate limit e realtime multi-worker (opcional) |
| `prometheus` + `grafana` + `alertmanager` | observabilidade |
| `caddy` | TLS e proxy reverso |
| `zrok` (host) | compartilhamento público reservado `public:gasflow-server` |

## Variantes de Compose (evidência na raiz)

`docker-compose.yml` (dev), `docker-compose.prod.yml` (produção),
`docker-compose.homeserver.yml`, `.lan.yml`, `.lab.yml`, `.lab.tls.yml`,
`docker-compose.osrm.yml` (roteamento),
`docker-compose.e2e.yml` (testes).

> A existência de 10 arquivos de compose é um ponto de complexidade (P2):
> cada variante precisa ser mantida e documentada. A recomendação é consolidar
> em `compose` base + overlays nomeados, sem remover variantes em uso.

## Rede e exposição

- LAN: HTTPS via Caddy com CA local (`deploy/home-server/certs/`, fora do Git).
- Remoto: Zrok reservado `public:gasflow-server` (`https://gasflow-server.shares.zrok.io`) atrás do Caddy.
- O app do entregador descobre o servidor e pareia por QR
  ([MOBILE_DRIVER_PRO.md](MOBILE_DRIVER_PRO.md)).

## Guardian (autorregulação)

Commits `34b0681` e o módulo `backend/app/application/guardian` +
`infrastructure/guardian` + `presentation/api/core/guardian.py` implementam
autorregulação determinística do servidor (saúde, pressão de recursos).
Runbook em [home-server/OPERATIONS.md](../home-server/OPERATIONS.md).

## Operação

| Tarefa | Onde |
|---|---|
| Instalar autostart | `deploy/home-server/install-home-server-task.ps1` / `systemd/*.service` |
| Backup SSD | `backup-ssd.sh`, `install-backup-ssd-task.ps1` |
| Restore verificado | `restore-verify-ssd-postgres.sh`, `restore-verify-ssd-whatsapp.sh` |
| Health | `server-health.sh`, `server-health-task.ps1` |
| Evidência de boot | `deploy/home-server/boot-evidence/` |
| Stack de laboratório | `start-lab-stack.sh` / `stop-lab-stack.sh` |

Documentação existente e detalhada:
[home-server/README.md](../home-server/README.md),
[HOME_SERVER_NETWORK.md](../home-server/HOME_SERVER_NETWORK.md),
[SECURITY_HARDENING.md](../home-server/SECURITY_HARDENING.md),
[BACKUP_SSD.md](../home-server/BACKUP_SSD.md),
[AUTOSTART.md](../home-server/AUTOSTART.md),
[AUTH_CONTRACT.md](../home-server/AUTH_CONTRACT.md).

## Verificação

Os scripts foram inspecionados, não executados: o ambiente desta missão é um
contêiner Linux sem o hardware/serviços do Home Server. Estado de execução real
deve ser confirmado no servidor com `server-health.sh`.
