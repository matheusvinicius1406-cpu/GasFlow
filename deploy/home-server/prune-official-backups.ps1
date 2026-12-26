param(
    [string]$BackupRoot = 'C:\GasFlowBackups\official',
    [int]$DailyKeep = 7,
    [int]$WeeklyKeep = 4,
    [int]$MonthlyKeep = 6,
    [datetime]$ReferenceTime = (Get-Date),
    [string]$StateDir = 'C:\ProgramData\GasFlow',
    [switch]$Apply
)

# GasFlow — retencao conservadora de bundles oficiais locais.
#
# - DRY-RUN por padrao: sem -Apply nada e apagado.
# - So considera candidatos bundles com nome yyyyMMdd-HHmmss, STATUS=COMPLETO,
#   manifest.json/MANIFEST.sha256/SHA256SUMS validos, componentes obrigatorios e
#   quick_check=ok (mesmas regras de verify-official-backup.ps1).
# - SEMPRE preserva o bundle valido mais novo, mesmo com keep=0.
# - Nao apaga bundle invalido/incompleto, diretorios com outro nome nem nada no SSD.
# - Pula se backup oficial ou sync do SSD estiverem em execucao (lock vivo).
# - Revalida a integridade imediatamente antes de remover cada bundle.
# - Politica configuravel; producao permanece em dry-run ate aprovacao do proprietario.
#
# Exit: 0 = ok/dry-run; 2 = erro, lock conflitante ou integridade mudou antes de apagar.

$ErrorActionPreference = 'Stop'
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Write-Info([string]$text) { Write-Output $text }

function Get-Sha256([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Test-LiveLock([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return $false }
    $text = (Get-Content -LiteralPath $path -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($text -match '^\d+$') {
        $lockPid = [int]$text
        if ($lockPid -gt 0 -and $lockPid -ne $PID -and (Get-Process -Id $lockPid -ErrorAction SilentlyContinue)) {
            return $true
        }
    }
    return $false
}

function Test-BundleValid([string]$dir) {
    if (-not (Test-Path -LiteralPath $dir)) { return $false }
    $names = @(Get-ChildItem -LiteralPath $dir -File | Select-Object -ExpandProperty Name)
    foreach ($r in @('manifest.json', 'SHA256SUMS', 'MANIFEST.sha256', 'STATUS')) {
        if ($names -notcontains $r) { return $false }
    }
    $status = (Get-Content -Raw -LiteralPath (Join-Path $dir 'STATUS')).Trim()
    if ($status -ne 'COMPLETO') { return $false }
    foreach ($rf in @('postgres\postgres.dump', 'postgres\postgres.restore-list.txt', 'whatsapp\app.db', 'whatsapp\quick_check.txt')) {
        if (-not (Test-Path -LiteralPath (Join-Path $dir $rf))) { return $false }
    }
    $expectedManifest = ((Get-Content -Raw -LiteralPath (Join-Path $dir 'MANIFEST.sha256')).Trim() -split '\s+')[0].ToLowerInvariant()
    if ((Get-Sha256 (Join-Path $dir 'manifest.json')) -ne $expectedManifest) { return $false }
    $verified = 0
    foreach ($line in Get-Content -LiteralPath (Join-Path $dir 'SHA256SUMS')) {
        if ($line -match '^([A-Fa-f0-9]{64})\s+(.+)$') {
            $expected = $Matches[1].ToLowerInvariant()
            $leaf = $Matches[2].Trim().Replace('/', '\')
            $file = Join-Path $dir $leaf
            if (-not (Test-Path -LiteralPath $file)) { return $false }
            if ((Get-Sha256 $file) -ne $expected) { return $false }
            $verified++
        }
    }
    if ($verified -lt 4) { return $false }
    $qc = (Get-Content -Raw -LiteralPath (Join-Path $dir 'whatsapp\quick_check.txt')).Trim()
    if ($qc -ne 'ok') { return $false }
    return $true
}

# ---------------------------------------------------------------------------
# Lock: nao roda durante backup/sync; lock proprio atomico.
# ---------------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
foreach ($other in @('backup-official.lock', 'sync-official-ssd.lock')) {
    if (Test-LiveLock (Join-Path $StateDir $other)) {
        Write-Info "STATE=LOCKED DETAIL=outro processo em execucao ($other)"
        exit 2
    }
}
$lockPath = Join-Path $StateDir 'prune-official-backups.lock'
if (Test-Path -LiteralPath $lockPath) {
    if (Test-LiveLock $lockPath) {
        Write-Info 'STATE=LOCKED DETAIL=prune ja em execucao'
        exit 2
    }
    Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
}
try {
    $fs = [System.IO.File]::Open($lockPath, 'CreateNew', 'Write', 'None')
    $bytes = $script:Utf8NoBom.GetBytes([string]$PID)
    $fs.Write($bytes, 0, $bytes.Length)
    $fs.Close()
}
catch {
    Write-Info 'STATE=LOCKED DETAIL=prune ja em execucao'
    exit 2
}

$exitCode = 0
try {
    foreach ($n in @($DailyKeep, $WeeklyKeep, $MonthlyKeep)) {
        if ($n -lt 0) { throw 'parametros de retencao nao podem ser negativos' }
    }
    if (-not (Test-Path -LiteralPath $BackupRoot)) {
        Write-Info 'STATE=ROOT_MISSING'
        $exitCode = 2
        exit $exitCode
    }

    $culture = [System.Globalization.CultureInfo]::InvariantCulture
    $valid = @()
    $invalid = @()
    foreach ($d in @(Get-ChildItem -LiteralPath $BackupRoot -Directory | Sort-Object Name -Descending)) {
        if ($d.Name -notmatch '^\d{8}-\d{6}$') {
            Write-Info ("SKIP_NON_BUNDLE={0}" -f $d.Name)
            continue
        }
        $stamp = [datetime]::MinValue
        if (-not [datetime]::TryParseExact($d.Name, 'yyyyMMdd-HHmmss', $culture, [System.Globalization.DateTimeStyles]::None, [ref]$stamp)) {
            Write-Info ("SKIP_NON_BUNDLE={0}" -f $d.Name)
            continue
        }
        if ($stamp -gt $ReferenceTime) {
            # Bundle com timestamp no futuro: nao e candidato seguro.
            Write-Info ("SKIP_FUTURE={0}" -f $d.Name)
            continue
        }
        if (Test-BundleValid $d.FullName) {
            $valid += [pscustomobject]@{ Name = $d.Name; Path = $d.FullName; Stamp = $stamp }
        }
        else {
            $invalid += [pscustomobject]@{ Name = $d.Name; Path = $d.FullName; Stamp = $stamp }
        }
    }
    $valid = @($valid | Sort-Object Stamp -Descending)

    # Conjuntos de preservacao: N dias, N semanas ISO e N meses mais recentes.
    $keep = @{}
    if ($valid.Count -gt 0) {
        $keep[$valid[0].Name] = 'NEWEST'
    }
    $dayKeys = @($valid | ForEach-Object { $_.Stamp.ToString('yyyy-MM-dd') } | Select-Object -Unique)
    $weekKeys = @($valid | ForEach-Object {
        $cal = [System.Globalization.CultureInfo]::InvariantCulture.Calendar
        $wk = $cal.GetWeekOfYear($_.Stamp, [System.Globalization.CalendarWeekRule]::FirstFourDayWeek, [System.DayOfWeek]::Monday)
        "{0}-W{1:00}" -f $_.Stamp.Year, $wk
    } | Select-Object -Unique)
    $monthKeys = @($valid | ForEach-Object { $_.Stamp.ToString('yyyy-MM') } | Select-Object -Unique)

    $dayKeep = @($dayKeys | Select-Object -First $DailyKeep)
    $weekKeep = @($weekKeys | Select-Object -First $WeeklyKeep)
    $monthKeep = @($monthKeys | Select-Object -First $MonthlyKeep)
    $calInv = [System.Globalization.CultureInfo]::InvariantCulture.Calendar

    foreach ($b in $valid) {
        if ($keep.ContainsKey($b.Name)) { continue }
        $day = $b.Stamp.ToString('yyyy-MM-dd')
        $wk = "{0}-W{1:00}" -f $b.Stamp.Year, $calInv.GetWeekOfYear($b.Stamp, [System.Globalization.CalendarWeekRule]::FirstFourDayWeek, [System.DayOfWeek]::Monday)
        $mon = $b.Stamp.ToString('yyyy-MM')
        if ($dayKeep -contains $day) { $keep[$b.Name] = 'DAILY'; continue }
        if ($weekKeep -contains $wk) { $keep[$b.Name] = 'WEEKLY'; continue }
        if ($monthKeep -contains $mon) { $keep[$b.Name] = 'MONTHLY'; continue }
    }

    $prune = @($valid | Where-Object { -not $keep.ContainsKey($_.Name) })
    Write-Info ("RETENTION daily={0} weekly={1} monthly={2} reference={3}" -f $DailyKeep, $WeeklyKeep, $MonthlyKeep, $ReferenceTime.ToString('yyyy-MM-dd HH:mm:ss'))
    Write-Info ("TOTAL_VALID={0} TOTAL_INVALID={1} TO_PRUNE={2}" -f $valid.Count, $invalid.Count, $prune.Count)
    foreach ($b in $valid) {
        if ($keep.ContainsKey($b.Name)) {
            Write-Info ("PLAN_KEEP={0} reason={1}" -f $b.Name, $keep[$b.Name])
        }
    }
    foreach ($b in $invalid) {
        Write-Info ("SKIP_INVALID={0}" -f $b.Name)
    }

    if (-not $Apply) {
        foreach ($p in $prune) { Write-Info ("PLAN_PRUNE={0}" -f $p.Name) }
        if ($prune.Count -eq 0) {
            Write-Info 'STATE=NOTHING_TO_PRUNE'
        }
        else {
            Write-Info ("DRY_RUN=NO_CHANGES to_prune={0} RUN_AGAIN_WITH=-Apply" -f $prune.Count)
        }
        exit 0
    }

    $removed = 0
    foreach ($p in $prune) {
        # Revalida imediatamente antes de remover; se mudou, nao apaga.
        if (-not (Test-BundleValid $p.Path)) {
            Write-Info ("SKIP_CHANGED={0}" -f $p.Name)
            $exitCode = 2
            continue
        }
        Remove-Item -LiteralPath $p.Path -Recurse -Force
        if (Test-Path -LiteralPath $p.Path) {
            Write-Info ("DELETE_FAILED={0}" -f $p.Name)
            $exitCode = 2
            continue
        }
        Write-Info ("PRUNED={0}" -f $p.Name)
        $removed++
    }
    Write-Info ("STATE=PRUNED removed={0} failed={1}" -f $removed, ($prune.Count - $removed))
    if ($exitCode -eq 0) {
        $history = [ordered]@{
            status      = 'PRUNED'
            removed     = $removed
            daily_keep  = $DailyKeep
            weekly_keep = $WeeklyKeep
            monthly_keep = $MonthlyKeep
            finished_at = (Get-Date).ToString('o')
        }
        [System.IO.File]::AppendAllText((Join-Path $StateDir 'prune-status.jsonl'), (($history | ConvertTo-Json -Compress) + "`n"), $script:Utf8NoBom)
    }
}
catch {
    Write-Info ("STATE=ERROR DETAIL={0}" -f $_.Exception.Message)
    $exitCode = 2
}
finally {
    Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
}
exit $exitCode
