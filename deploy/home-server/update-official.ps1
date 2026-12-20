$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

$services = @("postgres", "redis", "backend", "frontend", "whatsapp", "caddy")

docker compose `
    -p gasflow-home-server `
    -f docker-compose.prod.yml `
    -f docker-compose.homeserver.yml `
    -f docker-compose.home-server.yml `
    --env-file .env.production `
    up -d --build --wait @services

if ($LASTEXITCODE -ne 0) { throw "Falha ao atualizar o Home Server oficial." }
