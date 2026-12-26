# =====================================================================
# GasFlow — Fase 0 do backup remoto (Restic + Rest Server + WireGuard)
#
# Auditoria SOMENTE LEITURA do Home Server e dos backups locais.
# Nao instala nada, nao altera arquivos de backup, nao toca em C:/Z:,
# nao cria tarefas, nao altera firewall e nao imprime segredos.
#
# Uso (PowerShell 5.1):
#   powershell -ExecutionPolicy Bypass -File deploy\remote-backup\audit-remote-backup-readiness.ps1
#
# Saida: relatorio na tela + log em
#   C:\ProgramData\GasFlow\logs\remote-backup\phase0-audit-<timestamp>.log
# Exit: 0 = auditoria concluida (o veredito e texto no log); 2 = erro.
# =====================================================================
param(
  [string]$LogDir = 'C:\ProgramData\GasFlow\logs\remote-backup',
  [string]$BackupRoot = 'C:\GasFlowBackups',
  [string]$IdentityPath = 'C:\ProgramData\GasFlow\backup-ssd.identity.json'
)

$ErrorActionPreference = 'Stop'
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$script:Lines = New-Object System.Collections.Generic.List[string]

function Add-Line([string]$text) {
  $script:Lines.Add($text)
  Write-Output $text
}

function Add-Section([string]$title) {
  Add-Line ''
  Add-Line ('== ' + $title + ' ==')
}

function Get-Sha256([string]$path) {
  return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-DirStats([string]$path) {
  if (-not (Test-Path -LiteralPath $path)) { return $null }
  $files = @(Get-ChildItem -LiteralPath $path -Recurse -File -Force -ErrorAction SilentlyContinue)
  $bytes = 0
  foreach ($f in $files) { $bytes += [int64]$f.Length }
  return [pscustomobject]@{ Files = $files.Count; Bytes = $bytes }
}

try {
  New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
  # ACL restrita: apenas SYSTEM, Administradores e o proprietario atual.
  # Usa SIDs para nao depender do idioma do Windows.
  $owner = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
  & icacls.exe $LogDir '/inheritance:r' '/grant:r' '*S-1-5-18:(OI)(CI)F' '/grant:r' '*S-1-5-32-544:(OI)(CI)F' "/grant:r" ("{0}:(OI)(CI)F" -f $owner) | Out-Null
  if ($LASTEXITCODE -ne 0) { throw ('icacls falhou ao aplicar ACL em ' + $LogDir) }

  Add-Line ('PHASE0_REMOTE_BACKUP_AUDIT started_at=' + (Get-Date).ToString('o'))

  # -------------------------------------------------------------------
  Add-Section 'HOST'
  Add-Line ('hostname=' + $env:COMPUTERNAME)
  Add-Line ('user=' + [System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
  $os = Get-CimInstance Win32_OperatingSystem
  Add-Line ('os=' + $os.Caption)
  Add-Line ('os_version=' + $os.Version + ' build=' + $os.BuildNumber + ' arch=' + $os.OSArchitecture)
  Add-Line ('powershell=' + $PSVersionTable.PSVersion.ToString())
  $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
  Add-Line ('is_admin=' + $isAdmin)
  try { Add-Line ('windows_edition=' + (Get-WindowsEdition -Online).Edition) } catch { Add-Line 'windows_edition=UNKNOWN' }

  $cpu = @(Get-CimInstance Win32_Processor)
  foreach ($c in $cpu) { Add-Line ('cpu=' + $c.Name + ' cores=' + $c.NumberOfCores + ' logical=' + $c.NumberOfLogicalProcessors) }
  $ramGb = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 2)
  Add-Line ('ram_gb=' + $ramGb)

  # -------------------------------------------------------------------
  Add-Section 'DISK'
  foreach ($d in @(Get-PSDrive -PSProvider FileSystem)) {
    Add-Line ('drive=' + $d.Name + ' used_gb=' + [math]::Round($d.Used / 1GB, 2) + ' free_gb=' + [math]::Round($d.Free / 1GB, 2))
  }

  # -------------------------------------------------------------------
  Add-Section 'NETWORK'
  foreach ($ip in @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' })) {
    Add-Line ('ip=' + $ip.InterfaceAlias + ' ' + $ip.IPAddress + '/' + $ip.PrefixLength)
  }
  foreach ($r in @(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue)) {
    Add-Line ('default_route=' + $r.NextHop + ' via=' + $r.InterfaceAlias + ' metric=' + $r.RouteMetric)
  }
  try {
    $pub = (Invoke-RestMethod -Uri 'https://api.ipify.org' -TimeoutSec 10)
    Add-Line ('public_ip=' + $pub)
  } catch {
    Add-Line ('public_ip=UNKNOWN (' + $_.Exception.Message + ')')
  }
  foreach ($p in @(Get-NetFirewallProfile -ErrorAction SilentlyContinue)) {
    Add-Line ('firewall_profile=' + $p.Name + ' enabled=' + $p.Enabled + ' default_in=' + $p.DefaultInboundAction)
  }

  # -------------------------------------------------------------------
  Add-Section 'TOOLS_AND_VERSIONS'
  foreach ($t in @('docker', 'wsl', 'restic', 'wireguard', 'wg')) {
    $cmd = Get-Command $t -ErrorAction SilentlyContinue
    Add-Line ('tool=' + $t + '=' + $(if ($cmd) { $cmd.Source } else { 'NOT_FOUND' }))
  }
  try { Add-Line ('docker_server=' + ((docker version --format '{{.Server.Version}}' 2>$null) | Out-String).Trim()) } catch { Add-Line 'docker_server=UNKNOWN' }

  # -------------------------------------------------------------------
  Add-Section 'SCHEDULED_TASKS'
  foreach ($t in @(Get-ScheduledTask | Where-Object { $_.TaskName -like 'GasFlow*' } | Sort-Object TaskName)) {
    $info = $t | Get-ScheduledTaskInfo
    Add-Line ('task=' + $t.TaskName + ' state=' + $t.State + ' last=' + $info.LastRunTime.ToString('o') +
      ' result=' + $info.LastTaskResult + ' next=' + $(if ($info.NextRunTime) { $info.NextRunTime.ToString('o') } else { 'none' }))
  }

  # -------------------------------------------------------------------
  Add-Section 'BACKUPS_LOCAL'
  if (Test-Path -LiteralPath $BackupRoot) {
    foreach ($child in @(Get-ChildItem -LiteralPath $BackupRoot -Force | Sort-Object Name)) {
      Add-Line ('backup_root_entry=' + $child.Name + ' mtime=' + $child.LastWriteTime.ToString('o'))
    }
  } else {
    Add-Line ('backup_root=MISSING ' + $BackupRoot)
  }

  $officialDir = Join-Path $BackupRoot 'official'
  $latestBundle = $null
  if (Test-Path -LiteralPath $officialDir) {
    $bundles = @(Get-ChildItem -LiteralPath $officialDir -Directory | Sort-Object Name)
    $complete = 0
    $incomplete = 0
    foreach ($b in $bundles) {
      $statusPath = Join-Path $b.FullName 'STATUS'
      $status = ''
      if (Test-Path -LiteralPath $statusPath) { $status = (Get-Content -Raw -LiteralPath $statusPath).Trim() }
      if ($status -eq 'COMPLETO') { $complete++ } else { $incomplete++ }
    }
    Add-Line ('official_bundles=' + $bundles.Count + ' complete=' + $complete + ' incomplete=' + $incomplete)

    for ($i = $bundles.Count - 1; $i -ge 0; $i--) {
      $cand = $bundles[$i]
      $statusPath = Join-Path $cand.FullName 'STATUS'
      if ((Test-Path -LiteralPath $statusPath) -and ((Get-Content -Raw -LiteralPath $statusPath).Trim() -eq 'COMPLETO')) {
        $latestBundle = $cand
        break
      }
    }
    if ($latestBundle) {
      Add-Line ('latest_complete_bundle=' + $latestBundle.FullName)
      $stats = Get-DirStats $latestBundle.FullName
      Add-Line ('latest_bundle_files=' + $stats.Files + ' bytes=' + $stats.Bytes)
      $manifestPath = Join-Path $latestBundle.FullName 'manifest.json'
      $manifestHashPath = Join-Path $latestBundle.FullName 'MANIFEST.sha256'
      if ((Test-Path -LiteralPath $manifestPath) -and (Test-Path -LiteralPath $manifestHashPath)) {
        $expected = ((Get-Content -Raw -LiteralPath $manifestHashPath).Trim() -split '\s+')[0].ToLowerInvariant()
        $actual = Get-Sha256 $manifestPath
        Add-Line ('manifest_sha256_match=' + ($actual -eq $expected))
      } else {
        Add-Line 'manifest_sha256_match=UNKNOWN (manifestos ausentes)'
      }
    } else {
      Add-Line 'latest_complete_bundle=NONE'
    }
  } else {
    Add-Line ('official_dir=MISSING ' + $officialDir)
  }

  # -------------------------------------------------------------------
  Add-Section 'INDEPENDENT_COPY'
  $copyPath = Join-Path $BackupRoot 'ssd-pre-encryption-20261226'
  $copyStats = Get-DirStats $copyPath
  if ($copyStats) {
    Add-Line ('independent_copy=' + $copyPath + ' files=' + $copyStats.Files + ' bytes=' + $copyStats.Bytes)
    $sumsPath = Join-Path $copyPath 'SHA256SUMS-ssd.txt'
    Add-Line ('independent_copy_sha256sums_present=' + (Test-Path -LiteralPath $sumsPath))
  } else {
    Add-Line ('independent_copy=MISSING ' + $copyPath)
  }

  # -------------------------------------------------------------------
  Add-Section 'SSD_EXTERNAL'
  try {
    $vol = Get-Volume -DriveLetter Z -ErrorAction Stop
    Add-Line ('ssd_volume=Z: label=' + $vol.FileSystemLabel + ' fs=' + $vol.FileSystem + ' health=' + $vol.HealthStatus +
      ' size=' + $vol.Size + ' free=' + $vol.SizeRemaining)
  } catch {
    Add-Line 'ssd_volume=ABSENT_OR_UNMOUNTED'
  }
  if (Test-Path -LiteralPath $IdentityPath) {
    $id = Get-Content -Raw -LiteralPath $IdentityPath | ConvertFrom-Json
    Add-Line ('ssd_identity=' + $id.schema + ' serial=' + $id.serial + ' volume_guid=' + $id.volume_guid + ' label=' + $id.label)
  } else {
    Add-Line 'ssd_identity=MISSING'
  }

  # -------------------------------------------------------------------
  Add-Section 'REMOTE_BACKUP_PREP'
  foreach ($d in @('C:\ProgramData\GasFlow\remote-backup', 'C:\ProgramData\GasFlow\logs\remote-backup')) {
    Add-Line ('path=' + $d + ' exists=' + (Test-Path -LiteralPath $d))
  }
  Add-Line 'remote_server_second_equipment=REPORTED_ABSENT_BY_OWNER'
  Add-Line 'remote_server_external_access=REPORTED_UNAVAILABLE_BY_OWNER'

  # -------------------------------------------------------------------
  Add-Section 'PHASE0_VERDICT'
  Add-Line 'RESULT=BLOQUEADO POR AUSENCIA DE SERVIDOR REMOTO'
  Add-Line 'LOCAL_LAYERS=unchanged'
  Add-Line 'ACTIONS=read-only audit; no install; no service; no task; no change on C:/Z:'

  Add-Line ('PHASE0_REMOTE_BACKUP_AUDIT finished_at=' + (Get-Date).ToString('o'))

  $stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
  $logPath = Join-Path $LogDir ('phase0-audit-' + $stamp + '.log')
  [System.IO.File]::WriteAllLines($logPath, $script:Lines, $script:Utf8NoBom)
  Add-Line ('LOG=' + $logPath)
  exit 0
}
catch {
  Write-Error ('Phase 0 audit failed: ' + $_.Exception.Message)
  exit 2
}
