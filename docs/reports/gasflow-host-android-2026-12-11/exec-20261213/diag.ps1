$ErrorActionPreference = 'SilentlyContinue'
Write-Output "=== DATE ==="
Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
Write-Output "=== OS ==="
$os = Get-CimInstance Win32_OperatingSystem
"FreeGB={0} TotalGB={1} Uptime={2}" -f [math]::Round($os.FreePhysicalMemory/1MB,2), [math]::Round($os.TotalVisibleMemorySize/1MB,2), ((Get-Date)-$os.LastBootUpTime)
Write-Output "=== CPU ==="
Get-CimInstance Win32_Processor | ForEach-Object { "{0} Load={1}%" -f $_.Name, $_.LoadPercentage }
Write-Output "=== TOP RAM ==="
Get-Process | Sort-Object WS -Descending | Select-Object -First 20 | ForEach-Object { "{0,-26} {1,-7} {2,7} MB  cpu={3}" -f $_.Name, $_.Id, [math]::Round($_.WS/1MB,0), [math]::Round($_.CPU,1) }
Write-Output "=== TOP CPU ==="
Get-Process | Sort-Object CPU -Descending | Select-Object -First 15 | ForEach-Object { "{0,-26} {1,-7} {2,7} MB  cpu={3}" -f $_.Name, $_.Id, [math]::Round($_.WS/1MB,0), [math]::Round($_.CPU,1) }
Write-Output "=== DISK ==="
Get-PSDrive -PSProvider FileSystem | ForEach-Object { "{0}: used={1}GB free={2}GB" -f $_.Name, [math]::Round($_.Used/1GB,1), [math]::Round($_.Free/1GB,1) }
Write-Output "=== DISK QUEUE (5s sample) ==="
(Get-Counter '\PhysicalDisk(_Total)\Current Disk Queue Length' -SampleInterval 1 -MaxSamples 5).CounterSamples | ForEach-Object { "queue={0}" -f [math]::Round($_.CookedValue,2) }
Write-Output "=== WSL / VMMEM ==="
Get-Process vmmem*,wslservice -ErrorAction SilentlyContinue | ForEach-Object { "{0} {1} MB" -f $_.Name, [math]::Round($_.WS/1MB,0) }
Write-Output "=== STARTUP APPS ==="
Get-CimInstance Win32_StartupCommand | ForEach-Object { "{0,-30} {1}" -f $_.Name, $_.Command }
