$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..\.."))

$ipv4 = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -match '^192\.168\.' -and $_.PrefixOrigin -ne "WellKnown" } |
    Sort-Object -Property InterfaceMetric |
    Select-Object -First 1 -ExpandProperty IPAddress

if (-not $ipv4) { throw "Nenhum endereço IPv4 da LAN foi encontrado." }

$envFile = Join-Path (Get-Location) ".env.production"
$lines = Get-Content $envFile
$map = @{
    "GASFLOW_LAN_IP" = $ipv4
    "GASFLOW_LAN_ENDPOINTS" = "https://gasflow.home,https://$ipv4"
    "GASFLOW_LAN_PORT" = "443"
}
foreach ($key in $map.Keys) {
    if ($lines -match "^$key=") {
        $lines = $lines -replace "^$key=.*$", "$key=$($map[$key])"
    } else {
        $lines += "$key=$($map[$key])"
    }
}
Set-Content -Encoding ascii $envFile $lines

# Mantem o arquivo de segredos restrito em repouso (o diretorio pai tem ACL ampla).
try {
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls $envFile /inheritance:r /grant:r "*${sid}:(F)" '*S-1-5-32-544:(F)' '*S-1-5-18:(F)' | Out-Null
} catch { }

foreach ($port in @(80, 443)) {
    netsh interface portproxy delete v4tov4 listenaddress="$ipv4" listenport="$port" 2>$null | Out-Null
    netsh interface portproxy add v4tov4 listenaddress="$ipv4" listenport="$port" connectaddress="127.0.0.1" connectport="$port" | Out-Null
}

docker compose `
    -p gasflow-home-server `
    -f docker-compose.prod.yml `
    -f docker-compose.homeserver.yml `
    -f docker-compose.home-server.yml `
    --env-file .env.production `
    up -d --no-build caddy backend

Write-Output "LAN_IP=$ipv4"
