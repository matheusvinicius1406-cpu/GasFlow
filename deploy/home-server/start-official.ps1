param(
    [switch]$NoWait
)

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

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

& docker @args
if ($LASTEXITCODE -ne 0) { throw "Falha ao iniciar o Home Server oficial." }
