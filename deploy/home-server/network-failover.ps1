$ErrorActionPreference = "Stop"

$configPath = "C:\ProgramData\GasFlow\network-failover.json"
$statePath = "C:\ProgramData\GasFlow\network-failover-state.json"

function Test-Internet {
    try {
        $tcp = Test-NetConnection -ComputerName "1.1.1.1" -Port 443 -InformationLevel Quiet -WarningAction SilentlyContinue
        $dns = Resolve-DnsName "example.com" -Type A -ErrorAction SilentlyContinue
        return $tcp -and $null -ne $dns
    } catch {
        return $false
    }
}

function Write-State([string]$state, [string]$details) {
    @{
        state = $state
        details = $details
        updatedAt = (Get-Date).ToString("o")
    } | ConvertTo-Json -Compress | Set-Content -Encoding ascii $statePath
}

if (-not (Test-Path $configPath)) {
    Write-State "LOCAL_ONLY_UNCONFIGURED" "Nenhuma rede alternativa autorizada configurada"
    exit 0
}

try {
    $config = Get-Content $configPath -Raw | ConvertFrom-Json
} catch {
    Write-State "CONFIG_ERROR" "Configuracao de failover invalida"
    exit 2
}

$preferred = ""
$alternates = @()
if ($null -ne $config.preferredInterface) {
    $preferred = [string]$config.preferredInterface
}
if ($null -ne $config.alternateWifiProfiles) {
    $alternates = @($config.alternateWifiProfiles)
}
$internet = Test-Internet

if ($internet) {
    if ($preferred) {
        $wifi = Get-NetAdapter | Where-Object { $_.Name -eq $preferred -and $_.Status -eq "Up" }
        if (-not $wifi) {
            Write-State "INTERNET_OK_PREFERRED_DOWN" "Internet ativa, interface preferencial indisponivel"
            exit 0
        }
    }
    Write-State "INTERNET_OK" "Conectividade principal verificada"
    exit 0
}

foreach ($profile in $alternates) {
    $profileName = [string]$profile
    if (-not $profileName) { continue }
    $saved = netsh wlan show profiles name="$profileName" 2>$null
    if ($LASTEXITCODE -ne 0) { continue }
    netsh wlan connect name="$profileName" 2>$null | Out-Null
    Start-Sleep -Seconds 8
    if (Test-Internet) {
        Write-State "FAILOVER_ACTIVE" "Rede alternativa autorizada conectada"
        exit 0
    }
}

Write-State "LOCAL_ONLY" "Internet indisponivel; LAN local preservada"
