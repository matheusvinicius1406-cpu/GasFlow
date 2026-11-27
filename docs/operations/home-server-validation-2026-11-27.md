# Home Server — validação ao vivo em 27/11/2026

Ambiente: Windows 11 + WSL2, distro `GasFlow-HS` (running), Docker Engine
dentro da distro. Nenhum serviço foi reiniciado ou reconfigurado.

## Resultado

| Item | Comando | Resultado |
|---|---|---|
| Distro WSL2 | `wsl -l -v` | `GasFlow-HS` **Running** |
| Docker | `docker ps` | 12 containers no ar |
| Caddy | healthcheck | `healthy` |
| Backend | healthcheck | `healthy` |
| Frontend | healthcheck | `healthy` |
| PostgreSQL | `pg_isready -U gasflow_lab` | `accepting connections` |
| Redis | `redis-cli ping` | `PONG` |
| WhatsApp | healthcheck | `healthy` |
| Prometheus / Grafana / Alertmanager | healthcheck | `healthy` |
| Rota raiz | `curl https://127.0.0.1/` | **200** |
| API health | `curl https://127.0.0.1/api/health` | **200** |
| LAN | `curl https://192.168.0.152/` | **200** |
| Túnel público | `curl https://sends-appliances-finally-tyler.trycloudflare.com/` | **200** |
| Túnel público (API) | `curl .../api/health` | **200** |

Observação: `localhost` resolve para IPv6 (`::1`) e o Caddy escuta IPv4;
por isso `curl https://localhost/` retorna `000`. Com `127.0.0.1` a rota
responde 200. Isso é comportamento de rede, não falha do serviço.

## Timers ativos

```
gasflow-whatsapp-keepalive.timer   a cada 10 min
gasflow-lab-backup.timer           diário, 03:16
```

## Backup

Execução real registrada em 27/11 10:24 (`journalctl -u gasflow-lab-backup`):

```
fim do backup ok (dumps integros=7 ssd=1 secundaria=1)
Finished GasFlow LAB PostgreSQL backup (dump + hash + retencao).
```

Retenção também executou (removeu dump de 26/11).

## Bloqueio: SSD externo não montado

- Disco físico presente no WSL: `/dev/sde`, `ext4`,
  UUID `9d268f6c-77f9-4b60-b0d0-7770a858e2a0`.
- `/mnt/z` e `/mnt/d` existem como diretórios **vazios** (mountpoints sem
  dispositivo): `ls /mnt/z` → `No such device`.
- Nenhuma unit `mnt-z.mount` registrada.

Consequência: a **cópia secundária** do backup dependia desse destino e está
indisponível até o disco ser montado. O dump primário interno continua íntegro
(7 dumps).

Ação necessária (requer autorização, é mudança de estado no servidor):

```bash
# dentro de GasFlow-HS
sudo mkdir -p /mnt/z
sudo mount -o noatime /dev/sde /mnt/z
```

Impacto: torna o destino secundário disponível. Não interrompe containers.
Requer que o disco **não** esteja em uso pelo Windows no momento.

## Bloqueados nesta validação

- Restauração isolada (exige montagem do SSD + autorização).
- Rotas com autenticação real por usuário (exigiria credenciais de teste).
- Cloudflare Quick Tunnel é temporário por natureza: a URL muda a cada reinício.
