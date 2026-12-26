param(
    [string]$RepoRoot = (Split-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) -Parent),
    [string]$RealIdentityPath = 'C:\ProgramData\GasFlow\backup-ssd.identity.json'
)

# Testes dos scripts oficiais de backup/sync do Home Server (PowerShell 5.1).
# Nao toca em containers, no SSD nem nos backups reais; usa diretorios temp.

$ErrorActionPreference = 'Stop'
$scripts = Join-Path $RepoRoot 'deploy\home-server'
$verify = Join-Path $scripts 'verify-official-backup.ps1'
$sync = Join-Path $scripts 'sync-official-ssd.ps1'
$backup = Join-Path $scripts 'backup-official.ps1'
$tmpRoot = Join-Path $env:TEMP ("gf-backup-test-" + [guid]::NewGuid().ToString('N'))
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

function New-ValidBundle([string]$dir, [string]$status = 'COMPLETO') {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Write-File (Join-Path $dir 'postgres\postgres.dump') 'PGDUMP-TEST'
    Write-File (Join-Path $dir 'postgres\postgres.restore-list.txt') 'TOC'
    Write-File (Join-Path $dir 'whatsapp\app.db') 'SQLITE-TEST'
    Write-File (Join-Path $dir 'whatsapp\quick_check.txt') "ok`n"
    $manifest = [ordered]@{ schema = 'gasflow-official-backup/v2'; bundle_id = (Split-Path $dir -Leaf); encryption = [ordered]@{ enabled = $false; mode = 'none' }; status = $status }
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
    Write-File (Join-Path $dir 'STATUS') ($status + "`n")
}

function Invoke-Script([string]$path, [string[]]$arguments) {
    $argLine = ($arguments | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $path $arguments 2>&1
    return [pscustomobject]@{ Exit = $LASTEXITCODE; Text = (($out | Out-String).Trim()) }
}

try {
    # --- verify-official-backup.ps1 ---
    $root = Join-Path $tmpRoot 'verify-root'
    New-ValidBundle (Join-Path $root '20261225-120000')
    $r = Invoke-Script $verify @('-BackupRoot', $root)
    Assert-True ($r.Exit -eq 0 -and $r.Text -match 'STATUS=OK') 'verify: bundle v2 valido => exit 0/OK'

    $r = Invoke-Script $verify @('-BackupRoot', $root, '-MaxAgeHours', '0')
    Assert-True ($r.Exit -eq 2 -and $r.Text -match 'STATUS=STALE') 'verify: bundle antigo => exit 2/STALE'

    New-Item -ItemType Directory -Force -Path (Join-Path $root '20261225-130000') | Out-Null
    $r = Invoke-Script $verify @('-BackupRoot', $root)
    Assert-True ($r.Exit -eq 2 -and $r.Text -match 'DEGRADED_NEWER_INCOMPLETE') 'verify: bundle mais novo incompleto => exit 2/DEGRADED'

    Remove-Item -LiteralPath (Join-Path $root '20261225-130000') -Recurse -Force
    Add-Content -LiteralPath (Join-Path $root '20261225-120000\postgres\postgres.dump') -Value 'TAMPER'
    $r = Invoke-Script $verify @('-BackupRoot', $root)
    Assert-True ($r.Exit -eq 1 -and $r.Text -match 'STATUS=INVALID') 'verify: hash divergente => exit 1/INVALID'

    # --- sync-official-ssd.ps1 ---
    $emptySource = Join-Path $tmpRoot 'empty-source'
    New-Item -ItemType Directory -Force -Path $emptySource | Out-Null
    $state = Join-Path $tmpRoot 'state'
    New-Item -ItemType Directory -Force -Path $state | Out-Null

    $r = Invoke-Script $sync @('-IdentityPath', (Join-Path $tmpRoot 'missing.json'), '-SourceRoot', $emptySource, '-StateDir', $state)
    Assert-True ($r.Exit -eq 2 -and $r.Text -match 'SSD_STATE=IDENTITY_MISSING') 'sync: identidade ausente => exit 2'

    $bogus = Join-Path $tmpRoot 'bogus-identity.json'
    Write-File $bogus '{"serial":"000","volume_guid":"00000000-0000-0000-0000-000000000000","label":"X","filesystem":"NTFS","root_dir":"GasFlowBackups","marker":".gasflow-ssd-id"}'
    $r = Invoke-Script $sync @('-IdentityPath', $bogus, '-SourceRoot', $emptySource, '-StateDir', $state)
    Assert-True ($r.Exit -eq 4 -and $r.Text -match 'SSD_STATE=ABSENT') 'sync: volume ausente => exit 4/ABSENT'

    $hasReal = Test-Path -LiteralPath $RealIdentityPath
    $realSsdPresent = $false
    if ($hasReal) {
        $real = Get-Content -Raw -LiteralPath $RealIdentityPath | ConvertFrom-Json
        # Testes que dependem do SSD fisico so rodam quando o volume real esta montado.
        $realSsdPresent = @(Get-Volume -ErrorAction SilentlyContinue | Where-Object {
            $_.DriveLetter -and $_.UniqueId -and ($_.UniqueId -match [regex]::Escape($real.volume_guid))
        }).Count -gt 0
    }
    if ($hasReal -and $realSsdPresent) {
        $real = Get-Content -Raw -LiteralPath $RealIdentityPath | ConvertFrom-Json
        $wrongSerial = Join-Path $tmpRoot 'wrong-serial.json'
        $obj = [ordered]@{
            serial = 'SERIAL-DIVERGENTE'; volume_guid = $real.volume_guid; label = $real.label
            filesystem = $real.filesystem; root_dir = $real.root_dir; marker = $real.marker
        }
        Write-File $wrongSerial ($obj | ConvertTo-Json)
        $r = Invoke-Script $sync @('-IdentityPath', $wrongSerial, '-SourceRoot', $emptySource, '-StateDir', $state)
        Assert-True ($r.Exit -eq 3 -and $r.Text -match 'SSD_STATE=INCOMPATIBLE') 'sync: serial divergente => exit 3/INCOMPATIBLE'

        $unencSource = Join-Path $tmpRoot 'unenc-source'
        New-ValidBundle (Join-Path $unencSource '20261225-120000')
        $r = Invoke-Script $sync @('-IdentityPath', $RealIdentityPath, '-SourceRoot', $unencSource, '-StateDir', $state)
        Assert-True ($r.Exit -eq 6 -and $r.Text -match 'SSD_STATE=ENCRYPTION_REQUIRED') 'sync: SSD sem BitLocker + bundle sem cifra => exit 6'

        $r = Invoke-Script $sync @('-IdentityPath', $RealIdentityPath, '-SourceRoot', $emptySource, '-StateDir', $state)
        Assert-True ($r.Exit -eq 0 -and $r.Text -match 'SSD_STATE=UP_TO_DATE') 'sync: nada novo => UP_TO_DATE exit 0'
    }
    elseif ($hasReal) {
        Write-Output 'SKIP sync: SSD real (identidade valida) nao esta montado neste momento'
    }
    else {
        Write-Output 'SKIP sync: identidade real ausente neste host'
    }

    # --- backup-official.ps1: lock ativo, lock orfao e falha ---
    $lockState = Join-Path $tmpRoot 'lock-state'
    New-Item -ItemType Directory -Force -Path $lockState | Out-Null
    Write-File (Join-Path $lockState 'backup-official.lock') ([string]$PID)
    $bkRoot = Join-Path $tmpRoot 'bk-root'
    $r = Invoke-Script $backup @('-BackupRoot', $bkRoot, '-StateDir', $lockState)
    Assert-True ($r.Exit -eq 0 -and $r.Text -match 'BACKUP_STATE=ALREADY_RUNNING') 'backup: lock ativo => ALREADY_RUNNING exit 0'

    $deadState = Join-Path $tmpRoot 'dead-state'
    New-Item -ItemType Directory -Force -Path $deadState | Out-Null
    Write-File (Join-Path $deadState 'backup-official.lock') '999999'
    $failRoot = Join-Path $tmpRoot 'fail-root'
    $r = Invoke-Script $backup @('-BackupRoot', $failRoot, '-StateDir', $deadState, '-ComposeProject', 'projeto-inexistente-teste', '-DockerWaitSeconds', '0')
    $statusFile = Get-ChildItem -LiteralPath $failRoot -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
    $statusText = if ($statusFile) { (Get-Content -Raw -LiteralPath (Join-Path $statusFile.FullName 'STATUS') -ErrorAction SilentlyContinue) } else { '' }
    $lockGone = -not (Test-Path -LiteralPath (Join-Path $deadState 'backup-official.lock'))
    Assert-True ($r.Exit -eq 1 -and $r.Text -match 'BACKUP_STATE=FALHOU' -and $statusText -match '^FALHOU' -and $lockGone) 'backup: lock orfao removido + falha registrada + STATUS=FALHOU'
    $historyOk = Test-Path -LiteralPath (Join-Path $deadState 'backup-status.jsonl')
    Assert-True $historyOk 'backup: historico append-only gravado'
}
finally {
    Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Output ("RESULT passes={0} failures={1}" -f $script:passes, $script:failures)
if ($script:failures -gt 0) { exit 1 }
exit 0
