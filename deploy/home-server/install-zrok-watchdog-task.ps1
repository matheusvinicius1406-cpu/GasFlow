#requires -Version 5.1
<#
Registra/atualiza a tarefa independente do watchdog do supervisor oficial do
zrok (`GasFlow Official Zrok Watchdog`).

Caracteristicas:
- Executa watchdog-zrok-share.ps1 a cada 1 minuto (tarefa finita, repeticao);
- Login S4U: roda no boot e sobrevive a logoff da sessao interativa;
- MultipleInstances = IgnoreNew (nunca duas execucoes do watchdog ao mesmo tempo);
- ExecutionTimeLimit 1 minuto;
- Aciona a tarefa existente `GasFlow Official Zrok Share` somente quando o
  supervisor esta morto ou travado sem worker;
- A tarefa principal do supervisor continua sem gatilho de repeticao.
#>
[CmdletBinding()]
param(
    [string]$TaskName = 'GasFlow Official Zrok Watchdog',
    [string]$SupervisorTaskName = 'GasFlow Official Zrok Share',
    [string]$ScriptPath = '',
    [string]$WorkingDirectory = '',
    [string]$UserId = '',
    [switch]$Disable,
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

if (-not $ScriptPath) {
    $ScriptPath = Join-Path $PSScriptRoot 'watchdog-zrok-share.ps1'
}
if (-not $WorkingDirectory) {
    $WorkingDirectory = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
}
if (-not $UserId) {
    $UserId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
}

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output ("TASK_REMOVED task={0}" -f $TaskName)
    exit 0
}

if (-not (Test-Path -LiteralPath $ScriptPath -PathType Leaf)) {
    throw "Script do watchdog ausente em $ScriptPath"
}

$action = New-ScheduledTaskAction `
    -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
    -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -SupervisorTaskName "{1}"' -f $ScriptPath, $SupervisorTaskName) `
    -WorkingDirectory $WorkingDirectory

$trigger = New-ScheduledTaskTrigger `
    -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType S4U -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 1) `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

$description = 'Watchdog independente do supervisor zrok: verifica PID/identidade/lock e aciona a tarefa GasFlow Official Zrok Share somente quando o supervisor esta morto ou travado. Nunca cria nova reserva ou share.'

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description $description `
    -Force | Out-Null

if ($Disable) {
    Disable-ScheduledTask -TaskName $TaskName | Out-Null
    Write-Output ("TASK_INSTALLED_DISABLED task={0} user={1}" -f $TaskName, $UserId)
} else {
    Write-Output ("TASK_INSTALLED task={0} user={1} script={2}" -f $TaskName, $UserId, $ScriptPath)
}
