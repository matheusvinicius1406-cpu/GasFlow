param(
    [switch]$Apply
)

# Consolida as tarefas de backup do Home Server.
# DRY-RUN por padrao: sem -Apply nada e alterado.
# Com -Apply: exporta o XML das tarefas afetadas para rollback e desabilita
# APENAS as duas tarefas legadas duplicadas do pipeline P09.4/WSL:
#   - GasFlow Backup Internal
#   - GasFlow Backup Internal Watchdog
# As tarefas oficiais (GasFlow Official Backup / SSD Sync / Zrok) nao sao tocadas.

$ErrorActionPreference = 'Stop'

$legacy = @('GasFlow Backup Internal', 'GasFlow Backup Internal Watchdog')
$plan = @()

foreach ($name in $legacy) {
    $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($null -eq $task) {
        $plan += [pscustomobject]@{ Task = $name; Exists = $false; State = 'ABSENT'; Action = 'NONE' }
        continue
    }
    $action = if ($task.State -eq 'Disabled') { 'ALREADY_DISABLED' } else { 'DISABLE' }
    $plan += [pscustomobject]@{ Task = $name; Exists = $true; State = [string]$task.State; Action = $action }
}

$plan | ForEach-Object { Write-Output ("PLAN task={0} exists={1} state={2} action={3}" -f $_.Task, $_.Exists, $_.State, $_.Action) }
$toDisable = @($plan | Where-Object { $_.Action -eq 'DISABLE' })

if ($toDisable.Count -eq 0) {
    Write-Output 'RESULT=ALREADY_CONSOLIDATED'
    exit 0
}

if (-not $Apply) {
    Write-Output ("DRY_RUN=NO_CHANGES tasks_to_disable={0}" -f $toDisable.Count)
    Write-Output ("RUN_AGAIN_WITH=-Apply (exige autorizacao do proprietario; backup={0})" -f 'C:\ProgramData\GasFlow\task-backups\<timestamp>')
    exit 0
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupDir = Join-Path 'C:\ProgramData\GasFlow\task-backups' $stamp
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

foreach ($item in $toDisable) {
    $xml = Export-ScheduledTask -TaskName $item.Task
    $safe = $item.Task -replace '[^A-Za-z0-9_-]', '_'
    Set-Content -Path (Join-Path $backupDir "$safe.xml") -Value $xml -Encoding utf8
}

foreach ($item in $toDisable) {
    Disable-ScheduledTask -TaskName $item.Task | Out-Null
    Write-Output ("DISABLED={0}" -f $item.Task)
}
Write-Output "BACKUP_XML=$backupDir"
Write-Output 'ROLLBACK: Enable-ScheduledTask -TaskName "GasFlow Backup Internal"; Enable-ScheduledTask -TaskName "GasFlow Backup Internal Watchdog"'
Write-Output 'RESULT=CONSOLIDATED'
