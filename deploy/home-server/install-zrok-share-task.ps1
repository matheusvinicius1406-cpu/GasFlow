#requires -Version 5.1
<#
Registra/atualiza a tarefa persistente do supervisor oficial do zrok.

Caracteristicas:
- Executa start-zrok-share.ps1 em primeiro plano (supervisor persistente, sem repeticao);
- Login S4U: roda no boot e sobrevive a logoff da sessao interativa;
- Disparos no boot (AtStartup) e no logon;
- MultipleInstances = IgnoreNew (nunca duas instancias do supervisor);
- ExecutionTimeLimit ilimitado (PT0S);
- Reinicio automatico da tarefa em falha (3 tentativas, 1 min);
- Nivel mais alto.
#>
[CmdletBinding()]
param(
    [string]$TaskName = 'GasFlow Official Zrok Share',
    [string]$ScriptPath = '',
    [string]$WorkingDirectory = '',
    [string]$UserId = '',
    [switch]$Disable
)

$ErrorActionPreference = 'Stop'

if (-not $ScriptPath) {
    $ScriptPath = Join-Path $PSScriptRoot 'start-zrok-share.ps1'
}
if (-not $WorkingDirectory) {
    $WorkingDirectory = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
}
if (-not $UserId) {
    $UserId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
}

if (-not (Test-Path -LiteralPath $ScriptPath -PathType Leaf)) {
    throw "Script do supervisor ausente em $ScriptPath"
}

$action = New-ScheduledTaskAction `
    -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
    -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}"' -f $ScriptPath) `
    -WorkingDirectory $WorkingDirectory

$triggers = @(
    (New-ScheduledTaskTrigger -AtStartup),
    (New-ScheduledTaskTrigger -AtLogOn -User $UserId)
)
$principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType S4U -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)

$description = 'Supervisor persistente do share publico zrok (public:gasflow-server -> http://127.0.0.1:80). S4U, boot + logon, lock atomico, instancia unica e recuperacao controlada.'

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $triggers `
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
