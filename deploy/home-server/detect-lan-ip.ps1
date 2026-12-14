<#
.SYNOPSIS
  Descobre o IPv4 da interface FÍSICA principal do Windows (rota default).

.DESCRIPTION
  O GasFlow não pode gravar o IP em código nem em configuração de produção:
  DHCP, troca de Wi-Fi e reinício do Windows mudam o endereço. Este script
  devolve o IPv4 que o telefone consegue alcançar na LAN.

  Regras:
  - só considera interface COM rota default (IPv4DefaultGateway);
  - descarta adaptador virtual (VirtualBox, VMware, Hyper-V/vEthernet, WSL,
    VPN, TAP/TUN, Bluetooth, loopback, pseudo-interface);
  - descarta interface Down e endereço APIPA (169.254/16) ou loopback;
  - em caso de empate, vence a menor métrica de interface.

  Saída (stdout, uma linha; campos separados por TAB):
    <ip>  <alias>  <descrição>  <origem do endereço>

  Com -Json devolve { ip, interface, description, origin, metric }.

  Exit 0 quando encontra um IP; exit 1 quando não encontra (nunca inventa).
#>
[CmdletBinding()]
param(
    [switch]$Json
)

$ErrorActionPreference = 'Continue'

# Adaptadores que nunca são a LAN do depósito. A comparação é sobre a
# DESCRIÇÃO do hardware (o alias muda com o idioma do Windows).
$virtualPattern = 'virtual|vmware|virtualbox|hyper-?v|vethernet|pseudo|loopback|' +
    'tap(?:-| )|tun(?:-| )|vpn|wireguard|openvpn|bluetooth|host-?only|npcap|' +
    'zerotier|tailscale|wsl|docker|bridge|hamachi'

function Test-LanIpv4 {
    param([string]$Raw)
    $addr = $null
    if (-not [System.Net.IPAddress]::TryParse($Raw, [ref]$addr)) { return $false }
    if ($addr.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) { return $false }
    $bytes = $addr.GetAddressBytes()
    if ($bytes[0] -eq 127) { return $false }                       # loopback
    if ($bytes[0] -eq 0) { return $false }                         # 0.0.0.0/8
    if ($bytes[0] -eq 169 -and $bytes[1] -eq 254) { return $false } # APIPA
    if ($bytes[0] -ge 224) { return $false }                       # multicast/reservado
    return $true
}

$candidates = @()

$configs = Get-NetIPConfiguration -ErrorAction SilentlyContinue
foreach ($cfg in $configs) {
    if (-not $cfg.IPv4DefaultGateway) { continue }
    if (-not $cfg.IPv4Address) { continue }

    $adapter = Get-NetAdapter -InterfaceAlias $cfg.InterfaceAlias -ErrorAction SilentlyContinue
    if ($null -eq $adapter) { continue }
    if ($adapter.Status -ne 'Up') { continue }
    if ($adapter.Virtual -eq $true) { continue }
    if ($adapter.InterfaceDescription -match $virtualPattern) { continue }

    $metric = [int]$cfg.InterfaceMetric
    if ($metric -le 0) { $metric = 9999 }

    foreach ($ip in @($cfg.IPv4Address)) {
        $raw = [string]$ip.IPAddress
        if (-not (Test-LanIpv4 -Raw $raw)) { continue }
        $candidates += [pscustomobject]@{
            ip          = $raw
            interface   = [string]$cfg.InterfaceAlias
            description = [string]$adapter.InterfaceDescription
            origin      = [string]$ip.PrefixOrigin
            metric      = $metric
        }
    }
}

if ($candidates.Count -eq 0) {
    [Console]::Error.WriteLine('Nenhuma interface fisica com rota default e IPv4 valido')
    exit 1
}

$best = $candidates | Sort-Object metric, ip | Select-Object -First 1

if ($Json) {
    $best | ConvertTo-Json -Compress
} else {
    @($best.ip, $best.interface, $best.description, $best.origin) -join "`t"
}
exit 0
