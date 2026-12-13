$ErrorActionPreference = 'SilentlyContinue'
Write-Output "=== antes ==="
$os = Get-CimInstance Win32_OperatingSystem
"FreeGB={0}" -f [math]::Round($os.FreePhysicalMemory/1MB,2)
Get-Process OneDrive,"OneDrive.Sync.Service",FileCoAuth,copilotapp,copilotapphost -ErrorAction SilentlyContinue | ForEach-Object { "running: {0} {1} {2}MB cpu={3}" -f $_.Name,$_.Id,[math]::Round($_.WS/1MB,0),[math]::Round($_.CPU,1) }

Write-Output "=== acao ==="
# Pausa temporaria do sync do OneDrive (reversivel: religar OneDrive.exe).
Get-Process OneDrive,"OneDrive.Sync.Service",FileCoAuth -ErrorAction SilentlyContinue | ForEach-Object {
  "stop: {0} {1}" -f $_.Name, $_.Id
  Stop-Process -Id $_.Id -Force
}
# Fecha copias ociosas do Copilot mantendo o host principal.
Get-Process copilotapp -ErrorAction SilentlyContinue | Sort-Object StartTime | Select-Object -First 2 | ForEach-Object {
  "stop: copilotapp {0}" -f $_.Id
  Stop-Process -Id $_.Id -Force
}

Start-Sleep -Seconds 8
Write-Output "=== depois ==="
$os2 = Get-CimInstance Win32_OperatingSystem
"FreeGB={0}" -f [math]::Round($os2.FreePhysicalMemory/1MB,2)
Get-Process OneDrive,"OneDrive.Sync.Service",FileCoAuth,copilotapp,copilotapphost -ErrorAction SilentlyContinue | ForEach-Object { "running: {0} {1} {2}MB" -f $_.Name,$_.Id,[math]::Round($_.WS/1MB,0) }
Write-Output "=== fim ==="
