<#
    GasFlow Home Server - Boot Evidence Collector  (P09.8)
    ------------------------------------------------------
    PURPOSE
      Observe, from inside Windows only, whether the GasFlow Home Server
      starts by itself after a reboot, without logon and without a terminal.

    HARD RULES (do not remove)
      * READ ONLY. This script never starts, stops or repairs anything.
      * It NEVER calls wsl.exe, docker, systemctl, wsl --shutdown or any
        recovery script. It cannot start the WSL distribution, so it cannot
        mask the behaviour it is supposed to observe.
      * It does not modify the official GasFlow tasks.
      * Ports are detected with a TCP connect probe from Windows, because
        WSL2 NAT forwarding does not always expose a listener visible to
        Get-NetTCPConnection (proven on this host: 443 and 8088 answer while
        no listening socket is listed).

    OUTPUT
      <OutputRoot>\BOOT-<yyyyMMdd>-<id>\...   one folder per Windows boot
      <OutputRoot>\PREPARATION-TEST\...       local dry run, never evidence

    Exit codes: 0 = completed, 1 = completed with errors, 2 = fatal.
#>
[CmdletBinding()]
param(
    [int]$DurationMinutes = 20,
    [int]$SampleSeconds   = 60,
    [string]$OutputRoot   = 'C:\ProgramData\GasFlow\BootEvidence',
    [int]$MaxOwnerLookups = 8,
    [int]$EventBudgetSeconds = 300,
    [switch]$PreparationTest
)

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'
$script:Errors         = New-Object System.Collections.ArrayList

$OfficialTasks = @(
    'GasFlow Home Server',
    'GasFlow Home Server Health',
    'GasFlow Backup Internal',
    'GasFlow Backup Internal Watchdog'
)

# Candidate services related to WSL / virtualisation. Missing ones are recorded
# as present=$false instead of being silently skipped.
$CandidateServices = @(
    'WslService', 'LxssManager', 'vmcompute', 'HvHost', 'com.docker.service',
    'WslInstaller', 'AppXSvc', 'StateRepository'
)

$CandidateProcesses = @(
    'wsl.exe', 'wslhost.exe', 'wslrelay.exe', 'wslservice.exe', 'vmwp.exe',
    'vmmem', 'vmmemWSL', 'explorer.exe', 'powershell.exe', 'pwsh.exe',
    'wscript.exe', 'conhost.exe', 'quser.exe', 'Docker Desktop.exe',
    'com.docker.backend.exe'
)

# Ports published by the stack, confirmed from `docker ps` and the compose
# overlays on 2026-11-20 (127.0.0.1:443 caddy, 192.168.0.152:443 caddy LAN,
# 127.0.0.1:8088 frontend). Keep the loopback probes as the signature.
$ProbeTargets = @(
    @{ Host = '127.0.0.1'; Port = 443;  Name = 'caddy-https-loopback' },
    @{ Host = '127.0.0.1'; Port = 8088; Name = 'frontend-loopback' }
)

$EventSources = @(
    @{ File = 'system-events.xml'; Channel = 'System'; Ids = $null },
    @{ File = 'taskscheduler-events.xml'; Channel = 'Microsoft-Windows-TaskScheduler/Operational'; Ids = $null },
    @{ File = 'wsl-events.xml'; Channel = 'Microsoft-Windows-Hyper-V-Compute-Operational'; Ids = $null },
    @{ File = 'wsl-events.xml'; Channel = 'Microsoft-Windows-Hyper-V-VmSwitch-Operational'; Ids = $null },
    @{ File = 'wsl-events.xml'; Channel = 'Microsoft-Windows-Kernel-Boot/Operational'; Ids = $null },
    @{ File = 'wsl-events.xml'; Channel = 'Microsoft-Windows-Winlogon/Operational'; Ids = $null },
    @{ File = 'wsl-events.xml'; Channel = 'Microsoft-Windows-TerminalServices-LocalSessionManager/Operational'; Ids = $null },
    @{ File = 'security-logon-events.xml'; Channel = 'Security'; Ids = @(4624, 4634, 4647, 4778, 4800, 4801) }
)

# ---------------------------------------------------------------- helpers ---

function Write-Log {
    param([string]$Message, [string]$Level = 'INFO')
    $line = '{0} [{1}] {2}' -f (Get-Date).ToString('o'), $Level, $Message
    if ($script:LogPath) {
        try { Add-Content -LiteralPath $script:LogPath -Value $line -Encoding UTF8 } catch { }
    }
    Write-Output $line
}

function Add-CollectorError {
    param([string]$Where, [string]$Message)
    $e = [pscustomobject]@{ at = (Get-Date).ToString('o'); where = $Where; error = $Message }
    [void]$script:Errors.Add($e)
    Write-Log ("ERRO em {0}: {1}" -f $Where, $Message) 'ERROR'
}

# Boot time WITHOUT WMI/CIM: TickCount64 is available immediately after boot.
# This is what makes the first log line possible before any potentially
# blocking query (P09.8: first log arrived 28 min after the task started).
function Get-BootInfoFast {
    $uptimeMs = [Environment]::TickCount64
    $boot = (Get-Date).AddMilliseconds(-$uptimeMs)
    $mg = ''
    try { $mg = [string](Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Cryptography' -Name MachineGuid -ErrorAction Stop).MachineGuid } catch { }
    $seed = ('{0}|{1}|{2}' -f $boot.ToString('o'), $mg, $env:COMPUTERNAME)
    $sha  = [System.Security.Cryptography.SHA256]::Create()
    $hash = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($seed))
    $id   = (($hash[0..3] | ForEach-Object { $_.ToString('x2') }) -join '')
    [pscustomobject]@{
        BootTime    = $boot
        BootId      = ('BOOT-{0}-{1}' -f $boot.ToString('yyyyMMdd'), $id)
        MachineGuid = $mg
        UptimeMs    = $uptimeMs
        Source      = 'TickCount64'
    }
}

function Invoke-ExeWithTimeout {
    param([string]$FileName, [string]$Arguments, [int]$TimeoutMs = 10000)
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $FileName; $psi.Arguments = $Arguments
        $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true; $psi.CreateNoWindow = $true
        $p = New-Object System.Diagnostics.Process; $p.StartInfo = $psi
        [void]$p.Start()
        if (-not $p.WaitForExit($TimeoutMs)) {
            try { & "$env:SystemRoot\System32\taskkill.exe" /PID $p.Id /T /F 2>&1 | Out-Null } catch { }
            try { $p.Kill() } catch { }
            return '[TIMEOUT]'
        }
        return (($p.StandardOutput.ReadToEnd() + $p.StandardError.ReadToEnd()) -replace "`0", '').Trim()
    } catch { return ('[ERRO] ' + $_.Exception.Message) }
}

function Get-BootInfo {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem -OperationTimeoutSec 20 -ErrorAction Stop
    $mg = ''
    try { $mg = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Cryptography' -Name MachineGuid -ErrorAction Stop).MachineGuid } catch { }
    $boot = $os.LastBootUpTime
    $seed = ('{0}|{1}|{2}' -f $boot.ToString('o'), $mg, $os.Caption)
    $sha  = [System.Security.Cryptography.SHA256]::Create()
    $hash = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($seed))
    $id   = (($hash[0..3] | ForEach-Object { $_.ToString('x2') }) -join '')
    [pscustomobject]@{
        BootTime    = $boot
        BootId      = ('BOOT-{0}-{1}' -f $boot.ToString('yyyyMMdd'), $id)
        MachineGuid = $mg
        OsCaption   = $os.Caption
        OsVersion   = $os.Version
        TotalMemMB  = [int]($os.TotalVisibleMemorySize / 1024)
    }
}

function Get-UptimeSeconds {
    try { return [int]((Get-Date) - $script:BootTime).TotalSeconds } catch { return -1 }
}

function Get-SessionInfo {
    $r = [ordered]@{}
    $r.timestamp = (Get-Date).ToString('o')
    $r.computer_user = ''
    try { $r.computer_user = [string](Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop).UserName } catch { }
    $r.quser_available = $false
    $r.quser_raw = ''
    $quser = Join-Path $env:SystemRoot 'System32\quser.exe'
    if (Test-Path -LiteralPath $quser) {
        $r.quser_available = $true
        $r.quser_raw = Invoke-ExeWithTimeout -FileName $quser -Arguments '' -TimeoutMs 10000
        if ($r.quser_raw -eq '[TIMEOUT]') { Add-CollectorError 'quser.exe' 'timeout apos 10s' }
    }
    $r.interactive_logon_count = 0
    $r.earliest_interactive_logon = $null
    try {
        $since = $script:BootTime.AddMinutes(-2)
        $sessions = Get-CimInstance -ClassName Win32_LogonSession -OperationTimeoutSec 20 -ErrorAction Stop |
                    Where-Object { $_.LogonType -in 2, 10, 11 -and $_.StartTime -and $_.StartTime -gt $since }
        $r.interactive_logon_count = @($sessions).Count
        if ($r.interactive_logon_count -gt 0) {
            $r.earliest_interactive_logon = (@($sessions) | Sort-Object StartTime | Select-Object -First 1).StartTime.ToString('o')
        }
    } catch { }
    $r.explorer_processes = 0
    try {
        $expl = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='explorer.exe'" -OperationTimeoutSec 20 -ErrorAction Stop)
        $r.explorer_processes = $expl.Count
    } catch { }
    [pscustomobject]$r
}

function Get-TaskSnapshot {
    $rows = New-Object System.Collections.ArrayList
    foreach ($name in $OfficialTasks) {
        $row = [ordered]@{
            timestamp = (Get-Date).ToString('o'); task = $name
            exists = $false; state = ''; last_run = ''; last_result = ''
            next_run = ''; missed_runs = ''
        }
        try {
            $t = Get-ScheduledTask -TaskName $name -ErrorAction Stop
            $row.exists = $true
            $row.state  = [string]$t.State
            try {
                $i = Get-ScheduledTaskInfo -TaskName $name -ErrorAction Stop
                if ($i.LastRunTime) { $row.last_run = $i.LastRunTime.ToString('o') }
                $row.last_result = [string]$i.LastTaskResult
                if ($i.NextRunTime) { $row.next_run = $i.NextRunTime.ToString('o') }
                $row.missed_runs = [string]$i.NumberOfMissedRuns
            } catch { Add-CollectorError "Get-ScheduledTaskInfo($name)" $_.Exception.Message }
        } catch {
            $row.state = 'MISSING'
        }
        [void]$rows.Add([pscustomobject]$row)
    }
    $rows
}

function Get-ServiceSnapshot {
    $rows = New-Object System.Collections.ArrayList
    foreach ($name in $CandidateServices) {
        $row = [ordered]@{
            timestamp = (Get-Date).ToString('o'); service = $name
            exists = $false; status = ''; start_type = ''; start_name = ''
        }
        try {
            $s = Get-Service -Name $name -ErrorAction Stop
            $row.exists = $true; $row.status = [string]$s.Status; $row.start_type = [string]$s.StartType
            try { $row.start_name = [string](Get-CimInstance -ClassName Win32_Service -Filter ("Name='{0}'" -f $name) -OperationTimeoutSec 10 -ErrorAction Stop).StartName } catch { }
        } catch { $row.status = 'MISSING' }
        [void]$rows.Add([pscustomobject]$row)
    }
    $rows
}

function Get-ProcessSnapshot {
    $rows = New-Object System.Collections.ArrayList
    $all = @()
    try { $all = @(Get-CimInstance -ClassName Win32_Process -OperationTimeoutSec 30 -ErrorAction Stop) } catch { Add-CollectorError 'Win32_Process' $_.Exception.Message }
    $ownerLookups = 0
    foreach ($p in $all) {
        $n = [string]$p.Name
        $match = $false
        foreach ($c in $CandidateProcesses) {
            if ($n -ieq $c) { $match = $true; break }
            if ($c -eq 'vmmem' -and $n -like 'vmmem*') { $match = $true; break }
        }
        if (-not $match) { continue }
        # GetOwner is an expensive RPC per process. It is capped so a slow
        # CIM cannot delay the whole sample; the cap is recorded in the CSV.
        $owner = ''
        $ownerNote = ''
        if ($ownerLookups -lt $MaxOwnerLookups) {
            $ownerLookups++
            try {
                $o = Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction Stop
                if ($o.ReturnValue -eq 0) { $owner = '{0}\{1}' -f $o.Domain, $o.User }
            } catch { $ownerNote = 'owner-error' }
        } else {
            $ownerNote = 'owner-skipped-cap'
        }
        $startedTxt = ''
        if ($p.CreationDate) { $startedTxt = $p.CreationDate.ToString('o') }
        $cmdTxt = ''
        if ($p.CommandLine) { $cmdTxt = $p.CommandLine.Substring(0, [Math]::Min(160, $p.CommandLine.Length)) }
        [void]$rows.Add([pscustomobject][ordered]@{
            timestamp = (Get-Date).ToString('o'); name = $n; pid = $p.ProcessId
            session_id = $p.SessionId; owner = $owner; owner_note = $ownerNote
            started = $startedTxt
            workingset_mb = [int]($p.WorkingSetSize / 1MB)
            commandline_short = $cmdTxt
        })
    }
    $rows
}

function Get-PortSnapshot {
    $rows = New-Object System.Collections.ArrayList
    $ts = (Get-Date).ToString('o')
    # 1) listening sockets visible to Windows
    try {
        foreach ($c in (Get-NetTCPConnection -State Listen -ErrorAction Stop)) {
            $pname = ''
            try { $pname = (Get-Process -Id $c.OwningProcess -ErrorAction Stop).ProcessName } catch { }
            [void]$rows.Add([pscustomobject][ordered]@{
                timestamp = $ts; kind = 'listen'; host = $c.LocalAddress; port = $c.LocalPort
                remote = $c.RemoteAddress; state = [string]$c.State; pid = $c.OwningProcess
                process = $pname; probe_ok = ''
            })
        }
    } catch { Add-CollectorError 'Get-NetTCPConnection' $_.Exception.Message }
    # 2) TCP connect probes (the evidence that actually matters here)
    foreach ($t in $ProbeTargets) {
        $ok = $false
        try {
            $client = New-Object System.Net.Sockets.TcpClient
            $ar = $client.BeginConnect($t.Host, $t.Port, $null, $null)
            if ($ar.AsyncWaitHandle.WaitOne(1500)) { $client.EndConnect($ar); $ok = $client.Connected }
            $client.Close()
        } catch { $ok = $false }
        [void]$rows.Add([pscustomobject][ordered]@{
            timestamp = $ts; kind = 'probe'; host = $t.Host; port = $t.Port
            remote = ''; state = $t.Name; pid = ''; process = ''; probe_ok = [bool]$ok
        })
    }
    $rows
}

function Get-NetworkSnapshot {
    $ok = $false
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $ar = $client.BeginConnect('1.1.1.1', 443, $null, $null)
        if ($ar.AsyncWaitHandle.WaitOne(2000)) { $client.EndConnect($ar); $ok = $client.Connected }
        $client.Close()
    } catch { $ok = $false }
    [pscustomobject][ordered]@{
        timestamp = (Get-Date).ToString('o'); internet_tcp443_ok = [bool]$ok
    }
}

function Get-ResourceSnapshot {
    $r = [ordered]@{ timestamp = (Get-Date).ToString('o') }
    try {
        $os = Get-CimInstance -ClassName Win32_OperatingSystem -OperationTimeoutSec 10 -ErrorAction Stop
        $r.free_mem_mb  = [int]($os.FreePhysicalMemory / 1024)
        $r.total_mem_mb = [int]($os.TotalVisibleMemorySize / 1024)
        $r.mem_free_pct = [math]::Round(($r.free_mem_mb / $r.total_mem_mb) * 100, 1)
    } catch { $r.mem_free_pct = '' }
    try {
        $d = Get-PSDrive -Name C -ErrorAction Stop
        $r.free_disk_gb = [math]::Round($d.Free / 1GB, 1)
    } catch { $r.free_disk_gb = '' }
    try { $r.cpu_load_pct = [int](Get-CimInstance -ClassName Win32_Processor -OperationTimeoutSec 10 -ErrorAction Stop | Measure-Object -Property LoadPercentage -Average).Average } catch { $r.cpu_load_pct = '' }
    [pscustomobject]$r
}

function Export-Events {
    param([string]$Tag, [switch]$Light)
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    # No boot real a janela e curta (segundos a minutos). No teste de preparacao o
    # boot e antigo, entao limita-se a janela para nao medir o custo de dias de log.
    if ($PreparationTest) { $since = $startedAt.AddMinutes(-3) } else { $since = $script:BootTime.AddMinutes(-3) }
    $groups = @{}
    $messages = New-Object System.Collections.ArrayList
    $availability = New-Object System.Collections.ArrayList

    # Light mode = only the cheap channels, used for the early crash-safe export.
    # Heavy channels (System, Security, VmSwitch) are exported once at the end.
    $sources = $EventSources
    if ($Light) {
        $keep = @(
            'Microsoft-Windows-TaskScheduler/Operational',
            'Microsoft-Windows-Kernel-Boot/Operational',
            'Microsoft-Windows-Winlogon/Operational',
            'Microsoft-Windows-TerminalServices-LocalSessionManager/Operational',
            'Microsoft-Windows-Hyper-V-Compute-Operational'
        )
        $sources = $EventSources | Where-Object { $keep -contains $_.Channel }
    }

    foreach ($src in (@($sources | ForEach-Object { $_.Channel }) | Select-Object -Unique)) {
        $log = $null
        try { $log = Get-WinEvent -ListLog $src -ErrorAction Stop } catch { }
        [void]$availability.Add([pscustomobject]@{
            channel = $src
            exists  = [bool]$log
            enabled = if ($log) { [bool]$log.IsEnabled } else { $false }
            records = if ($log) { $log.RecordCount } else { $null }
        })
        if (-not $log) { Write-Log ("fonte indisponivel: {0}" -f $src) 'WARN' }
        elseif (-not $log.IsEnabled) { Write-Log ("canal desabilitado (nao habilitado por este coletor): {0}" -f $src) 'WARN' }
    }

    foreach ($spec in $sources) {
        if ($sw.Elapsed.TotalSeconds -gt $EventBudgetSeconds) {
            Write-Log ('orcamento de eventos esgotado ({0}s); canais restantes nao exportados' -f $EventBudgetSeconds) 'WARN'
            [void]$availability.Add([pscustomobject]@{ channel = 'BUDGET_EXHAUSTED'; exists = $false; enabled = $false; records = $null })
            break
        }
        if (-not $groups.ContainsKey($spec.File)) { $groups[$spec.File] = New-Object System.Collections.ArrayList }
        $fh = @{ LogName = $spec.Channel; StartTime = $since }
        if ($spec.Ids) { $fh.Id = $spec.Ids }
        $evts = @()
        $chSw = [System.Diagnostics.Stopwatch]::StartNew()
        try { $evts = @(Get-WinEvent -FilterHashtable $fh -MaxEvents 3000 -ErrorAction Stop) }
        catch {
            $m = $_.Exception.Message
            if ($m -notmatch 'Nenhum evento|No events were found') {
                Add-CollectorError ("Get-WinEvent({0})" -f $spec.Channel) $m
            }
        }
        Write-Log ('canal {0}: {1} eventos em {2} ms' -f $spec.Channel, $evts.Count, $chSw.ElapsedMilliseconds)
        foreach ($e in $evts) {
            [void]$groups[$spec.File].Add($e)
            $msg = ''
            try { if ($e.Level -le 3 -or $e.Id -in 107, 129, 200, 201, 102, 103, 100, 329, 7001, 7002, 6005, 6006, 6008) { $msg = ($e.Message -replace '\r?\n', ' ') } } catch { }
            [void]$messages.Add([pscustomobject][ordered]@{
                file = $spec.File; time = $e.TimeCreated.ToString('o'); id = $e.Id
                level = $e.LevelDisplayName; provider = $e.ProviderName
                channel = $e.LogName; message = $msg
            })
        }
    }

    $written = New-Object System.Collections.ArrayList
    foreach ($file in $groups.Keys) {
        $name = $file
        if ($Tag) { $name = $file -replace '\.xml$', ("-$Tag.xml") }
        $path = Join-Path $script:RunDir $name
        $sb = New-Object System.Text.StringBuilder
        [void]$sb.AppendLine('<?xml version="1.0" encoding="UTF-8"?>')
        [void]$sb.AppendLine(('<Events collected="{0}" boot="{1}" tag="{2}">' -f (Get-Date).ToString('o'), $script:BootTime.ToString('o'), $Tag))
        foreach ($e in ($groups[$file] | Sort-Object TimeCreated)) {
            try { [void]$sb.AppendLine($e.ToXml()) } catch { }
        }
        [void]$sb.AppendLine('</Events>')
        try { Set-Content -LiteralPath $path -Value $sb.ToString() -Encoding UTF8; [void]$written.Add($name) } catch { Add-CollectorError "write $name" $_.Exception.Message }
    }

    $csvName = 'events-messages.csv'
    if ($Tag) { $csvName = "events-messages-$Tag.csv" }
    $csv = Join-Path $script:RunDir $csvName
    try {
        if ($messages.Count -gt 0) { $messages | Sort-Object time | Export-Csv -LiteralPath $csv -NoTypeInformation -Encoding UTF8 }
        else { Set-Content -LiteralPath $csv -Value 'file,time,id,level,provider,channel,message' -Encoding UTF8 }
    } catch { Add-CollectorError 'write events-messages.csv' $_.Exception.Message }

    Write-Log ('export de eventos concluido em {0} ms | arquivos: {1}' -f $sw.ElapsedMilliseconds, (@($written) -join ','))
    return $availability
}

function Export-TaskDefinitions {
    $dir = Join-Path $script:RunDir 'task-definitions'
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    foreach ($n in $OfficialTasks) {
        $f = Join-Path $dir (($n -replace ' ', '_') + '.xml')
        try { Export-ScheduledTask -TaskName $n -ErrorAction Stop | Set-Content -LiteralPath $f -Encoding UTF8 }
        catch { Add-CollectorError "Export-ScheduledTask($n)" $_.Exception.Message }
    }
}

function Write-Checksums {
    # Format compatible with both `sha256sum -c` and PowerShell: forward slashes,
    # LF endings, UTF-8 without BOM, paths relative to the run folder.
    $all = Get-ChildItem -LiteralPath $script:RunDir -Recurse -File | Where-Object { $_.Name -ne 'checksums.sha256' }
    $lines = foreach ($f in $all) {
        $h = Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256
        '{0}  {1}' -f $h.Hash.ToLower(), ($f.FullName.Substring($script:RunDir.Length + 1) -replace '\\', '/')
    }
    $text = (@($lines) -join "`n") + "`n"
    [System.IO.File]::WriteAllText((Join-Path $script:RunDir 'checksums.sha256'), $text, (New-Object System.Text.UTF8Encoding($false)))
    return @($lines).Count
}

# ------------------------------------------------------------------- main ---

$startedAt = Get-Date
if (-not (Test-Path -LiteralPath $OutputRoot)) { New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null }

# PRIMEIRA escrita: prova de bootstrap imediata, ANTES de CIM, quser,
# eventos ou tarefas. TickCount64 e instantaneo, mas nao conta suspensao;
# por isso ele NAO define o boot oficial, apenas preenche o bootstrap.
$fastBoot = Get-BootInfoFast
$bootstrapId = 'BOOTSTRAP-' + $startedAt.ToString('yyyyMMdd-HHmmss')
$bootstrapDir = Join-Path $OutputRoot $bootstrapId
New-Item -ItemType Directory -Path $bootstrapDir -Force | Out-Null
$bootstrapLog = Join-Path $bootstrapDir 'bootstrap.log'
$be = New-Object System.Text.UTF8Encoding($false)
$firstLine = '{0} [INFO] BOOTSTRAP collector start | pid={1} | preparationTest={2} | tickcount={3}s' -f $startedAt.ToString('o'), $PID, [bool]$PreparationTest, [int]($fastBoot.UptimeMs / 1000)
[IO.File]::WriteAllText($bootstrapLog, $firstLine + "`n", $be)

# Boot oficial via CIM, com timeout e no maximo 3 tentativas (45s).
$boot = $null
$bootSource = ''
$bootErrors = New-Object System.Collections.ArrayList
for ($i = 0; $i -lt 3; $i++) {
    try { $boot = Get-BootInfo; $bootSource = 'CIM Win32_OperatingSystem'; break }
    catch {
        [void]$bootErrors.Add($_.Exception.Message)
        [IO.File]::AppendAllText($bootstrapLog, ('{0} [WARN] CIM tentativa {1} falhou: {2}' -f (Get-Date).ToString('o'), ($i + 1), $_.Exception.Message) + "`n", $be)
        Start-Sleep -Seconds 3
    }
}
if (-not $boot) {
    $boot = Get-BootInfoFast
    $bootSource = 'TickCount64 (estimado; nao conta suspensao/hibernacao)'
}
$script:BootTime = $boot.BootTime

if ($PreparationTest) {
    $testRoot = Join-Path $OutputRoot 'PREPARATION-TEST'
    if (-not (Test-Path -LiteralPath $testRoot)) { New-Item -ItemType Directory -Path $testRoot -Force | Out-Null }
    $script:RunDir = Join-Path $testRoot ('TEST-' + $startedAt.ToString('yyyyMMdd-HHmmss'))
} else {
    $script:RunDir = Join-Path $OutputRoot $boot.BootId
    $n = 1
    while (Test-Path -LiteralPath $script:RunDir) { $n++; $script:RunDir = (Join-Path $OutputRoot $boot.BootId) + ('-r{0}' -f $n) }
}
New-Item -ItemType Directory -Path $script:RunDir -Force | Out-Null
$script:LogPath = Join-Path $script:RunDir 'collector.log'

Write-Log ('P09.8 collector start | pid={0} | preparationTest={1} | duration={2}min | sample={3}s | bootSource={4}' -f $PID, [bool]$PreparationTest, $DurationMinutes, $SampleSeconds, $bootSource)
Write-Log ('boot={0} | bootId={1} | runDir={2}' -f $script:BootTime.ToString('o'), $boot.BootId, $script:RunDir)
Write-Log ('uptime at start = {0}s' -f (Get-UptimeSeconds))
foreach ($e in $bootErrors) { Add-CollectorError 'Get-BootInfo(CIM)' $e }
try { Copy-Item -LiteralPath $bootstrapLog -Destination (Join-Path $script:RunDir 'bootstrap-pre.log') -Force } catch { }

$bootstrap = [ordered]@{
    phase = 'bootstrap'
    written_at = (Get-Date).ToString('o')
    pid = $PID
    user = [string](whoami)
    session_id = (Get-Process -Id $PID).SessionId
    boot_time = $script:BootTime.ToString('o')
    boot_source = $bootSource
    tickcount_boot_estimate = $fastBoot.BootTime.ToString('o')
    tickcount_uptime_seconds = [int]($fastBoot.UptimeMs / 1000)
    boot_id = $boot.BootId
    run_dir = $script:RunDir
    preparation_test = [bool]$PreparationTest
}
try {
    Set-Content -LiteralPath (Join-Path $script:RunDir 'bootstrap.json') -Value ($bootstrap | ConvertTo-Json -Depth 5) -Encoding UTF8
} catch { Write-Log ('falha ao gravar bootstrap.json: ' + $_.Exception.Message) 'ERROR' }

$deadline = $startedAt.AddMinutes($DurationMinutes)
$hardExportDeadline = $startedAt.AddMinutes($DurationMinutes + 15)

# Evidencia precoce de portas (TCP connect, barato) e definicoes de tarefa.
try { @(Get-PortSnapshot) | Export-Csv -LiteralPath (Join-Path $script:RunDir 'ports-bootstrap.csv') -NoTypeInformation -Encoding UTF8 } catch { Add-CollectorError 'ports bootstrap' $_.Exception.Message }
try { Export-TaskDefinitions } catch { Add-CollectorError 'task definitions bootstrap' $_.Exception.Message }
try { [void](Export-Events -Tag 'early' -Light) } catch { Add-CollectorError 'events bootstrap' $_.Exception.Message }
Write-Log 'bootstrap de evidencia concluido (json + portas + tarefas + eventos leves)'
$samples  = 0
$firstHealthRun   = $null
$firstServerRun   = $null
$firstPortOpen    = @{}
$firstLogin       = $null
$firstExplorer    = $null
$firstWslService  = $null
$channelsInfo     = @()
$lastTaskState    = @()
$lastResource     = $null

try {
    do {
        $samples++
        $snapTs = (Get-Date)
        $sampleStarted = $snapTs
        $errBefore = $script:Errors.Count

        $session  = Get-SessionInfo
        $tasks    = @(Get-TaskSnapshot)
        $services = @(Get-ServiceSnapshot)
        $procs    = @(Get-ProcessSnapshot)
        $ports    = @(Get-PortSnapshot)
        $net      = Get-NetworkSnapshot
        $res      = Get-ResourceSnapshot

        $lastTaskState = $tasks
        $lastResource  = $res

        # ---- firsts (never overwritten once set)
        foreach ($t in $tasks) {
            if ($t.task -eq 'GasFlow Home Server Health' -and -not $firstHealthRun -and $t.last_run) {
                try { $lr = [datetime]::Parse($t.last_run); if ($lr -gt $script:BootTime) { $firstHealthRun = $lr } } catch { }
            }
            if ($t.task -eq 'GasFlow Home Server' -and $t.last_run) {
                try { $lr = [datetime]::Parse($t.last_run); if (-not $firstServerRun -and $lr -gt $script:BootTime) { $firstServerRun = $lr } } catch { }
            }
        }
        foreach ($p in $ports) {
            if ($p.kind -eq 'probe' -and $p.probe_ok -eq $true -and -not $firstPortOpen.ContainsKey([string]$p.port)) {
                $firstPortOpen[[string]$p.port] = $snapTs.ToString('o')
            }
        }
        if ($session.earliest_interactive_logon -and -not $firstLogin) { $firstLogin = $session.earliest_interactive_logon }
        if ($session.explorer_processes -gt 0 -and -not $firstExplorer) { $firstExplorer = $snapTs.ToString('o') }
        if (-not $firstWslService) {
            $ws = $services | Where-Object { $_.service -eq 'WslService' } | Select-Object -First 1
            if ($ws -and $ws.status -eq 'Running') { $firstWslService = $snapTs.ToString('o') }
        }

        # ---- append tabular evidence
        $tasks    | Export-Csv -LiteralPath (Join-Path $script:RunDir 'task-state.csv')    -Append -NoTypeInformation -Encoding UTF8
        $services | Export-Csv -LiteralPath (Join-Path $script:RunDir 'services.csv')      -Append -NoTypeInformation -Encoding UTF8
        $procs    | Export-Csv -LiteralPath (Join-Path $script:RunDir 'processes.csv')     -Append -NoTypeInformation -Encoding UTF8
        $ports    | Export-Csv -LiteralPath (Join-Path $script:RunDir 'ports.csv')         -Append -NoTypeInformation -Encoding UTF8

        # ---- one JSON snapshot per sample
        $snap = [ordered]@{
            sample = $samples
            timestamp = $snapTs.ToString('o')
            boot_id = $boot.BootId
            boot_time = $script:BootTime.ToString('o')
            uptime_seconds = (Get-UptimeSeconds)
            session = $session
            network = $net
            resources = $res
            tasks = $tasks
            services = $services
            probes = @($ports | Where-Object { $_.kind -eq 'probe' })
            listen_count = @($ports | Where-Object { $_.kind -eq 'listen' }).Count
            gasflow_processes = @($procs | Select-Object name, pid, session_id, owner)
            errors_in_sample = ($script:Errors.Count - $errBefore)
        }
        Add-Content -LiteralPath (Join-Path $script:RunDir 'snapshots.jsonl') -Value ($snap | ConvertTo-Json -Depth 8 -Compress) -Encoding UTF8

        Write-Log ('sample {0}: uptime={1}s tasks={2} probes={3} listen={4} user="{5}" explorer={6}' -f `
            $samples, $snap.uptime_seconds,
            (($tasks | ForEach-Object { '{0}={1}' -f ($_.task -replace 'GasFlow ',''), $_.state }) -join ';'),
            (($ports | Where-Object { $_.kind -eq 'probe' } | ForEach-Object { '{0}:{1}={2}' -f $_.host, $_.port, $_.probe_ok }) -join ';'),
            $snap.listen_count, $session.computer_user, $session.explorer_processes)

        # As definicoes de tarefa e os eventos leves ja foram exportados no
        # bootstrap, antes da primeira amostra pesada.

        # keep an approximately constant cadence: subtract the work time
        $elapsed = ((Get-Date) - $sampleStarted).TotalSeconds
        $wait = [int]($SampleSeconds - $elapsed)
        if ($wait -lt 5) { $wait = 5 }
        if ((Get-Date).AddSeconds($wait) -lt $deadline) { Start-Sleep -Seconds $wait }
    } while ((Get-Date) -lt $deadline)
}
catch {
    Add-CollectorError 'main loop' $_.Exception.Message
}

Write-Log ('loop finished after {0} samples' -f $samples)

# ---- final exports
try { Export-TaskDefinitions } catch { Add-CollectorError 'task definitions final' $_.Exception.Message }
if ((Get-Date) -le $hardExportDeadline) {
    try {
        $channelsInfo = Export-Events -Tag ''
        $channelsInfo | Export-Csv -LiteralPath (Join-Path $script:RunDir 'event-channels.csv') -NoTypeInformation -Encoding UTF8
    } catch { Add-CollectorError 'events final' $_.Exception.Message }
} else {
    Write-Log 'deadline de exportacao atingido; export final de eventos omitido (evidencia early preservada)' 'WARN'
}

# ---- summary
$firstsObj = [ordered]@{
    wsl_service_running    = $firstWslService
    task_health_last_run   = $null
    task_home_server_last_run = $null
    port_443_open          = $null
    port_8088_open         = $null
    interactive_logon      = $firstLogin
    explorer_started       = $firstExplorer
}
if ($firstHealthRun) { $firstsObj.task_health_last_run = $firstHealthRun.ToString('o') }
if ($firstServerRun) { $firstsObj.task_home_server_last_run = $firstServerRun.ToString('o') }
if ($firstPortOpen.ContainsKey('443'))  { $firstsObj.port_443_open  = $firstPortOpen['443'] }
if ($firstPortOpen.ContainsKey('8088')) { $firstsObj.port_8088_open = $firstPortOpen['8088'] }

$summary = [ordered]@{
    phase = 'pre-login'
    preparation_test = [bool]$PreparationTest
    generated_at = (Get-Date).ToString('o')
    boot_id = $boot.BootId
    boot_time = $script:BootTime.ToString('o')
    boot_source = $bootSource
    machine_name = $env:COMPUTERNAME
    machine_guid = $boot.MachineGuid
    os = ('{0} {1}' -f $boot.OsCaption, $boot.OsVersion)
    total_mem_mb = $boot.TotalMemMB
    collector_start = $startedAt.ToString('o')
    collector_end = (Get-Date).ToString('o')
    sample_seconds = $SampleSeconds
    duration_minutes = $DurationMinutes
    samples = $samples
    firsts = $firstsObj
    final_task_state = $lastTaskState
    final_resources = $lastResource
    event_sources = $channelsInfo
    errors = $script:Errors
    notes = @(
        'Este coletor nao executa wsl.exe, docker, systemctl nem scripts de recuperacao.',
        'Portas detectadas por TCP connect; Get-NetTCPConnection pode nao listar portas do WSL2 em modo NAT.',
        'LastTaskResult isolado nao comprova inicializacao; usar firsts + samples + eventos.',
        '0x800710E0 (2147946720) significa instancia recusada por IgnoreNew, nao falha do servidor.'
    )
}
Set-Content -LiteralPath (Join-Path $script:RunDir 'boot-summary.json') -Value ($summary | ConvertTo-Json -Depth 8) -Encoding UTF8

# The checksum file must be the very last write, otherwise collector.log itself
# would change after being hashed. Success is reported on stdout only.
$count = Write-Checksums
Write-Output ('checksums written for {0} files | errors={1} | dir={2}' -f $count, $script:Errors.Count, $script:RunDir)

if ($script:Errors.Count -gt 0) { exit 1 }
exit 0
