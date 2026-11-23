# Auto-start do Home Server no Windows (M2.19)

O Docker do Home Server roda dentro da distro WSL2 `GasFlow-HS` (systemd). O
WSL2 **desliga a distro quando a última sessão `wsl.exe` termina**, o que
interrompia o systemd durante o boot, matava o `dockerd` no meio do
`Restoring containers` e corrompia o store de redes do libnetwork
(`networks have same bridge name`). Resultado: o Docker exigia início manual.

> **P09.5 (2026-11-20) — mecanismo substituído.** O modelo antigo
> (`keepalive.vbs` + `sh.Run(..., False)`) não esperava o processo: o `wscript`
> terminava em ~1 s, a tarefa registrava `0` e o servidor podia estar parado. Use
> o instalador abaixo. O `install-autostart-windows.ps1` continua no repositório
> apenas como histórico; o `keepalive.vbs` antigo segue no disco, sem uso.

## Instalação (uma vez, no usuário que opera o servidor)

```powershell
powershell -ExecutionPolicy Bypass -File deploy/home-server/install-home-server-task.ps1
```

O instalador copia `gasflow-keepalive.sh` e `gasflow-health.sh` para
`/usr/local/sbin` na distro e registra **duas** tarefas, ambas em logon **S4U**
(sessão 0, sem terminal):

| Tarefa | Papel |
|---|---|
| `GasFlow Home Server` | executa `wsl.exe ... gasflow-keepalive.sh` **direto** — fica `Running` enquanto o servidor está vivo e o exit code passa a ser o real |
| `GasFlow Home Server Health` | a cada 5 min: religa o keep-alive se ele caiu e roda o health check real de cada serviço |

O keep-alive tem `flock` (nunca duas sessões), verifica a stack a cada 60 s e
reaplica `up -d` com cooldown de 10 min quando algo degrada. Ele **não** usa
mais `systemctl start --no-block`: o unit é `oneshot` + `RemainAfterExit`, então
quando ele já está `active` com containers mortos a recuperação roda o script de
convergência diretamente.

E, dentro da distro (root), para instalar/atualizar a unidade e o symlink ASCII:

```bash
bash /mnt/c/Users/mathe/OneDrive/Desktop/automa*/GasFlow-m2-global/deploy/home-server/install-lab-stack-unit.sh
```

> **Por que o symlink `/opt/gasflow`:** o repositório vive em um caminho com
> acento e espaço. Editar a unit no Windows pode corromper esse caminho
> (mojibake CP1252 x UTF-8) e a stack deixa de achar o `.env.lab`. A unit usa
> `GASFLOW_REPO_ROOT=/opt/gasflow`, que é ASCII.

Isso garante:

1. a tarefa **"GasFlow Home Server"** roda `wsl.exe` diretamente (sessão 0),
   com `ExecutionTimeLimit=0`, `MultipleInstances=IgnoreNew` e
   `RestartCount`/`RestartInterval` para religar sozinha;
2. a sessão do keep-alive é o que mantém a VM viva — ela pertence à tarefa,
   não a um terminal;
3. logs em `/var/log/gasflow-keepalive.log` (WSL) e
   `%USERPROFILE%\.gasflow\server-state\health.log` (Windows).

O health check (`/usr/local/sbin/gasflow-health.sh`) valida systemd, Docker,
health declarado de cada container, `pg_isready`, `redis-cli ping` e HTTPS local;
exit `0` saudável, `2` recuperado, `3` ainda degradado.

## Ordem de boot

```
WSL2 inicia a distro -> systemd -> docker.socket/docker.service (enabled)
  -> gasflow-lab-stack.service (enabled) -> docker compose up -d --wait
```

A unidade tem `TimeoutStartSec=3600` como rede de segurança: mesmo que a
recuperação do PostgreSQL fique patológica, o boot não falha por timeout. Com a
correção do `syncfs` (abaixo) o caso normal leva segundos.

O script de subida distingue dois cenários:

- **rede ausente** (`network ... not found` / `networks have same bridge name`)
  → recria **os containers** (`--force-recreate`) para reconectar, sem tocar em
  volumes;
- **healthcheck lento** (recuperação do PostgreSQL) → reaplica `up -d` a cada
  10 s **sem recriar nada**, até `11 running / 0 unhealthy / 0 starting`. Um
  único `compose start` não bastava: ele falha enquanto o Postgres não está
  saudável e não é repetido, deixando a unidade presa em `activating`. Enquanto
  o Postgres está `unhealthy` o compose nem é chamado (não há como progredir).

### Por que a recuperação era lenta (e o que mudou)

O disco `C:` é um HDD **TOSHIBA MQ04ABF100 (5400 rpm)**; medido com
`dd ... oflag=dsync`, entrega **~330 kB/s** de escrita com fsync. Depois de um
desligamento sujo, o PostgreSQL 16 sincroniza o data dir inteiro *antes* do
crash recovery. No modo padrão (`recovery_init_sync_method=fsync`) ele abre e
sincroniza **arquivo por arquivo**: 93 MB levaram **~25 min** (medido em
13/11/2026, 14:08, no boot do teste).

Correção aplicada em `docker-compose.homeserver.yml`:

```yaml
command: ["postgres", "-c", "recovery_init_sync_method=syncfs"]
```

`syncfs` faz **uma** chamada ao sistema para o filesystem inteiro, com a mesma
garantia de durabilidade (recurso do PG16; requer kernel Linux ≥ 5.8 — o WSL2
atual tem 6.x). Depois disso, o mesmo cenário de desligamento sujo passou a
convergir em segundos.

### Shutdown ordeiro (`ExecStop`)

`ExecStop=/usr/local/sbin/gasflow-stop-lab-stack.sh` executa
`docker compose stop -t 120`: o PostgreSQL recebe SIGTERM, faz checkpoint e
sai com `database system is shut down`, então o boot seguinte **não** entra em
crash recovery. `TimeoutStopSec=300` é necessário porque o default de 90 s do
systemd matava o script no meio (o backend leva ~30 s para drenar).

Nada é removido: `stop` preserva volumes, redes e definições.

## Quando algo falhar

| Sintoma | Ação |
|---|---|
| `conflicts with network ... (docker0)` | store de redes corrompido: parar docker, mover `local-kv.db` para backup, iniciar docker e rodar `systemctl start gasflow-lab-stack` |
| `network ... not found` nos containers | o script detecta e recria os containers (volumes intactos) |
| unidade `failed` por timeout | `systemctl reset-failed gasflow-lab-stack && systemctl start gasflow-lab-stack` (a unidade também tenta sozinha: `Restart=on-failure`, 3 tentativas/hora) |
| `Stopping timed out` no journal | `TimeoutStopSec` menor que o `compose stop`: confira a unit instalada (`systemctl show gasflow-lab-stack -p TimeoutStopUSec`) |
| distro parada | `Start-ScheduledTask -TaskName "GasFlow Home Server"` |

Comandos de verificação:

```bash
systemctl is-active docker gasflow-lab-stack
systemctl show gasflow-lab-stack -p Result -p TimeoutStartUSec -p TimeoutStopUSec
docker ps
bash deploy/home-server/m2-19-verify-runtime.sh
```

Nunca use `docker compose down -v`, `docker volume prune` ou `docker system prune`.
