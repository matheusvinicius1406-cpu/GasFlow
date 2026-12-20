$ErrorActionPreference = "Stop"
$zrok = "C:\ProgramData\GasFlow\bin\zrok.exe"
$logDir = "C:\ProgramData\GasFlow\logs"
$stdoutFile = Join-Path $logDir "zrok-share.stdout.log"
$stderrFile = Join-Path $logDir "zrok-share.stderr.log"

New-Item -ItemType Directory -Force $logDir | Out-Null
if (-not (Test-Path $zrok)) {
    throw "Zrok nao esta instalado em $zrok"
}

$existing = Get-Process zrok -ErrorAction SilentlyContinue
if ($existing) {
    $exact = Get-CimInstance Win32_Process |
        Where-Object {
            $_.Name -eq "zrok.exe" -and
            $_.CommandLine -match "share public http://127\.0\.0\.1:80" -and
            $_.CommandLine -match "gasflow-server"
        }
    if ($exact) {
        Write-Output "ZROK_SHARE_ALREADY_RUNNING"
        exit 0
    }
}

$lockPath = "C:\ProgramData\GasFlow\zrok-share.lock"
if (Test-Path $lockPath) {
    $lockPidText = (Get-Content $lockPath -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($lockPidText -match '^\d+$') {
        $lockProcess = Get-Process -Id ([int]$lockPidText) -ErrorAction SilentlyContinue
        if ($lockProcess) {
            Write-Output "ZROK_SHARE_START_IN_PROGRESS"
            exit 0
        }
    }
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
}
Set-Content -Encoding ascii $lockPath ([string]$PID)
trap {
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    throw
}

$null = & $zrok delete share public:gasflow-server 2>$null
$deleteExit = $LASTEXITCODE

Start-Process -FilePath $zrok `
    -ArgumentList 'share','public','http://127.0.0.1:80','--headless','--backend-mode','proxy','--name-selection','public:gasflow-server' `
    -RedirectStandardOutput $stdoutFile `
    -RedirectStandardError $stderrFile `
    -WindowStyle Hidden `
    -PassThru | Out-Null

Write-Output "ZROK_SHARE_STARTED"
Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
