<#
.SYNOPSIS
  Reaplica o IPv4 atual da LAN no GasFlow Home Server (Docker Desktop).

.DESCRIPTION
  Roda no Windows, onde o Docker Desktop vive. Fluxo:
    1. detecta o IPv4 da interface fisica com rota default (detect-lan-ip.ps1);
    2. grava GASFLOW_LAN_IP e GASFLOW_LAN_ENDPOINTS no .env.lab, sem tocar
       nas outras variaveis (grava de forma atomica);
    3. se o IP nao mudou, sai sem recriar nenhum container;
    4. se mudou, recria APENAS backend e caddy (--no-deps --no-build);
    5. espera /health no endereco novo e confere que a descoberta anuncia o
       IP novo e que o server_id continua o mesmo.

  Nunca remove volume, nunca faz `down`, nunca apaga dados.

.PARAMETER Force
  Recria backend/caddy mesmo com o IP igual (uso manual de reparo).

.PARAMETER DryRun
  Mostra o que faria, sem gravar arquivo e sem chamar o Docker.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = '',
    [string]$EnvFile = '',
    [string]$Project = 'gasflow-hs-lab',
    [int]$Port = 8090,
    [switch]$Force,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

if (-not $RepoRoot) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
}
if (-not $EnvFile) {
    $EnvFile = Join-Path $RepoRoot 'deploy\home-server\.env.lab'
}

$stateDir = Join-Path $env:ProgramData 'GasFlow\HomeServer\state'
$logDir = Join-Path $env:ProgramData 'GasFlow\HomeServer\logs'
foreach ($d in @($stateDir, $logDir)) {
    if (-not (Test-Path -LiteralPath $d)) {
        New-Item -ItemType Directory -Force -Path $d | Out-Null
    }
}
$logFile = Join-Path $logDir 'lan-ip.log'

function Write-Log([string]$Message) {
    $line = '[{0}] {1}' -f (Get-Date).ToString('s'), $Message
    Write-Verbose $line
    try { Add-Content -LiteralPath $logFile -Value $line -Encoding utf8 } catch { }
}

function Get-DetectedLan {
    $helper = Join-Path $PSScriptRoot 'detect-lan-ip.ps1'
    if (-not (Test-Path -LiteralPath $helper)) { throw "detect-lan-ip.ps1 ausente em $PSScriptRoot" }
    $previousEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $raw = & $helper
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previousEap
    if ($code -ne 0 -or -not $raw) { return $null }
    $parts = ($raw -split "`t")
    if ($parts.Count -lt 1) { return $null }
    return [pscustomobject]@{
        ip          = $parts[0].Trim()
        interface   = if ($parts.Count -gt 1) { $parts[1] } else { '' }
        description = if ($parts.Count -gt 2) { $parts[2] } else { '' }
        source      = if ($parts.Count -gt 3) { $parts[3] } else { '' }
    }
}

function Set-EnvValue {
    param([string]$Text, [string]$Key, [string]$Value)
    $pattern = "(?m)^$([regex]::Escape($Key))=[^\r\n]*"
    $line = "$Key=$Value"
    if ($Text -match $pattern) {
        return [regex]::Replace($Text, $pattern, $line, 1)
    }
    if ($Text -and -not $Text.EndsWith("`n")) { $Text += "`r`n" }
    return $Text + $line + "`r`n"
}

if (-not (Test-Path -LiteralPath $EnvFile)) {
    Write-Log "ERRO: $EnvFile nao existe"
    exit 2
}

$detected = Get-DetectedLan
if (-not $detected) {
    Write-Log 'AVISO: nenhum IPv4 de LAN detectado; mantenho o valor atual'
    exit 0
}
Write-Log ("IPv4 detectado: {0} ({1}, {2})" -f $detected.ip, $detected.interface, $detected.source)

$original = [IO.File]::ReadAllText($EnvFile)
$updated = Set-EnvValue $original 'GASFLOW_LAN_IP' $detected.ip
$updated = Set-EnvValue $updated 'GASFLOW_LAN_ENDPOINTS' ("http://{0}:{1}" -f $detected.ip, $Port)

$previousIp = ''
$m = [regex]::Match($original, '(?m)^GASFLOW_LAN_IP=([^\r\n]*)')
if ($m.Success) { $previousIp = $m.Groups[1].Value.Trim() }

$changed = ($updated -ne $original)
Write-Log ("IP anterior: {0}; mudou: {1}" -f ($(if ($previousIp) { $previousIp } else { 'desconhecido' })), $changed)

if ($DryRun) {
    Write-Log 'DRYRUN: nenhuma gravacao e nenhuma chamada ao Docker'
    exit 0
}

if ($changed) {
    $tmp = "$EnvFile.$PID.tmp"
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($tmp, $updated, $utf8)
    $mode = (Get-Item -LiteralPath $EnvFile).Mode
    Move-Item -LiteralPath $tmp -Destination $EnvFile -Force
    Write-Log 'env.lab atualizado (GASFLOW_LAN_IP e GASFLOW_LAN_ENDPOINTS)'
}

if (-not $changed -and -not $Force) {
    Write-Log 'sem mudanca de IP; nenhum container recriado'
    exit 0
}

$compose = @(
    'compose', '-p', $Project,
    '-f', (Join-Path $RepoRoot 'docker-compose.prod.yml'),
    '-f', (Join-Path $RepoRoot 'docker-compose.homeserver.yml'),
    '-f', (Join-Path $RepoRoot 'docker-compose.homeserver.lab.yml'),
    '-f', (Join-Path $RepoRoot 'docker-compose.homeserver.lan.yml'),
    '--env-file', $EnvFile,
    'up', '-d', '--no-deps', '--no-build', 'backend', 'caddy'
)

Push-Location $RepoRoot
try {
    Write-Log 'recriando apenas backend e caddy'
    # O compose escreve progresso em stderr; com ErrorActionPreference=Stop
    # isso viraria excecao e abortaria no meio da recriacao.
    $previousEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $out = & docker @compose 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previousEap
    foreach ($line in $out) { Write-Log ("compose: {0}" -f $line) }
    if ($code -ne 0) {
        Write-Log "ERRO: docker compose falhou (exit=$code)"
        exit 4
    }
} finally {
    Pop-Location
}

# A checagem usa loopback: com o perfil de rede Public o Windows bloqueia
# ate a conexao para o proprio IP da LAN. O endpoint LAN anunciado e
# verificado no documento e testado do telefone.
$endpoint = 'http://{0}:{1}' -f $detected.ip, $Port
$local = 'http://127.0.0.1:{0}' -f $Port
$healthy = $false
for ($i = 1; $i -le 60; $i++) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri "$local/health" -TimeoutSec 5
        if ([int]$r.StatusCode -eq 200) { $healthy = $true; break }
    } catch { }
    Start-Sleep -Seconds 2
}
if (-not $healthy) {
    Write-Log "ERRO: backend nao respondeu em $local/health"
    exit 5
}
Write-Log "backend saudavel em $local/health"

try {
    $doc = Invoke-WebRequest -UseBasicParsing -Uri "$local/.well-known/gasflow-server.json" -TimeoutSec 8
    $json = $doc.Content | ConvertFrom-Json
} catch {
    Write-Log 'ERRO: descoberta nao respondeu em 127.0.0.1 (.well-known)'
    exit 6
}

if ($json.lan_endpoints -notcontains $endpoint) {
    Write-Log ("ERRO: descoberta nao anuncia {0} (anuncia: {1})" -f $endpoint, ($json.lan_endpoints -join ', '))
    exit 6
}

$serverIdFile = Join-Path $stateDir 'server-id'
$known = if (Test-Path -LiteralPath $serverIdFile) { (Get-Content -LiteralPath $serverIdFile -Raw).Trim() } else { '' }
if ($known -and $json.server_id -ne $known) {
    Write-Log ("ERRO: server_id mudou ({0} -> {1})" -f $known, $json.server_id)
    exit 7
}
if (-not $known) {
    Set-Content -LiteralPath $serverIdFile -Value $json.server_id -Encoding ascii
}
Write-Log ("OK: descoberta anuncia {0}; server_id {1} preservado" -f $endpoint, $json.server_id)
exit 0
