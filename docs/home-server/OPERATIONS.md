# Operação: backup, gate de migração, resiliência e continuidade

Nada aqui é teórico: os números vêm das execuções de 04/11/2026 registradas em
`evidence/`.

## 1. Backup do banco

```powershell
bash scripts/home-server/verify_backup_restore.sh
```

O script:

1. roda `pg_dump -Fc` **dentro** do container (nada de cliente no host);
2. copia o dump para um diretório com timestamp e grava
   `*.manifest.json` com tamanho, `sha256`, formato, `magic_ok` e `off_host`;
3. cria um banco descartável `gasflow_hs_restore`;
4. restaura com `pg_restore --exit-on-error`;
5. compara origem e destino: tabelas, índices, constraints, `alembic_version`
   e contagem por tabela;
6. apaga o banco descartável.

Resultado medido (execução `20261104T125554Z`, após a reconstrução do backend):

| Item | Valor |
|---|---|
| Tamanho do dump | 240.467 bytes |
| SHA-256 | `a990eeedde0629f53a2a11b14c08f9bd16d4de83817e85b8c9d679cec4305f4b` |
| Tabelas | 69 em ambos |
| Índices | 299 em ambos |
| Constraints | 113 em ambos |
| `alembic_version` | `a4b5c6d7e8f9` em ambos |
| Divergências por tabela | **0** (69 tabelas comparadas) |
| Destino independente | `"off_host": false` (um disco só) |

### Limitação registrada: destino no mesmo disco

O host tem **um único disco**. Não existe "off-host" real, então o manifest
sai com `"off_host": false` e a nota correspondente. Isso protege contra
erro de operação e corrupção lógica, **não** contra perda do disco.

Para fechar essa lacuna (pendência P1):

- copiar o dump para um HD externo, pendrive ou NAS após cada backup;
- ou habilitar um segundo volume (`docker volume create` em outro disco);
- e só então rodar o gate com `--confirm-off-host`.

### 1.0 Backup externo no SSD D: (verificado em 13/11/2026)

O limite de "um disco só" foi superado com um SSD externo (`D:`, NTFS). O
procedimento abaixo foi **executado e comprovado**, não é teórico:

```bash
# dentro da distro WSL2 GasFlow-HS (root); o script ancora sozinho na raiz do repo
DEST_ROOT=/mnt/d/GasFlow-Backups KEEP=0 bash deploy/home-server/backup-external-d.sh
```

O script:

1. aborta se `/mnt/d` não estiver montado (SSD desconectado), se o container
   não for do LAB ou se o PostgreSQL não estiver `healthy`;
2. exige `MIN_FREE_MB` livre em `D:` antes de escrever;
3. roda `backup-lab.sh` (dump `-Fc` dentro do container, `pg_restore -l` com
   pelo menos 1 `TABLE DATA`, SHA-256 ao lado do dump);
4. copia dump + Compose + Caddyfile + monitoramento + scripts + docs para
   `/mnt/d/GasFlow-Backups/<timestamp>/`;
5. grava `MANIFEST.sha256`, revalida com `sha256sum -c` e **só então** cria o
   marcador `OK`.

`KEEP=0` desliga a retenção: **nenhum bundle antigo é apagado**. Para conferir
sem gravar, use `--dry-run`.

**Conferir um bundle (do Windows):**

```bash
cd /d/GasFlow-Backups/<timestamp> && sha256sum -c MANIFEST.sha256
```

Todos os itens precisam sair `OK`, e o arquivo `OK` deve existir — marcador
sozinho não é prova (um bundle vazio também pode ter marcador).

**Restaurar em ambiente descartável (nunca sobre produção):** criar um banco
exclusivo (`createdb a3_restore_<ts>`), restaurar com
`pg_restore --no-owner --no-privileges`, conferir `tables`, `constraints`,
`indexes`, `sequences` e `alembic_version`, comparar com a origem e só então
`dropdb`. Execução de 13/11: **77 tabelas, 602 constraints, 339 índices, 51
sequences, `d2_002`** — inventário idêntico ao banco de origem.

**Segredos:** o bundle inclui `config/env.lab`. `chmod 600` **não** vale em
`/mnt/d` (drvfs ignora modo POSIX), então aplique ACL NTFS na pasta nova:

```powershell
icacls "D:\GasFlow-Backups\<ts>" /inheritance:r `
  /grant:r "<usuario>:(OI)(CI)F" `
  /grant:r "*S-1-5-18:(OI)(CI)F" `
  /grant:r "*S-1-5-32-544:(OI)(CI)F"
```

ACL restringe a leitura por outros usuários do Windows, mas **não substitui
criptografia** contra roubo físico do SSD: sem BitLocker os arquivos seguem
legíveis fora deste computador. O BitLocker não é ativado automaticamente
(exige guardar a chave de recuperação).

**Docker do laboratório:** o daemon fica na distro WSL2 `GasFlow-HS`. Ela
precisa continuar rodando enquanto os containers estiverem de pé: ao encerrar
com o PostgreSQL em execução, o próximo boot faz recuperação de crash (fsync)
e pode levar minutos antes do `healthy`.

### 1.1 Desligamento limpo (medido em 05/11/2026)

Fechar o Docker Desktop com a pilha rodando deixa o Postgres sem shutdown
limpo. No boot seguinte o `StartupXLOG` faz `SyncDataDirectory` (fsync do
diretório inteiro) **antes** de aceitar conexões:

| Cenário | Tempo até `healthy` |
|---|---|
| `docker compose stop` antes de fechar o Desktop | segundos |
| Desktop fechado com containers rodando (HDD 5400 rpm) | **~28 min** |

Durante a recuperação o backend entra em restart loop (não alcança o banco) —
é esperado e se resolve sozinho. **Não reinicie o container do Postgres** para
"acelerar": o fsync recomeça do zero.

```powershell
# sequência correta ao desligar a máquina
docker compose ... stop
# (feche o Docker Desktop depois)
```

### 1.2 Backup dos segredos de assinatura

O `pg_dump` não inclui os segredos de token (não são banco). Sem eles, um
restore obriga todo mundo a logar de novo — inclusive os links públicos já
enviados. Copie junto com cada backup:

```powershell
docker run --rm -v gasflow-hs-lab_gasflow_secrets:/s:ro `
  -v "E:\backups\gasflow\secrets":/b alpine sh -c "cp /s/*.key /b/"
```

## 2. Gate de migração (`pg_deploy_gate.py`)

O gate recusa migrar sem backup verificado e sem confirmação de destino
independente. Códigos observados:

| Cenário | Exit | Esperado |
|---|---|---|
| dry-run (sem `--execute`) | 0 | 0 |
| `--execute` com `--backup-dir` **dentro do repositório** | 2 | 2 (`EXIT_SAFETY`) |
| `--execute` sem `--confirm-off-host` | 2 | 2 |
| `--execute` com diretório de backup inexistente | 2 | 2 |

Uso pretendido (quando houver destino independente de verdade):

```powershell
python scripts/home-server/data/pg_deploy_gate.py `
  --project gasflow-hs-lab --env-file deploy/home-server/.env.lab `
  --database-name gasflow_lab `
  --backup-dir E:\backups\gasflow `
  --execute --confirm-off-host
```

O `--backup-dir` **não pode** ficar dentro do repositório — o gate compara o
`st_dev` e recusa. É proteção contra "backup" que mora no mesmo volume dos
dados.

## 3. Resiliência (restarts controlados)

```powershell
python scripts/home-server/verify_resilience.py
```

Cada serviço é reiniciado e a pilha precisa voltar sozinha. Medições:

| Serviço reiniciado | Recuperação | Dados/sessão |
|---|---|---|
| redis | 8 s | rate limit volta a contar; API responde |
| frontend | 10 s | SPA volta; `/api` continua |
| caddy | 17 s | TLS/handshake volta |
| postgres | 23 s | 5 clientes, 4 pedidos, 1 entregador e 6 usuários intactos |

**Comportamento observado e aceito:** a primeira requisição que toca o banco
logo após o restart do Postgres pode devolver **500** uma vez; as seguintes
voltam a `200` (na execução de 04/11 a recuperação levou 3 s). A causa é
conexão morta no pool durante a janela de recuperação — `pool_pre_ping=True`
está ativo e a API se recupera sozinha em segundos. Para o operador: **se
aparecer um 500 isolado após reiniciar o banco, recarregue antes de
investigar**.

Sessões sobrevivem ao restart porque são persistidas em `auth_sessions` (não
em memória).

## 4. Procedimento de restauração (desastre real)

```powershell
# 1. parar quem escreve
docker stop gasflow-hs-lab-backend gasflow-hs-lab-whatsapp

# 2. (se o volume morreu) recriar o banco vazio
docker exec gasflow-hs-lab-postgres psql -U gasflow_lab -d postgres `
  -c "DROP DATABASE IF EXISTS gasflow_lab" `
  -c "CREATE DATABASE gasflow_lab"

# 3. restaurar o dump (o arquivo já está dentro do container ou copie com docker cp)
docker cp "C:\caminho\database-XXXX.dump" gasflow-hs-lab-postgres:/tmp/restore.dump
docker exec gasflow-hs-lab-postgres pg_restore -U gasflow_lab -d gasflow_lab `
  --exit-on-error /tmp/restore.dump

# 4. conferir versão do schema e subir de novo
docker exec gasflow-hs-lab-backend alembic current
docker start gasflow-hs-lab-backend gasflow-hs-lab-whatsapp
```

Depois: `python scripts/home-server/verify_lan_https.py ...` (9/9) e um login
real. Se o dump for de uma versão anterior, rode `alembic upgrade head` antes
de liberar o acesso.

## 5. Continuidade: cenários e resposta

| Cenário | Impacto | Resposta |
|---|---|---|
| Queda de energia / reboot do PC | tudo para | Docker sobe sozinho (`restart: unless-stopped`); conferir `/ready` |
| Postgres reinicia | 500 pontual + ~35 s | aguardar; recarregar; dados persistem |
| Redis reinicia | rate limit zera, cache frio | nenhuma ação |
| Caddy cai | LAN sem HTTPS; loopback segue | `docker start` no caddy; certificados persistem no volume |
| Volume `caddy_data` perdido | aviso de certificado em todos os aparelhos | reinstalar a CA (ver `HOME_SERVER_NETWORK.md`) |
| Disco cheio | Postgres/backup falham | liberar espaço; conferir `docker system df`; nunca apagar `postgres_data` |
| Internet cai | **nada** quebra | a pilha é 100% local; só atualizações de imagem dependem de rede |
| Celular sem Wi-Fi | app sem acesso | é esperado: acesso restrito à LAN |
| IP do servidor muda por DHCP | `https://<ip>` deixa de responder | reservar DHCP ou atualizar `GASFLOW_LAN_IP` + recriar o caddy |
| Falha de energia durante escrita | risco de corrupção | restaurar do último dump verificado (seção 4) |
| Docker Desktop fechado com a pilha rodando | Postgres recupera no próximo boot | aguardar; **não** reiniciar o container. Com `recovery_init_sync_method=syncfs` (M2.19) o mesmo cenário caiu de ~25 min para segundos. Ver §1.1 e `AUTOSTART.md` |
| Volume `gasflow_secrets` perdido | todos os tokens emitidos deixam de valer | novo login geral; links públicos antigos caem. Recuperar do backup (§1.2) |

## 5.1 Auto-start após o boot (M2.19)

Ver `docs/home-server/AUTOSTART.md`: tarefa agendada no logon + keep-alive do
WSL2, ordem de boot, timeouts (`TimeoutStartSec=3600`, `TimeoutStopSec=300`) e
recuperação do store de redes do Docker.

Parada manual (preserva volumes e dá checkpoint limpo ao Postgres):

```bash
systemctl stop gasflow-lab-stack   # ExecStop -> docker compose stop -t 120
systemctl start gasflow-lab-stack
```

## 6. Rotina sugerida

**Diário:** `docker compose ps` (6/6 healthy) e `https://<ip>/api/health`.

**Semanal:** `bash scripts/home-server/verify_backup_restore.sh` e copiar o
dump para fora do disco do servidor.

**Antes de qualquer migração:** `pg_deploy_gate.py` em dry-run, ler a saída,
só então `--execute` com backup em destino independente.

**Mensal:** `docker system df`; conferir espaço e logs (`max-size` já limita
cada serviço).

---

## Credenciais de impressão e relay no Home Server

O Home Server **não** recebe `PRINTER_SERVICE_KEY`/`RELAY_SERVICE_KEY`: a
impressora USB e a escuta do relay pertencem ao computador do operador. Uma
chave global no Compose autenticaria qualquer Desktop em qualquer tenant e não
seria revogável por máquina.

No modo central, cada computador é registrado pelo administrador do tenant:

```bash
curl -fsS -X POST "$CENTRAL_URL/admin/service-credentials/devices" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"device_id":"hostname-ou-patrimonio","scopes":["printer.agent","driver.relay"]}'
```

A chave é devolvida uma única vez, instalada no cofre DPAPI do Desktop, e pode
ser rotacionada/revogada individualmente. Sem credencial registrada o Desktop
não inicia impressão/relay (fail-closed). Procedimentos completos:
`docs/security/SERVICE_CREDENTIALS.md` e `docs/operations/RUNBOOK.md`.
