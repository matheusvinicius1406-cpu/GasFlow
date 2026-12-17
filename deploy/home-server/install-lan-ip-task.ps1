<#
.SYNOPSIS
  Instala a tarefa "GasFlow LAN IP" (Windows) que mantem a descoberta no IP atual.

.DESCRIPTION
  A stack oficial roda no Docker Desktop. Docker Desktop sobe no logon do
  usuario, por isso a tarefa tem gatilho AtLogOn (com atraso) e repeticao a
  cada 10 minutos. O script chamado e idempotente: sem mudanca de IP ele sai
  em segundos e nao toca em container algum. A execucao e silenciosa (sem
  janela de console); o resultado fica em
  C:\ProgramData\GasFlow\HomeServer\logs\lan-ip.log.

  Requer PowerShell elevado (registrar tarefa). Nao altera firewall.

.PARAMETER Remove
  Remove a tarefa registrada.
#>
[CmdletBinding()]
param(
    [switch]$Remove,
    [switch]$DryRun,
    [string]$TaskName = 'GasFlow LAN IP',
    [int]$IntervalMinutes = 10,
    [int]$LogonDelaySeconds = 90
)

$ErrorActionPreference = 'Stop'

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'execute em um PowerShell elevado (Administrador)'
    }
}

if ($Remove) {
    Assert-Admin
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "removida: $TaskName"
    exit 0
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = (Resolve-Path (Join-Path $scriptDir '..\..')).Path
$refresh = Join-Path $scriptDir 'refresh-lan-ip.ps1'
if (-not (Test-Path -LiteralPath $refresh)) { throw "refresh-lan-ip.ps1 ausente em $scriptDir" }

if ($DryRun) {
    Write-Host "DRYRUN: registraria '$TaskName' -> powershell -File $refresh"
    exit 0
}

Assert-Admin

$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$action = New-ScheduledTaskAction -Execute $ps `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$refresh`"" `
    -WorkingDirectory $repoRoot

$logon = New-ScheduledTaskTrigger -AtLogOn
$logon.Delay = "PT${LogonDelaySeconds}S"
$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(3) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)

# Interactive: o pipe do Docker Desktop pertence a sessao do usuario.
# S4U/session 0 nao alcanca o Docker Desktop.
$user = '{0}\{1}' -f $env:USERDOMAIN, $env:USERNAME
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($logon, $repeat) `
    -Principal $principal -Settings $settings -Force `
    -Description 'GasFlow Home Server - mantem a descoberta no IPv4 atual da LAN (10 min, sem janela)' | Out-Null

$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Host "OK: tarefa '$TaskName' registrada (state=$((Get-ScheduledTask -TaskName $TaskName).State), next=$($info.NextRunTime))"
