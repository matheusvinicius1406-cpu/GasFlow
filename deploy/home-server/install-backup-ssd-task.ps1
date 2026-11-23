# =====================================================================
# GasFlow — P0.9 agendamento do backup no SSD (Windows Task Scheduler)
#
# Escolha do agendador: Windows Task Scheduler.
#   - o SSD e um volume Windows (D:), nao um device passado para o WSL2;
#   - o systemd do WSL2 esta inativo/instavel nesta maquina e a distro
#     desliga quando nao ha sessao, o que perderia a execucao diaria;
#   - o Docker usado pelo stack roda no engine do Docker Desktop (Windows),
#     acessivel por docker.exe sem depender da distro.
# Consequencia: a tarefa roda no contexto do usuario no logon e nao precisa
# de administrador, de systemd nem de manter o WSL2 vivo.
#
# Uso:
#   powershell -ExecutionPolicy Bypass -File install-backup-ssd-task.ps1
#   powershell -ExecutionPolicy Bypass -File install-backup-ssd-task.ps1 -Remove
#
# A tarefa NAO reinicia em loop: sem RestartCount/RestartInterval, e
# MultipleInstances=IgnoreNew impede duas execucoes simultaneas. Exit 2
# (PARCIAL) fica registrado no log e no LastTaskResult, sem retentativa.
# =====================================================================
param(
  [switch]$Remove,
  [string]$TaskName = 'GasFlow Backup SSD',
  [string]$Time = '03:15'
)

$ErrorActionPreference = 'Stop'

if ($Remove) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "OK: tarefa '$TaskName' removida (logs e backups preservados)."
  exit 0
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = (Resolve-Path (Join-Path $scriptDir '..\..')).Path

# localiza bash.exe do Git for Windows
$candidates = @(
  'C:\Program Files\Git\bin\bash.exe',
  'C:\Program Files (x86)\Git\bin\bash.exe',
  "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe"
)
$bash = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $bash) { throw "bash.exe do Git for Windows nao encontrado." }

$stateDir = Join-Path $env:USERPROFILE '.gasflow\backup-state'
$logDir   = Join-Path $stateDir 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$wrapper = Join-Path $stateDir 'run-scheduled-backup.sh'

# Converte C:\... para /c/... (formato aceito pelo bash do Git)
function To-BashPath([string]$p) {
  $p = $p -replace '\\', '/'
  if ($p -match '^([A-Za-z]):(.*)$') { return '/' + $matches[1].ToLower() + $matches[2] }
  return $p
}
$repoBash = To-BashPath $repoRoot

$content = @"
#!/usr/bin/env bash
# Gerado por install-backup-ssd-task.ps1 — execucao agendada do backup P0.9.
set -uo pipefail
STATE="`$HOME/.gasflow/backup-state"
LOG="`$STATE/logs/scheduled-run.log"
mkdir -p "`$STATE/logs"
{
  echo "=== `$(date -Is) execucao agendada (Task Scheduler) ==="
  # Contexto de sessao: se a execucao morrer com 0xC000013A (console
  # encerrado), o log precisa mostrar em que sessao ela estava e se o
  # Docker Desktop ja estava de pe quando comecou.
  echo "--- sessao: user=`$(whoami 2>/dev/null) console=`${SESSIONNAME:-nenhum} ---"
  if docker version --format '{{.Server.Version}}' >/dev/null 2>&1; then
    echo "--- docker engine: UP ---"
  else
    echo "--- docker engine: DOWN (a execucao vai falhar ou ficar PARCIAL) ---"
  fi
  cd "$repoBash" || { echo "ERRO: repositorio ausente $repoBash"; exit 1; }
  bash deploy/home-server/backup-ssd.sh
  rc=`$?
  echo "=== `$(date -Is) fim exit=`$rc ==="
  exit `$rc
} >> "`$LOG" 2>&1
"@
# newline LF e obrigatorio para o bash
[IO.File]::WriteAllText($wrapper, ($content -replace "`r`n", "`n"))

$action  = New-ScheduledTaskAction -Execute $bash -Argument "`"$(To-BashPath $wrapper)`"" -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -StartWhenAvailable -MultipleInstances IgnoreNew `
  -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
  -Settings $settings -Principal $principal -Force | Out-Null

$task = Get-ScheduledTask -TaskName $TaskName
Write-Host "OK: tarefa '$TaskName' registrada."
Write-Host "  horario : diario $Time (StartWhenAvailable)"
Write-Host "  wrapper : $wrapper"
Write-Host "  log     : $logDir\scheduled-run.log"
Write-Host "  estado  : $($task.State)"
Write-Host "Teste agora: Start-ScheduledTask -TaskName '$TaskName'"
