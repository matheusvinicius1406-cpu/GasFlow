$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

docker compose `
    -p gasflow-home-server `
    -f docker-compose.prod.yml `
    -f docker-compose.homeserver.yml `
    -f docker-compose.home-server.yml `
    --env-file .env.production `
    stop -t 120

if ($LASTEXITCODE -ne 0) { throw "Falha ao parar o Home Server oficial de forma ordenada." }
