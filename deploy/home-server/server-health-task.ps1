# =====================================================================
# GasFlow Home Server - verificacao periodica (P09.5 / P09.9)
#
# Roda a cada 5 min pela tarefa 'GasFlow Home Server Health'.
#   1. garante que a tarefa de keep-alive esta em execucao (se nao,
#      religa, com cooldown para nao entrar em cascata);
#   2. executa o health check real dentro do WSL (gasflow-health.sh);
#   3. aplica TIMEOUT REAL as duas chamadas externas;
#   4. registra inicio, fim, duracao, saida, codigo e excecoes sempre,
#      inclusive quando a chamada trava ou e encerrada.
#
# Exit: 0 saudavel | 2 recuperado | 3 degradado | 4 timeout/erro interno
#
# A recuperacao de containers NAO acontece aqui (`--no-recover`): o
# keep-alive e o unico responsavel por convergir a stack.
# =====================================================================
param(
  [string]$TaskName    = 'GasFlow Home Server',
  [string]$Distro      = 'GasFlow-HS',
  [int]$CooldownMinutes = 10,
  [int]$InternalTimeoutSeconds = 150,
  [int]$WslTimeoutSeconds = 180,
  [string]$StateDir    = (Join-Path $env:ProgramData 'GasFlow\HomeServer\state')
)

$ErrorActionPreference = 'Continue'

$logDir = Join-Path $StateDir 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log       = Join-Path $logDir 'health.log'
$cooldown  = Join-Path $StateDir 'last-keepalive-start'
$lastState = Join-Path $StateDir 'last-health.json'
$startedAt = Get-Date

function Write-Log([string]$msg) {
  $line = '{0} {1}' -f (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss'), $msg
  try { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 } catch { }
}

function Rotate-Log {
  try {
    if ((Test-Path -LiteralPath $log) -and ((Get-Item -LiteralPath $log).Length -gt 5MB)) {
      Move-Item -LiteralPath $log -Destination "$log.1" -Force
    }
  } catch { }
}

function Test-Cooldown {
  if (-not (Test-Path $cooldown)) { return $true }
  try {
    $last = [datetime]::Parse((Get-Content $cooldown -Raw).Trim())
    return ((Get-Date) - $last).TotalMinutes -ge $CooldownMinutes
  } catch { return $true }
}

# Serializa execucoes mesmo se o Agendador iniciar duas instancias.
$mutex = New-Object System.Threading.Mutex($false, 'Local\GasFlowHealthCheck')
$hasMutex = $false
try { $hasMutex = $mutex.WaitOne(0) } catch { }

if (-not $hasMutex) {
  Write-Log 'SKIP outra execucao de health ainda esta ativa'
  exit 0
}

$exitCode = 4
$record = [ordered]@{
  started_at    = $startedAt.ToString('o')
  ended_at      = $null
  duration_s    = $null
  exit_code     = 4
  timed_out     = $false
  exception     = $null
  keepalive     = $null
  failed_checks = @()
  detail        = ''
}

try {
  Rotate-Log
  Write-Log "START pid=$PID distro=$Distro internal_timeout=${InternalTimeoutSeconds}s wsl_timeout=${WslTimeoutSeconds}s"

  $stop = $false

  # -- 1. keep-alive vivo? --------------------------------------------
  $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  if (-not $task) {
    Write-Log "ERRO tarefa '$TaskName' nao existe"
    $exitCode = 3
    $record.exception = "tarefa $TaskName ausente"
    $stop = $true
  }
  if (-not $stop) {
    $record.keepalive = $task.State.ToString()

    if ($task.State -ne 'Running') {
      if (-not (Test-Cooldown)) {
        Write-Log "keep-alive parado (state=$($task.State)); reinicio em cooldown de $CooldownMinutes min"
      } else {
        Write-Log "keep-alive parado (state=$($task.State)); iniciando"
        (Get-Date).ToString('s') | Set-Content -Path $cooldown -Encoding ASCII
        Start-ScheduledTask -TaskName $TaskName
        Start-Sleep -Seconds 20
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        $record.keepalive = if ($task) { $task.State.ToString() } else { 'missing' }
      }
    }

    if (-not $task -or $task.State -ne 'Running') {
      Write-Log 'FALHA keep-alive nao entrou em execucao'
      $exitCode = 3
      $record.failed_checks = @('keepalive=nao esta Running')
      $stop = $true
    }
  }

  if (-not $stop) {
  # -- 2. health check real dentro do WSL, com timeout ---------------
  # Timeout em duas camadas:
  #   a) `timeout` DENTRO da distro limita o trabalho do bash;
  #   b) WaitForExit limita o proprio wsl.exe (boot/attach travado).
  $wsl      = Join-Path $env:SystemRoot 'System32\wsl.exe'
  $innerCmd = "/usr/bin/timeout -k 10 $InternalTimeoutSeconds /usr/local/sbin/gasflow-health.sh --no-recover"
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName               = $wsl
  $psi.Arguments              = "-d $Distro -u root -e $innerCmd"
  $psi.UseShellExecute        = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError  = $true
  $psi.CreateNoWindow         = $true
  $env:MSYS2_ARG_CONV_EXCL    = '*'

  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  $sw = [System.Diagnostics.Stopwatch]::StartNew()
  [void]$proc.Start()

  $finished = $proc.WaitForExit($WslTimeoutSeconds * 1000)
  $sw.Stop()
  $record.duration_s = [math]::Round($sw.Elapsed.TotalSeconds, 1)

  if (-not $finished) {
    $record.timed_out = $true
    try { & "$env:SystemRoot\System32\taskkill.exe" /PID $proc.Id /T /F 2>&1 | Out-Null } catch { }
    try { $proc.Kill() } catch { }
    $out = ''
    try { $out = $proc.StandardOutput.ReadToEnd() } catch { }
    $record.detail = "TIMEOUT apos ${WslTimeoutSeconds}s`n$out"
    Write-Log "TIMEOUT wsl.exe apos ${WslTimeoutSeconds}s (pid=$($proc.Id) encerrado)"
    if ($out.Trim()) { foreach ($line in ($out -split "`r?`n")) { if ($line.Trim()) { Write-Log "  $line" } } }
    $exitCode = 4
    $finished = $false
  }

  if ($finished) {
  $stdout = $proc.StandardOutput.ReadToEnd()
  $stderr = $proc.StandardError.ReadToEnd()
  $rc = $proc.ExitCode
  $text = (($stdout, $stderr) -join "`n").Trim()
  $lines = @($text -split "`r?`n" | Where-Object { $_.Trim() })
  $failed = @($lines | Where-Object { $_ -like 'FALHA*' })

  $record.exit_code     = $rc
  $record.failed_checks = $failed
  $record.detail        = $text

  foreach ($line in $lines) { Write-Log "  $line" }

  if ($rc -eq 124 -or $rc -eq 137) {
    $record.timed_out = $true
    Write-Log "TIMEOUT interno (rc=$rc) apos $($record.duration_s)s"
    $exitCode = 4
  } elseif ($rc -eq 0) {
    Write-Log "OK exit=0 falhas=0 duracao=$($record.duration_s)s"
    $exitCode = 0
  } elseif ($rc -eq 2) {
    Write-Log "RECUPERADO exit=2 duracao=$($record.duration_s)s"
    $exitCode = 2
  } else {
    Write-Log "DEGRADADO exit=$rc falhas=$($failed.Count) duracao=$($record.duration_s)s"
    $exitCode = 3
  }
  }
  }
}
catch {
  $record.exception = $_.Exception.Message
  Write-Log "EXCECAO: $($_.Exception.Message)"
  $exitCode = 4
}
finally {
  try {
    $record.exit_code = $exitCode
    $record.ended_at  = (Get-Date).ToString('o')
    if ($null -eq $record.duration_s) {
      $record.duration_s = [math]::Round(((Get-Date) - $startedAt).TotalSeconds, 1)
    }
    $record | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $lastState -Encoding UTF8
  } catch { }
  try { Write-Log "END exit=$exitCode" } catch { }
  if ($hasMutex) { try { $mutex.ReleaseMutex() } catch { } }
  try { $mutex.Dispose() } catch { }
}

exit $exitCode
