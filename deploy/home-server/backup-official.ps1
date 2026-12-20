$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

$lockDir = "C:\ProgramData\GasFlow"
New-Item -ItemType Directory -Force $lockDir | Out-Null
$lockPath = Join-Path $lockDir "backup-official.lock"
if (Test-Path $lockPath) {
    $lockPidText = (Get-Content $lockPath -ErrorAction SilentlyContinue | Select-Object -First 1)
    $lockPid = 0
    if ($lockPidText -match '^\d+$') { $lockPid = [int]$lockPidText }
    if ($lockPid -gt 0 -and (Get-Process -Id $lockPid -ErrorAction SilentlyContinue)) {
        Write-Output "BACKUP_STATE=ALREADY_RUNNING"
        exit 0
    }
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
}
Set-Content -Encoding ascii $lockPath ([string]$PID)
$base = "C:\GasFlowBackups\official"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$target = Join-Path $base $stamp
New-Item -ItemType Directory -Force $target | Out-Null

$dumpContainer = "/tmp/gasflow-$stamp.dump"
$pgDumpArgs = "exec gasflow-postgres pg_dump -Fc -Z 9 -d gasflow_lab -U gasflow_lab -f $dumpContainer"
$pgDump = Start-Process -FilePath "docker" -ArgumentList $pgDumpArgs -WindowStyle Hidden -PassThru
if (-not $pgDump.WaitForExit(120000)) {
    Stop-Process -Id $pgDump.Id -Force -ErrorAction SilentlyContinue
    throw "pg_dump excedeu timeout de 120 segundos"
}
if ($pgDump.ExitCode -ne 0) { throw "pg_dump falhou." }
docker cp "gasflow-postgres:$dumpContainer" (Join-Path $target "postgres.dump")
docker exec gasflow-postgres pg_restore --list $dumpContainer | Out-File -Encoding ascii (Join-Path $target "postgres.restore-list.txt")

docker exec gasflow-whatsapp tar -C /app -czf "/tmp/gasflow-whatsapp-$stamp.tgz" data baileys_auth uploads export wwebjs_auth
if ($LASTEXITCODE -ne 0) { throw "Backup WhatsApp falhou." }
docker cp "gasflow-whatsapp:/tmp/gasflow-whatsapp-$stamp.tgz" (Join-Path $target "whatsapp.tgz")

Get-ChildItem $target -File | Get-FileHash -Algorithm SHA256 |
    ForEach-Object { "{0}  {1}" -f $_.Hash, $_.Path } |
    Set-Content -Encoding ascii (Join-Path $target "SHA256SUMS")

Write-Output "BACKUP=$target"
Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
