# GasFlow Home Server — auto-start no logon do Windows.
#
# Cria (idempotente):
#   1. um wrapper VBS que executa o keep-alive do WSL2 sem janela visível;
#   2. uma tarefa agendada no logon do usuário atual.
#
# O keep-alive (`keepalive-lab-stack.sh`, instalado na distro em
# /usr/local/sbin/gasflow-keepalive.sh) mantém a distro `GasFlow-HS` viva e
# dispara `gasflow-lab-stack.service` (docker + compose `up -d`).
#
# Sem isso, o WSL2 desliga a distro quando a última sessão termina, o dockerd é
# interrompido no meio do boot e o Docker pode falhar no boot seguinte.
#
# Uso (PowerShell do usuário, sem admin):
#   powershell -ExecutionPolicy Bypass -File install-autostart-windows.ps1
#
# Remoção:
#   Unregister-ScheduledTask -TaskName "GasFlow Home Server" -Confirm:$false
#   Remove-Item "$env:APPDATA\GasFlow\keepalive.vbs"

$ErrorActionPreference = 'Stop'

$distro   = 'GasFlow-HS'
$taskName = 'GasFlow Home Server'
$vbsDir   = Join-Path $env:APPDATA 'GasFlow'
$vbsPath  = Join-Path $vbsDir 'keepalive.vbs'
$wsl      = Join-Path $env:SystemRoot 'System32\wsl.exe'
$script   = '/usr/local/sbin/gasflow-keepalive.sh'

if (-not (Test-Path $wsl)) { throw "wsl.exe nao encontrado em $wsl" }

New-Item -ItemType Directory -Force -Path $vbsDir | Out-Null

# VBS: roda o wsl.exe com janela oculta (0) e sem esperar (False), para o
# wsl.exe ficar vivo enquanto o `sleep infinity` interno existir.
$vbs = @"
' GasFlow Home Server - keep-alive do WSL2 (gerado por install-autostart-windows.ps1)
Set sh = CreateObject("WScript.Shell")
sh.Run "$wsl -d $distro -u root -e $script", 0, False
"@
Set-Content -Path $vbsPath -Value $vbs -Encoding ASCII

$action  = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\wscript.exe') -Argument "`"$vbsPath`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$trigger.Delay = 'PT15S'
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
  -Settings $settings -Principal $principal -Force | Out-Null

Write-Host "OK: tarefa '$taskName' registrada (logon de $env:USERNAME, atraso 15s)."
Write-Host "Wrapper: $vbsPath"
Write-Host "Teste agora: Start-ScheduledTask -TaskName '$taskName'"
