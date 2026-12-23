# Recuperação do túnel público Zrok (502 Bad Gateway)

## Sintoma

`https://gasflow-server.shares.zrok.io` respondia **502 Bad Gateway**, enquanto
o acesso local (`http://127.0.0.1/`) e os containers `gasflow-caddy`,
`gasflow-frontend`, `gasflow-backend`, `gasflow-postgres`, `gasflow-redis` e
`gasflow-whatsapp` estavam saudáveis (`healthy`).

## Causa raiz

1. **Túnel sem worker local.** O edge do Zrok mantinha a reserva
   `public:gasflow-server`, mas não havia processo `zrok.exe share` conectado ao
   Caddy local (`http://127.0.0.1:80`). O edge devolvia 502.
2. **Tarefa agendada presa ao logon interativo.** A tarefa `GasFlow Official
   Zrok Share` rodava como usuário interativo (`LogonType Interactive`) e só
   tinha gatilho `AtLogOn`. Ela foi encerrada com código `0xC000013A`
   (`STATUS_CONTROL_C_EXIT`) em 23/12/2026 07:19 e ficou em `Ready` sem
   religar; como o supervisor só sobe em sessão interativa e não há gatilho de
   boot, um logoff ou encerramento de sessão derruba o túnel até o próximo
   logon. O lock `C:\ProgramData\GasFlow\zrok-share.lock` ficou obsoleto com
   PID morto.
3. **Sem detecção de conexão perdida.** O supervisor só percebia o fim quando o
   processo filho `zrok.exe` terminava. Em 22/12/2026 o log mostrou timeouts
   repetidos do SDK OpenZiti (`service-updates`/`services`); um worker que
   continua vivo mas sem conectividade não era reciclado.

Caddy, frontend e backend não foram a causa. Nenhuma alteração foi feita neles.

## Evidências

- `curl http://127.0.0.1/` e `/produtos` → `200`; containers Docker `healthy`.
- `curl https://gasflow-server.shares.zrok.io/` → `502`.
- Nenhum processo `zrok.exe`; tarefa em `Ready`; último resultado
  `3221225786` (`0xC000013A`).
- Log do supervisor: último evento em 22/12/2026 15:39; depois, somente
  `STALE_LOCK_RECOVERED` e `ATTACH_EXISTING_SHARE` no religamento controlado.
- Eventos do Task Scheduler: início por logon em 07:14:58 e término em
  07:19:32 com `3221225786`.

## Correções aplicadas

- `deploy/home-server/start-zrok-share.ps1`:
  - sonda de saúde periódica do endereço público (padrão: a cada 30 s, timeout
    10 s, 3 falhas consecutivas, 25 s de carência após o início);
  - se a sonda falhar 3 vezes, registra `TUNNEL_UNHEALTHY_RESTART`, encerra o
    worker e volta ao loop de reconexão, que religa o **mesmo share** via
    `--subordinate --share-token` com backoff;
  - a mesma sonda vale para processo adotado (`ADOPT_SHARE`).
  - mantidos: lock atômico com PID + horário de início, recuperação de lock
    obsoleto, instância única, limpeza de duplicatas, rotação de log.
- `deploy/home-server/install-zrok-share-task.ps1`:
  - principal `S4U` (roda sem sessão interativa e sobrevive a logoff);
  - gatilhos: boot (`AtStartup`) e logon;
  - `MultipleInstances = IgnoreNew`, `ExecutionTimeLimit = PT0S`, reinício em
    falha;
  - sem gatilho de repetição: o supervisor é persistente em primeiro plano e o
    lock impede instâncias duplicadas (invariante coberta por teste).
- A reserva `public:gasflow-server` e a URL
  `https://gasflow-server.shares.zrok.io` foram preservadas; o túnel continua
  apontando para `http://127.0.0.1:80`. Nenhum volume, banco ou migration foi
  tocado.

## Comandos de recuperação

```powershell
# 1. Ver estado
Get-ScheduledTask -TaskName "GasFlow Official Zrok Share" | Select-Object State
Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^zrok2?\.exe$' } |
  Select-Object ProcessId, ParentProcessId, CommandLine
Get-Content C:\ProgramData\GasFlow\logs\zrok-share.log -Tail 30

# 2. Reinstalar a tarefa (uma vez, se necessário)
powershell -NoProfile -ExecutionPolicy Bypass -File deploy/home-server/install-zrok-share-task.ps1

# 3. Iniciar/religar (o script recupera lock obsoleto e reanexa ao share existente)
Start-ScheduledTask -TaskName "GasFlow Official Zrok Share"
```

Se a tarefa já estiver rodando, não inicie um segundo supervisor: o lock e
`MultipleInstances = IgnoreNew` bloqueiam duplicatas.

## Validação

- Local: `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`,
  `/app/login` → `200`.
- Público: as mesmas rotas → `200`; `/api/public/catalog/products` e
  `/api/public/contact/info` → `200`.
- Reinício controlado da tarefa: lock obsoleto recuperado, `ATTACH_EXISTING_SHARE`
  no mesmo token, um único worker, URL inalterada, público `200`.
- Teste de falha: ao encerrar apenas o `zrok.exe`, o supervisor registrou
  `ZROK_EXIT`, agendou recuperação (`delay=5s`) e religou o mesmo share; um
  único processo voltou a atender e o público retornou `200`.

## Proteções contra recorrência

- Boot + logon com instância única (sem gatilho de repetição).
- S4U: a queda/logoff do usuário interativo não encerra o túnel.
- Após falha do processo filho, o supervisor religa sozinho com backoff.
- Sonda de saúde recicla worker conectado mas sem service updates.
- Backoff progressivo (5 s até 60 s) e reset após execução saudável.
- Logs rotativos por tamanho (`5 MB`, 5 arquivos), sem tokens ou segredos.
- Redação obrigatória em `Write-Log` (`Protect-LogText`): `--share-token`,
  `token=`, `tokens=[...]` e o token ativo viram `<redacted>` antes de qualquer
  gravação ou saída no console.
- `Repair-HistoricalLogs` redige logs antigos no início do supervisor, sem
  remover as evidências não sensíveis.
- Testes: `backend/tests/test_prod_stack_config.py` valida a redação via
  PowerShell real e o parser do script.
- O supervisor nunca recria nem renomeia a reserva; somente reanexa.

## Watchdog independente (23/12/2026)

O supervisor persistente cobre a queda do processo filho e a perda de
conectividade, mas não reinicia a si mesmo se o processo supervisor morrer por
completo (a tarefa ficaria em `Ready` até o próximo boot/logon). Foi criada uma
tarefa separada, `GasFlow Official Zrok Watchdog`, que executa a cada 1 minuto:

- `deploy/home-server/watchdog-zrok-share.ps1` verifica o lock (PID, linha de
  comando e horário de início do processo do supervisor) e a existência do
  worker `zrok.exe`;
- se o supervisor está vivo e com worker, não faz nada;
- se o supervisor morreu, inicia **a tarefa existente**
  `GasFlow Official Zrok Share` (nunca cria share/reserva);
- se o supervisor está vivo mas sem worker por 2 verificações consecutivas,
  religa a mesma tarefa;
- cooldown evita acionamentos repetidos; o instalador usa `MultipleInstances =
  IgnoreNew` e a tarefa principal continua sem gatilho de repetição.
- `deploy/home-server/install-zrok-watchdog-task.ps1` registra/remove a tarefa.
- Log em `C:\ProgramData\GasFlow\logs\zrok-watchdog.log` (sem segredos) e
  estado em `C:\ProgramData\GasFlow\zrok-watchdog-state.json`.

### Validação real (23/12/2026)

| Cenário | Evidência |
|---|---|
| Supervisor vivo | watchdog não grava ação (exit 0, log inalterado) |
| Morte forçada do supervisor (`taskkill /T /F`) | watchdog registrou `RECOVERY_TRIGGER reason=supervisor_dead` e `RECOVERY_STARTED`; novo supervisor (PID 7960) reanexou o mesmo share; URL pública voltou a `200`; log `ATTACH_EXISTING_SHARE token=<redacted>` |
| Morte forçada só do `zrok.exe` | supervisor registrou `ZROK_EXIT` e `RECOVERY_SCHEDULED delay=5s`; novo worker (PID 3356) reanexou o mesmo share; URL pública `200` |
| Logs | 0 ocorrências de `--share-token <token>`; 33 marcações `<redacted>` |
| Testes | `pytest tests/test_prod_stack_config.py -q` → 25 passed (inclui parser PowerShell 5.1 real dos dois scripts) |
