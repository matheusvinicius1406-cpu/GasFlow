# =====================================================================
# GasFlow - P09.4 agendamento do backup no HD interno (contingencia)
#
# Registra as tarefas 'GasFlow Backup Internal' (03:15) e
# 'GasFlow Backup Internal Watchdog' (06:00), ambas apontando para o
# destino interno descrito em backup-internal.identity.
#
# Diferencas em relacao ao instalador do SSD (install-backup-ssd-task.ps1):
#   1. LogonType S4U quando disponivel: a tarefa roda na sessao 0 e nao
#      herda console, entao nao morre com STATUS_CONTROL_C_EXIT (0xC000013A)
#      quando a sessao interativa cai. Se o registro S4U for recusado, cai
#      para Interactive + wscript.exe oculto (sem console, mesmo efeito).
#   2. O backup e disparado por um .vbs oculto que AGUARDA o termino e
#      devolve o exit code real, em vez de um bash com console.
#   3. O engine Docker usado e o nativo do WSL (GASFLOW_DOCKER_MODE=wsl),
#      nao o Docker Desktop.
#   4. As tarefas antigas do SSD ficam DESABILITADAS (nao removidas) para
#      nao gerarem falso alarme diario com o D: desconectado.
#
# Uso:
#   powershell -ExecutionPolicy Bypass -File install-backup-internal-task.ps1
#   powershell -ExecutionPolicy Bypass -File install-backup-internal-task.ps1 -Remove
# =====================================================================
param(
  [switch]$Remove,
  [string]$BackupTaskName    = 'GasFlow Backup Internal',
  [string]$WatchdogTaskName  = 'GasFlow Backup Internal Watchdog',
  [string]$BackupTime   = '03:15',
  [string]$WatchdogTime = '06:00',
  [string]$Distro       = 'GasFlow-HS',
  [string]$Identity     = 'deploy/home-server/backup-internal.identity'
)

$ErrorActionPreference = 'Stop'

if ($Remove) {
  foreach ($n in @($BackupTaskName, $WatchdogTaskName)) {
    Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue
  }
  Write-Host "OK: tarefas '$BackupTaskName' e '$WatchdogTaskName' removidas (logs e backups preservados)."
  exit 0
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = (Resolve-Path (Join-Path $scriptDir '..\..')).Path

$candidates = @(
  'C:\Program Files\Git\bin\bash.exe',
  'C:\Program Files (x86)\Git\bin\bash.exe',
  "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe"
)
$bash = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $bash) { throw "bash.exe do Git for Windows nao encontrado." }

$identityPath = Join-Path $repoRoot $Identity
if (-not (Test-Path $identityPath)) { throw "identidade do destino nao encontrada: $identityPath" }

$stateDir = Join-Path $env:USERPROFILE '.gasflow\backup-state'
$logDir   = Join-Path $stateDir 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

function To-BashPath([string]$p) {
  $p = $p -replace '\\', '/'
  if ($p -match '^([A-Za-z]):(.*)$') { return '/' + $matches[1].ToLower() + $matches[2] }
  return $p
}

# -- wrapper do backup ------------------------------------------------
# Here-strings LITERAIS ('@ ... '@) com placeholders: o conteudo tem muito
# `$` e `${...}`, que num here-string duplo virariam variaveis do PowerShell.
$backupWrapper = Join-Path $stateDir 'run-scheduled-backup.sh'
$backupContent = @'
#!/usr/bin/env bash
# Gerado por install-backup-internal-task.ps1 - execucao agendada do backup P09.4.
set -uo pipefail
STATE="$HOME/.gasflow/backup-state"
LOG="$STATE/logs/scheduled-run.log"
mkdir -p "$STATE/logs"
{
  echo "=== $(date -Is) execucao agendada (Task Scheduler) ==="
  echo "--- sessao: user=$(whoami 2>/dev/null) console=${SESSIONNAME:-nenhum} ---"
  cd "@@REPO@@" || { echo "ERRO: repositorio ausente @@REPO@@"; exit 1; }
  export GASFLOW_BACKUP_IDENTITY="@@IDENTITY@@"
  export GASFLOW_DOCKER_MODE="wsl"
  export GASFLOW_DOCKER_DISTRO="@@DISTRO@@"
  bash deploy/home-server/backup-ssd.sh
  rc=$?
  echo "=== $(date -Is) fim exit=$rc ==="
  exit $rc
} >> "$LOG" 2>&1
'@
$backupContent = $backupContent.Replace('@@REPO@@', (To-BashPath $repoRoot)).Replace('@@IDENTITY@@', $Identity).Replace('@@DISTRO@@', $Distro)
[IO.File]::WriteAllText($backupWrapper, ($backupContent -replace "`r`n", "`n"))

# -- wrapper do watchdog ----------------------------------------------
$watchWrapper = Join-Path $stateDir 'run-scheduled-watchdog.sh'
$watchContent = @'
#!/usr/bin/env bash
# Gerado por install-backup-internal-task.ps1 - verificacao pos-horario (P09.4).
set -uo pipefail
cd "@@REPO@@" || { echo "ERRO: repositorio ausente @@REPO@@"; exit 1; }
export GASFLOW_BACKUP_IDENTITY="@@IDENTITY@@"
exec bash deploy/home-server/check-scheduled-backup.sh
'@
$watchContent = $watchContent.Replace('@@REPO@@', (To-BashPath $repoRoot)).Replace('@@IDENTITY@@', $Identity)
[IO.File]::WriteAllText($watchWrapper, ($watchContent -replace "`r`n", "`n"))

# -- lancador oculto (sem console => imune a CTRL_CLOSE / 0xC000013A) -
function Write-HiddenLauncher([string]$path, [string]$target) {
  $vbs = @'
' Gerado por install-backup-internal-task.ps1
' Roda o script bash sem janela e devolve o exit code real ao Task Scheduler.
Set sh = CreateObject("WScript.Shell")
rc = sh.Run("""@@BASH@@"" ""@@TARGET@@""", 0, True)
WScript.Quit rc
'@
  $vbs = $vbs.Replace('@@BASH@@', $bash).Replace('@@TARGET@@', $target)
  [IO.File]::WriteAllText($path, ($vbs -replace "`r`n", "`n"))
}
$backupVbs = Join-Path $stateDir 'run-backup-hidden.vbs'
$watchVbs  = Join-Path $stateDir 'run-watchdog-hidden.vbs'
Write-HiddenLauncher $backupVbs $backupWrapper
Write-HiddenLauncher $watchVbs  $watchWrapper

$wscript = Join-Path $env:SystemRoot 'System32\wscript.exe'

function Register-GasFlowTask {
  param([string]$Name, [string]$Time, [string]$Vbs, [int]$LimitHours = 2)

  $action = New-ScheduledTaskAction -Execute $wscript -Argument "//nologo `"$Vbs`"" -WorkingDirectory $repoRoot
  $trigger = New-ScheduledTaskTrigger -Daily -At $Time
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours $LimitHours)

  # 1a tentativa: S4U (sessao 0, nao depende de logon nem de console)
  try {
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger `
      -Settings $settings -Principal $principal -Force | Out-Null
    Write-Host "  $Name : registrada (S4U, sem sessao interativa)"
  } catch {
    Write-Host "  $Name : S4U recusado ($($_.Exception.Message)) - usando Interactive + wscript oculto"
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger `
      -Settings $settings -Principal $principal -Force | Out-Null
  }
}

Write-Host "Registrando tarefas do backup interno:"
Register-GasFlowTask -Name $BackupTaskName   -Time $BackupTime   -Vbs $backupVbs -LimitHours 2
Register-GasFlowTask -Name $WatchdogTaskName -Time $WatchdogTime -Vbs $watchVbs  -LimitHours 1

# Tarefas antigas do SSD: desabilitadas (o D: esta ausente; mante-las ativas
# geraria um alerta CRITICAL falso todos os dias as 03:15).
foreach ($old in @('GasFlow Backup SSD', 'GasFlow Backup SSD Watchdog')) {
  $t = Get-ScheduledTask -TaskName $old -ErrorAction SilentlyContinue
  if ($t -and $t.State -ne 'Disabled') {
    Disable-ScheduledTask -TaskName $old | Out-Null
    Write-Host "  $old : desabilitada (SSD desconectado)"
  }
}

Write-Host ""
Write-Host "OK. Resumo:"
Write-Host "  destino   : (ver $Identity)"
Write-Host "  backup    : diario $BackupTime  -> $backupWrapper"
Write-Host "  watchdog  : diario $WatchdogTime -> $watchWrapper"
Write-Host "  log       : $logDir\scheduled-run.log"
Write-Host "  lancador  : $backupVbs"
Write-Host "Teste agora: Start-ScheduledTask -TaskName '$BackupTaskName'"
