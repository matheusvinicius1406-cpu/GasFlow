$ErrorActionPreference = 'Continue'
$ev = "C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow\docs\reports\gasflow-host-android-2026-12-11\exec-20261212-1"
New-Item -ItemType Directory -Force -Path $ev | Out-Null
$log = Join-Path $ev "stack-publish.log"

function L($m) {
  $line = "$(Get-Date -Format s) $m"
  Add-Content -Path $log -Value $line -Encoding utf8
}

L "=== 1) node --test deliveryFlow ==="
Set-Location "C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow\mobile"
$t = & node --test tests/deliveryFlow.test.ts 2>&1
L ("exit=" + $LASTEXITCODE)
$t | ForEach-Object { L $_ }

L "=== 2) node --test suite completa ==="
$t2 = & node --test "tests/**/*.test.ts" 2>&1
L ("exit=" + $LASTEXITCODE)
$t2 | Select-Object -Last 40 | ForEach-Object { L $_ }

L "=== 3) compose overlay (publica 8090/8089) ==="
Set-Location "C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow-integration"
$cargs = @(
  '-p','gasflow-hs-lab',
  '-f','docker-compose.prod.yml',
  '-f','docker-compose.homeserver.yml',
  '-f','docker-compose.homeserver.lab.yml',
  '-f','docker-compose.homeserver.lan.yml',
  '-f','docker-compose.homolog-exec.yml',
  '--env-file','deploy/home-server/.env.lab',
  'up','-d','--no-deps','backend','frontend'
)
$o = & docker compose @cargs 2>&1
L ("compose exit=" + $LASTEXITCODE)
$o | ForEach-Object { L $_ }

L "=== 4) aguarda backend responder na porta 8090 ==="
$ok = $false
for ($i = 1; $i -le 20; $i++) {
  Start-Sleep -Seconds 10
  try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8090/health' -TimeoutSec 10
    L ("health tentativa $i -> " + [int]$r.StatusCode)
    if ($r.StatusCode -eq 200) { $ok = $true; break }
  } catch { L ("health tentativa $i -> ERR " + $_.Exception.Message) }
}
L ("health_ok=" + $ok)

L "=== 5) checks HTTP no host ==="
foreach ($u in @(
  'http://127.0.0.1:8090/health',
  'http://127.0.0.1:8090/ready',
  'http://127.0.0.1:8090/api/v1/mobile/version',
  'http://127.0.0.1:8089/'
)) {
  try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri $u -TimeoutSec 20
    L ("$u -> " + [int]$r.StatusCode + " bytes=" + $r.RawContentLength)
  } catch {
    L ("$u -> ERR " + $_.Exception.Message)
  }
}

L "=== 6) status containers ==="
$ps = & docker ps --format '{{.Names}}|{{.Status}}|{{.Ports}}' 2>&1
$ps | Where-Object { $_ -match 'hs-lab' } | ForEach-Object { L $_ }

L "DONE"
