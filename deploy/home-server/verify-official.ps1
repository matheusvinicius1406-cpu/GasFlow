$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

$compose = @(
    "compose", "-p", "gasflow-home-server",
    "-f", "docker-compose.prod.yml",
    "-f", "docker-compose.homeserver.yml",
    "-f", "docker-compose.home-server.yml",
    "--env-file", ".env.production",
    "ps"
)
& docker @compose

$health = & curl.exe --ssl-no-revoke -fsS --max-time 10 https://gasflow.home/health
if ($LASTEXITCODE -ne 0) { throw "Health HTTPS falhou." }
Write-Output "HTTPS_HEALTH=ok"

$tableCount = docker exec gasflow-postgres psql -U gasflow_lab -d gasflow_lab -tAc "select count(*) from pg_tables where schemaname='public';"
if ($LASTEXITCODE -ne 0) { throw "Consulta PostgreSQL falhou." }
Write-Output "POSTGRES_PUBLIC_TABLES=$tableCount"
