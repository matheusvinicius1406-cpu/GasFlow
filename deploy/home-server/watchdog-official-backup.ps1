param(
    [string]$BackupRoot = 'C:\GasFlowBackups\official',
    [string]$StateDir = 'C:\ProgramData\GasFlow',
    [string]$IdentityPath = 'C:\ProgramData\GasFlow\backup-ssd.identity.json',
    [string]$TaskName = 'GasFlow Official Backup',
    [int]$MaxAgeHours = 26,
    [int]$MaxConsecutiveFailures = 2,
    [string]$VerifyScript = (Join-Path $PSScriptRoot 'verify-official-backup.ps1'),
    [string]$LogPath = 'C:\ProgramData\GasFlow\logs\backup-watchdog.log',
    [string]$StatePath = 'C:\ProgramData\GasFlow\backup-watchdog-state.json',
    [int]$MaxLogBytes = 1048576,
    [switch]$SkipSsdCheck,
    [switch]$SkipTaskCheck
)

# GasFlow — watchdog do backup oficial (SOMENTE LEITURA).
#
# Verifica:
# - o bundle oficial valido mais novo, hashes e idade (verify-official-backup.ps1);
# - o historico backup-status.jsonl (ultima execucao e falhas recorrentes);
# - a ultima execucao da tarefa agendada (GasFlow Official Backup);
# - a identidade, disponibilidade e cifragem do SSD externo e a presenca da
#   copia do bundle mais novo no SSD (via backup-ssd.identity.json);
# - o ultimo resultado da sincronizacao externa (ssd-sync-status.jsonl).
#
# Nao executa backup, nao copia nada, nao instala tarefas e nao apaga arquivos.
# Registra log e estado sem vazar segredos (redacao de token/senha/chave).
# Compativel com Windows PowerShell 5.1.
#
# Exit: 0 = OK; 1 = ALERTA (backup ausente/invalido/vencido ou falhas
#       recorrentes); 2 = AVISO (SSD ausente/sem cifragem, copia externa
#       pendente, tarefa sem execucao recente) — verificar e agir.

$ErrorActionPreference = 'Stop'
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$script:Problems = New-Object System.Collections.ArrayList
$script:Warnings = New-Object System.Collections.ArrayList

if ($MaxLogBytes -lt 1024) { $MaxLogBytes = 1024 }
if ($MaxConsecutiveFailures -lt 1) { $MaxConsecutiveFailures = 1 }

function Protect-LogText {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return $Text }
    $result = $Text
    $result = [regex]::Replace($result, '(?i)((?:password|passwd|senha|token|secret|api[_-]?key|authorization)\s*[:=]\s*)[^\s,;"]+', '$1<redacted>')
    $result = [regex]::Replace($result, '(?i)(bearer\s+)[A-Za-z0-9._\-]+', '$1<redacted>')
    $result = [regex]::Replace($result, '(?i)(--(?:share-token|token)\s+)[^\s]+', '$1<redacted>')
    return $result
}

function Write-WatchdogLog {
    param([string]$Level, [string]$Message)
    $safe = Protect-LogText -Text $Message
    $line = '{0} [{1}] {2}' -f (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss.fffK'), $Level, $safe
    try {
        $dir = Split-Path -Parent $LogPath
        if ($dir -and (-not (Test-Path -LiteralPath $dir))) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        if ((Test-Path -LiteralPath $LogPath) -and ((Get-Item -LiteralPath $LogPath).Length -ge $MaxLogBytes)) {
            $backup = $LogPath + '.1'
            if (Test-Path -LiteralPath $backup) { Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue }
            Move-Item -LiteralPath $LogPath -Destination $backup -Force -ErrorAction SilentlyContinue
        }
        [System.IO.File]::AppendAllText($LogPath, $line + [Environment]::NewLine, $script:Utf8NoBom)
    } catch { }
}

function Add-Problem([string]$Message) {
    [void]$script:Problems.Add($Message)
}

function Add-Warning([string]$Message) {
    [void]$script:Warnings.Add($Message)
}

function Test-BundleFiles([string]$dir) {
    if (-not (Test-Path -LiteralPath $dir)) { return $false }
    $names = @(Get-ChildItem -LiteralPath $dir -File | Select-Object -ExpandProperty Name)
    foreach ($r in @('manifest.json', 'SHA256SUMS', 'MANIFEST.sha256', 'STATUS')) {
        if ($names -notcontains $r) { return $false }
    }
    return ((Get-Content -Raw -LiteralPath (Join-Path $dir 'STATUS')).Trim() -eq 'COMPLETO')
}

function Get-LastBackupHistory {
    $path = Join-Path $StateDir 'backup-status.jsonl'
    $result = [pscustomobject]@{ Exists = $false; Last = $null; ConsecutiveFailures = 0 }
    if (-not (Test-Path -LiteralPath $path)) { return $result }
    $lines = @(Get-Content -LiteralPath $path -ErrorAction SilentlyContinue | Where-Object { $_.Trim() -ne '' })
    if ($lines.Count -eq 0) { return $result }
    $entries = @()
    foreach ($line in $lines) {
        try { $entries += ($line | ConvertFrom-Json) } catch { }
    }
    if ($entries.Count -eq 0) { return $result }
    $last = $entries[$entries.Count - 1]
    $consecutive = 0
    for ($i = $entries.Count - 1; $i -ge 0; $i--) {
        if ([string]$entries[$i].status -eq 'COMPLETO' -and [int]$entries[$i].exit_code -eq 0) { break }
        $consecutive++
    }
    return [pscustomobject]@{ Exists = $true; Last = $last; ConsecutiveFailures = $consecutive }
}

function Get-LastSyncStatus {
    $path = Join-Path $StateDir 'ssd-sync-status.jsonl'
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $lines = @(Get-Content -LiteralPath $path -ErrorAction SilentlyContinue | Where-Object { $_.Trim() -ne '' })
    if ($lines.Count -eq 0) { return $null }
    try { return ($lines[$lines.Count - 1] | ConvertFrom-Json) } catch { return $null }
}

function Get-SsdInfo {
    if (-not (Test-Path -LiteralPath $IdentityPath)) {
        return [pscustomobject]@{ State = 'IDENTITY_MISSING' }
    }
    try {
        $identity = Get-Content -Raw -LiteralPath $IdentityPath | ConvertFrom-Json
    } catch {
        return [pscustomobject]@{ State = 'IDENTITY_INVALID' }
    }
    if (-not $identity.volume_guid -or -not $identity.root_dir) {
        return [pscustomobject]@{ State = 'IDENTITY_INVALID' }
    }
    $volume = $null
    try {
        $volume = @(Get-Volume -ErrorAction Stop | Where-Object {
            $_.DriveLetter -and $_.UniqueId -and $_.UniqueId -match [regex]::Escape([string]$identity.volume_guid)
        }) | Select-Object -First 1
    } catch { }
    if ($null -eq $volume) {
        return [pscustomobject]@{ State = 'ABSENT' }
    }
    $destRoot = Join-Path ("{0}:\{1}" -f $volume.DriveLetter, $identity.root_dir) 'official'
    $protected = $false
    try {
        $bl = Get-BitLockerVolume -MountPoint ("{0}:" -f $volume.DriveLetter) -ErrorAction Stop
        $protected = ($bl.ProtectionStatus -eq 'On')
    } catch { $protected = $false }
    return [pscustomobject]@{
        State        = 'OK'
        DriveLetter  = [string]$volume.DriveLetter
        Destination  = $destRoot
        Encrypted    = $protected
        HealthStatus = [string]$volume.HealthStatus
    }
}

function Get-LatestLocalValidBundle {
    # Ultimo bundle local valido (mesmas regras de verify-official-backup.ps1).
    $verifyOut = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $VerifyScript -BackupRoot $BackupRoot -MaxAgeHours $MaxAgeHours 2>&1
    $verifyExit = $LASTEXITCODE
    $text = (($verifyOut | Out-String).Trim())
    $status = ''
    $latest = ''
    foreach ($line in ($text -split "`r?`n")) {
        if ($line -match '^STATUS=(.+)$') { $status = $Matches[1].Trim() }
        if ($line -match '^LATEST_VALID_BUNDLE=(.+)$') { $latest = $Matches[1].Trim() }
    }
    return [pscustomobject]@{
        ExitCode = $verifyExit
        Status   = $status
        Latest   = $latest
        Text     = $text
    }
}

try {
    # 1) Integridade, hashes e idade do backup local (RPO).
    if (-not (Test-Path -LiteralPath $VerifyScript)) {
        Add-Problem ('VERIFY_SCRIPT_MISSING path={0}' -f $VerifyScript)
        Write-WatchdogLog ERROR ('VERIFY_SCRIPT_MISSING path={0}' -f $VerifyScript)
    } else {
        $verify = Get-LatestLocalValidBundle
        if ($verify.ExitCode -eq 0) {
            Write-WatchdogLog INFO ('BACKUP_VERIFY=OK status={0}' -f $verify.Status)
        } elseif ($verify.ExitCode -eq 1) {
            Add-Problem ('BACKUP_INVALID status={0}' -f $verify.Status)
            Write-WatchdogLog ERROR ('BACKUP_INVALID status={0}' -f $verify.Status)
        } else {
            Add-Problem ('BACKUP_UNHEALTHY status={0} exit={1}' -f $verify.Status, $verify.ExitCode)
            Write-WatchdogLog ERROR ('BACKUP_UNHEALTHY status={0} exit={1}' -f $verify.Status, $verify.ExitCode)
        }
    }

    # 2) Historico de execucoes (ultima e falhas recorrentes).
    $history = Get-LastBackupHistory
    $consecutiveFailures = 0
    if (-not $history.Exists) {
        Add-Warning 'BACKUP_HISTORY_MISSING'
        Write-WatchdogLog WARN 'BACKUP_HISTORY_MISSING'
    } else {
        $consecutiveFailures = [int]$history.ConsecutiveFailures
        $last = $history.Last
        if ($consecutiveFailures -ge $MaxConsecutiveFailures) {
            Add-Problem ('BACKUP_RECURRING_FAILURES consecutive={0} limit={1}' -f $consecutiveFailures, $MaxConsecutiveFailures)
            Write-WatchdogLog ERROR ('BACKUP_RECURRING_FAILURES consecutive={0} limit={1}' -f $consecutiveFailures, $MaxConsecutiveFailures)
        } elseif ($consecutiveFailures -gt 0) {
            Add-Warning ('BACKUP_LAST_RUN_FAILED consecutive={0} reason={1}' -f $consecutiveFailures, [string]$last.reason)
            Write-WatchdogLog WARN ('BACKUP_LAST_RUN_FAILED consecutive={0} reason={1}' -f $consecutiveFailures, [string]$last.reason)
        } else {
            Write-WatchdogLog INFO ('BACKUP_LAST_RUN=OK bundle={0}' -f [string]$last.bundle_id)
        }
    }

    # 3) Ultima execucao da tarefa agendada.
    $taskState = 'SKIPPED'
    $taskLastResult = $null
    if (-not $SkipTaskCheck) {
        try {
            $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
            $info = Get-ScheduledTaskInfo -TaskName $TaskName
            $taskState = [string]$task.State
            $taskLastResult = $info.LastTaskResult
            if ($null -eq $info.LastRunTime -or $info.LastRunTime -eq [datetime]::MinValue) {
                Add-Warning ('TASK_NEVER_RAN task={0}' -f $TaskName)
                Write-WatchdogLog WARN ('TASK_NEVER_RAN task={0}' -f $TaskName)
            } elseif (((Get-Date) - $info.LastRunTime).TotalHours -gt $MaxAgeHours) {
                Add-Warning ('TASK_STALE task={0} last_run={1:o} age_hours={2}' -f $TaskName, $info.LastRunTime, [math]::Round(((Get-Date) - $info.LastRunTime).TotalHours, 2))
                Write-WatchdogLog WARN ('TASK_STALE task={0} last_run={1:o}' -f $TaskName, $info.LastRunTime)
            } elseif ([int]$info.LastTaskResult -ne 0) {
                Add-Warning ('TASK_LAST_RESULT_NONZERO task={0} result={1}' -f $TaskName, $info.LastTaskResult)
                Write-WatchdogLog WARN ('TASK_LAST_RESULT_NONZERO task={0} result={1}' -f $TaskName, $info.LastTaskResult)
            } else {
                Write-WatchdogLog INFO ('TASK_LAST_RUN=OK task={0} result=0' -f $TaskName)
            }
        } catch {
            Add-Warning ('TASK_NOT_FOUND task={0}' -f $TaskName)
            Write-WatchdogLog WARN ('TASK_NOT_FOUND task={0}' -f $TaskName)
        }
    }

    # 4) SSD externo: identidade, disponibilidade, cifragem e copia do bundle.
    if (-not $SkipSsdCheck) {
        $ssd = Get-SsdInfo
        if ($ssd.State -eq 'OK') {
            Write-WatchdogLog INFO ('SSD_STATE=OK drive={0}: health={1} encrypted={2}' -f $ssd.DriveLetter, $ssd.HealthStatus, $ssd.Encrypted)
            if (-not $ssd.Encrypted) {
                Add-Warning 'SSD_ENCRYPTION_OFF'
                Write-WatchdogLog WARN 'SSD_ENCRYPTION_OFF'
            }
            if ($ssd.HealthStatus -ne 'Healthy') {
                Add-Problem ('SSD_UNHEALTHY health={0}' -f $ssd.HealthStatus)
                Write-WatchdogLog ERROR ('SSD_UNHEALTHY health={0}' -f $ssd.HealthStatus)
            }
            if ($verify -and $verify.Latest) {
                $latestName = Split-Path -Leaf $verify.Latest
                $ssdBundle = Join-Path $ssd.Destination $latestName
                if (-not (Test-BundleFiles $ssdBundle)) {
                    Add-Warning ('SSD_COPY_PENDING bundle={0}' -f $latestName)
                    Write-WatchdogLog WARN ('SSD_COPY_PENDING bundle={0}' -f $latestName)
                } else {
                    Write-WatchdogLog INFO ('SSD_COPY=PRESENT bundle={0}' -f $latestName)
                }
            }
        } elseif ($ssd.State -eq 'ABSENT') {
            Add-Warning 'SSD_ABSENT'
            Write-WatchdogLog WARN 'SSD_ABSENT'
        } else {
            Add-Warning ('SSD_{0}' -f $ssd.State)
            Write-WatchdogLog WARN ('SSD_{0}' -f $ssd.State)
        }
        $lastSync = Get-LastSyncStatus
        if ($null -ne $lastSync) {
            if ([string]$lastSync.status -notin @('SYNC_COMPLETED', 'UP_TO_DATE')) {
                Add-Warning ('SSD_SYNC_LAST_STATUS={0}' -f [string]$lastSync.status)
                Write-WatchdogLog WARN ('SSD_SYNC_LAST_STATUS={0}' -f [string]$lastSync.status)
            } else {
                Write-WatchdogLog INFO ('SSD_SYNC_LAST_STATUS={0}' -f [string]$lastSync.status)
            }
        }
    }

    # Resumo + estado.
    if ($script:Problems.Count -gt 0) {
        $finalStatus = 'ALERT'
        $exitCode = 1
    } elseif ($script:Warnings.Count -gt 0) {
        $finalStatus = 'WARN'
        $exitCode = 2
    } else {
        $finalStatus = 'OK'
        $exitCode = 0
    }

    $state = [ordered]@{
        status                = $finalStatus
        problems              = @($script:Problems)
        warnings              = @($script:Warnings)
        consecutiveFailures   = $consecutiveFailures
        taskState             = $taskState
        taskLastResult        = $taskLastResult
        updatedAt             = (Get-Date).ToString('o')
    }
    try {
        $stateDirPath = Split-Path -Parent $StatePath
        if ($stateDirPath -and (-not (Test-Path -LiteralPath $stateDirPath))) {
            New-Item -ItemType Directory -Force -Path $stateDirPath | Out-Null
        }
        [System.IO.File]::WriteAllText($StatePath, (($state | ConvertTo-Json -Depth 5) + "`n"), $script:Utf8NoBom)
    } catch {
        Write-WatchdogLog WARN ('STATE_WRITE_FAILED {0}' -f $_.Exception.Message)
    }

    foreach ($p in $script:Problems) { Write-Output ("PROBLEM={0}" -f $p) }
    foreach ($w in $script:Warnings) { Write-Output ("WARNING={0}" -f $w) }
    Write-Output ("STATUS={0}" -f $finalStatus)
    Write-WatchdogLog INFO ('STATUS={0} exit={1}' -f $finalStatus, $exitCode)
    exit $exitCode
} catch {
    Write-WatchdogLog ERROR ('WATCHDOG_ERROR {0}' -f $_.Exception.Message)
    Write-Output 'STATUS=ERROR'
    exit 1
}
