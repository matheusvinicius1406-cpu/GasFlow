param(
    [string]$IdentityPath = 'C:\ProgramData\GasFlow\backup-ssd.identity.json',
    [string]$SourceRoot = 'C:\GasFlowBackups\official',
    [string]$DestinationSubdir = 'GasFlowBackups\official',
    [string]$StateDir = 'C:\ProgramData\GasFlow'
)

# GasFlow — replica dos bundles oficiais no SSD externo.
#
# - Identifica o disco por serial fisico + GUID do volume + rotulo + filesystem
#   (arquivo de identidade host-only; nunca cria identidade automaticamente).
# - SSD ausente / identidade divergente / espaco insuficiente => exit NAO ZERO.
# - Se o SSD nao estiver cifrado (BitLocker) e o bundle nao for cifrado
#   (manifest.encryption.enabled != true), recusa copiar dados sensiveis.
# - Copia apenas bundles STATUS=COMPLETO, para diretorio temporario, verifica
#   SHA-256 no destino e renomeia. Nunca apaga, move ou sobrescreve destino.
#
# Exit: 0 = SYNC_COMPLETED ou UP_TO_DATE; 2 = erro/identidade ausente;
#       3 = DEVICE_INCOMPATIBLE; 4 = SSD_ABSENT; 5 = SPACE_INSUFFICIENT;
#       6 = ENCRYPTION_REQUIRED.

$ErrorActionPreference = 'Stop'
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Write-State([string]$state) { Write-Output ("SSD_STATE={0}" -f $state) }

function Get-FileSha256([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Test-BundleIntegrity([string]$dir) {
    $statusPath = Join-Path $dir 'STATUS'
    if (-not (Test-Path -LiteralPath $statusPath)) { return $false }
    $status = (Get-Content -Raw -LiteralPath $statusPath).Trim()
    if ($status -ne 'COMPLETO') { return $false }
    $sumsPath = Join-Path $dir 'SHA256SUMS'
    $manifestHashPath = Join-Path $dir 'MANIFEST.sha256'
    $manifestPath = Join-Path $dir 'manifest.json'
    if (-not (Test-Path -LiteralPath $sumsPath)) { return $false }
    if (-not (Test-Path -LiteralPath $manifestPath)) { return $false }
    if (-not (Test-Path -LiteralPath $manifestHashPath)) { return $false }
    $expectedManifest = ((Get-Content -Raw -LiteralPath $manifestHashPath).Trim() -split '\s+')[0].ToLowerInvariant()
    if ((Get-FileSha256 $manifestPath) -ne $expectedManifest) { return $false }
    $count = 0
    foreach ($line in Get-Content -LiteralPath $sumsPath) {
        if ($line -match '^([A-Fa-f0-9]{64})\s+(.+)$') {
            $expected = $Matches[1].ToLowerInvariant()
            $rel = $Matches[2].Trim().Replace('/', '\')
            $file = Join-Path $dir $rel
            if (-not (Test-Path -LiteralPath $file)) { return $false }
            if ((Get-FileSha256 $file) -ne $expected) { return $false }
            $count++
        }
    }
    return ($count -ge 4)
}

function Get-SsdTarget {
    param($identity)
    $volumes = @(Get-Volume | Where-Object { $_.DriveLetter -and $_.UniqueId })
    $match = $null
    foreach ($v in $volumes) {
        if ($v.UniqueId -match [regex]::Escape($identity.volume_guid)) { $match = $v; break }
    }
    if ($null -eq $match) { return [pscustomobject]@{ State = 'ABSENT' } }

    $part = Get-Partition -DriveLetter $match.DriveLetter -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $part) { return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'particao nao encontrada' } }
    $disk = Get-Disk -Number $part.DiskNumber -ErrorAction SilentlyContinue
    if ($null -eq $disk) { return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'disco fisico nao encontrado' } }

    $serial = ([string]$disk.SerialNumber).Trim()
    if ($serial -ne [string]$identity.serial) {
        return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'serial fisico divergente' }
    }
    if ($disk.IsSystem -or $disk.IsBoot) {
        return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'disco de sistema/boot' }
    }
    if ($match.FileSystem -ne $identity.filesystem) {
        return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'filesystem divergente' }
    }
    if ($match.FileSystemLabel -ne $identity.label) {
        return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'rotulo do volume divergente' }
    }
    if ($match.HealthStatus -ne 'Healthy') {
        return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'volume nao saudavel' }
    }
    $root = ("{0}:\{1}" -f $match.DriveLetter, $identity.root_dir)
    if (-not (Test-Path -LiteralPath $root)) {
        return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'diretorio raiz de backup ausente no SSD' }
    }
    $markerPath = Join-Path ("{0}:\" -f $match.DriveLetter) $identity.marker
    $localIdPath = Join-Path $StateDir 'ssd-id'
    if (-not (Test-Path -LiteralPath $markerPath)) {
        return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'marcador .gasflow-ssd-id ausente' }
    }
    if (Test-Path -LiteralPath $localIdPath) {
        $remoteId = (Get-Content -Raw -LiteralPath $markerPath).Trim()
        $localId = (Get-Content -Raw -LiteralPath $localIdPath).Trim()
        if ($remoteId -ne $localId) {
            return [pscustomobject]@{ State = 'INCOMPATIBLE'; Reason = 'marcador .gasflow-ssd-id divergente' }
        }
    }
    return [pscustomobject]@{
        State        = 'OK'
        DriveLetter  = $match.DriveLetter
        Destination  = Join-Path $root $DestinationSubdir
        FreeBytes    = [int64]$match.SizeRemaining
        Volume       = $match
        Disk         = $disk
    }
}

function Get-BitLockerProtected([string]$driveLetter) {
    try {
        $bl = Get-BitLockerVolume -MountPoint ("{0}:" -f $driveLetter) -ErrorAction Stop
        return ($bl.ProtectionStatus -eq 'On')
    }
    catch {
        return $false
    }
}

# ---------------------------------------------------------------------------
# Lock
# ---------------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$lockPath = Join-Path $StateDir 'sync-official-ssd.lock'
if (Test-Path -LiteralPath $lockPath) {
    $lockPidText = (Get-Content -LiteralPath $lockPath -ErrorAction SilentlyContinue | Select-Object -First 1)
    $lockPid = 0
    if ($lockPidText -match '^\d+$') { $lockPid = [int]$lockPidText }
    if ($lockPid -gt 0 -and $lockPid -ne $PID -and (Get-Process -Id $lockPid -ErrorAction SilentlyContinue)) {
        Write-State 'ALREADY_RUNNING'
        exit 0
    }
    Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
}
try {
    $fs = [System.IO.File]::Open($lockPath, 'CreateNew', 'Write', 'None')
    $bytes = $script:Utf8NoBom.GetBytes([string]$PID)
    $fs.Write($bytes, 0, $bytes.Length)
    $fs.Close()
}
catch {
    Write-State 'ALREADY_RUNNING'
    exit 0
}
$exitCode = 2
try {
    if (-not (Test-Path -LiteralPath $IdentityPath)) {
        Write-State 'IDENTITY_MISSING'
        Write-Output "IDENTITY_PATH=$IdentityPath"
        $exitCode = 2
        exit $exitCode
    }
    $identity = Get-Content -Raw -LiteralPath $IdentityPath | ConvertFrom-Json
    if (-not $identity.serial -or -not $identity.volume_guid) {
        Write-State 'IDENTITY_INVALID'
        $exitCode = 2
        exit $exitCode
    }

    $target = Get-SsdTarget -identity $identity
    if ($target.State -ne 'OK') {
        Write-State $target.State
        if ($target.PSObject.Properties['Reason'] -and $target.Reason) { Write-Output ("DETAIL={0}" -f $target.Reason) }
        if ($target.State -eq 'ABSENT') { $exitCode = 4 } else { $exitCode = 3 }
        exit $exitCode
    }
    $destinationRoot = $target.Destination
    Write-Output ("SSD_IDENTITY=OK serial={0} volume={1} drive={2}:" -f $identity.serial, $identity.volume_guid, $target.DriveLetter)

    if (-not (Test-Path -LiteralPath $SourceRoot)) {
        Write-State 'SOURCE_MISSING'
        $exitCode = 2
        exit $exitCode
    }

    # Bundles candidatos: apenas STATUS=COMPLETO com integridade valida.
    $sourceBundles = @(Get-ChildItem -LiteralPath $SourceRoot -Directory | Sort-Object Name)
    $toCopy = @()
    foreach ($b in $sourceBundles) {
        if (-not (Test-BundleIntegrity $b.FullName)) { continue }
        $destDir = Join-Path $destinationRoot $b.Name
        if (Test-Path -LiteralPath $destDir) {
            if (Test-BundleIntegrity $destDir) { continue }
            Write-State 'DEST_CONFLICT'
            Write-Output ("DETAIL=bundle existente no SSD difere/incompleto: {0}" -f $b.Name)
            $exitCode = 2
            exit $exitCode
        }
        $toCopy += $b
    }
    if ($toCopy.Count -eq 0) {
        Write-State 'UP_TO_DATE'
        Write-Output 'SSD=OK'
        $exitCode = 0
        exit $exitCode
    }

    $needed = 0
    foreach ($b in $toCopy) {
        $needed += [int64]((Get-ChildItem -LiteralPath $b.FullName -Recurse -File | Measure-Object Length -Sum).Sum)
    }
    if ($needed -gt $target.FreeBytes) {
        Write-State 'SPACE_INSUFFICIENT'
        Write-Output ("NEEDED_BYTES={0} FREE_BYTES={1}" -f $needed, $target.FreeBytes)
        $exitCode = 5
        exit $exitCode
    }

    # Gate de cifragem: sem BitLocker, so copia bundle com encryption.enabled=true.
    $protected = Get-BitLockerProtected $target.DriveLetter
    foreach ($b in $toCopy) {
        $manifest = Get-Content -Raw -LiteralPath (Join-Path $b.FullName 'manifest.json') | ConvertFrom-Json
        $encrypted = ($null -ne $manifest.encryption -and $manifest.encryption.enabled -eq $true)
        if (-not $protected -and -not $encrypted) {
            Write-State 'ENCRYPTION_REQUIRED'
            Write-Output 'DETAIL=volume SSD sem BitLocker e bundle sem cifragem; dados sensiveis nao podem ser copiados em texto claro'
            $exitCode = 6
            exit $exitCode
        }
    }

    New-Item -ItemType Directory -Force -Path $destinationRoot | Out-Null
    $copied = 0
    foreach ($b in $toCopy) {
        $destDir = Join-Path $destinationRoot $b.Name
        $tmpDir = Join-Path $destinationRoot (".tmp-{0}-{1}" -f $b.Name, $PID)
        if (Test-Path -LiteralPath $tmpDir) { Remove-Item -LiteralPath $tmpDir -Recurse -Force }
        Copy-Item -LiteralPath $b.FullName -Destination $tmpDir -Recurse -Force
        if (-not (Test-BundleIntegrity $tmpDir)) {
            Write-State 'COPY_HASH_MISMATCH'
            Write-Output ("DETAIL=falha de hash na copia temporaria do bundle {0}; temporario preservado em {1}" -f $b.Name, $tmpDir)
            $exitCode = 2
            exit $exitCode
        }
        Move-Item -LiteralPath $tmpDir -Destination $destDir
        if (-not (Test-BundleIntegrity $destDir)) {
            Write-State 'COPY_HASH_MISMATCH'
            Write-Output ("DETAIL=hash divergente apos gravar no SSD: {0}" -f $b.Name)
            $exitCode = 2
            exit $exitCode
        }
        Write-Output ("SSD_BUNDLE_VERIFIED={0}" -f $b.Name)
        $copied++
    }

    $history = [ordered]@{
        status     = 'SYNC_COMPLETED'
        copied     = $copied
        finished_at = (Get-Date).ToString('o')
    }
    [System.IO.File]::AppendAllText((Join-Path $StateDir 'ssd-sync-status.jsonl'), (($history | ConvertTo-Json -Compress) + "`n"), $script:Utf8NoBom)
    Write-State 'SYNC_COMPLETED'
    Write-Output 'SSD=OK'
    $exitCode = 0
}
catch {
    Write-State 'SYNC_ERROR'
    Write-Output ("DETAIL={0}" -f $_.Exception.Message)
    $exitCode = 2
}
finally {
    Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
}
exit $exitCode
