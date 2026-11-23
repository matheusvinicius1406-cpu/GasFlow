# =====================================================================
# GasFlow - P09.8/P09.9 instalacao do Boot Evidence Collector
#
# Copia Invoke-BootEvidenceCollector.ps1 e Finalize-BootEvidence.ps1 do
# repositorio para C:\ProgramData\GasFlow\BootEvidence, confere hashes e
# registra a tarefa 'GasFlow Boot Evidence Collector' com BootTrigger.
#
# O coletor continua ESTRITAMENTE observacional: nao chama wsl.exe,
# docker, systemctl nem inicia/recupera nada.
#
# ExecutionTimeLimit = 45 min (20 min de amostragem + exports limitados).
#
# Uso:
#   powershell -ExecutionPolicy Bypass -File install-boot-evidence-task.ps1
#   powershell -ExecutionPolicy Bypass -File install-boot-evidence-task.ps1 -Rollback
# =====================================================================
param(
  [switch]$Remove,
  [switch]$Rollback,
  [switch]$DryRun,
  [string]$TaskName = 'GasFlow Boot Evidence Collector',
  [string]$InstallRoot = 'C:\ProgramData\GasFlow\BootEvidence',
  [int]$DurationMinutes = 20,
  [int]$TimeLimitMinutes = 45,
  [string]$Snapshot = ''
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$srcDir = Join-Path $scriptDir 'boot-evidence'
$rollbackRoot = Join-Path $InstallRoot 'rollback'

function Assert-Admin {
  $p = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'execute em um PowerShell elevado (Administrador)'
  }
}

if ($Remove) {
  Assert-Admin
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "OK: tarefa '$TaskName' removida; evidencia preservada."
  exit 0
}

if ($Rollback) {
  Assert-Admin
  if ($Snapshot) {
    if (-not (Test-Path -LiteralPath $Snapshot)) { throw "snapshot inexistente: $Snapshot" }
    $snap = Get-Item -LiteralPath $Snapshot
  } else {
    $snap = Get-ChildItem -LiteralPath $rollbackRoot -Directory -ErrorAction SilentlyContinue |
            Sort-Object Name | Select-Object -Last 1
  }
  if (-not $snap) { throw "nenhum snapshot em $rollbackRoot" }
  $xml = Get-ChildItem -LiteralPath $snap.FullName -Filter '*.xml' | Select-Object -First 1
  if (-not $xml) { throw 'XML anterior nao encontrado' }
  if ($DryRun) { Write-Host "DRYRUN restauraria $($xml.FullName)"; exit 0 }
  Register-ScheduledTask -TaskName $TaskName -Xml (Get-Content -LiteralPath $xml.FullName -Raw) -Force | Out-Null
  Write-Host "OK: tarefa restaurada de $($xml.FullName)"
  exit 0
}

Assert-Admin
foreach ($f in @('Invoke-BootEvidenceCollector.ps1', 'Finalize-BootEvidence.ps1')) {
  if (-not (Test-Path -LiteralPath (Join-Path $srcDir $f))) { throw "origem ausente: $f" }
}
if ($DryRun) {
  Write-Host "DRYRUN copiaria $srcDir -> $InstallRoot e registraria '$TaskName' (PT${TimeLimitMinutes}M)"
  exit 0
}

New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$snap = Join-Path $rollbackRoot $stamp
New-Item -ItemType Directory -Force -Path $snap | Out-Null
try {
  Export-ScheduledTask -TaskName $TaskName -ErrorAction Stop |
    Set-Content -LiteralPath (Join-Path $snap "$TaskName.xml") -Encoding UTF8
  Write-Host "  XML anterior salvo em $snap"
} catch { Write-Host '  sem tarefa anterior para salvar' }

$hashes = [ordered]@{}
foreach ($f in @('Invoke-BootEvidenceCollector.ps1', 'Finalize-BootEvidence.ps1')) {
  $src = Join-Path $srcDir $f
  $dst = Join-Path $InstallRoot $f
  Copy-Item -LiteralPath $src -Destination $dst -Force
  $h = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLower()
  if ($h -ne (Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash.ToLower()) { throw "hash divergente: $f" }
  $hashes[$f] = $h
  Write-Host "  $f  $h"
}
$manifest = foreach ($k in $hashes.Keys) { '{0}  {1}' -f $hashes[$k], $k }
[IO.File]::WriteAllText((Join-Path $InstallRoot 'install-manifest.sha256'), (($manifest -join "`n") + "`n"),
  (New-Object System.Text.UTF8Encoding($false)))

$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$action = New-ScheduledTaskAction -Execute $ps `
  -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $InstallRoot 'Invoke-BootEvidenceCollector.ps1')`" -DurationMinutes $DurationMinutes" `
  -WorkingDirectory $InstallRoot
$trigger = New-ScheduledTaskTrigger -AtStartup
try { $trigger.Delay = 'PT15S' } catch { }
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes $TimeLimitMinutes)
$principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
  -Principal $principal -Description 'P09.9 - coleta read-only de evidencias de boot; nao inicia WSL/Docker/servicos.' -Force | Out-Null

$xml = Export-ScheduledTask -TaskName $TaskName
Set-Content -LiteralPath (Join-Path $InstallRoot 'task-definition.xml') -Value $xml -Encoding UTF8
foreach ($needle in @('<BootTrigger', 'Invoke-BootEvidenceCollector.ps1', '<ExecutionTimeLimit>PT45M')) {
  if ($xml -notmatch [regex]::Escape($needle)) { throw "verificacao falhou: XML sem '$needle'" }
}
# A acao e somente o powershell apontando para o coletor. A descricao
# menciona Docker (texto explicativo), por isso a checagem olha so o <Exec>.
$actionXml = ([xml]$xml).Task.Actions.Exec
$actionText = ('{0} {1}' -f $actionXml.Command, $actionXml.Arguments)
foreach ($forbidden in @('wsl.exe', 'systemctl', 'gasflow-keepalive', 'gasflow-start')) {
  if ($actionText -match [regex]::Escape($forbidden)) { throw "acao da tarefa nao pode conter '$forbidden'" }
}
if ($actionText -notmatch 'Invoke-BootEvidenceCollector\.ps1') { throw 'acao nao aponta para o coletor' }
Write-Host "OK: '$TaskName' registrada (SYSTEM, BootTrigger, PT${TimeLimitMinutes}M)."
