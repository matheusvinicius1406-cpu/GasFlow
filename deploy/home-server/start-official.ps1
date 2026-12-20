param(
    [switch]$NoWait
)

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

$lockDir = "C:\ProgramData\GasFlow"
New-Item -ItemType Directory -Force $lockDir | Out-Null
$lockPath = Join-Path $lockDir "start-official.lock"
if (Test-Path $lockPath) {
    $lockPidText = (Get-Content $lockPath -ErrorAction SilentlyContinue | Select-Object -First 1)
    $lockPid = 0
    if ($lockPidText -match '^\d+$') { $lockPid = [int]$lockPidText }
    if ($lockPid -gt 0) {
        $lockProcess = Get-Process -Id $lockPid -ErrorAction SilentlyContinue
        if ($lockProcess) {
            Write-Output "GasFlow Home Server ja esta sendo iniciado"
            exit 0
        }
    }
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
}
Set-Content -Encoding ascii $lockPath ([string]$PID)
trap {
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    throw
}

$args = @(
    "compose", "-p", "gasflow-home-server",
    "-f", "docker-compose.prod.yml",
    "-f", "docker-compose.homeserver.yml",
    "-f", "docker-compose.home-server.yml",
    "--env-file", ".env.production",
    "up", "-d"
)
if (-not $NoWait) {
    $args += @("--wait")
}

    $containerNames = @(
        "gasflow-backend",
        "gasflow-caddy",
        "gasflow-frontend",
        "gasflow-postgres",
        "gasflow-redis",
        "gasflow-whatsapp"
    )
    $allHealthy = $true
    foreach ($name in $containerNames) {
        $health = docker inspect $name --format "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}" 2>$null
        if (-not $health -or $health -notmatch "^running\|(healthy|no-healthcheck)$") {
            $allHealthy = $false
            break
        }
    }
    if ($allHealthy) {
        Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
        Write-Output "GasFlow Home Server ja esta operacional"
        exit 0
    }

& docker @args
if ($LASTEXITCODE -ne 0) { throw "Falha ao iniciar o Home Server oficial." }
Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
