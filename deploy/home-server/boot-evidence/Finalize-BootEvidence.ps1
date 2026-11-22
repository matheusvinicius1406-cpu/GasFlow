<#
    GasFlow Home Server - Finalize Boot Evidence  (P09.8)
    -----------------------------------------------------
    Run ONLY after the owner has logged in to Windows and the pre-login
    collector run has finished (or its 20 minutes have elapsed).

    WHAT IT DOES, IN THIS ORDER
      1. records the exact finalization time
      2. records the login time when it can be determined
      3. finds the evidence folder of the latest boot
      4. records the state of the WSL distribution WITHOUT starting it
      5. re-reads tasks, services and ports
      6. exports the available events
      7. builds a chronological summary
      8. writes SHA-256 hashes of everything

    Only AFTER steps 1-8 are on disk can it, with -CollectWslLogs, copy the
    internal WSL logs into a clearly separated subfolder. The pre-login
    evidence is never rewritten.

    It does not start WSL, Docker, containers or services.
#>
[CmdletBinding()]
param(
    [string]$OutputRoot = 'C:\ProgramData\GasFlow\BootEvidence',
    [string]$BootFolder = '',
    [switch]$CollectWslLogs,
    [string]$DistroName = 'GasFlow-HS',
    [int]$EventBudgetSeconds = 120
)

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'

$OfficialTasks = @(
    'GasFlow Home Server', 'GasFlow Home Server Health',
    'GasFlow Backup Internal', 'GasFlow Backup Internal Watchdog'
)
$ProbeTargets = @(
    @{ Host = '127.0.0.1'; Port = 443;  Name = 'caddy-https-loopback' },
    @{ Host = '127.0.0.1'; Port = 8088; Name = 'frontend-loopback' }
)

function Test-TcpPort {
    param([string]$TargetHost, [int]$Port, [int]$TimeoutMs = 1500)
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        $ar = $c.BeginConnect($TargetHost, $Port, $null, $null)
        if (-not $ar.AsyncWaitHandle.WaitOne($TimeoutMs)) { return $false }
        $c.EndConnect($ar); return $true
    } catch { return $false } finally { $c.Close() }
}

# Get-WinEvent nao tem timeout nativo e -MaxEvents limita itens, nao a
# varredura. No HDD esta maquina, uma unica consulta ao canal System levou
# 3min38s. O runspace abaixo aborta a consulta no prazo definido.
function Invoke-EventQuery {
    param([hashtable]$FilterHashtable, [int]$MaxEvents = 2000, [int]$TimeoutSeconds = 45)
    $scriptText = @'
param($fh, $max)
foreach ($e in @(Get-WinEvent -FilterHashtable $fh -MaxEvents $max -ErrorAction Stop)) {
    [pscustomobject]@{
        TimeCreated = $e.TimeCreated; Id = $e.Id; Level = $e.Level
        LevelDisplayName = $e.LevelDisplayName; ProviderName = $e.ProviderName
        LogName = $e.LogName; Message = $e.Message; Xml = $e.ToXml()
    }
}
'@
    $ps = [powershell]::Create()
    [void]$ps.AddScript($scriptText)
    [void]$ps.AddArgument($FilterHashtable)
    [void]$ps.AddArgument($MaxEvents)
    $h = $ps.BeginInvoke()
    if ($h.AsyncWaitHandle.WaitOne($TimeoutSeconds * 1000)) {
        $err = $null
        try { $r = @($ps.EndInvoke($h)) } catch { $r = @(); $err = $_.Exception.Message }
        try { $ps.Dispose() } catch { }
        return [pscustomobject]@{ ok = $true; events = @($r); error = $err; timeout = $false }
    }
    try { $ps.Stop() } catch { }
    try { $ps.Dispose() } catch { }
    return [pscustomobject]@{ ok = $false; events = @(); error = $null; timeout = $true }
}

# ---- 0. resolve target folder
if (-not $BootFolder) {
    # Choose by the real boot time recorded in boot-summary.json, never by name:
    # two boots on the same day share the date prefix and the id is a hash.
    $cand = Get-ChildItem -LiteralPath $OutputRoot -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like 'BOOT-*' -and $_.Name -notlike 'BOOT-*-r*' }
    if (-not $cand) {
        Write-Output ('FATAL: nenhuma pasta BOOT-* encontrada em {0}. O coletor rodou no boot?' -f $OutputRoot)
        exit 2
    }
    $ranked = foreach ($d in $cand) {
        $bt = [datetime]::MinValue
        $sp = Join-Path $d.FullName 'boot-summary.json'
        if (Test-Path -LiteralPath $sp) {
            try { $bt = [datetime]::Parse((Get-Content -LiteralPath $sp -Raw | ConvertFrom-Json).boot_time) } catch { }
        }
        [pscustomobject]@{ Folder = $d.FullName; BootTime = $bt; Modified = $d.LastWriteTime }
    }
    $BootFolder = ($ranked | Sort-Object BootTime, Modified | Select-Object -Last 1).Folder
}
if (-not (Test-Path -LiteralPath $BootFolder)) { Write-Output ('FATAL: pasta inexistente: {0}' -f $BootFolder); exit 2 }

# Cada execucao grava em uma pasta propria. Reexecutar o finalizador NUNCA
# sobrescreve a evidencia post-login anterior (nem a pre-login).
$post = Join-Path $BootFolder 'POST-LOGIN'
$n = 1
while (Test-Path -LiteralPath $post) {
    $n++
    $post = Join-Path $BootFolder ('POST-LOGIN-r{0}' -f $n)
}
New-Item -ItemType Directory -Path $post -Force | Out-Null
$logPath = Join-Path $post 'finalize.log'
function Write-Log { param([string]$m, [string]$lvl = 'INFO')
    $line = '{0} [{1}] {2}' -f (Get-Date).ToString('o'), $lvl, $m
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
    Write-Output $line
}

# ---- boot context
$os       = Get-CimInstance -ClassName Win32_OperatingSystem
$bootTime = $os.LastBootUpTime
$node     = $env:COMPUTERNAME
Write-Log ('finalize start | boot={0} | folder={1}' -f $bootTime.ToString('o'), $BootFolder)

# ---- 1 + 2. finish time and login time
$finishTime = (Get-Date)
$login = [ordered]@{ detected = $null; source = 'none'; computer_user = [string](Get-CimInstance -ClassName Win32_ComputerSystem -OperationTimeoutSec 20).UserName; detail = @() }
# ArrayList (nao array fixo): `@()` em ordered hashtable e object[] e .Add()
# falha com "Colecao tinha tamanho fixo" (bug observado em 20/11/2026).
$login.detail = New-Object System.Collections.ArrayList

# a) Security 4624 logon type 2/11 after boot (needs elevation)
try {
    $q = Invoke-EventQuery -FilterHashtable @{ LogName = 'Security'; StartTime = $bootTime; Id = 4624 } -MaxEvents 500 -TimeoutSeconds 45
    if ($q.timeout) { Write-Log 'Security 4624: timeout de 45s (consulta abortada)' 'WARN' }
    elseif ($q.error -and $q.error -notmatch 'Nenhum evento|No events') { throw $q.error }
    foreach ($e in ($q.events | Sort-Object TimeCreated)) {
        $x = [xml]$e.Xml
        $lt = ($x.Event.EventData.Data | Where-Object { $_.Name -eq 'LogonType' }).'#text'
        $tu = ($x.Event.EventData.Data | Where-Object { $_.Name -eq 'TargetUserName' }).'#text'
        if ($lt -in '2', '11' -and $tu -notmatch '\$$' -and $tu -notin 'SYSTEM', 'LOCAL SERVICE', 'NETWORK SERVICE') {
            if (-not $login.detected) { $login.detected = $e.TimeCreated.ToString('o'); $login.source = 'Security 4624 LogonType=' + $lt; }
            [void]$login.detail.Add(('{0} user={1} type={2}' -f $e.TimeCreated.ToString('o'), $tu, $lt))
        }
    }
} catch { Write-Log ('Security 4624 indisponivel: {0}' -f $_.Exception.Message) 'WARN' }

# b) Winlogon 7001 (interactive logon notification)
if (-not $login.detected) {
    try {
        $q7 = Invoke-EventQuery -FilterHashtable @{ LogName = 'Microsoft-Windows-Winlogon/Operational'; StartTime = $bootTime; Id = 7001 } -MaxEvents 50 -TimeoutSeconds 30
        $first = ($q7.events | Sort-Object TimeCreated | Select-Object -First 1)
        if ($first) { $login.detected = $first.TimeCreated.ToString('o'); $login.source = 'Winlogon 7001' }
    } catch { Write-Log 'Winlogon 7001 indisponivel' 'WARN' }
}

# c) current interactive sessions
if (-not $login.detected) {
    try {
        $s = Get-CimInstance -ClassName Win32_LogonSession | Where-Object { $_.LogonType -in 2, 11 -and $_.StartTime -gt $bootTime.AddMinutes(-2) } | Sort-Object StartTime | Select-Object -First 1
        if ($s) { $login.detected = $s.StartTime.ToString('o'); $login.source = 'Win32_LogonSession' }
    } catch { }
}
Write-Log ('login detectado: {0} ({1})' -f $login.detected, $login.source)

# ---- 4. distro state without starting it
$distro = [ordered]@{ name = $DistroName; state = 'unknown'; source = 'none'; raw = '' }
# a) registry (does not start anything)
try {
    $lx = Get-ChildItem -Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Lxss' -ErrorAction Stop
    foreach ($k in $lx) {
        $p = Get-ItemProperty -Path $k.PSPath -ErrorAction SilentlyContinue
        if ($p.DistributionName -eq $DistroName) {
            $distro.raw  = 'registry Version=' + $p.Version + ' State=' + $p.State
            $distro.source = 'registry'
            $distro.state = switch ([int]$p.State) { 1 { 'Running' } 0 { 'Stopped' } default { 'State=' + $p.State } }
            break
        }
    }
} catch { Write-Log 'registro Lxss indisponivel' 'WARN' }
# b) wsl -l -v (lists only; does not start a distribution)
try {
    $out = (& "$env:SystemRoot\System32\wsl.exe" -l -v 2>&1 | Out-String)
    $out = $out -replace "`0", ''
    $distro.raw = ($distro.raw + ' | ' + ($out -replace '\s+', ' ')).Trim()
    foreach ($line in ($out -split "`r?`n")) {
        if ($line -match [regex]::Escape($DistroName) -and $line -match '(Running|Stopped|Installing|Uninstalling)') {
            $distro.state = $Matches[1]; $distro.source = ($distro.source + '+wsl-l-v').Trim('+')
        }
    }
} catch { Write-Log 'wsl -l -v falhou' 'WARN' }
Write-Log ('distro {0} = {1} ({2})' -f $DistroName, $distro.state, $distro.source)

# ---- 5. tasks, services, ports
$ts = (Get-Date).ToString('o')
$tasks = foreach ($n in $OfficialTasks) {
    $row = [ordered]@{ timestamp = $ts; task = $n; state = ''; last_run = ''; last_result = ''; next_run = ''; missed_runs = '' }
    try {
        $t = Get-ScheduledTask -TaskName $n -ErrorAction Stop
        $row.state = [string]$t.State
        $i = Get-ScheduledTaskInfo -TaskName $n -ErrorAction Stop
        if ($i.LastRunTime) { $row.last_run = $i.LastRunTime.ToString('o') }
        $row.last_result = [string]$i.LastTaskResult
        if ($i.NextRunTime) { $row.next_run = $i.NextRunTime.ToString('o') }
        $row.missed_runs = [string]$i.NumberOfMissedRuns
    } catch { $row.state = 'MISSING' }
    [pscustomobject]$row
}
$tasks | Export-Csv -LiteralPath (Join-Path $post 'task-state-post-login.csv') -NoTypeInformation -Encoding UTF8

$services = foreach ($n in 'WslService', 'vmcompute', 'HvHost', 'com.docker.service') {
    $row = [ordered]@{ timestamp = $ts; service = $n; exists = $false; status = ''; start_type = '' }
    try { $s = Get-Service -Name $n -ErrorAction Stop; $row.exists = $true; $row.status = [string]$s.Status; $row.start_type = [string]$s.StartType } catch { $row.status = 'MISSING' }
    [pscustomobject]$row
}
$services | Export-Csv -LiteralPath (Join-Path $post 'services-post-login.csv') -NoTypeInformation -Encoding UTF8

$ports = foreach ($t in $ProbeTargets) {
    [pscustomobject][ordered]@{ timestamp = $ts; host = $t.Host; port = $t.Port; name = $t.Name; reachable = (Test-TcpPort -TargetHost $t.Host -Port $t.Port) }
}
$ports | Export-Csv -LiteralPath (Join-Path $post 'ports-post-login.csv') -NoTypeInformation -Encoding UTF8

$listeners = @()
try { $listeners = Get-NetTCPConnection -State Listen -ErrorAction Stop | Select-Object LocalAddress, LocalPort, OwningProcess | Sort-Object LocalPort } catch { }
$listeners | Export-Csv -LiteralPath (Join-Path $post 'listeners-post-login.csv') -NoTypeInformation -Encoding UTF8

# ---- 6. events
$since = $bootTime.AddMinutes(-3)
$evSpecs = @(
    @{ File = 'system-events-post-login.xml'; Channel = 'System'; Ids = $null },
    @{ File = 'taskscheduler-events-post-login.xml'; Channel = 'Microsoft-Windows-TaskScheduler/Operational'; Ids = $null },
    @{ File = 'wsl-events-post-login.xml'; Channel = 'Microsoft-Windows-Hyper-V-Compute-Operational'; Ids = $null },
    @{ File = 'wsl-events-post-login.xml'; Channel = 'Microsoft-Windows-Kernel-Boot/Operational'; Ids = $null },
    @{ File = 'wsl-events-post-login.xml'; Channel = 'Microsoft-Windows-Winlogon/Operational'; Ids = $null },
    @{ File = 'wsl-events-post-login.xml'; Channel = 'Microsoft-Windows-TerminalServices-LocalSessionManager/Operational'; Ids = $null }
)
$groups = @{}
$msgs = New-Object System.Collections.ArrayList
$evSw = [System.Diagnostics.Stopwatch]::StartNew()
foreach ($sp in $evSpecs) {
    if ($evSw.Elapsed.TotalSeconds -gt $EventBudgetSeconds) {
        Write-Log ('orcamento de eventos esgotado ({0}s); canais restantes omitidos' -f $EventBudgetSeconds) 'WARN'
        break
    }
    if (-not $groups.ContainsKey($sp.File)) { $groups[$sp.File] = New-Object System.Collections.ArrayList }
    $fh = @{ LogName = $sp.Channel; StartTime = $since }
    if ($sp.Ids) { $fh.Id = $sp.Ids }
    try {
        $q = Invoke-EventQuery -FilterHashtable $fh -MaxEvents 2000 -TimeoutSeconds 45
        if ($q.timeout) {
            Write-Log ('canal {0}: timeout de 45s (consulta abortada)' -f $sp.Channel) 'WARN'
        }
        foreach ($e in $q.events) {
            [void]$groups[$sp.File].Add($e)
            $m = ''; try { $m = ($e.Message -replace '\r?\n', ' ') } catch { }
            [void]$msgs.Add([pscustomobject][ordered]@{ time = $e.TimeCreated.ToString('o'); id = $e.Id; level = $e.LevelDisplayName; provider = $e.ProviderName; channel = $e.LogName; message = $m })
        }
    } catch { }
}
foreach ($f in $groups.Keys) {
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.AppendLine('<?xml version="1.0" encoding="UTF-8"?>')
    [void]$sb.AppendLine(('<Events collected="{0}" boot="{1}">' -f (Get-Date).ToString('o'), $bootTime.ToString('o')))
    foreach ($e in ($groups[$f] | Sort-Object TimeCreated)) { try { [void]$sb.AppendLine($e.Xml) } catch { } }
    [void]$sb.AppendLine('</Events>')
    Set-Content -LiteralPath (Join-Path $post $f) -Value $sb.ToString() -Encoding UTF8
}
if ($msgs.Count -gt 0) { $msgs | Sort-Object time | Export-Csv -LiteralPath (Join-Path $post 'events-messages-post-login.csv') -NoTypeInformation -Encoding UTF8 }

# ---- 7. chronology (pre-login summary + post-login facts)
$pre = $null
$summaryPath = Join-Path $BootFolder 'boot-summary.json'
if (Test-Path -LiteralPath $summaryPath) { try { $pre = Get-Content -LiteralPath $summaryPath -Raw | ConvertFrom-Json } catch { } }

$chrono = New-Object System.Collections.ArrayList
function Add-Chrono { param([string]$Event, $When, [string]$Evidence)
    [void]$chrono.Add([pscustomobject][ordered]@{ event = $Event; time = $When; evidence = $Evidence })
}
Add-Chrono 'Boot Windows' $bootTime.ToString('o') 'Win32_OperatingSystem.LastBootUpTime'
if ($pre) {
    if ($pre.firsts.wsl_service_running)      { Add-Chrono 'WslService Running'  $pre.firsts.wsl_service_running 'collector samples/services.csv' }
    if ($pre.firsts.task_health_last_run)     { Add-Chrono 'Health executou'     $pre.firsts.task_health_last_run 'collector samples/task-state.csv' }
    if ($pre.firsts.task_home_server_last_run){ Add-Chrono 'Home Server executou' $pre.firsts.task_home_server_last_run 'collector samples/task-state.csv' }
    if ($pre.firsts.port_443_open)            { Add-Chrono 'Porta 443 respondeu' $pre.firsts.port_443_open 'collector probes (pre-login)' }
    if ($pre.firsts.port_8088_open)           { Add-Chrono 'Porta 8088 respondeu' $pre.firsts.port_8088_open 'collector probes (pre-login)' }
    if ($pre.firsts.interactive_logon)        { Add-Chrono 'Logon interativo'    $pre.firsts.interactive_logon 'collector samples/session' }
}
if ($login.detected) { Add-Chrono 'Logon (pos-login apurado)' $login.detected ('Security/Winlogon: ' + $login.source) }
Add-Chrono 'Finalizacao da coleta' $finishTime.ToString('o') 'este script'

$chronoPath = Join-Path $post 'chronology.csv'
$chrono | Sort-Object { try { [datetime]::Parse($_.time) } catch { [datetime]::MaxValue } } |
    Export-Csv -LiteralPath $chronoPath -NoTypeInformation -Encoding UTF8

$preLoginHealthy = $false
$preLogin8088 = $false
if ($pre) {
    if ($pre.firsts.port_443_open)  { $preLoginHealthy = $true }
    if ($pre.firsts.port_8088_open) { $preLogin8088 = $true }
}
$finalize = [ordered]@{
    phase = 'post-login'
    finalized_at = $finishTime.ToString('o')
    boot_time = $bootTime.ToString('o')
    boot_folder = $BootFolder
    login = $login
    distro = $distro
    pre_login_collector_found = [bool]$pre
    pre_login_samples = if ($pre) { $pre.samples } else { $null }
    pre_login_firsts = if ($pre) { $pre.firsts } else { $null }
    service_443_before_login = $preLoginHealthy
    tasks_now = @($tasks)
    services_now = @($services)
    ports_now = @($ports)
    distro_was_running_at_finalize = ($distro.state -eq 'Running')
    wsl_logs_collected = $false
    notes = @(
        'Evidencia pre-login fica em ' + $BootFolder + ' (checksums.sha256).',
        'Este script nao inicia WSL nem Docker; se a distro estava Stopped, ela permanece Stopped.',
        'Logs internos do WSL so sao copiados com -CollectWslLogs e em subpasta separada.'
    )
}

# ---- 8. checksums of everything in the boot folder
function Write-PostChecksums {
    $hashFiles = Get-ChildItem -LiteralPath $BootFolder -Recurse -File | Where-Object { $_.Name -notlike 'checksums*.sha256' }
    $lines = foreach ($f in $hashFiles) {
        $h = Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256
        '{0}  {1}' -f $h.Hash.ToLower(), ($f.FullName.Substring($BootFolder.Length + 1) -replace '\\', '/')
    }
    $text = (@($lines) -join "`n") + "`n"
    [System.IO.File]::WriteAllText((Join-Path $post 'checksums-post-login.sha256'), $text, (New-Object System.Text.UTF8Encoding($false)))
    return @($lines).Count
}
$hashCount = Write-PostChecksums
Write-Log ('checksums post-login: {0} arquivos' -f $hashCount)

# ---- optional, explicitly separated: internal WSL logs
if ($CollectWslLogs) {
    if ($distro.state -ne 'Running') {
        $finalize.wsl_logs_skipped = 'distro Stopped - nada iniciado'
        Write-Log 'distro Stopped: coleta de logs internos NAO executada e nada foi iniciado' 'WARN'
    } else {
        $wslDir = Join-Path $post 'WSL-INTERNAL'
        New-Item -ItemType Directory -Path $wslDir -Force | Out-Null
        Write-Log 'copiando logs internos (leitura apenas, nada reiniciado)'
        $cmd = @'
set -u
out=/mnt/c/ProgramData/GasFlow/BootEvidence/.tmp_wsl_export
rm -rf "$out"; mkdir -p "$out"
for f in /var/log/gasflow-keepalive.log /var/log/gasflow-health.log /root/.gasflow/server-state/health.log /root/.gasflow/server-state/last-health.json; do
  [ -f "$f" ] && cp -a "$f" "$out/$(echo $f | tr '/' '_')" || true
done
journalctl -b -u gasflow-lab-stack.service --no-pager > "$out/journal-gasflow-lab-stack.txt" 2>/dev/null || true
journalctl -b -u docker --no-pager > "$out/journal-docker.txt" 2>/dev/null || true
journalctl -b -u docker.socket --no-pager > "$out/journal-docker-socket.txt" 2>/dev/null || true
systemctl status gasflow-lab-stack.service --no-pager -l > "$out/status-gasflow-lab-stack.txt" 2>/dev/null || true
docker ps -a --format '{{.Names}}|{{.Status}}|{{.Ports}}' > "$out/docker-ps.txt" 2>/dev/null || true
chmod -R a+r "$out"
ls -1 "$out"
'@
        try {
            $winTmp = 'C:\ProgramData\GasFlow\BootEvidence\.tmp_wsl_export'
            $hostScript = 'C:\ProgramData\GasFlow\BootEvidence\.tmp_wsl_export_run.sh'
            $wslScript = '/mnt/c/ProgramData/GasFlow/BootEvidence/.tmp_wsl_export_run.sh'
            Set-Content -LiteralPath $hostScript -Value $cmd -Encoding ASCII
            & "$env:SystemRoot\System32\wsl.exe" -d $DistroName -u root -e /bin/bash $wslScript 2>&1 | ForEach-Object { Write-Log ('wsl: ' + $_) }
            if (Test-Path -LiteralPath $winTmp) {
                Copy-Item -LiteralPath $winTmp -Destination (Join-Path $wslDir 'raw') -Recurse -Force
                Remove-Item -LiteralPath $winTmp -Recurse -Force -ErrorAction SilentlyContinue
                $finalize.wsl_logs_collected = $true
            }
            Remove-Item -LiteralPath $hostScript -Force -ErrorAction SilentlyContinue
        } catch {
            Write-Log ('falha ao copiar logs internos: ' + $_.Exception.Message) 'ERROR'
            $finalize.wsl_logs_skipped = $_.Exception.Message
        }
    }
} else {
    Write-Log 'logs internos nao coletados nesta execucao (use -CollectWslLogs apos analisar a evidencia pre-login)'
}

Set-Content -LiteralPath (Join-Path $post 'finalize-summary.json') -Value ($finalize | ConvertTo-Json -Depth 8) -Encoding UTF8

# O checksum TEM de ser a ultima escrita: qualquer log depois dele invalidaria
# o proprio finalize.log (defeito observado na evidencia de 20/11).
Write-Log ('finalize done | post-login dir={0}' -f $post)
$hashCount = Write-PostChecksums
Write-Output ''
Write-Output 'RESUMO:'
Write-Output ('  pasta do boot : {0}' -f $BootFolder)
Write-Output ('  boot          : {0}' -f $bootTime.ToString('o'))
Write-Output ('  login         : {0} ({1})' -f $login.detected, $login.source)
Write-Output ('  distro        : {0} ({1})' -f $distro.state, $distro.source)
Write-Output ('  443 antes do login? : {0}' -f $preLoginHealthy)
Write-Output ('  8088 antes do login? : {0}' -f $preLogin8088)
Write-Output ('  logs WSL coletados   : {0}' -f $finalize.wsl_logs_collected)
Write-Output ''
exit 0
