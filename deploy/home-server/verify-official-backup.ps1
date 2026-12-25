param(
    [string]$BackupRoot = 'C:\GasFlowBackups\official',
    [int]$MaxAgeHours = 26,
    [switch]$Quiet
)

# Verificacao SOMENTE LEITURA de um bundle oficial do GasFlow Server.
# Nao grava, nao apaga, nao executa backup e nao toca em containers.
# Exit: 0 = bundle valido e dentro do RPO; 2 = ausente/antigo/incompleto; 1 = hash divergente.

$ErrorActionPreference = 'Stop'

function Write-Line([string]$text) {
    if (-not $Quiet) { Write-Output $text }
}

if (-not (Test-Path $BackupRoot)) {
    Write-Output 'STATUS=ROOT_MISSING'
    exit 2
}

$dirs = @(Get-ChildItem $BackupRoot -Directory | Sort-Object Name -Descending)
$required = @('postgres.dump', 'whatsapp.tgz', 'postgres.restore-list.txt', 'SHA256SUMS')
$complete = 0
$incomplete = 0
$validBundle = $null
$invalidLatestReason = $null

foreach ($d in $dirs) {
    $names = @(Get-ChildItem $d.FullName -File | Select-Object -ExpandProperty Name)
    $isComplete = $true
    foreach ($r in $required) {
        if ($names -notcontains $r) { $isComplete = $false }
    }
    if (-not $isComplete) {
        $incomplete++
        continue
    }
    $complete++

    if ($null -eq $validBundle -and $null -eq $invalidLatestReason) {
        $ok = $true
        $verified = 0
        foreach ($line in Get-Content (Join-Path $d.FullName 'SHA256SUMS')) {
            if ($line -match '^([A-Fa-f0-9]{64})\s+(.+)$') {
                $expected = $Matches[1].ToLowerInvariant()
                $leaf = [System.IO.Path]::GetFileName($Matches[2].Trim())
                $file = Join-Path $d.FullName $leaf
                if (-not (Test-Path -LiteralPath $file)) { $ok = $false; break }
                $actual = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($actual -ne $expected) { $ok = $false; break }
                $verified++
            }
        }
        if ($ok -and $verified -ge 3) {
            $validBundle = $d
        } else {
            $invalidLatestReason = "Bundle $($d.Name) tem SHA-256 divergente ou incompleto."
        }
    }
}

Write-Line "TOTAL_DIRS=$($dirs.Count) COMPLETE=$complete INCOMPLETE=$incomplete"
if ($null -eq $validBundle) {
    if ($invalidLatestReason) { Write-Output "STATUS=INVALID"; Write-Output "DETAIL=$invalidLatestReason"; exit 1 }
    Write-Output 'STATUS=NO_VALID_BUNDLE'
    exit 2
}

$latestStamp = [datetime]::ParseExact($validBundle.Name, 'yyyyMMdd-HHmmss', [System.Globalization.CultureInfo]::InvariantCulture)
$ageHours = [math]::Round(((Get-Date) - $latestStamp).TotalHours, 2)
$files = @(Get-ChildItem $validBundle.FullName -File | Select-Object -ExpandProperty Name)
Write-Output "LATEST_VALID_BUNDLE=$($validBundle.FullName)"
Write-Output "LATEST_VALID_AT=$($latestStamp.ToString('yyyy-MM-dd HH:mm:ss'))"
Write-Output "AGE_HOURS=$ageHours"
Write-Output 'SHA256_VERIFIED=OK'
Write-Output "FILES=$($files -join ',')"

if ($ageHours -gt $MaxAgeHours) {
    Write-Output "STATUS=STALE RPO_EXCEEDED_HOURS=$MaxAgeHours"
    exit 2
}
Write-Output 'STATUS=OK'
exit 0
