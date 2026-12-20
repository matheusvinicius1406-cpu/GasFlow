$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

$ssd = "Z:"
$marker = Join-Path $ssd ".gasflow-ssd-id"
$localMarker = "C:\ProgramData\GasFlow\ssd-id"
$destination = Join-Path $ssd "GasFlowBackups\official"
$source = "C:\GasFlowBackups\official"

if (-not (Test-Path $marker)) {
    Write-Output "SSD_STATE=ABSENT_OR_UNIDENTIFIED"
    exit 0
}
if (-not (Test-Path $localMarker)) {
    Write-Output "SSD_STATE=LOCAL_ID_MARKER_MISSING"
    exit 2
}

$remoteId = (Get-Content $marker -Raw).Trim()
$localId = (Get-Content $localMarker -Raw).Trim()
if ($remoteId -ne $localId) {
    Write-Output "SSD_STATE=DEVICE_INCOMPATIBLE"
    exit 3
}

if (-not (Test-Path $source)) {
    Write-Output "SSD_STATE=SOURCE_MISSING"
    exit 4
}

$free = (Get-PSDrive Z).Free
$sourceSize = (Get-ChildItem $source -Recurse -File -ErrorAction SilentlyContinue |
    Measure-Object Length -Sum).Sum
if ($sourceSize -gt $free) {
    Write-Output "SSD_STATE=SPACE_INSUFFICIENT"
    exit 5
}

New-Item -ItemType Directory -Force $destination | Out-Null
& robocopy.exe $source $destination /E /COPY:DAT /R:2 /W:2 /NP /J
$exit = $LASTEXITCODE
if ($exit -gt 7) {
    Write-Output "SSD_STATE=SYNC_ERROR"
    exit $exit
}

Write-Output "SSD_STATE=SYNC_COMPLETED"
