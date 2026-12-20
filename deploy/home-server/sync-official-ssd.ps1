$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

$lockDir = "C:\ProgramData\GasFlow"
New-Item -ItemType Directory -Force $lockDir | Out-Null
$lockPath = Join-Path $lockDir "sync-official-ssd.lock"
if (Test-Path $lockPath) {
    $lockPidText = (Get-Content $lockPath -ErrorAction SilentlyContinue | Select-Object -First 1)
    $lockPid = 0
    if ($lockPidText -match '^\d+$') { $lockPid = [int]$lockPidText }
    if ($lockPid -gt 0 -and (Get-Process -Id $lockPid -ErrorAction SilentlyContinue)) {
        Write-Output "SSD_STATE=ALREADY_RUNNING"
        exit 0
    }
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
}
Set-Content -Encoding ascii $lockPath ([string]$PID)

$ssd = "Z:"
if (-not (Test-Path "Z:\")) {
    Write-Output "SSD_STATE=ABSENT_OR_UNIDENTIFIED"
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    exit 0
}
$marker = Join-Path $ssd ".gasflow-ssd-id"
$localMarker = "C:\ProgramData\GasFlow\ssd-id"
$destination = Join-Path $ssd "GasFlowBackups\official"
$source = "C:\GasFlowBackups\official"

if (-not (Test-Path $marker)) {
    Write-Output "SSD_STATE=ABSENT_OR_UNIDENTIFIED"
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    exit 0
}
if (-not (Test-Path $localMarker)) {
    Write-Output "SSD_STATE=LOCAL_ID_MARKER_MISSING"
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    exit 2
}

$remoteId = (Get-Content $marker -Raw).Trim()
$localId = (Get-Content $localMarker -Raw).Trim()
if ($remoteId -ne $localId) {
    Write-Output "SSD_STATE=DEVICE_INCOMPATIBLE"
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    exit 3
}

if (-not (Test-Path $source)) {
    Write-Output "SSD_STATE=SOURCE_MISSING"
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    exit 4
}

$free = (Get-PSDrive Z).Free
$sourceSize = (Get-ChildItem $source -Recurse -File -ErrorAction SilentlyContinue |
    Measure-Object Length -Sum).Sum
if ($sourceSize -gt $free) {
    Write-Output "SSD_STATE=SPACE_INSUFFICIENT"
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    exit 5
}

New-Item -ItemType Directory -Force $destination | Out-Null
& robocopy.exe $source $destination /E /COPY:DAT /R:2 /W:2 /NP /J
$exit = $LASTEXITCODE
if ($exit -gt 7) {
    Write-Output "SSD_STATE=SYNC_ERROR"
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    exit 2
}

Write-Output "SSD_STATE=SYNC_COMPLETED"
Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
exit 0
