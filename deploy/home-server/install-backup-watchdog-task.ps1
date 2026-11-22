# =====================================================================
# GasFlow — P0.9 verificacao pos-horario do backup (Windows Task Scheduler)
#
# Registra a tarefa 'GasFlow Backup SSD Watchdog', que roda depois do
# backup diario (03:15) e falha alto se a execucao do dia nao aconteceu,
# nao terminou com exit 0 ou nao deixou bundle COMPLETO no SSD.
#
# Nao faz backup, nao reinicia a tarefa de backup e nao apaga nada.
#
# Uso:
#   powershell -ExecutionPolicy Bypass -File install-backup-watchdog-task.ps1
#   powershell -ExecutionPolicy Bypass -File install-backup-watchdog-task.ps1 -Remove
# =====================================================================
param(
  [switch]$Remove,
  [string]$TaskName = 'GasFlow Backup SSD Watchdog',
  [string]$Time = '06:00'
)

$ErrorActionPreference = 'Stop'

if ($Remove) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "OK: tarefa '$TaskName' removida (logs e backups preservados)."
  exit 0
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = (Resolve-Path (Join-Path $scriptDir '..\..')).Path
$checker   = Join-Path $scriptDir 'check-scheduled-backup.sh'
if (-not (Test-Path $checker)) { throw "check-scheduled-backup.sh nao encontrado em $scriptDir" }

$candidates = @(
  'C:\Program Files\Git\bin\bash.exe',
  'C:\Program Files (x86)\Git\bin\bash.exe',
  "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe"
)
$bash = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $bash) { throw "bash.exe do Git for Windows nao encontrado." }

$action  = New-ScheduledTaskAction -Execute $bash `
  -Argument "`"$checker`"" -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -StartWhenAvailable -MultipleInstances IgnoreNew `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
  -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
  -Settings $settings -Principal $principal -Force | Out-Null

$task = Get-ScheduledTask -TaskName $TaskName
Write-Host "OK: tarefa '$TaskName' registrada."
Write-Host "  horario : diario $Time (StartWhenAvailable)"
Write-Host "  script  : $checker"
Write-Host "  alarme  : $env:USERPROFILE\.gasflow\backup-state\alerts.log"
Write-Host "  estado  : $($task.State)"
