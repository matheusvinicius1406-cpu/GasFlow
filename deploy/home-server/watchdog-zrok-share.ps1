#requires -Version 5.1
<#
GasFlow Official Zrok Share - watchdog independente.

Executa periodicamente (tarefa agendada propria) e aciona a tarefa existente
`GasFlow Official Zrok Share` SEMENTE quando comprovadamente necessario:

- Supervisor morto (lock ausente/obsoleto ou processo dono inexistente);
- Supervisor vivo porem travado sem processo filho zrok gerenciado por
  `HungThresholdRuns` execucoes consecutivas.

Invariantes:
- Nunca cria, apaga ou recria reserva/share; apenas inicia a tarefa existente;
- Nunca inicia uma segunda instancia quando o supervisor esta vivo;
- Cooldown/backoff evita acionamentos repetidos;
- Logs sem segredo (redacao de tokens);
- Compativel com Windows PowerShell 5.1.
#>
[CmdletBinding()]
param(
    [string]$SupervisorTaskName = 'GasFlow Official Zrok Share',
    [string]$LockPath = 'C:\ProgramData\GasFlow\zrok-share.lock',
    [string]$LogPath = 'C:\ProgramData\GasFlow\logs\zrok-watchdog.log',
    [string]$StatePath = 'C:\ProgramData\GasFlow\zrok-watchdog-state.json',
    [string]$TargetUrl = 'http://127.0.0.1:80',
    [string]$ShareName = 'public:gasflow-server',
    [int]$HungThresholdRuns = 2,
    [int]$CooldownSeconds = 60,
    [int]$StopTimeoutSeconds = 15,
    [int]$MaxLogBytes = 1048576
)

Set-StrictMode -Off
$ErrorActionPreference = 'Stop'

$script:Utf8NoBom = New-Object System.Text.UTF8Encoding -ArgumentList $false

if ($HungThresholdRuns -lt 1) { $HungThresholdRuns = 1 }
if ($CooldownSeconds -lt 0) { $CooldownSeconds = 0 }
if ($StopTimeoutSeconds -lt 1) { $StopTimeoutSeconds = 1 }
if ($MaxLogBytes -lt 1024) { $MaxLogBytes = 1024 }

function Protect-LogText {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return $Text }
    $result = $Text
    $result = [regex]::Replace($result, '(?i)(--share-token(?:\s+|=))("[^"]*"|\S+)', '$1<redacted>')
    $result = [regex]::Replace($result, '(?i)((?:share[-_]?token)"?\s*[:=]\s*"?)[A-Za-z0-9][A-Za-z0-9._-]*', '$1<redacted>')
    $result = [regex]::Replace($result, '(?i)(\btokens\s*=\s*)\[[^\]]*\]', '$1[<redacted>]')
    $result = [regex]::Replace($result, '(?i)(\btoken\s*=\s*)[^\s,;]+', '$1<redacted>')
    return $result
}

function Write-WatchdogLog {
    param(
        [string]$Level,
        [string]$Message
    )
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

function Read-LockMetadata {
    try {
        if (-not (Test-Path -LiteralPath $LockPath)) { return $null }
        $stream = [System.IO.File]::Open($LockPath, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        try {
            $reader = New-Object System.IO.StreamReader -ArgumentList $stream, $true
            $raw = $reader.ReadToEnd()
            $reader.Dispose()
        } finally {
            $stream.Dispose()
        }
        if ([string]::IsNullOrWhiteSpace($raw)) { return $null }
        $metadata = $raw | ConvertFrom-Json
        if (($null -eq $metadata) -or ($null -eq $metadata.pid)) { return $null }
        return $metadata
    } catch {
        return $null
    }
}

function Get-ProcessSnapshot {
    try {
        # Timeout explícito contra WMI/CIM travado no host (ver start-zrok-share.ps1).
        return @(Get-CimInstance Win32_Process -OperationTimeoutSec 15 -ErrorAction Stop |
            Select-Object ProcessId, ParentProcessId, Name, CommandLine, ExecutablePath, CreationDate)
    } catch {
        Write-WatchdogLog WARN ('PROCESS_SNAPSHOT_FAILED {0}' -f $_.Exception.Message)
        return @()
    }
}

function Get-ProcessStartTimeUtc {
    param($ProcessInfo)
    try {
        $value = $ProcessInfo.CreationDate
        if ($null -eq $value) { return [datetime]::MaxValue }
        if ($value -is [datetime]) { return $value.ToUniversalTime() }
        return [System.Management.ManagementDateTimeConverter]::ToDateTime([string]$value).ToUniversalTime()
    } catch {
        return [datetime]::MaxValue
    }
}

function Test-SupervisorAlive {
    param(
        $Metadata,
        $Snapshot
    )
    if ($null -eq $Metadata) {
        $Metadata = Read-LockMetadata
    }
    if ($null -eq $Metadata) { return $false }
    $ownerPid = 0
    if (-not [int]::TryParse([string]$Metadata.pid, [ref]$ownerPid)) { return $false }
    if ($ownerPid -le 0) { return $false }
    $process = @($Snapshot | Where-Object { [int]$_.ProcessId -eq $ownerPid }) | Select-Object -First 1
    if ($null -eq $process) { return $false }
    if ($process.Name -notmatch '^(?i:powershell|pwsh)\.exe$') { return $false }
    if ([string]$process.CommandLine -notmatch '(?i)start-zrok-share\.ps1') { return $false }
    if (($null -ne $Metadata.processStartFileTimeUtc) -and ([string]$Metadata.processStartFileTimeUtc -ne '')) {
        try {
            $actual = (Get-ProcessStartTimeUtc -ProcessInfo $process).ToFileTimeUtc()
            $stored = [int64]$Metadata.processStartFileTimeUtc
            if ([Math]::Abs($actual - $stored) -gt 20000000) { return $false }
        } catch {
            return $false
        }
    }
    return $true
}

function Test-ManagedWorkerAlive {
    param($Snapshot)
    $escapedTarget = [regex]::Escape($TargetUrl)
    $escapedName = [regex]::Escape($ShareName)
    foreach ($process in @($Snapshot)) {
        if ($process.Name -ine 'zrok.exe') { continue }
        $cmd = [string]$process.CommandLine
        if ([string]::IsNullOrWhiteSpace($cmd)) { continue }
        if (($cmd -match ('(?i)share\s+public\s+' + $escapedTarget + '(\s|$)')) -or
            ($cmd -match ('(?i)' + $escapedName)) -or
            ($cmd -match '(?i)--subordinate')) {
            return $true
        }
    }
    return $false
}

function Read-WatchdogState {
    try {
        if (-not (Test-Path -LiteralPath $StatePath)) {
            return [pscustomobject]@{ consecutiveMissingWorker = 0; lastRecoveryUtc = '' }
        }
        $raw = [System.IO.File]::ReadAllText($StatePath, $script:Utf8NoBom)
        if ([string]::IsNullOrWhiteSpace($raw)) {
            return [pscustomobject]@{ consecutiveMissingWorker = 0; lastRecoveryUtc = '' }
        }
        $parsed = $raw | ConvertFrom-Json
        if ($null -eq $parsed) {
            return [pscustomobject]@{ consecutiveMissingWorker = 0; lastRecoveryUtc = '' }
        }
        return [pscustomobject]@{
            consecutiveMissingWorker = [int]$parsed.consecutiveMissingWorker
            lastRecoveryUtc = [string]$parsed.lastRecoveryUtc
        }
    } catch {
        return [pscustomobject]@{ consecutiveMissingWorker = 0; lastRecoveryUtc = '' }
    }
}

function Write-WatchdogState {
    param([int]$ConsecutiveMissingWorker, [string]$LastRecoveryUtc)
    try {
        $dir = Split-Path -Parent $StatePath
        if ($dir -and (-not (Test-Path -LiteralPath $dir))) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        $json = ([ordered]@{
            consecutiveMissingWorker = $ConsecutiveMissingWorker
            lastRecoveryUtc = $LastRecoveryUtc
            updatedAtUtc = (Get-Date).ToUniversalTime().ToString('o')
        } | ConvertTo-Json -Compress)
        [System.IO.File]::WriteAllText($StatePath, $json, $script:Utf8NoBom)
    } catch {
        Write-WatchdogLog WARN ('STATE_WRITE_FAILED {0}' -f $_.Exception.Message)
    }
}

function Test-CooldownElapsed {
    param([string]$LastRecoveryUtc)
    if ([string]::IsNullOrWhiteSpace($LastRecoveryUtc)) { return $true }
    try {
        $last = [datetime]::Parse($LastRecoveryUtc, [System.Globalization.CultureInfo]::InvariantCulture, [System.Globalization.DateTimeStyles]::RoundtripKind).ToUniversalTime()
        return (((Get-Date).ToUniversalTime() - $last).TotalSeconds -ge $CooldownSeconds)
    } catch {
        return $true
    }
}

function Invoke-TaskRecovery {
    param(
        [bool]$TaskRunning,
        [string]$Reason
    )
    Write-WatchdogLog WARN ('RECOVERY_TRIGGER reason={0} task={1} taskRunning={2}' -f $Reason, $SupervisorTaskName, $TaskRunning)
    if ($TaskRunning) {
        try {
            Stop-ScheduledTask -TaskName $SupervisorTaskName -ErrorAction Stop
        } catch {
            Write-WatchdogLog WARN ('TASK_STOP_FAILED {0}' -f $_.Exception.Message)
        }
        $deadline = (Get-Date).AddSeconds($StopTimeoutSeconds)
        while ((Get-Date) -lt $deadline) {
            Start-Sleep -Milliseconds 500
            $current = Get-ScheduledTask -TaskName $SupervisorTaskName -ErrorAction SilentlyContinue
            if (($null -eq $current) -or ($current.State -ne 'Running')) { break }
        }
    }
    Start-ScheduledTask -TaskName $SupervisorTaskName -ErrorAction Stop
    Write-WatchdogLog INFO ('RECOVERY_STARTED task={0}' -f $SupervisorTaskName)
}

try {
    $snapshot = Get-ProcessSnapshot
    $metadata = Read-LockMetadata
    $state = Read-WatchdogState
    $task = Get-ScheduledTask -TaskName $SupervisorTaskName -ErrorAction SilentlyContinue
    if ($null -eq $task) {
        Write-WatchdogLog ERROR ('TASK_NOT_FOUND task={0}' -f $SupervisorTaskName)
        exit 1
    }
    $taskRunning = ([string]$task.State -eq 'Running')
    $supervisorAlive = Test-SupervisorAlive -Metadata $metadata -Snapshot $snapshot
    $workerAlive = Test-ManagedWorkerAlive -Snapshot $snapshot

    if ($supervisorAlive -and $workerAlive) {
        if ($state.consecutiveMissingWorker -ne 0) {
            Write-WatchdogLog INFO 'STATE_RESET supervisor_and_worker_alive'
            Write-WatchdogState -ConsecutiveMissingWorker 0 -LastRecoveryUtc $state.lastRecoveryUtc
        }
        exit 0
    }

    if ($supervisorAlive -and (-not $workerAlive)) {
        $missing = [int]$state.consecutiveMissingWorker + 1
        if ($missing -lt $HungThresholdRuns) {
            Write-WatchdogLog WARN ('WORKER_MISSING count={0}/{1} supervisor_pid={2}' -f $missing, $HungThresholdRuns, $metadata.pid)
            Write-WatchdogState -ConsecutiveMissingWorker $missing -LastRecoveryUtc $state.lastRecoveryUtc
            exit 0
        }
        if (-not (Test-CooldownElapsed -LastRecoveryUtc $state.lastRecoveryUtc)) {
            Write-WatchdogLog INFO 'RECOVERY_SKIPPED cooldown_active'
            exit 0
        }
        Invoke-TaskRecovery -TaskRunning $taskRunning -Reason 'supervisor_hung_without_worker'
        Write-WatchdogState -ConsecutiveMissingWorker 0 -LastRecoveryUtc (Get-Date).ToUniversalTime().ToString('o')
        exit 0
    }

    if (-not (Test-CooldownElapsed -LastRecoveryUtc $state.lastRecoveryUtc)) {
        Write-WatchdogLog INFO 'RECOVERY_SKIPPED cooldown_active supervisor_dead'
        exit 0
    }
    Invoke-TaskRecovery -TaskRunning $taskRunning -Reason 'supervisor_dead'
    Write-WatchdogState -ConsecutiveMissingWorker 0 -LastRecoveryUtc (Get-Date).ToUniversalTime().ToString('o')
    exit 0
} catch {
    Write-WatchdogLog ERROR ('WATCHDOG_ERROR {0}' -f $_.Exception.Message)
    exit 1
}
