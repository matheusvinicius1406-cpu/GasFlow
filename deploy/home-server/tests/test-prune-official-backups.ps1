param(
    [string]$RepoRoot = (Split-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) -Parent)
)

# Testes da retencao conservadora de bundles oficiais (PowerShell 5.1).
# Nao toca em C:\GasFlowBackups nem no SSD; usa diretorios temporarios.

$ErrorActionPreference = 'Stop'
$scripts = Join-Path $RepoRoot 'deploy\home-server'
$prune = Join-Path $scripts 'prune-official-backups.ps1'
$tmpRoot = Join-Path $env:TEMP ("gf-prune-test-" + [guid]::NewGuid().ToString('N'))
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
    $manifest = [ordered]@{ schema = 'gasflow-official-backup/v2'; bundle_id = (Split-Path $dir -Leaf); encryption = [ordered]@{ enabled = $false; mode = 'none' }; status = 'COMPLETO' }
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

function Invoke-Script([string]$path, [string[]]$arguments) {
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $path $arguments 2>&1
    return [pscustomobject]@{ Exit = $LASTEXITCODE; Text = (($out | Out-String).Trim()) }
}

try {
    $root = Join-Path $tmpRoot 'Backups'
    $state = Join-Path $tmpRoot 'state'
    New-Item -ItemType Directory -Force -Path $state | Out-Null
    $ref = '2026-12-26T12:00:00'
    foreach ($n in @('20260101-030000', '20260201-030000', '20260301-030000', '20261201-030000', '20261226-030000')) {
        New-ValidBundle (Join-Path $root $n)
    }
    # Bundle antigo invalido: nunca pode ser apagado automaticamente.
    New-ValidBundle (Join-Path $root '20250101-030000')
    Add-Content -LiteralPath (Join-Path $root '20250101-030000\postgres\postgres.dump') -Value 'TAMPER'
    # Diretorio fora do padrao: nunca e candidato.
    New-Item -ItemType Directory -Force -Path (Join-Path $root 'manual-keep') | Out-Null

    $baseArgs = @('-BackupRoot', $root, '-StateDir', $state, '-ReferenceTime', $ref, '-DailyKeep', '2', '-WeeklyKeep', '2', '-MonthlyKeep', '2')

    $r = Invoke-Script $prune $baseArgs
    $oldExists = (Test-Path -LiteralPath (Join-Path $root '20260101-030000')) -and (Test-Path -LiteralPath (Join-Path $root '20260201-030000'))
    $keepExists = (Test-Path -LiteralPath (Join-Path $root '20261226-030000')) -and (Test-Path -LiteralPath (Join-Path $root '20261201-030000')) -and (Test-Path -LiteralPath (Join-Path $root '20260301-030000'))
    Assert-True ($r.Exit -eq 0 -and $r.Text -match 'DRY_RUN=NO_CHANGES' -and $r.Text -match 'PLAN_PRUNE=20260101-030000' -and $r.Text -match 'PLAN_PRUNE=20260201-030000') 'prune: dry-run lista expirados sem apagar'
    Assert-True ($oldExists -and $keepExists) 'prune: dry-run preserva todos os diretorios'

    $r = Invoke-Script $prune ($baseArgs + @('-Apply'))
    $gone = -not (Test-Path -LiteralPath (Join-Path $root '20260101-030000')) -and -not (Test-Path -LiteralPath (Join-Path $root '20260201-030000'))
    $kept = (Test-Path -LiteralPath (Join-Path $root '20261226-030000')) -and (Test-Path -LiteralPath (Join-Path $root '20261201-030000')) -and (Test-Path -LiteralPath (Join-Path $root '20260301-030000'))
    $invalidKept = Test-Path -LiteralPath (Join-Path $root '20250101-030000')
    $manualKept = Test-Path -LiteralPath (Join-Path $root 'manual-keep')
    Assert-True ($r.Exit -eq 0 -and $gone -and $r.Text -match 'PRUNED=20260101-030000' -and $r.Text -match 'PRUNED=20260201-030000') 'prune: -Apply remove somente expirados verificados'
    Assert-True ($kept -and $invalidKept -and $manualKept -and $r.Text -match 'SKIP_INVALID=20250101-030000') 'prune: mantem recentes, invalido e diretorio fora do padrao'

    # keep=0 nunca apaga o bundle valido mais novo.
    $r = Invoke-Script $prune @('-BackupRoot', $root, '-StateDir', $state, '-ReferenceTime', $ref, '-DailyKeep', '0', '-WeeklyKeep', '0', '-MonthlyKeep', '0', '-Apply')
    $newestKept = Test-Path -LiteralPath (Join-Path $root '20261226-030000')
    Assert-True ($r.Exit -eq 0 -and $newestKept -and $r.Text -match 'PLAN_KEEP=20261226-030000 reason=NEWEST') 'prune: sempre preserva o bundle valido mais novo'

    # Lock de backup oficial vivo impede a retencao.
    $lockState = Join-Path $tmpRoot 'lock-state'
    New-Item -ItemType Directory -Force -Path $lockState | Out-Null
    Write-File (Join-Path $lockState 'backup-official.lock') ([string]$PID)
    $r = Invoke-Script $prune @('-BackupRoot', $root, '-StateDir', $lockState, '-ReferenceTime', $ref, '-DailyKeep', '0', '-WeeklyKeep', '0', '-MonthlyKeep', '0', '-Apply')
    $newestStill = Test-Path -LiteralPath (Join-Path $root '20261226-030000')
    Assert-True ($r.Exit -eq 2 -and $r.Text -match 'STATE=LOCKED' -and $newestStill) 'prune: lock de backup ativo => exit 2 sem apagar'
}
finally {
    Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Output ("RESULT passes={0} failures={1}" -f $script:passes, $script:failures)
if ($script:failures -gt 0) { exit 1 }
exit 0
