#requires -Version 5.1
<#
GasFlow Official Zrok Share - supervisor persistente.

Mantem o share publico oficial em primeiro plano (filho direto deste processo) e
permanece em execucao enquanto a tarefa agendada estiver ativa.

Estrategia de recuperacao:
- Consulta os shares ativos no controller (`zrok list shares --json`);
- Se o share reservado public:gasflow-server ja existir, religa um worker
  `--subordinate --share-token <token>` ao share existente (sem apagar/recriar);
- Somente cria um share novo com `--headless --name-selection public:gasflow-server`
  quando nenhum share correspondente existe no controller;
- O worker recebe o canal de controle por stdin; se o supervisor cair, o EOF
  encerra o worker com codigo 0 e o proximo supervisor religa o mesmo share.

Invariantes:
- Uma unica instancia efetiva do share oficial (PID/linha de comando/arvore);
- Lock atomico com PID + inicio do processo e recuperacao de lock obsoleto;
- Nunca apaga shares nem recria a reserva do nome;
- Reconhece/limpa duplicatas legadas antes de iniciar;
- Reinicio controlado com backoff exponencial limitado;
- Logs rotativos por tamanho;
- Compativel com Windows PowerShell 5.1.
#>
[CmdletBinding()]
param(
    [string]$ZrokPath = 'C:\ProgramData\GasFlow\bin\zrok.exe',
    [string]$LogDir = 'C:\ProgramData\GasFlow\logs',
    [string]$LockPath = 'C:\ProgramData\GasFlow\zrok-share.lock',
    [string]$TargetUrl = 'http://127.0.0.1:80',
    [string]$ShareName = 'public:gasflow-server',
    [string]$PublicHost = 'gasflow-server.shares.zrok.io',
    [int]$ShareLookupTimeoutSeconds = 30,
    [int]$MaxLogBytes = 5242880,
    [int]$MaxLogFiles = 5,
    [int]$RestartDelaySeconds = 5,
    [int]$MaxRestartDelaySeconds = 60,
    [int]$StopTimeoutSeconds = 10,
    [int]$DuplicateCheckIntervalSeconds = 30,
    [int]$HealthyRunSeconds = 120,
    [int]$HealthCheckIntervalSeconds = 30,
    [int]$HealthCheckTimeoutSeconds = 10,
    [int]$HealthCheckFailureThreshold = 3,
    [int]$HealthCheckStartupGraceSeconds = 25
)

Set-StrictMode -Off
$ErrorActionPreference = 'Stop'

$script:LogFile = Join-Path $LogDir 'zrok-share.log'
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding -ArgumentList $false
$script:LockStatus = 'UNKNOWN'
$script:ActiveManagedPid = 0
$script:ActiveShareToken = ''

if ($MaxLogBytes -lt 1024) { $MaxLogBytes = 1024 }
if ($MaxLogFiles -lt 2) { $MaxLogFiles = 2 }
if ($StopTimeoutSeconds -lt 1) { $StopTimeoutSeconds = 1 }
if ($RestartDelaySeconds -lt 1) { $RestartDelaySeconds = 1 }
if ($MaxRestartDelaySeconds -lt $RestartDelaySeconds) { $MaxRestartDelaySeconds = $RestartDelaySeconds }
if ($DuplicateCheckIntervalSeconds -lt 5) { $DuplicateCheckIntervalSeconds = 5 }
if ($ShareLookupTimeoutSeconds -lt 5) { $ShareLookupTimeoutSeconds = 5 }
if ($HealthCheckIntervalSeconds -lt 5) { $HealthCheckIntervalSeconds = 5 }
if ($HealthCheckTimeoutSeconds -lt 1) { $HealthCheckTimeoutSeconds = 1 }
if ($HealthCheckFailureThreshold -lt 1) { $HealthCheckFailureThreshold = 1 }
if ($HealthCheckStartupGraceSeconds -lt 0) { $HealthCheckStartupGraceSeconds = 0 }

function Invoke-LogRotation {
    for ($i = $MaxLogFiles - 1; $i -ge 1; $i--) {
        $destination = '{0}.{1}' -f $script:LogFile, $i
        if ($i -eq 1) {
            $source = $script:LogFile
        } else {
            $source = '{0}.{1}' -f $script:LogFile, ($i - 1)
        }
        try {
            if (Test-Path -LiteralPath $source) {
                if (Test-Path -LiteralPath $destination) {
                    Remove-Item -LiteralPath $destination -Force -ErrorAction SilentlyContinue
                }
                Move-Item -LiteralPath $source -Destination $destination -Force -ErrorAction SilentlyContinue
            }
        } catch { }
    }
}

function Protect-LogText {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return $Text }
    $result = $Text
    if (-not [string]::IsNullOrWhiteSpace($script:ActiveShareToken)) {
        $result = $result.Replace($script:ActiveShareToken, '<redacted>')
    }
    # `--share-token <token>` (com ou sem aspas, separado por espaco ou '=').
    $result = [regex]::Replace($result, '(?i)(--share-token(?:\s+|=))("[^"]*"|\S+)', '$1<redacted>')
    # `share-token=...`, `shareToken: "..."`, `share_token=...`.
    $result = [regex]::Replace($result, '(?i)((?:share[-_]?token)"?\s*[:=]\s*"?)[A-Za-z0-9][A-Za-z0-9._-]*', '$1<redacted>')
    # `tokens=[a,b]`.
    $result = [regex]::Replace($result, '(?i)(\btokens\s*=\s*)\[[^\]]*\]', '$1[<redacted>]')
    # `token=...`.
    $result = [regex]::Replace($result, '(?i)(\btoken\s*=\s*)[^\s,;]+', '$1<redacted>')
    return $result
}

function Repair-HistoricalLogs {
    $files = New-Object System.Collections.ArrayList
    if (Test-Path -LiteralPath $script:LogFile) { [void]$files.Add($script:LogFile) }
    for ($i = 1; $i -lt $MaxLogFiles; $i++) {
        $candidate = '{0}.{1}' -f $script:LogFile, $i
        if (Test-Path -LiteralPath $candidate) { [void]$files.Add($candidate) }
    }
    foreach ($file in $files) {
        try {
            $original = [System.IO.File]::ReadAllText($file, $script:Utf8NoBom)
            $clean = Protect-LogText -Text $original
            if ($clean -ne $original) {
                [System.IO.File]::WriteAllText($file, $clean, $script:Utf8NoBom)
            }
        } catch { }
    }
}

function Write-Log {
    param(
        [string]$Level,
        [string]$Message
    )
    $Message = Protect-LogText -Text $Message
    $line = '{0} [{1}] {2}' -f (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss.fffK'), $Level, $Message
    try {
        if (-not (Test-Path -LiteralPath $LogDir)) {
            New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
        }
        if ((Test-Path -LiteralPath $script:LogFile) -and ((Get-Item -LiteralPath $script:LogFile).Length -ge $MaxLogBytes)) {
            Invoke-LogRotation
        }
        [System.IO.File]::AppendAllText($script:LogFile, $line + [Environment]::NewLine, $script:Utf8NoBom)
    } catch { }
    Write-Host $line
}

function Get-ProcessSnapshot {
    try {
        # Timeout explícito: neste host o WMI/CIM pode travar por minutos
        # sob pressão de memória; sem limite o supervisor inteiro congela
        # (nem o loop de saúde nem a rotação de log andam).
        return @(Get-CimInstance Win32_Process -OperationTimeoutSec 15 -ErrorAction Stop |
            Select-Object ProcessId, ParentProcessId, Name, CommandLine, ExecutablePath, CreationDate)
    } catch {
        Write-Log WARN ("PROCESS_SNAPSHOT_FAILED {0}" -f $_.Exception.Message)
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

function Get-DescendantProcessIds {
    param(
        [int]$RootPid,
        $Snapshot
    )
    $childrenByParent = @{}
    foreach ($process in @($Snapshot)) {
        $parentPid = [int]$process.ParentProcessId
        if (-not $childrenByParent.ContainsKey($parentPid)) {
            $childrenByParent[$parentPid] = New-Object System.Collections.ArrayList
        }
        [void]$childrenByParent[$parentPid].Add([int]$process.ProcessId)
    }
    $result = New-Object System.Collections.ArrayList
    $queue = New-Object System.Collections.Queue
    $queue.Enqueue($RootPid)
    while ($queue.Count -gt 0) {
        $current = [int]$queue.Dequeue()
        if ($childrenByParent.ContainsKey($current)) {
            foreach ($childPid in @($childrenByParent[$current])) {
                if (-not $result.Contains([int]$childPid)) {
                    [void]$result.Add([int]$childPid)
                    $queue.Enqueue([int]$childPid)
                }
            }
        }
    }
    return @($result)
}

function Test-ExactShareCommandLine {
    param([string]$CommandLine)
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    $commonPatterns = @(
        ('(?i)(^|\s|"|\\)zrok\.exe"?\s+share\s+public\s+' + [regex]::Escape($TargetUrl) + '(\s|$)'),
        '(?i)(\s|^)--backend-mode\s+proxy(\s|$)'
    )
    foreach ($pattern in $commonPatterns) {
        if ($CommandLine -notmatch $pattern) { return $false }
    }
    $legacy = $true
    foreach ($pattern in @(
        '(?i)(\s|^)--headless(\s|$)',
        ('(?i)(\s|^)--name-selection\s+' + [regex]::Escape($ShareName) + '(\s|$)')
    )) {
        if ($CommandLine -notmatch $pattern) { $legacy = $false }
    }
    if ($legacy) { return $true }
    $worker = $true
    foreach ($pattern in @(
        '(?i)(\s|^)--subordinate(\s|$)',
        '(?i)(\s|^)--share-token\s+[A-Za-z0-9]+(\s|$)'
    )) {
        if ($CommandLine -notmatch $pattern) { $worker = $false }
    }
    return $worker
}

function Test-LegacyShareCommandLine {
    param([string]$CommandLine)
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    if (-not (Test-ExactShareCommandLine -CommandLine $CommandLine)) { return $false }
    if ($CommandLine -notmatch '(?i)(\s|^)--headless(\s|$)') { return $false }
    if ($CommandLine -notmatch ('(?i)(\s|^)--name-selection\s+' + [regex]::Escape($ShareName) + '(\s|$)')) { return $false }
    return $true
}

function Test-WorkerShareCommandLine {
    param([string]$CommandLine)
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    if (-not (Test-ExactShareCommandLine -CommandLine $CommandLine)) { return $false }
    if ($CommandLine -notmatch '(?i)(\s|^)--subordinate(\s|$)') { return $false }
    if ($CommandLine -notmatch '(?i)(\s|^)--share-token\s+[A-Za-z0-9]+(\s|$)') { return $false }
    return $true
}

function Test-ManagedShareCommandLine {
    param([string]$CommandLine)
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    if (Test-ExactShareCommandLine -CommandLine $CommandLine) { return $true }
    if ($CommandLine -match ('(?i)share\s+public\s+' + [regex]::Escape($TargetUrl) + '(\s|$)')) { return $true }
    if ($CommandLine -match '(?i)gasflow-server') { return $true }
    return $false
}

function Get-ManagedZrokProcesses {
    param($Snapshot = $null)
    if ($null -eq $Snapshot) { $Snapshot = Get-ProcessSnapshot }
    $managed = New-Object System.Collections.ArrayList
    foreach ($process in @($Snapshot)) {
        if ($process.Name -ieq 'zrok.exe') {
            if (Test-ManagedShareCommandLine -CommandLine ([string]$process.CommandLine)) {
                [void]$managed.Add($process)
            }
        }
    }
    return @($managed)
}

function Stop-ManagedProcessTree {
    param(
        [int]$RootPid,
        [int[]]$ProtectedPids = @()
    )
    if ($RootPid -le 0) { return }
    if ($ProtectedPids -contains $RootPid) { return }
    $snapshot = Get-ProcessSnapshot
    $targets = New-Object System.Collections.ArrayList
    foreach ($descendantPid in @(Get-DescendantProcessIds -RootPid $RootPid -Snapshot $snapshot)) {
        $pidValue = [int]$descendantPid
        if (($pidValue -gt 0) -and ($ProtectedPids -notcontains $pidValue) -and (-not $targets.Contains($pidValue))) {
            [void]$targets.Add($pidValue)
        }
    }
    if (-not $targets.Contains($RootPid)) { [void]$targets.Add($RootPid) }
    $ordered = @($targets)

    foreach ($targetPid in $ordered) {
        if ($ProtectedPids -contains $targetPid) { continue }
        try { Stop-Process -Id $targetPid -ErrorAction SilentlyContinue } catch { }
    }

    $deadline = (Get-Date).AddSeconds($StopTimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $alive = @($ordered | Where-Object {
            ($ProtectedPids -notcontains $_) -and (Get-Process -Id $_ -ErrorAction SilentlyContinue)
        })
        if ($alive.Count -eq 0) { break }
        Start-Sleep -Milliseconds 250
    }

    foreach ($targetPid in $ordered) {
        if ($ProtectedPids -contains $targetPid) { continue }
        if (Get-Process -Id $targetPid -ErrorAction SilentlyContinue) {
            Write-Log WARN ("FORCE_STOP pid={0}" -f $targetPid)
            try {
                & (Join-Path $env:SystemRoot 'System32\taskkill.exe') /PID $targetPid /T /F 2>$null | Out-Null
            } catch { }
            try { Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue } catch { }
        }
    }
    Write-Log INFO ("STOPPED_TREE root={0} targets=[{1}]" -f $RootPid, ($ordered -join ','))
}

function Remove-ExtraManagedZrok {
    param([int]$KeepPid = 0)
    $snapshot = Get-ProcessSnapshot
    $managed = @(Get-ManagedZrokProcesses -Snapshot $snapshot)
    $extras = @($managed | Where-Object { [int]$_.ProcessId -ne $KeepPid })
    foreach ($extra in $extras) {
        $extraPid = [int]$extra.ProcessId
        Write-Log WARN ("DUPLICATE_DETECTED pid={0} ppid={1} cmd={2}" -f $extraPid, $extra.ParentProcessId, $extra.CommandLine)
        if ($KeepPid -gt 0) {
            Stop-ManagedProcessTree -RootPid $extraPid -ProtectedPids @($KeepPid)
        } else {
            Stop-ManagedProcessTree -RootPid $extraPid -ProtectedPids @()
        }
    }
    if ($extras.Count -gt 0) {
        $snapshot2 = Get-ProcessSnapshot
        $remaining = @(Get-ManagedZrokProcesses -Snapshot $snapshot2 | Where-Object { [int]$_.ProcessId -ne $KeepPid })
        foreach ($item in $remaining) {
            Write-Log ERROR ("DUPLICATE_STILL_PRESENT pid={0}" -f $item.ProcessId)
        }
    }
}

function Initialize-ManagedShareProcess {
    for ($round = 0; $round -lt 3; $round++) {
        $snapshot = Get-ProcessSnapshot
        foreach ($zrokProcess in @($snapshot | Where-Object { $_.Name -ieq 'zrok.exe' })) {
            $children = @(Get-DescendantProcessIds -RootPid ([int]$zrokProcess.ProcessId) -Snapshot $snapshot)
            Write-Log INFO ("ZROK_PROCESS pid={0} ppid={1} children=[{2}] cmd={3}" -f `
                $zrokProcess.ProcessId, $zrokProcess.ParentProcessId, ($children -join ','), $zrokProcess.CommandLine)
        }

        $managed = @(Get-ManagedZrokProcesses -Snapshot $snapshot)
        if ($managed.Count -eq 0) {
            Write-Log INFO 'NO_MANAGED_ZROK'
            return $null
        }

        $legacyExact = @($managed | Where-Object { Test-LegacyShareCommandLine -CommandLine ([string]$_.CommandLine) })
        $workers = @($managed | Where-Object { Test-WorkerShareCommandLine -CommandLine ([string]$_.CommandLine) })
        $rogue = @($managed | Where-Object { -not (Test-ExactShareCommandLine -CommandLine ([string]$_.CommandLine)) })

        foreach ($invalid in $rogue) {
            $invalidPid = [int]$invalid.ProcessId
            Write-Log WARN ("LEGACY_OR_INVALID_SHARE pid={0} ppid={1} cmd={2}" -f $invalidPid, $invalid.ParentProcessId, $invalid.CommandLine)
            Stop-ManagedProcessTree -RootPid $invalidPid -ProtectedPids @()
        }

        # Um worker --subordinate depende do stdin do supervisor que o criou; sem esse
        # canal ele nao pode ser adotado. Encerra o orfao e religa o mesmo share via token.
        foreach ($orphanWorker in $workers) {
            $workerPid = [int]$orphanWorker.ProcessId
            Write-Log WARN ("ORPHAN_WORKER_STOPPED pid={0} ppid={1} cmd={2}" -f $workerPid, $orphanWorker.ParentProcessId, $orphanWorker.CommandLine)
            Stop-ManagedProcessTree -RootPid $workerPid -ProtectedPids @()
        }

        if ($legacyExact.Count -gt 1) {
            $sorted = @($legacyExact | Sort-Object @{ Expression = { Get-ProcessStartTimeUtc -ProcessInfo $_ } }, @{ Expression = { [int]$_.ProcessId } })
            $keep = $sorted[0]
            $protected = @([int]$keep.ProcessId)
            Write-Log WARN ("DUPLICATE_EXACT count={0} keep_pid={1}" -f $legacyExact.Count, $keep.ProcessId)
            foreach ($duplicate in @($sorted | Select-Object -Skip 1)) {
                Stop-ManagedProcessTree -RootPid ([int]$duplicate.ProcessId) -ProtectedPids $protected
            }
        }

        $snapshot2 = Get-ProcessSnapshot
        $managed2 = @(Get-ManagedZrokProcesses -Snapshot $snapshot2)
        $legacy2 = @($managed2 | Where-Object { Test-LegacyShareCommandLine -CommandLine ([string]$_.CommandLine) })
        if (($managed2.Count -eq 1) -and ($legacy2.Count -eq 1)) {
            $chosen = $legacy2[0]
            Write-Log INFO ("SINGLE_INSTANCE pid={0} ppid={1} cmd={2}" -f $chosen.ProcessId, $chosen.ParentProcessId, $chosen.CommandLine)
            return $chosen
        }
        if ($managed2.Count -eq 0) { return $null }
        Write-Log WARN ("REMAINING_MANAGED count={0} legacy={1}" -f $managed2.Count, $legacy2.Count)
    }

    Write-Log WARN 'CLEANUP_FALLBACK stopping all managed zrok processes before fresh start'
    $snapshot3 = Get-ProcessSnapshot
    foreach ($item in @(Get-ManagedZrokProcesses -Snapshot $snapshot3)) {
        Stop-ManagedProcessTree -RootPid ([int]$item.ProcessId) -ProtectedPids @()
    }
    return $null
}

function Invoke-ZrokListSharesJson {
    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $ZrokPath
    $startInfo.Arguments = 'list shares --json'
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $zrokDir = Split-Path -Parent $ZrokPath
    if ($zrokDir) { $startInfo.WorkingDirectory = $zrokDir }
    try {
        $startInfo.StandardOutputEncoding = New-Object System.Text.UTF8Encoding -ArgumentList $false
        $startInfo.StandardErrorEncoding = New-Object System.Text.UTF8Encoding -ArgumentList $false
    } catch { }

    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $startInfo
    try {
        [void]$process.Start()
        $outTask = $process.StandardOutput.ReadToEndAsync()
        $errTask = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($ShareLookupTimeoutSeconds * 1000)) {
            try { $process.Kill() } catch { }
            try { [void]$process.WaitForExit(2000) } catch { }
            return [pscustomobject]@{ Success = $false; Raw = ''; Error = ('timeout after {0}s' -f $ShareLookupTimeoutSeconds) }
        }
        $stdout = ''
        $stderr = ''
        try { $stdout = $outTask.Result } catch { $stdout = '' }
        try { $stderr = $errTask.Result } catch { $stderr = '' }
        if ($process.ExitCode -ne 0) {
            $detail = ([string]$stderr).Trim()
            if ([string]::IsNullOrWhiteSpace($detail)) { $detail = ([string]$stdout).Trim() }
            return [pscustomobject]@{ Success = $false; Raw = $stdout; Error = ('exit={0} {1}' -f $process.ExitCode, $detail) }
        }
        return [pscustomobject]@{ Success = $true; Raw = $stdout; Error = '' }
    } catch {
        return [pscustomobject]@{ Success = $false; Raw = ''; Error = $_.Exception.Message }
    } finally {
        try { $process.Dispose() } catch { }
    }
}

function Find-ActiveShare {
    $listing = Invoke-ZrokListSharesJson
    if (-not $listing.Success) {
        return [pscustomobject]@{ Success = $false; ShareToken = ''; FrontendEndpoints = @(); Error = $listing.Error }
    }
    $raw = ([string]$listing.Raw).Trim()
    if ([string]::IsNullOrWhiteSpace($raw)) {
        return [pscustomobject]@{ Success = $false; ShareToken = ''; FrontendEndpoints = @(); Error = 'empty list shares output' }
    }
    try {
        $parsed = $raw | ConvertFrom-Json
    } catch {
        return [pscustomobject]@{ Success = $false; ShareToken = ''; FrontendEndpoints = @(); Error = ('invalid json: ' + $_.Exception.Message) }
    }
    $shares = @()
    if (($null -ne $parsed) -and ($null -ne $parsed.shares)) {
        $shares = @($parsed.shares)
    }
    $candidateShares = New-Object System.Collections.ArrayList
    foreach ($share in $shares) {
        if ($null -eq $share) { continue }
        if ([string]$share.shareMode -ne 'public') { continue }
        if ([string]$share.backendMode -ne 'proxy') { continue }
        if ([string]$share.target -ne $TargetUrl) { continue }
        $token = [string]$share.shareToken
        if ($token -notmatch '^[A-Za-z0-9]+$') { continue }
        $endpoints = @($share.frontendEndpoints)
        $hostMatch = $false
        foreach ($endpoint in $endpoints) {
            $value = ([string]$endpoint).Trim().TrimEnd('/')
            if ($value -ieq $PublicHost) { $hostMatch = $true; break }
            if ($value -match ('(?i)^https?://' + [regex]::Escape($PublicHost) + '(:[0-9]+)?$')) { $hostMatch = $true; break }
        }
        if (-not $hostMatch) { continue }
        [void]$candidateShares.Add([pscustomobject]@{
            ShareToken = $token
            FrontendEndpoints = $endpoints
            CreatedAt = [double]$share.createdAt
        })
    }
    if ($candidateShares.Count -eq 0) {
        return [pscustomobject]@{ Success = $true; ShareToken = ''; FrontendEndpoints = @(); Error = '' }
    }
    if ($candidateShares.Count -gt 1) {
        Write-Log WARN ("MULTIPLE_ACTIVE_SHARES count={0} tokens=[{1}]" -f $candidateShares.Count, ((@($candidateShares) | ForEach-Object { $_.ShareToken }) -join ','))
    }
    $chosen = @($candidateShares | Sort-Object CreatedAt | Select-Object -First 1)[0]
    $script:ActiveShareToken = [string]$chosen.ShareToken
    return [pscustomobject]@{ Success = $true; ShareToken = [string]$chosen.ShareToken; FrontendEndpoints = @($chosen.FrontendEndpoints); Error = '' }
}

function Get-LockMetadata {
    param([string]$Path)
    try {
        $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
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

function Test-LockOwnerAlive {
    param($Metadata)
    if ($null -eq $Metadata) { return $false }
    $ownerPid = 0
    if (-not [int]::TryParse([string]$Metadata.pid, [ref]$ownerPid)) { return $false }
    if ($ownerPid -le 0) { return $false }
    try {
        $process = Get-CimInstance Win32_Process -OperationTimeoutSec 5 -Filter ('ProcessId={0}' -f $ownerPid) -ErrorAction Stop
    } catch {
        return $true
    }
    if (-not $process) { return $false }
    if ($process.Name -notmatch '^(?i:powershell|pwsh)\.exe$') { return $false }
    if ([string]$process.CommandLine -notmatch '(?i)start-zrok-share\.ps1') { return $false }
    if (($null -ne $Metadata.processStartFileTimeUtc) -and ([string]$Metadata.processStartFileTimeUtc -ne '')) {
        try {
            $live = Get-Process -Id $ownerPid -ErrorAction Stop
            $actualStart = $live.StartTime.ToUniversalTime().ToFileTimeUtc()
            $storedStart = [int64]$Metadata.processStartFileTimeUtc
            if ([Math]::Abs($actualStart - $storedStart) -gt 20000000) { return $false }
        } catch {
            return $false
        }
    }
    return $true
}

function Get-SupervisorLock {
    $lockDir = Split-Path -Parent $LockPath
    if ($lockDir -and (-not (Test-Path -LiteralPath $lockDir))) {
        New-Item -ItemType Directory -Force -Path $lockDir | Out-Null
    }
    $self = Get-Process -Id $PID -ErrorAction Stop
    $startFileTimeUtc = $self.StartTime.ToUniversalTime().ToFileTimeUtc()
    $metadataJson = ([ordered]@{
        pid = $PID
        script = 'start-zrok-share.ps1'
        startedAtUtc = (Get-Date).ToUniversalTime().ToString('o')
        processStartFileTimeUtc = $startFileTimeUtc
    } | ConvertTo-Json -Compress)

    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        $stream = $null
        try {
            $stream = [System.IO.File]::Open($LockPath, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::Read)
            $bytes = $script:Utf8NoBom.GetBytes($metadataJson)
            $stream.Write($bytes, 0, $bytes.Length)
            $stream.Flush()
            $script:LockStatus = 'ACQUIRED'
            return $stream
        } catch {
            if ($stream) { try { $stream.Dispose() } catch { } }
            if (-not (Test-Path -LiteralPath $LockPath)) {
                Start-Sleep -Milliseconds 100
                continue
            }
            $metadata = Get-LockMetadata -Path $LockPath
            if (Test-LockOwnerAlive -Metadata $metadata) {
                $script:LockStatus = 'ACTIVE'
                return $null
            }
            if ($null -eq $metadata) {
                $ageSeconds = [double]::MaxValue
                try {
                    $ageSeconds = ((Get-Date).ToUniversalTime() - (Get-Item -LiteralPath $LockPath).LastWriteTimeUtc).TotalSeconds
                } catch { }
                if ($ageSeconds -lt 15) {
                    Start-Sleep -Milliseconds 300
                    continue
                }
            }
            Write-Log WARN ("STALE_LOCK_RECOVERED path={0}" -f $LockPath)
            try { Remove-Item -LiteralPath $LockPath -Force -ErrorAction SilentlyContinue } catch { }
            Start-Sleep -Milliseconds (100 * ($attempt + 1))
        }
    }
    $script:LockStatus = 'FAILED'
    return $null
}

function Release-SupervisorLock {
    param($LockStream)
    if ($LockStream) {
        try { $LockStream.Dispose() } catch { }
    }
    try {
        $metadata = Get-LockMetadata -Path $LockPath
        if ($metadata -and ([int]$metadata.pid -eq $PID)) {
            Remove-Item -LiteralPath $LockPath -Force -ErrorAction SilentlyContinue
        }
    } catch { }
}

function Test-PublicTunnelHealthy {
    $status = 0
    $errorText = ''
    $healthy = $false
    try {
        try { [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12 } catch { }
        $uri = 'https://' + $PublicHost + '/'
        $request = [System.Net.HttpWebRequest]::Create($uri)
        $request.Method = 'GET'
        $request.Timeout = $HealthCheckTimeoutSeconds * 1000
        $request.ReadWriteTimeout = $HealthCheckTimeoutSeconds * 1000
        $request.AllowAutoRedirect = $false
        $request.UserAgent = 'GasFlow-ZrokSupervisor/1.0'
        $response = $request.GetResponse()
        try { $status = [int]$response.StatusCode } finally { $response.Close() }
        if (($status -ge 200) -and ($status -lt 400)) { $healthy = $true }
    } catch [System.Net.WebException] {
        $resp = $_.Exception.Response
        if ($null -ne $resp) {
            try { $status = [int]$resp.StatusCode } catch { }
            try { $resp.Close() } catch { }
        }
        $errorText = $_.Exception.Message
    } catch {
        $errorText = $_.Exception.Message
    }
    return [pscustomobject]@{ Healthy = $healthy; Status = $status; Error = $errorText }
}

function Wait-ForAdoptedProcess {
    param($ProcessInfo)
    $targetPid = [int]$ProcessInfo.ProcessId
    $started = Get-Date
    $lastDuplicateCheck = Get-Date
    $lastHealthCheck = Get-Date
    $healthFailures = 0
    $healthGraceUntil = $started.AddSeconds($HealthCheckStartupGraceSeconds)
    $script:ActiveManagedPid = $targetPid
    Write-Log INFO ("ADOPT_SHARE pid={0} ppid={1} cmd={2}" -f $targetPid, $ProcessInfo.ParentProcessId, $ProcessInfo.CommandLine)
    while ($true) {
        $alive = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
        if (-not $alive) { break }
        try { if ($alive.HasExited) { break } } catch { }
        if (((Get-Date) - $lastDuplicateCheck).TotalSeconds -ge $DuplicateCheckIntervalSeconds) {
            Remove-ExtraManagedZrok -KeepPid $targetPid
            $lastDuplicateCheck = Get-Date
        }
        if ((((Get-Date) - $lastHealthCheck).TotalSeconds -ge $HealthCheckIntervalSeconds) -and ((Get-Date) -ge $healthGraceUntil)) {
            $lastHealthCheck = Get-Date
            $probe = Test-PublicTunnelHealthy
            if ($probe.Healthy) {
                if ($healthFailures -gt 0) { Write-Log INFO ("TUNNEL_HEALTH_RECOVERED pid={0} status={1}" -f $targetPid, $probe.Status) }
                $healthFailures = 0
            } else {
                $healthFailures++
                Write-Log WARN ("TUNNEL_HEALTH_FAIL pid={0} count={1}/{2} status={3}" -f $targetPid, $healthFailures, $HealthCheckFailureThreshold, $probe.Status)
                if ($healthFailures -ge $HealthCheckFailureThreshold) {
                    Write-Log WARN ("TUNNEL_UNHEALTHY_RESTART pid={0} status={1}" -f $targetPid, $probe.Status)
                    Stop-ManagedProcessTree -RootPid $targetPid -ProtectedPids @()
                    break
                }
            }
        }
        Start-Sleep -Seconds 2
    }
    $script:ActiveManagedPid = 0
    $runtime = ((Get-Date) - $started).TotalSeconds
    Write-Log WARN ("ADOPTED_SHARE_EXIT pid={0} runtime={1}s" -f $targetPid, [math]::Round($runtime, 1))
    return [pscustomobject]@{ ExitCode = $null; RuntimeSeconds = $runtime }
}

function Start-ManagedShare {
    param([string]$ShareToken = '')
    $attachWorker = -not [string]::IsNullOrWhiteSpace($ShareToken)
    if ($attachWorker) {
        $script:ActiveShareToken = $ShareToken
        if ($ShareToken -notmatch '^[A-Za-z0-9]+$') { throw ('invalid share token: ' + $ShareToken) }
        $arguments = @('share', 'public', $TargetUrl, '--subordinate', '--backend-mode', 'proxy', '--share-token', $ShareToken)
        $mode = 'attach'
    } else {
        $arguments = @('share', 'public', $TargetUrl, '--headless', '--backend-mode', 'proxy', '--name-selection', $ShareName)
        $mode = 'create'
    }
    $argumentString = ($arguments | ForEach-Object {
        if ($_ -match '\s') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ }
    }) -join ' '

    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $ZrokPath
    $startInfo.Arguments = $argumentString
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    if ($attachWorker) { $startInfo.RedirectStandardInput = $true }
    $zrokDir = Split-Path -Parent $ZrokPath
    if ($zrokDir) { $startInfo.WorkingDirectory = $zrokDir }
    try {
        $startInfo.StandardOutputEncoding = New-Object System.Text.UTF8Encoding -ArgumentList $false
        $startInfo.StandardErrorEncoding = New-Object System.Text.UTF8Encoding -ArgumentList $false
    } catch { }

    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $startInfo
    Write-Log INFO ("START_ZROK mode={0} args={1}" -f $mode, $argumentString)
    [void]$process.Start()
    $childPid = $process.Id
    $script:ActiveManagedPid = $childPid
    $started = Get-Date
    Write-Log INFO ("STARTED_ZROK pid={0}" -f $childPid)

    $outClosed = $false
    $errClosed = $false
    $outTask = $process.StandardOutput.ReadLineAsync()
    $errTask = $process.StandardError.ReadLineAsync()
    $lastDuplicateCheck = Get-Date
    $lastHealthCheck = Get-Date
    $healthFailures = 0
    $healthGraceUntil = $started.AddSeconds($HealthCheckStartupGraceSeconds)

    while (-not $process.HasExited) {
        if ((-not $outClosed) -and $outTask.IsCompleted) {
            $line = $null
            try { $line = $outTask.Result } catch { $line = $null }
            if ($null -eq $line) {
                $outClosed = $true
            } else {
                Write-Log INFO ("ZROK_OUT {0}" -f $line)
                $outTask = $process.StandardOutput.ReadLineAsync()
            }
        }
        if ((-not $errClosed) -and $errTask.IsCompleted) {
            $errLine = $null
            try { $errLine = $errTask.Result } catch { $errLine = $null }
            if ($null -eq $errLine) {
                $errClosed = $true
            } else {
                Write-Log WARN ("ZROK_ERR {0}" -f $errLine)
                $errTask = $process.StandardError.ReadLineAsync()
            }
        }
        if (((Get-Date) - $lastDuplicateCheck).TotalSeconds -ge $DuplicateCheckIntervalSeconds) {
            Remove-ExtraManagedZrok -KeepPid $childPid
            $lastDuplicateCheck = Get-Date
        }
        if ((((Get-Date) - $lastHealthCheck).TotalSeconds -ge $HealthCheckIntervalSeconds) -and ((Get-Date) -ge $healthGraceUntil)) {
            $lastHealthCheck = Get-Date
            $probe = Test-PublicTunnelHealthy
            if ($probe.Healthy) {
                if ($healthFailures -gt 0) { Write-Log INFO ("TUNNEL_HEALTH_RECOVERED pid={0} status={1}" -f $childPid, $probe.Status) }
                $healthFailures = 0
            } else {
                $healthFailures++
                Write-Log WARN ("TUNNEL_HEALTH_FAIL pid={0} count={1}/{2} status={3}" -f $childPid, $healthFailures, $HealthCheckFailureThreshold, $probe.Status)
                if ($healthFailures -ge $HealthCheckFailureThreshold) {
                    Write-Log WARN ("TUNNEL_UNHEALTHY_RESTART pid={0} status={1}" -f $childPid, $probe.Status)
                    Stop-ManagedProcessTree -RootPid $childPid -ProtectedPids @()
                }
            }
        }
        Start-Sleep -Milliseconds 200
    }

    try { $process.WaitForExit() } catch { }
    $drainDeadline = (Get-Date).AddSeconds(3)
    while (((Get-Date) -lt $drainDeadline) -and ((-not $outClosed) -or (-not $errClosed))) {
        if ((-not $outClosed) -and $outTask.IsCompleted) {
            $line = $null
            try { $line = $outTask.Result } catch { $line = $null }
            if ($null -eq $line) {
                $outClosed = $true
            } else {
                Write-Log INFO ("ZROK_OUT {0}" -f $line)
                $outTask = $process.StandardOutput.ReadLineAsync()
            }
        }
        if ((-not $errClosed) -and $errTask.IsCompleted) {
            $errLine = $null
            try { $errLine = $errTask.Result } catch { $errLine = $null }
            if ($null -eq $errLine) {
                $errClosed = $true
            } else {
                Write-Log WARN ("ZROK_ERR {0}" -f $errLine)
                $errTask = $process.StandardError.ReadLineAsync()
            }
        }
        Start-Sleep -Milliseconds 50
    }

    $exitCode = $null
    try { $exitCode = $process.ExitCode } catch { }
    $runtime = ((Get-Date) - $started).TotalSeconds
    $script:ActiveManagedPid = 0
    Write-Log WARN ("ZROK_EXIT pid={0} exit={1} runtime={2}s" -f $childPid, $exitCode, [math]::Round($runtime, 1))
    try { $process.Dispose() } catch { }
    return [pscustomobject]@{ ExitCode = $exitCode; RuntimeSeconds = $runtime }
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
Repair-HistoricalLogs
if (-not (Test-Path -LiteralPath $ZrokPath -PathType Leaf)) {
    Write-Log ERROR ("ZROK_NOT_FOUND path={0}" -f $ZrokPath)
    exit 1
}

$lockStream = Get-SupervisorLock
if ($null -eq $lockStream) {
    if ($script:LockStatus -eq 'ACTIVE') {
        Write-Log INFO ("SUPERVISOR_ALREADY_RUNNING lock={0}" -f $LockPath)
        exit 0
    }
    Write-Log ERROR ("LOCK_ACQUIRE_FAILED lock={0}" -f $LockPath)
    exit 1
}

Write-Log INFO ("SUPERVISOR_START pid={0} lock={1} target={2} share={3}" -f $PID, $LockPath, $TargetUrl, $ShareName)
$restartDelay = $RestartDelaySeconds
$fatal = $false
try {
    while ($true) {
        try {
            $existing = Initialize-ManagedShareProcess
            if ($null -ne $existing) {
                $runResult = Wait-ForAdoptedProcess -ProcessInfo $existing
            } else {
                $activeShare = Find-ActiveShare
                if (-not $activeShare.Success) {
                    Write-Log WARN ("SHARE_LOOKUP_FAILED error={0}" -f $activeShare.Error)
                    $runResult = [pscustomobject]@{ ExitCode = $null; RuntimeSeconds = 0 }
                } elseif (-not [string]::IsNullOrWhiteSpace($activeShare.ShareToken)) {
                    Write-Log INFO ("ATTACH_EXISTING_SHARE token={0} frontends=[{1}] target={2}" -f `
                        $activeShare.ShareToken, (@($activeShare.FrontendEndpoints) -join ','), $TargetUrl)
                    $runResult = Start-ManagedShare -ShareToken $activeShare.ShareToken
                } else {
                    Write-Log INFO ("NO_EXISTING_SHARE_CREATE name={0} target={1}" -f $ShareName, $TargetUrl)
                    $runResult = Start-ManagedShare
                }
            }
            $runtime = [double]$runResult.RuntimeSeconds
            if ($runtime -ge $HealthyRunSeconds) {
                $restartDelay = $RestartDelaySeconds
            }
            Write-Log WARN ("RECOVERY_SCHEDULED delay={0}s runtime={1}s" -f $restartDelay, [math]::Round($runtime, 1))
            Start-Sleep -Seconds $restartDelay
            $restartDelay = [Math]::Min($restartDelay * 2, $MaxRestartDelaySeconds)
        } catch {
            Write-Log ERROR ("SUPERVISOR_LOOP_ERROR {0}" -f $_.Exception.Message)
            Start-Sleep -Seconds $restartDelay
            $restartDelay = [Math]::Min($restartDelay * 2, $MaxRestartDelaySeconds)
        }
    }
} catch {
    $fatal = $true
    Write-Log ERROR ("SUPERVISOR_FATAL {0}" -f $_.Exception.Message)
} finally {
    if ($script:ActiveManagedPid -gt 0) {
        $activePid = [int]$script:ActiveManagedPid
        if (Get-Process -Id $activePid -ErrorAction SilentlyContinue) {
            Stop-ManagedProcessTree -RootPid $activePid -ProtectedPids @()
        }
        $script:ActiveManagedPid = 0
    }
    Release-SupervisorLock -LockStream $lockStream
    Write-Log INFO ("SUPERVISOR_STOP pid={0}" -f $PID)
}
if ($fatal) { exit 1 }
exit 0
