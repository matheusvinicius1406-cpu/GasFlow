param(
    [string]$BackupRoot = 'C:\GasFlowBackups\official',
    [int]$MaxAgeHours = 26,
    [switch]$Quiet
)

# Verificacao SOMENTE LEITURA de bundles oficiais do GasFlow Server.
# Suporta o formato v2 (manifest.json + SHA256SUMS + MANIFEST.sha256 + STATUS)
# e le bundles legados (postgres.dump + whatsapp.tgz + SHA256SUMS) para nao
# invalidar o historico.
# Nao grava, nao apaga, nao executa backup e nao toca em containers.
#
# Exit: 0 = bundle valido e dentro do RPO; 2 = ausente/antigo/incompleto ou
# bundle mais novo incompleto; 1 = hash divergente/invalido.

$ErrorActionPreference = 'Stop'

function Write-Line([string]$text) {
    if (-not $Quiet) { Write-Output $text }
}

function Get-Sha256([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Test-SumsFile([string]$dir, [string]$sumsName, [int]$minEntries) {
    $sumsPath = Join-Path $dir $sumsName
    if (-not (Test-Path -LiteralPath $sumsPath)) { return $false }
    $verified = 0
    foreach ($line in Get-Content -LiteralPath $sumsPath) {
        if ($line -match '^([A-Fa-f0-9]{64})\s+(.+)$') {
            $expected = $Matches[1].ToLowerInvariant()
            $leaf = $Matches[2].Trim().Replace('/', '\')
            $file = Join-Path $dir $leaf
            if (-not (Test-Path -LiteralPath $file)) { return $false }
            if ((Get-Sha256 $file) -ne $expected) { return $false }
            $verified++
        }
    }
    return ($verified -ge $minEntries)
}

function Get-BundleState([string]$dir) {
    $names = @(Get-ChildItem -LiteralPath $dir -File | Select-Object -ExpandProperty Name)
    $v2Required = @('manifest.json', 'SHA256SUMS', 'MANIFEST.sha256', 'STATUS')
    $isV2 = $true
    foreach ($r in $v2Required) { if ($names -notcontains $r) { $isV2 = $false } }
    if ($isV2) {
        $status = (Get-Content -Raw -LiteralPath (Join-Path $dir 'STATUS')).Trim()
        if ($status -ne 'COMPLETO') {
            return [pscustomobject]@{ Kind = 'v2'; Complete = $false; Valid = $false; Reason = "STATUS=$status" }
        }
        $requiredFiles = @(
            'postgres\postgres.dump',
            'postgres\postgres.restore-list.txt',
            'whatsapp\app.db',
            'whatsapp\quick_check.txt'
        )
        foreach ($rf in $requiredFiles) {
            if (-not (Test-Path -LiteralPath (Join-Path $dir $rf))) {
                return [pscustomobject]@{ Kind = 'v2'; Complete = $false; Valid = $false; Reason = "componente obrigatorio ausente: $rf" }
            }
        }
        $manifestHashPath = Join-Path $dir 'MANIFEST.sha256'
        $expectedManifest = ((Get-Content -Raw -LiteralPath $manifestHashPath).Trim() -split '\s+')[0].ToLowerInvariant()
        if ((Get-Sha256 (Join-Path $dir 'manifest.json')) -ne $expectedManifest) {
            return [pscustomobject]@{ Kind = 'v2'; Complete = $true; Valid = $false; Reason = 'manifest.json com SHA-256 divergente' }
        }
        if (-not (Test-SumsFile $dir 'SHA256SUMS' 4)) {
            return [pscustomobject]@{ Kind = 'v2'; Complete = $true; Valid = $false; Reason = 'SHA256SUMS divergente ou incompleto' }
        }
        $qcPath = Join-Path $dir 'whatsapp\quick_check.txt'
        $qc = (Get-Content -Raw -LiteralPath $qcPath).Trim()
        if ($qc -ne 'ok') {
            return [pscustomobject]@{ Kind = 'v2'; Complete = $true; Valid = $false; Reason = "quick_check=$qc" }
        }
        return [pscustomobject]@{ Kind = 'v2'; Complete = $true; Valid = $true; Reason = $null }
    }

    # Formato legado (pre-v2): 4 arquivos.
    $legacyRequired = @('postgres.dump', 'whatsapp.tgz', 'postgres.restore-list.txt', 'SHA256SUMS')
    foreach ($r in $legacyRequired) {
        if ($names -notcontains $r) {
            return [pscustomobject]@{ Kind = 'legacy'; Complete = $false; Valid = $false; Reason = 'arquivo legado ausente' }
        }
    }
    if (-not (Test-SumsFile $dir 'SHA256SUMS' 1)) {
        return [pscustomobject]@{ Kind = 'legacy'; Complete = $true; Valid = $false; Reason = 'SHA256SUMS legado divergente' }
    }
    return [pscustomobject]@{ Kind = 'legacy'; Complete = $true; Valid = $true; Reason = $null }
}

if (-not (Test-Path -LiteralPath $BackupRoot)) {
    Write-Output 'STATUS=ROOT_MISSING'
    exit 2
}

$dirs = @(Get-ChildItem -LiteralPath $BackupRoot -Directory | Sort-Object Name -Descending)
$validBundle = $null
$invalidNewer = $null
$newerIncomplete = $null
$complete = 0
$incomplete = 0

foreach ($d in $dirs) {
    $state = Get-BundleState $d.FullName
    if (-not $state.Complete) { $incomplete++ } else { $complete++ }
    if ($null -eq $validBundle) {
        if ($state.Valid) {
            $validBundle = $d
        }
        elseif ($state.Complete -and $null -eq $invalidNewer) {
            $invalidNewer = [pscustomobject]@{ Name = $d.Name; Reason = $state.Reason }
        }
        elseif (-not $state.Complete -and $null -eq $newerIncomplete) {
            $newerIncomplete = $d.Name
        }
    }
}

Write-Line "TOTAL_DIRS=$($dirs.Count) COMPLETE=$complete INCOMPLETE=$incomplete"
if ($null -eq $validBundle) {
    if ($invalidNewer) {
        Write-Output 'STATUS=INVALID'
        Write-Output ("DETAIL=Bundle {0}: {1}" -f $invalidNewer.Name, $invalidNewer.Reason)
        exit 1
    }
    Write-Output 'STATUS=NO_VALID_BUNDLE'
    exit 2
}

$latestStamp = [datetime]::ParseExact($validBundle.Name, 'yyyyMMdd-HHmmss', [System.Globalization.CultureInfo]::InvariantCulture)
$ageHours = [math]::Round(((Get-Date) - $latestStamp).TotalHours, 2)
Write-Line "LATEST_VALID_BUNDLE=$($validBundle.FullName)"
Write-Line "LATEST_VALID_AT=$($latestStamp.ToString('yyyy-MM-dd HH:mm:ss'))"
Write-Line "AGE_HOURS=$ageHours"
Write-Line 'SHA256_VERIFIED=OK'

if ($newerIncomplete) {
    Write-Output ("STATUS=DEGRADED_NEWER_INCOMPLETE DETAIL=bundle mais novo {0} nao esta completo; usando {1}" -f $newerIncomplete, $validBundle.Name)
    exit 2
}
if ($ageHours -gt $MaxAgeHours) {
    Write-Output "STATUS=STALE RPO_EXCEEDED_HOURS=$MaxAgeHours"
    exit 2
}
Write-Output 'STATUS=OK'
exit 0
