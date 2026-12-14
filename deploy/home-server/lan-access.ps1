<#
.SYNOPSIS
  Diagnostica e (se autorizado) libera o acesso LAN ao GasFlow Home Server.

.DESCRIPTION
  O servidor publica 8090 (app do entregador) e 443 (HTTPS do Caddy). O
  Windows bloqueia conexoes de entrada quando o perfil da rede e Public.

  -Diagnose (padrao): somente leitura. Mostra perfil, IP, listeners, regras
  existentes e o resultado dos testes loopback/LAN. Nao altera nada.
  -Apply: cria DUAS regras de entrada, so para o perfil Private, so TCP,
  so nas portas 8090/443, so a partir da sub-rede local. Requer Administrador.
  -Remove: remove as duas regras criadas por este script.

  Este script NAO muda o perfil da rede. Trocar Public -> Private e decisao
  do dono da maquina (Configuracoes > Rede, ou Set-NetConnectionProfile).
#>
[CmdletBinding()]
param(
    [switch]$Apply,
    [switch]$Remove,
    [int]$Port = 8090,
    [int]$HttpsPort = 443,
    [string]$RulePrefix = 'GasFlow Home Server LAN'
)

$ErrorActionPreference = 'Stop'
$ruleNames = @("$RulePrefix ($Port)", "$RulePrefix ($HttpsPort)")

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'execute em um PowerShell elevado (Administrador)'
    }
}

# Aceita o certificado interno do Caddy (CA local) so neste processo.
# Windows PowerShell 5.1 nao tem -SkipCertificateCheck; o callback em
# scriptblock falha fora da runspace, entao a politica e uma classe .NET.
if (-not ('GasFlowTrustAllPolicy' -as [type])) {
    Add-Type -TypeDefinition @'
using System.Net;
using System.Security.Cryptography.X509Certificates;
public class GasFlowTrustAllPolicy : ICertificatePolicy {
    public bool CheckValidationResult(ServicePoint sp, X509Certificate cert, WebRequest req, int problem) {
        return true;
    }
}
'@
}
[System.Net.ServicePointManager]::CertificatePolicy = New-Object GasFlowTrustAllPolicy

function Test-Url([string]$Url) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 5
        return "HTTP $([int]$r.StatusCode)"
    } catch {
        if ($_.Exception.Response) { return "HTTP $([int]$_.Exception.Response.StatusCode)" }
        return "falhou: $($_.Exception.GetBaseException().Message)"
    }
}

if ($Remove) {
    Assert-Admin
    foreach ($n in $ruleNames) {
        Get-NetFirewallRule -DisplayName $n -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        Write-Host "removida (se existia): $n"
    }
    exit 0
}

if ($Apply) {
    Assert-Admin
    $profile = (Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -ne 'Disconnected' } | Select-Object -First 1)
    if (-not $profile) { throw 'nenhum perfil de rede ativo' }

    foreach ($p in @(@{ name = $ruleNames[0]; port = $Port }, @{ name = $ruleNames[1]; port = $HttpsPort })) {
        Get-NetFirewallRule -DisplayName $p.name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        New-NetFirewallRule -DisplayName $p.name -Direction Inbound -Action Allow `
            -Protocol TCP -LocalPort $p.port -RemoteAddress LocalSubnet -Profile Private `
            -Description 'GasFlow Home Server - acesso da sub-rede local, apenas perfil Private' | Out-Null
        Write-Host "criada: $($p.name) TCP $($p.port) entrada, LocalSubnet, perfil Private"
    }

    if ($profile.NetworkCategory -ne 'Private') {
        Write-Host ''
        Write-Host "AVISO: o perfil '$($profile.Name)' esta como $($profile.NetworkCategory)."
        Write-Host 'As regras acima so valem no perfil Private. Troque o perfil (decisao do dono):'
        Write-Host "  Set-NetConnectionProfile -InterfaceAlias '$($profile.InterfaceAlias)' -NetworkCategory Private"
    }
    exit 0
}

# ---------------------------------------------------------------- diagnose --
Write-Host '== Perfis de rede =='
Get-NetConnectionProfile | Select-Object Name, InterfaceAlias, NetworkCategory, IPv4Connectivity | Format-Table -AutoSize

Write-Host '== Perfil do firewall =='
Get-NetFirewallProfile -Profile Domain, Private, Public |
    Select-Object Name, Enabled, DefaultInboundAction | Format-Table -AutoSize

Write-Host '== Enderecos IPv4 =='
Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -ne '127.0.0.1' } |
    Select-Object InterfaceAlias, IPAddress, PrefixLength, PrefixOrigin | Format-Table -AutoSize

Write-Host "== Listeners (TCP $Port e $HttpsPort) =="
$listeners = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
    Where-Object { $_.LocalPort -in @($Port, $HttpsPort) }
if ($listeners) {
    $listeners | Select-Object LocalAddress, LocalPort, OwningProcess | Format-Table -AutoSize
} else {
    Write-Host 'nenhum listener nessas portas (o Docker Desktop publica via proxy em WSL)'
}

Write-Host '== Regras de firewall do GasFlow =='
$rules = Get-NetFirewallRule -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -like "$RulePrefix*" }
if ($rules) {
    $rules | Select-Object DisplayName, Enabled, Direction, Action, Profile | Format-Table -AutoSize
} else {
    Write-Host 'nenhuma regra GasFlow LAN registrada'
}

Write-Host '== Testes de conectividade =='
# Mesmo detector da stack: interface fisica com rota default (nao a
# VirtualBox/loopback).
$ip = $null
try {
    $detected = & (Join-Path $PSScriptRoot 'detect-lan-ip.ps1')
    if ($LASTEXITCODE -eq 0 -and $detected) { $ip = ($detected -split "`t")[0] }
} catch { }
Write-Host ("loopback  http://127.0.0.1:{0}/health -> {1}" -f $Port, (Test-Url "http://127.0.0.1:$Port/health"))
Write-Host ("loopback  https://127.0.0.1/            -> {0}" -f (Test-Url 'https://127.0.0.1/'))
if ($ip) {
    Write-Host ("LAN       http://{0}:{1}/health -> {2}" -f $ip, $Port, (Test-Url "http://$ip`:$Port/health"))
    Write-Host ("LAN       https://{0}/            -> {1}" -f $ip, (Test-Url "https://$ip/"))
} else {
    Write-Host 'LAN: nenhum IPv4 utilizavel encontrado'
}

Write-Host ''
Write-Host 'Para liberar (Administrador): powershell -ExecutionPolicy Bypass -File lan-access.ps1 -Apply'
exit 0
