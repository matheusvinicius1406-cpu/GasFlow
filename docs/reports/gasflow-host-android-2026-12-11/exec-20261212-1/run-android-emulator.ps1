$ErrorActionPreference = 'Continue'
$ev = "C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow\docs\reports\gasflow-host-android-2026-12-11\exec-20261212-1"
New-Item -ItemType Directory -Force -Path $ev | Out-Null
$log = Join-Path $ev "android-emulator.log"
$apk = "C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow\mobile\android\app\build\outputs\apk\release\app-release.apk"

function L($m) {
  Add-Content -Path $log -Value "$(Get-Date -Format s) $m" -Encoding utf8
}

L "=== 0) ambiente ==="
L ((& docker version --format '{{.Server.Version}}' 2>&1 | Out-String).Trim())
L ("adb host: " + ((& adb version 2>&1 | Select-Object -First 1) -join ' '))

L "=== 1) KVM dentro do Docker (necessário para emulador x86) ==="
$kvm = & docker run --rm --device /dev/kvm --entrypoint sh gasflow-hs-lab-backend -c "ls -l /dev/kvm" 2>&1
L ("kvm_exit=" + $LASTEXITCODE)
$kvm | ForEach-Object { L $_ }

if ($LASTEXITCODE -ne 0) {
  L "BLOQUEADO: /dev/kvm indisponível no Docker. Emulador x86 não inicializa sem KVM."
  L "DONE"
  exit 0
}

L "=== 2) pull budtmo/docker-android:emulator_12.0 ==="
& docker pull budtmo/docker-android:emulator_12.0 2>&1 | ForEach-Object { L $_ }
$pullExit = $LASTEXITCODE
L ("pull_exit=" + $pullExit)
if ($pullExit -ne 0) { L "BLOQUEADO: pull falhou."; L "DONE"; exit 0 }

L "=== 3) cria/reaproveita container gasflow-android-s10 ==="
$exists = (& docker ps -a --filter 'name=^gasflow-android-s10$' --format '{{.Names}}' 2>&1) -join ''
if ($exists -eq 'gasflow-android-s10') {
  L "container existente; iniciando"
  & docker start gasflow-android-s10 2>&1 | ForEach-Object { L $_ }
} else {
  $run = & docker run -d --name gasflow-android-s10 `
    --device /dev/kvm `
    -p 127.0.0.1:5555:5555 `
    -p 127.0.0.1:6080:6080 `
    -e EMULATOR_DEVICE="Samsung Galaxy S10" `
    -e WEB_VNC=true `
    --memory 4g --cpus 2.5 `
    -v gasflow-android-s10-data:/home/androidusr `
    budtmo/docker-android:emulator_12.0 2>&1
  L ("run_exit=" + $LASTEXITCODE)
  $run | ForEach-Object { L $_ }
}

L "=== 4) aguarda boot do Android (até 30 min) ==="
$booted = $false
for ($i = 1; $i -le 60; $i++) {
  Start-Sleep -Seconds 30
  $c = & adb connect 127.0.0.1:5555 2>&1
  $b = & adb -s 127.0.0.1:5555 shell getprop sys.boot_completed 2>&1
  $b = ($b -join '').Trim()
  L ("tentativa $i: connect=" + (($c -join ' ').Trim()) + " boot_completed=" + $b)
  if ($b -eq '1') { $booted = $true; break }
  if ($i % 10 -eq 0) {
    & docker ps --filter 'name=gasflow-android-s10' --format '{{.Status}}' 2>&1 | ForEach-Object { L ("  status: " + $_) }
    & docker logs --tail 20 gasflow-android-s10 2>&1 | ForEach-Object { L ("  log: " + $_) }
  }
}
L ("booted=" + $booted)
if (-not $booted) { L "BLOQUEADO: emulador não concluiu boot na janela observada."; L "DONE"; exit 0 }

L "=== 5) identifica o dispositivo ==="
& adb -s 127.0.0.1:5555 shell "getprop ro.product.model; getprop ro.build.version.release; getprop ro.product.manufacturer; getprop ro.build.version.sdk" 2>&1 | ForEach-Object { L $_ }

L "=== 6) instala APK 1.2.4 ==="
$inst = & adb -s 127.0.0.1:5555 install -r $apk 2>&1
L ("install_exit=" + $LASTEXITCODE)
$inst | ForEach-Object { L $_ }
L ("apk_bytes=" + (Get-Item $apk).Length)
L ("apk_sha256=" + (Get-FileHash $apk -Algorithm SHA256).Hash.ToLower())

L "=== 7) abre o app ==="
& adb -s 127.0.0.1:5555 shell monkey -p com.gasflowdriver -c android.intent.category.LAUNCHER 1 2>&1 | ForEach-Object { L $_ }
Start-Sleep -Seconds 15
& adb -s 127.0.0.1:5555 shell "dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity'" 2>&1 | ForEach-Object { L $_ }

L "=== 8) screenshot ==="
& cmd /c "adb -s 127.0.0.1:5555 exec-out screencap -p > `"$ev\android-01-launch.png`"" 2>&1 | ForEach-Object { L $_ }
L ("screenshot_bytes=" + (Get-Item "$ev\android-01-launch.png" -ErrorAction SilentlyContinue).Length)

L "=== 9) logcat do app (janela recente) ==="
& adb -s 127.0.0.1:5555 logcat -d -t 300 2>&1 | Where-Object { $_ -match 'gasflow|ReactNativeJS|AndroidRuntime|FATAL' } | Select-Object -Last 60 | ForEach-Object { L $_ }

L "DONE"
