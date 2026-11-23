# =====================================================================
# GasFlow - P09.5/P09.9 instalacao do Home Server
#
# O que este instalador faz (idempotente):
#   1. congela os scripts operacionais em C:\ProgramData\GasFlow\HomeServer
#      (a execucao diaria NAO depende do OneDrive nem do repositorio);
#   2. grava manifest com SHA-256 e version.json;
#   3. instala gasflow-keepalive.sh e gasflow-health.sh em /usr/local/sbin
#      da distro GasFlow-HS e confere o hash dentro do WSL;
#   4. registra 'GasFlow Home Server' com BootTrigger (S4U) + LogonTrigger,
#      sem gatilho periodico concorrente;
#   5. registra 'GasFlow Home Server Health' a cada 5 min, com timeout
#      interno e ExecutionTimeLimit coerente;
#   6. salva XMLs e scripts anteriores para rollback.
#
# Principal: S4U do usuario dono da distro. SYSTEM foi testado e o proprio
# WSL recusa (Wsl/WSL_E_LOCAL_SYSTEM_NOT_SUPPORTED), por isso nao e usado.
#
# Uso:
#   powershell -ExecutionPolicy Bypass -File install-home-server-task.ps1
#   powershell -ExecutionPolicy Bypass -File install-home-server-task.ps1 -DryRun
#   powershell -ExecutionPolicy Bypass -File install-home-server-task.ps1 -Rollback
#   powershell -ExecutionPolicy Bypass -File install-home-server-task.ps1 -Remove
# =====================================================================
param(
  [switch]$Remove,
  [switch]$Rollback,
  [switch]$DryRun,
  [string]$TaskName       = 'GasFlow Home Server',
  [string]$HealthTaskName = 'GasFlow Home Server Health',
  [string]$Distro         = 'GasFlow-HS',
  [int]$HealthIntervalMinutes = 5,
  [int]$StartupDelaySeconds = 120,
  [string]$Snapshot       = '',
  [string]$InstallRoot    = 'C:\ProgramData\GasFlow\HomeServer'
)

$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = (Resolve-Path (Join-Path $scriptDir '..\..')).Path
$scriptsDir = Join-Path $InstallRoot 'scripts'
$stateDir   = Join-Path $InstallRoot 'state'
$logDir     = Join-Path $InstallRoot 'logs'
$rollbackRoot = Join-Path $InstallRoot 'rollback'

$sources = [ordered]@{
  'keepalive-lab-stack.sh'    = 'gasflow-keepalive.sh'
  'server-health.sh'          = 'gasflow-health.sh'
  'server-health-task.ps1'    = 'server-health-task.ps1'
  'install-home-server-task.ps1' = 'install-home-server-task.ps1'
}

function Write-Step([string]$m) { Write-Host "  $m" }
function Assert-Admin {
  $id = [Security.Principal.WindowsIdentity]::GetCurrent()
  $p  = New-Object Security.Principal.WindowsPrincipal($id)
  if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'execute em um PowerShell elevado (Administrador)'
  }
}
function To-WslPath([string]$p) {
  $p = $p -replace '\\', '/'
  if ($p -match '^([A-Za-z]):(.*)$') { return '/mnt/' + $matches[1].ToLower() + $matches[2] }
  return $p
}

# ---------------------------------------------------------------- remove ---
if ($Remove) {
  Assert-Admin
  foreach ($n in @($TaskName, $HealthTaskName)) {
    Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue
    Write-Step "removida: $n"
  }
  Write-Step 'scripts e logs preservados em ProgramData'
  exit 0
}

# --------------------------------------------------------------- rollback --
if ($Rollback) {
  Assert-Admin
  if ($Snapshot) {
    if (-not (Test-Path -LiteralPath $Snapshot)) { throw "snapshot inexistente: $Snapshot" }
    $snap = Get-Item -LiteralPath $Snapshot
  } else {
    $snap = Get-ChildItem -LiteralPath $rollbackRoot -Directory -ErrorAction SilentlyContinue |
            Sort-Object Name | Select-Object -Last 1
  }
  if (-not $snap) { throw "nenhum snapshot de rollback em $rollbackRoot" }
  Write-Step "rollback a partir de $($snap.FullName)"

  foreach ($xml in Get-ChildItem -LiteralPath (Join-Path $snap.FullName 'tasks') -Filter *.xml -ErrorAction SilentlyContinue) {
    if ($DryRun) { Write-Step "DRYRUN registraria $($xml.Name)"; continue }
    Register-ScheduledTask -TaskName ([IO.Path]::GetFileNameWithoutExtension($xml.Name)) -Xml (Get-Content -LiteralPath $xml.FullName -Raw) -Force | Out-Null
    Write-Step "tarefa restaurada: $($xml.Name)"
  }
  foreach ($f in Get-ChildItem -LiteralPath (Join-Path $snap.FullName 'wsl') -File -ErrorAction SilentlyContinue) {
    $dst = "/usr/local/sbin/$($f.Name)"
    if ($DryRun) { Write-Step "DRYRUN copiaria $($f.Name) -> $dst"; continue }
    & wsl.exe -d $Distro -u root -e bash -c "install -m 0755 '$(To-WslPath $f.FullName)' '$dst'"
    if ($LASTEXITCODE -ne 0) { throw "falha ao restaurar $dst" }
    Write-Step "WSL restaurado: $dst"
  }
  Write-Step 'rollback concluido'
  exit 0
}

# ------------------------------------------------------------ pre-checks ---
Assert-Admin
foreach ($s in $sources.Keys) {
  $p = Join-Path $scriptDir $s
  if (-not (Test-Path -LiteralPath $p)) { throw "arquivo de origem ausente: $p" }
}

if ($DryRun) {
  Write-Step "DRYRUN origem: $repoRoot"
  Write-Step "DRYRUN destino: $InstallRoot"
  Write-Step "DRYRUN tarefas: $TaskName / $HealthTaskName (S4U + BootTrigger + LogonTrigger)"
  exit 0
}

foreach ($d in @($InstallRoot, $scriptsDir, $stateDir, $logDir, $rollbackRoot)) {
  New-Item -ItemType Directory -Force -Path $d | Out-Null
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$snapDir = Join-Path $rollbackRoot $stamp
New-Item -ItemType Directory -Force -Path (Join-Path $snapDir 'tasks'), (Join-Path $snapDir 'wsl') | Out-Null

# -- 1. snapshot do estado anterior -----------------------------------
Write-Host 'Snapshot do estado anterior:'
foreach ($n in @($TaskName, $HealthTaskName)) {
  try {
    Export-ScheduledTask -TaskName $n -ErrorAction Stop |
      Set-Content -LiteralPath (Join-Path $snapDir "tasks\$n.xml") -Encoding UTF8
    Write-Step "XML salvo: $n"
  } catch { Write-Step "sem tarefa anterior: $n" }
}
foreach ($wslName in @('gasflow-keepalive.sh', 'gasflow-health.sh')) {
  & wsl.exe -d $Distro -u root -e bash -c "cp -a '/usr/local/sbin/$wslName' '$(To-WslPath (Join-Path $snapDir 'wsl'))/$wslName' 2>/dev/null || true"
  Write-Step "WSL salvo (se existia): $wslName"
}

# -- 2. copiar scripts para o diretorio estavel -----------------------
Write-Host 'Instalando scripts em ProgramData:'
$hashes = [ordered]@{}
foreach ($srcName in $sources.Keys) {
  $src = Join-Path $scriptDir $srcName
  $dst = Join-Path $scriptsDir $sources[$srcName]
  Copy-Item -LiteralPath $src -Destination $dst -Force
  $h = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLower()
  $srcH = (Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash.ToLower()
  if ($h -ne $srcH) { throw "hash divergente apos copiar $srcName" }
  $hashes[$sources[$srcName]] = $h
  Write-Step "$($sources[$srcName])  $h"
}

# manifest relativo a InstallRoot (formato compativel com sha256sum -c)
$manifestLines = foreach ($k in $hashes.Keys) {
  '{0}  scripts/{1}' -f $hashes[$k], $k
}
[IO.File]::WriteAllText(
  (Join-Path $InstallRoot 'install-manifest.sha256'),
  (($manifestLines -join "`n") + "`n"),
  (New-Object System.Text.UTF8Encoding($false))
)

$gitHead = ''
$gitDirty = $null
try { $gitHead = (& git -C $repoRoot rev-parse --short HEAD 2>$null) } catch { }
try { $gitDirty = @(& git -C $repoRoot status --porcelain 2>$null).Count } catch { }

$version = [ordered]@{
  installed_at      = (Get-Date).ToString('o')
  install_root      = $InstallRoot
  source_repo       = $repoRoot
  git_head          = $gitHead
  git_dirty_files   = $gitDirty
  distro            = $Distro
  scripts           = $hashes
  wsl_install       = @{}
  tasks             = @($TaskName, $HealthTaskName)
}
[IO.File]::WriteAllText(
  (Join-Path $InstallRoot 'version.json'),
  ($version | ConvertTo-Json -Depth 5),
  (New-Object System.Text.UTF8Encoding($false))
)

# -- 3. instalar scripts dentro do WSL e conferir hash ----------------
Write-Host "Instalando scripts em /usr/local/sbin ($Distro):"
$wslHashes = @{}
foreach ($pair in @(
    @{ src = 'gasflow-keepalive.sh'; dst = '/usr/local/sbin/gasflow-keepalive.sh' },
    @{ src = 'gasflow-health.sh';    dst = '/usr/local/sbin/gasflow-health.sh' })) {
  $local = Join-Path $scriptsDir $pair.src
  # Copia para um temporario e renomeia: nunca trunca um script em execucao
  # (ETXTBSY) e a troca e atomica para quem ja esta rodando.
  & wsl.exe -d $Distro -u root -e bash -c "cp '$(To-WslPath $local)' '$($pair.dst).new' && chmod 0755 '$($pair.dst).new' && mv -f '$($pair.dst).new' '$($pair.dst)'"
  if ($LASTEXITCODE -ne 0) { throw "falha ao instalar $($pair.dst)" }
  $remote = (& wsl.exe -d $Distro -u root -e sha256sum $pair.dst 2>$null | Out-String)
  if ($remote -notmatch '([0-9a-f]{64})') { throw "nao foi possivel ler o hash de $($pair.dst)" }
  $wslHashes[$pair.dst] = $matches[1]
  if ($matches[1] -ne $hashes[$pair.src]) {
    throw "hash dentro do WSL diverge para $($pair.dst): $($matches[1]) != $($hashes[$pair.src])"
  }
  Write-Step "$($pair.dst)  $($matches[1])"
}
$version.wsl_install = $wslHashes
[IO.File]::WriteAllText(
  (Join-Path $InstallRoot 'version.json'),
  ($version | ConvertTo-Json -Depth 5),
  (New-Object System.Text.UTF8Encoding($false))
)

# -- 4. tarefas -------------------------------------------------------
$currentUser = '{0}\{1}' -f $env:USERDOMAIN, $env:USERNAME
$wsl = Join-Path $env:SystemRoot 'System32\wsl.exe'
$ps  = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$env:MSYS2_ARG_CONV_EXCL = '*'

$mainAction = New-ScheduledTaskAction -Execute $wsl `
  -Argument "-d $Distro -u root -e /usr/local/sbin/gasflow-keepalive.sh" `
  -WorkingDirectory $InstallRoot

$bootTrigger = New-ScheduledTaskTrigger -AtStartup
try { $bootTrigger.Delay = ('PT{0}S' -f $StartupDelaySeconds) } catch {
  Write-Host "  AVISO: BootTrigger sem Delay ($($_.Exception.Message))"
}
$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User $currentUser
$logonTrigger.Delay = 'PT15S'

$mainSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)

$healthAction = New-ScheduledTaskAction -Execute $ps `
  -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$(Join-Path $scriptsDir 'server-health-task.ps1')`" -StateDir `"$stateDir`"" `
  -WorkingDirectory $InstallRoot
$healthTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) `
  -RepetitionInterval (New-TimeSpan -Minutes $HealthIntervalMinutes)
$healthSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

function Register-WithS4U {
  param([string]$Name, $Action, $Triggers, $Settings, [string]$Description)
  try {
    $principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType S4U -RunLevel Limited
    Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Triggers -Settings $Settings `
      -Principal $principal -Description $Description -Force | Out-Null
    Write-Step "$Name : S4U (sessao 0)"
  } catch {
    Write-Host "  AVISO: S4U recusado para $Name ($($_.Exception.Message)) - usando Interactive" -ForegroundColor Yellow
    $principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Triggers -Settings $Settings `
      -Principal $principal -Description $Description -Force | Out-Null
    Write-Step "$Name : Interactive (BootTrigger NAO inicia antes do logon neste modo)"
  }
}

Write-Host 'Registrando tarefas:'
Register-WithS4U -Name $TaskName -Action $mainAction -Triggers @($bootTrigger, $logonTrigger) `
  -Settings $mainSettings -Description 'Keep-alive WSL2 GasFlow-HS + supervisao da stack (P09.9, BootTrigger S4U)'
Register-WithS4U -Name $HealthTaskName -Action $healthAction -Triggers @($healthTrigger) `
  -Settings $healthSettings -Description 'Health check do Home Server a cada 5 min, timeout interno (P09.9)'

# -- 5. verificar o que ficou realmente instalado --------------------
Write-Host 'Verificando instalacao efetiva:'
$errors = @()
foreach ($n in @($TaskName, $HealthTaskName)) {
  $xml = Export-ScheduledTask -TaskName $n
  Set-Content -LiteralPath (Join-Path $InstallRoot ("task-{0}.xml" -f ($n -replace ' ', '-'))) -Value $xml -Encoding UTF8
  if ($xml -match 'OneDrive') { $errors += "$n ainda referencia OneDrive" }
  if ($xml -notmatch [regex]::Escape($InstallRoot)) { $errors += "$n nao aponta para $InstallRoot" }
  $info = Get-ScheduledTaskInfo -TaskName $n
  $state = (Get-ScheduledTask -TaskName $n).State
  Write-Step "$n state=$state lastResult=0x$('{0:X8}' -f [uint32]$info.LastTaskResult)"
}
$mainXml = Get-Content -LiteralPath (Join-Path $InstallRoot ("task-{0}.xml" -f ($TaskName -replace ' ', '-'))) -Raw
if ($mainXml -notmatch '<BootTrigger') { $errors += "tarefa principal sem BootTrigger" }
if ($mainXml -notmatch 'LogonType>S4U') { $errors += "tarefa principal nao esta em S4U" }
if ($mainXml -match '<TimeTrigger') { $errors += "tarefa principal ainda tem TimeTrigger periodico" }

if ($errors.Count -gt 0) {
  Write-Host ''
  foreach ($e in $errors) { Write-Host "  ERRO: $e" -ForegroundColor Red }
  throw 'verificacao pos-instalacao falhou'
}

Write-Host ''
Write-Host 'OK. Home Server instalado a partir de ProgramData.'
Write-Host "  install root : $InstallRoot"
Write-Host "  scripts      : $scriptsDir"
Write-Host "  logs         : $logDir"
Write-Host "  snapshot     : $snapDir"
Write-Host "  version      : $(Join-Path $InstallRoot 'version.json')"
