param(
    [string]$RepoRoot = (Split-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) -Parent)
)

# Testes do watchdog do backup oficial (PowerShell 5.1).
# Nao le nem altera C:\GasFlowBackups, o SSD ou tarefas reais; usa temporarios.

$ErrorActionPreference = 'Stop'
$scripts = Join-Path $RepoRoot 'deploy\home-server'
$watchdog = Join-Path $scripts 'watchdog-official-backup.ps1'
$verify = Join-Path $scripts 'verify-official-backup.ps1'
$tmpRoot = Join-Path $env:TEMP ("gf-watchdog-test-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null
$script:failures = 0
$script:passes = 0
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Assert-True([bool]$cond, [string]$name) {
    if ($cond) { $script:passes++; Write-Output "PASS $name" }
    else { $script:failures++; Write-Output "FAIL $name" }
}

function Write-File([string]$path, [string]$text) {
    $dir = Split-Path $path -Parent
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    [System.IO.File]::WriteAllText($path, $text, $utf8)
}

function New-ValidBundle([string]$dir) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Write-File (Join-Path $dir 'postgres\postgres.dump') 'PGDUMP-TEST'
    Write-File (Join-Path $dir 'postgres\postgres.restore-list.txt') 'TOC'
    Write-File (Join-Path $dir 'whatsapp\app.db') 'SQLITE-TEST'
    Write-File (Join-Path $dir 'whatsapp\quick_check.txt') "ok`n"
    $manifest = [ordered]@{ schema = 'gasflow-official-backup/v2'; bundle_id = (Split-Path $dir -Leaf); status = 'COMPLETO' }
    $manifestPath = Join-Path $dir 'manifest.json'
    Write-File $manifestPath (($manifest | ConvertTo-Json -Depth 5) + "`n")
    $sumLines = @()
    foreach ($f in @(Get-ChildItem -LiteralPath $dir -Recurse -File | Sort-Object FullName)) {
        $rel = $f.FullName.Substring($dir.Length + 1).Replace('\', '/')
        if ($rel -eq 'SHA256SUMS' -or $rel -eq 'MANIFEST.sha256' -or $rel -eq 'STATUS') { continue }
        $h = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        $sumLines += ("{0}  {1}" -f $h, $rel)
    }
    Write-File (Join-Path $dir 'SHA256SUMS') (($sumLines -join "`n") + "`n")
    $mh = (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-File (Join-Path $dir 'MANIFEST.sha256') ("{0}  manifest.json`n" -f $mh)
    Write-File (Join-Path $dir 'STATUS') "COMPLETO`n"
}

function Invoke-Watchdog([string[]]$arguments) {
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $watchdog -VerifyScript $verify @arguments 2>&1
    return [pscustomobject]@{ Exit = $LASTEXITCODE; Text = (($out | Out-String).Trim()) }
}

try {
    $fresh = (Get-Date).ToString('yyyyMMdd-HHmmss')
    $stale = '20200101-030000'

    # 1) Backup fresco e valido, sem historico/problematicos de tarefa/SSD.
    $root1 = Join-Path $tmpRoot 'r1\Backups'
    $state1 = Join-Path $tmpRoot 'r1\state'
    New-ValidBundle (Join-Path $root1 $fresh)
    Write-File (Join-Path $state1 'backup-status.jsonl') ((@{ bundle_id = $fresh; status = 'COMPLETO'; exit_code = 0; reason = $null } | ConvertTo-Json -Compress) + "`n")
    $r = Invoke-Watchdog @('-BackupRoot', $root1, '-StateDir', $state1, '-LogPath', (Join-Path $state1 'w.log'), '-StatePath', (Join-Path $state1 'w.json'), '-IdentityPath', (Join-Path $state1 'none.json'), '-SkipSsdCheck', '-SkipTaskCheck')
    Assert-True ($r.Exit -eq 0 -and $r.Text -match 'STATUS=OK') 'watchdog: backup fresco valido => exit 0/OK'

    # 2) Bundle vencido (RPO).
    $root2 = Join-Path $tmpRoot 'r2\Backups'
    $state2 = Join-Path $tmpRoot 'r2\state'
    New-ValidBundle (Join-Path $root2 $stale)
    Write-File (Join-Path $state2 'backup-status.jsonl') ((@{ bundle_id = $stale; status = 'COMPLETO'; exit_code = 0; reason = $null } | ConvertTo-Json -Compress) + "`n")
    $r = Invoke-Watchdog @('-BackupRoot', $root2, '-StateDir', $state2, '-LogPath', (Join-Path $state2 'w.log'), '-StatePath', (Join-Path $state2 'w.json'), '-IdentityPath', (Join-Path $state2 'none.json'), '-SkipSsdCheck', '-SkipTaskCheck')
    Assert-True ($r.Exit -eq 1 -and $r.Text -match 'STATUS=ALERT' -and $r.Text -match 'BACKUP_UNHEALTHY') 'watchdog: bundle vencido => exit 1/ALERT'

    # 3) Hash divergente.
    $root3 = Join-Path $tmpRoot 'r3\Backups'
    $state3 = Join-Path $tmpRoot 'r3\state'
    New-ValidBundle (Join-Path $root3 $fresh)
    Add-Content -LiteralPath (Join-Path $root3 "$fresh\postgres\postgres.dump") -Value 'TAMPER'
    Write-File (Join-Path $state3 'backup-status.jsonl') ((@{ bundle_id = $fresh; status = 'COMPLETO'; exit_code = 0; reason = $null } | ConvertTo-Json -Compress) + "`n")
    $r = Invoke-Watchdog @('-BackupRoot', $root3, '-StateDir', $state3, '-LogPath', (Join-Path $state3 'w.log'), '-StatePath', (Join-Path $state3 'w.json'), '-IdentityPath', (Join-Path $state3 'none.json'), '-SkipSsdCheck', '-SkipTaskCheck')
    Assert-True ($r.Exit -eq 1 -and $r.Text -match 'STATUS=ALERT' -and $r.Text -match 'BACKUP_INVALID') 'watchdog: hash divergente => exit 1/ALERT'

    # 4) Raiz de backup ausente.
    $root4 = Join-Path $tmpRoot 'r4\Backups'
    $state4 = Join-Path $tmpRoot 'r4\state'
    New-Item -ItemType Directory -Force -Path $state4 | Out-Null
    $r = Invoke-Watchdog @('-BackupRoot', $root4, '-StateDir', $state4, '-LogPath', (Join-Path $state4 'w.log'), '-StatePath', (Join-Path $state4 'w.json'), '-IdentityPath', (Join-Path $state4 'none.json'), '-SkipSsdCheck', '-SkipTaskCheck')
    Assert-True ($r.Exit -eq 1 -and $r.Text -match 'STATUS=ALERT') 'watchdog: backup ausente => exit 1/ALERT'

    # 5) Falhas recorrentes no historico.
    $root5 = Join-Path $tmpRoot 'r5\Backups'
    $state5 = Join-Path $tmpRoot 'r5\state'
    New-ValidBundle (Join-Path $root5 $fresh)
    $hist = @(
        (@{ bundle_id = 'a'; status = 'COMPLETO'; exit_code = 0; reason = $null }),
        (@{ bundle_id = 'b'; status = 'FALHOU'; exit_code = 1; reason = 'erro 1' }),
        (@{ bundle_id = 'c'; status = 'FALHOU'; exit_code = 1; reason = 'erro 2' })
    ) | ForEach-Object { ($_ | ConvertTo-Json -Compress) }
    Write-File (Join-Path $state5 'backup-status.jsonl') (($hist -join "`n") + "`n")
    $r = Invoke-Watchdog @('-BackupRoot', $root5, '-StateDir', $state5, '-LogPath', (Join-Path $state5 'w.log'), '-StatePath', (Join-Path $state5 'w.json'), '-IdentityPath', (Join-Path $state5 'none.json'), '-SkipSsdCheck', '-SkipTaskCheck')
    Assert-True ($r.Exit -eq 1 -and $r.Text -match 'STATUS=ALERT' -and $r.Text -match 'BACKUP_RECURRING_FAILURES') 'watchdog: falhas recorrentes => exit 1/ALERT'

    # 6) Uma falha recente => AVISO, nao alerta critico.
    $root6 = Join-Path $tmpRoot 'r6\Backups'
    $state6 = Join-Path $tmpRoot 'r6\state'
    New-ValidBundle (Join-Path $root6 $fresh)
    $hist6 = @(
        (@{ bundle_id = 'a'; status = 'COMPLETO'; exit_code = 0; reason = $null }),
        (@{ bundle_id = 'b'; status = 'FALHOU'; exit_code = 1; reason = 'erro unico' })
    ) | ForEach-Object { ($_ | ConvertTo-Json -Compress) }
    Write-File (Join-Path $state6 'backup-status.jsonl') (($hist6 -join "`n") + "`n")
    $r = Invoke-Watchdog @('-BackupRoot', $root6, '-StateDir', $state6, '-LogPath', (Join-Path $state6 'w.log'), '-StatePath', (Join-Path $state6 'w.json'), '-IdentityPath', (Join-Path $state6 'none.json'), '-SkipSsdCheck', '-SkipTaskCheck')
    Assert-True ($r.Exit -eq 2 -and $r.Text -match 'STATUS=WARN' -and $r.Text -match 'BACKUP_LAST_RUN_FAILED') 'watchdog: uma falha recente => exit 2/WARN'

    # 7) SSD ausente (identidade aponta para GUID inexistente).
    $root7 = Join-Path $tmpRoot 'r7\Backups'
    $state7 = Join-Path $tmpRoot 'r7\state'
    New-ValidBundle (Join-Path $root7 $fresh)
    Write-File (Join-Path $state7 'backup-status.jsonl') ((@{ bundle_id = $fresh; status = 'COMPLETO'; exit_code = 0; reason = $null } | ConvertTo-Json -Compress) + "`n")
    Write-File (Join-Path $state7 'identity.json') '{"volume_guid":"00000000-0000-0000-0000-000000000000","root_dir":"GasFlowBackups"}'
    $r = Invoke-Watchdog @('-BackupRoot', $root7, '-StateDir', $state7, '-LogPath', (Join-Path $state7 'w.log'), '-StatePath', (Join-Path $state7 'w.json'), '-IdentityPath', (Join-Path $state7 'identity.json'), '-SkipTaskCheck')
    Assert-True ($r.Exit -eq 2 -and $r.Text -match 'STATUS=WARN' -and $r.Text -match 'SSD_ABSENT') 'watchdog: SSD ausente => exit 2/WARN'

    # 8) Log nao vaza segredo em motivo de falha.
    $root8 = Join-Path $tmpRoot 'r8\Backups'
    $state8 = Join-Path $tmpRoot 'r8\state'
    New-ValidBundle (Join-Path $root8 $fresh)
    $hist8 = @(
        (@{ bundle_id = 'a'; status = 'COMPLETO'; exit_code = 0; reason = $null }),
        (@{ bundle_id = 'b'; status = 'FALHOU'; exit_code = 1; reason = 'falha password=SuperSecret123 token=abc987' })
    ) | ForEach-Object { ($_ | ConvertTo-Json -Compress) }
    Write-File (Join-Path $state8 'backup-status.jsonl') (($hist8 -join "`n") + "`n")
    $log8 = Join-Path $state8 'w.log'
    $r = Invoke-Watchdog @('-BackupRoot', $root8, '-StateDir', $state8, '-LogPath', $log8, '-StatePath', (Join-Path $state8 'w.json'), '-IdentityPath', (Join-Path $state8 'none.json'), '-SkipSsdCheck', '-SkipTaskCheck')
    $logText = if (Test-Path -LiteralPath $log8) { Get-Content -Raw -LiteralPath $log8 } else { '' }
    Assert-True (($logText -notmatch 'SuperSecret123') -and ($logText -notmatch 'abc987') -and ($logText -match '<redacted>')) 'watchdog: log redige segredos'
}
finally {
    Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Output ("RESULT passes={0} failures={1}" -f $script:passes, $script:failures)
if ($script:failures -gt 0) { exit 1 }
exit 0
