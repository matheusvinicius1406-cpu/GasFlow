param(
    [string]$BackupRoot = 'C:\GasFlowBackups\official',
    [string]$StateDir = 'C:\ProgramData\GasFlow',
    [string]$ComposeProject = 'gasflow-home-server',
    [int]$PgTimeoutSeconds = 180,
    [int]$WaTimeoutSeconds = 120,
    [int]$DockerWaitSeconds = 180
)

# GasFlow — backup oficial da stack do Home Server.
#
# - Descobre containers por label do Compose (nao por nome fixo).
# - Gera dump logico PostgreSQL (pg_dump -Fc) + restore-list.
# - Gera snapshot consistente do SQLite do WhatsApp (VACUUM INTO) + quick_check.
# - Inclui baileys_auth e uploads (quando existirem) sem wwebjs_auth/export.
# - Inclui configs nao secretas e o certificado publico da CA do Caddy.
# - Nao inclui .env, chaves privadas, sessoes wwebjs, caches ou segredos.
# - Publica manifest.json, SHA256SUMS, MANIFEST.sha256, STATUS e historico
#   append-only (status.jsonl) em StateDir.
# - Lock atomico, timeout e liberacao do lock em try/finally.
# - -DockerWaitSeconds (default 180): espera limitada por daemon/container
#   saudavel antes de falhar (evita falha transitoria de pos-boot).
#
# Exit: 0 = COMPLETO ou ALREADY_RUNNING; 1 = FALHOU; 2 = preflight invalido.

$ErrorActionPreference = 'Stop'
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Write-TextFile([string]$path, [string]$text) {
    [System.IO.File]::WriteAllText($path, $text, $script:Utf8NoBom)
}

function ConvertTo-JsonCompact($obj) {
    return ($obj | ConvertTo-Json -Depth 8 -Compress)
}

function Quote-WinArg([string]$arg) {
    if ($arg -notmatch '[\s"]') { return $arg }
    $escaped = $arg -replace '(\\*)"', '$1$1\"'
    $escaped = $escaped -replace '(\\+)$', '$1$1'
    return '"' + $escaped + '"'
}

function Invoke-Native {
    param(
        [string]$FilePath,
        [string[]]$Arguments,
        [int]$TimeoutSeconds = 60
    )
    $outFile = Join-Path $env:TEMP ("gf-native-{0}-{1}.out" -f $PID, [guid]::NewGuid().ToString('N'))
    $errFile = $outFile + '.err'
    $argLine = (($Arguments | ForEach-Object { Quote-WinArg ([string]$_) }) -join ' ')
    try {
        $p = Start-Process -FilePath $FilePath -ArgumentList $argLine -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $outFile -RedirectStandardError $errFile
        $null = $p.Handle
        if (-not $p.WaitForExit($TimeoutSeconds * 1000)) {
            try { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } catch { }
            return [pscustomobject]@{ ExitCode = 124; Output = ''; Error = "timeout apos ${TimeoutSeconds}s" }
        }
        $out = if (Test-Path $outFile) { (Get-Content -Raw $outFile -ErrorAction SilentlyContinue) } else { '' }
        $err = if (Test-Path $errFile) { (Get-Content -Raw $errFile -ErrorAction SilentlyContinue) } else { '' }
        return [pscustomobject]@{
            ExitCode = $p.ExitCode
            Output   = if ($null -eq $out) { '' } else { $out.Trim() }
            Error    = if ($null -eq $err) { '' } else { $err.Trim() }
        }
    }
    finally {
        Remove-Item $outFile, $errFile -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-Docker([string[]]$DockerArgs, [int]$TimeoutSeconds = 60) {
    return Invoke-Native -FilePath 'docker' -Arguments $DockerArgs -TimeoutSeconds $TimeoutSeconds
}

function Get-DockerContainer([string]$service) {
    $r = Invoke-Docker @('ps', '-q',
        '--filter', "label=com.docker.compose.project=$ComposeProject",
        '--filter', "label=com.docker.compose.service=$service") 30
    if ($r.ExitCode -ne 0) { throw "docker ps falhou para o servico $service" }
    $id = @($r.Output -split "`r?`n" | Where-Object { $_.Trim() -ne '' }) | Select-Object -First 1
    if (-not $id) { throw "container do servico $service nao encontrado no projeto $ComposeProject" }
    $nameRes = Invoke-Docker @('inspect', '--format', '{{.Name}}', $id) 30
    $healthRes = Invoke-Docker @('inspect', '--format', '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}', $id) 30
    $imageRes = Invoke-Docker @('inspect', '--format', '{{.Image}}', $id) 30
    if ($nameRes.ExitCode -ne 0 -or $healthRes.ExitCode -ne 0 -or $imageRes.ExitCode -ne 0) {
        throw "nao foi possivel inspecionar o container $service"
    }
    $name = $nameRes.Output.TrimStart('/')
    $health = $healthRes.Output.Trim()
    if ($health -ne 'healthy' -and $health -ne 'running') {
        throw "container $name nao esta saudavel ($health)"
    }
    return [pscustomobject]@{
        Id       = $id
        Name     = $name
        Health   = $health
        ImageId  = $imageRes.Output.Trim()
        Service  = $service
        Project  = $ComposeProject
    }
}

function Wait-DockerContainer([string]$service, [int]$TimeoutSeconds) {
    # Aguarda o daemon/containers ficarem prontos (ex.: inicio de sessao/pos-boot).
    # Com TimeoutSeconds=0 faz uma unica tentativa. Falha real continua com exit 1.
    $deadline = (Get-Date).AddSeconds([Math]::Max(0, $TimeoutSeconds))
    while ($true) {
        try {
            return Get-DockerContainer $service
        }
        catch {
            $lastError = $_.Exception.Message
            if ((Get-Date) -ge $deadline) { throw $lastError }
            Start-Sleep -Seconds 5
        }
    }
}

function Get-ContainerEnv([string]$name) {
    $r = Invoke-Docker @('inspect', '--format', '{{range .Config.Env}}{{println .}}{{end}}', $name) 30
    if ($r.ExitCode -ne 0) { throw "nao foi possivel ler as variaveis do container $name" }
    $map = @{}
    foreach ($line in ($r.Output -split "`r?`n")) {
        $idx = $line.IndexOf('=')
        if ($idx -gt 0) {
            $map[$line.Substring(0, $idx)] = $line.Substring($idx + 1)
        }
    }
    return $map
}

function Get-GitCommit {
    try {
        $r = Invoke-Native -FilePath 'git' -Arguments @('rev-parse', 'HEAD') -TimeoutSeconds 15
        if ($r.ExitCode -eq 0 -and $r.Output -match '^[0-9a-f]{40}$') { return $r.Output.Trim() }
    } catch { }
    return 'unknown'
}

function Add-RunHistory([string]$stateDir, $entry) {
    New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
    $line = (ConvertTo-JsonCompact $entry) + "`n"
    [System.IO.File]::AppendAllText((Join-Path $stateDir 'backup-status.jsonl'), $line, $script:Utf8NoBom)
}

# ---------------------------------------------------------------------------
# Lock atomico
# ---------------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$lockPath = Join-Path $StateDir 'backup-official.lock'
if (Test-Path $lockPath) {
    $lockPidText = (Get-Content $lockPath -ErrorAction SilentlyContinue | Select-Object -First 1)
    $lockPid = 0
    if ($lockPidText -match '^\d+$') { $lockPid = [int]$lockPidText }
    if ($lockPid -gt 0 -and $lockPid -ne $PID -and (Get-Process -Id $lockPid -ErrorAction SilentlyContinue)) {
        Write-Output 'BACKUP_STATE=ALREADY_RUNNING'
        exit 0
    }
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
}
try {
    $fs = [System.IO.File]::Open($lockPath, 'CreateNew', 'Write', 'None')
    $bytes = $script:Utf8NoBom.GetBytes([string]$PID)
    $fs.Write($bytes, 0, $bytes.Length)
    $fs.Close()
} catch {
    Write-Output 'BACKUP_STATE=ALREADY_RUNNING'
    exit 0
}

$startedAt = (Get-Date).ToString('o')
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$target = Join-Path $BackupRoot $stamp
$status = 'FALHOU'
$failReason = $null
$lockHeld = $true
$containers = @()
$tmpInContainer = @()
$exitCode = 1

try {
    if (-not (Test-Path $BackupRoot)) { New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null }
    if (Test-Path $target) { throw "diretorio de bundle ja existe: $target" }
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    foreach ($sub in @('postgres', 'whatsapp', 'config', 'caddy')) {
        New-Item -ItemType Directory -Force -Path (Join-Path $target $sub) | Out-Null
    }

    # Preflight: docker + containers saudaveis (com espera limitada).
    $pg = Wait-DockerContainer 'postgres' $DockerWaitSeconds
    $wa = Wait-DockerContainer 'whatsapp' $DockerWaitSeconds
    $containers = @($pg, $wa)

    $pgEnv = Get-ContainerEnv $pg.Name
    $pgDb = $pgEnv['POSTGRES_DB']
    $pgUser = $pgEnv['POSTGRES_USER']
    if (-not $pgDb -or -not $pgUser) { throw 'POSTGRES_DB/POSTGRES_USER ausentes no container postgres' }

    $pgVersionRes = Invoke-Docker @('exec', $pg.Name, 'psql', '-U', $pgUser, '-d', $pgDb, '-Atc', 'select version();') 30
    if ($pgVersionRes.ExitCode -ne 0 -or -not $pgVersionRes.Output) { throw 'consulta de versao do PostgreSQL falhou' }
    $pgVersion = ($pgVersionRes.Output -split "`r?`n")[0].Trim()

    $alembicRes = Invoke-Docker @('exec', $pg.Name, 'psql', '-U', $pgUser, '-d', $pgDb, '-Atc', 'select version_num from alembic_version;') 30
    if ($alembicRes.ExitCode -ne 0) { throw 'consulta de alembic_version falhou' }
    $alembic = ($alembicRes.Output -split "`r?`n" | Where-Object { $_.Trim() -ne '' } | Select-Object -First 1)
    if (-not $alembic) { $alembic = 'unknown'; }

    # PostgreSQL: dump logico + restore-list.
    $dumpContainerPath = "/tmp/gasflow-$stamp.dump"
    $tmpInContainer += , @($pg.Name, $dumpContainerPath)
    $dump = Invoke-Docker @('exec', $pg.Name, 'pg_dump', '-Fc', '-Z', '9', '-d', $pgDb, '-U', $pgUser, '-f', $dumpContainerPath) $PgTimeoutSeconds
    if ($dump.ExitCode -ne 0) { throw "pg_dump falhou (exit $($dump.ExitCode))" }

    $cpDump = Invoke-Docker @('cp', "$($pg.Name):$dumpContainerPath", (Join-Path $target 'postgres\postgres.dump')) 120
    if ($cpDump.ExitCode -ne 0) { throw 'copia do dump PostgreSQL falhou' }

    $toc = Invoke-Docker @('exec', $pg.Name, 'pg_restore', '--list', $dumpContainerPath) 60
    if ($toc.ExitCode -ne 0 -or -not $toc.Output) { throw 'pg_restore --list falhou' }
    Write-TextFile (Join-Path $target 'postgres\postgres.restore-list.txt') ($toc.Output + "`n")

    # WhatsApp: snapshot consistente do SQLite (VACUUM INTO) + quick_check.
    $waEnv = Get-ContainerEnv $wa.Name
    $dataDir = $waEnv['DATA_DIR']
    if (-not $dataDir) { $dataDir = '/app/data' }
    $snapContainerPath = "/tmp/gasflow-app-$stamp.db"
    $tmpInContainer += , @($wa.Name, $snapContainerPath)
    $srcDb = "$dataDir/app.db"
    $checkDb = Invoke-Docker @('exec', $wa.Name, 'sh', '-c', "test -f '$srcDb' && echo OK") 30
    if ($checkDb.ExitCode -ne 0) { throw "app.db do WhatsApp nao encontrado em $srcDb" }

    $vacuumScript = 'const {DatabaseSync}=require("node:sqlite");const db=new DatabaseSync(process.argv[1]);db.exec("VACUUM INTO ''"+process.argv[2]+"''");db.close();'
    $vacuum = Invoke-Docker @('exec', $wa.Name, 'node', '-e', $vacuumScript, $srcDb, $snapContainerPath) $WaTimeoutSeconds
    if ($vacuum.ExitCode -ne 0) { throw "VACUUM INTO do WhatsApp falhou (exit $($vacuum.ExitCode))" }

    $qcheckScript = 'const {DatabaseSync}=require("node:sqlite");const db=new DatabaseSync(process.argv[1]);console.log(db.prepare("PRAGMA quick_check").all().map(r=>Object.values(r)[0]).join(","));db.close();'
    $qcheck = Invoke-Docker @('exec', $wa.Name, 'node', '-e', $qcheckScript, $snapContainerPath) 60
    if ($qcheck.ExitCode -ne 0) { throw 'PRAGMA quick_check falhou' }
    $quickCheck = ($qcheck.Output -split "`r?`n" | Where-Object { $_.Trim() -ne '' } | Select-Object -First 1).Trim()
    if ($quickCheck -ne 'ok') { throw "PRAGMA quick_check retornou '$quickCheck'" }
    Write-TextFile (Join-Path $target 'whatsapp\quick_check.txt') ($quickCheck + "`n")

    $cpSnap = Invoke-Docker @('cp', "$($wa.Name):$snapContainerPath", (Join-Path $target 'whatsapp\app.db')) 120
    if ($cpSnap.ExitCode -ne 0) { throw 'copia do snapshot SQLite falhou' }

    # Sessao Baileys + uploads, somente se existirem; nunca wwebjs_auth/export.
    $dirs = @()
    foreach ($d in @('baileys_auth', 'uploads')) {
        $exists = Invoke-Docker @('exec', $wa.Name, 'sh', '-c', "test -d '/app/$d' && echo YES") 30
        if ($exists.ExitCode -eq 0 -and $exists.Output.Trim() -eq 'YES') { $dirs += $d }
    }
    $waTarFiles = @()
    if ($dirs.Count -gt 0) {
        $tarContainerPath = "/tmp/gasflow-wa-$stamp.tgz"
        $tmpInContainer += , @($wa.Name, $tarContainerPath)
        $tarArgs = @('exec', $wa.Name, 'tar', '-C', '/app', '-czf', $tarContainerPath) + $dirs
        $tar = Invoke-Docker $tarArgs $WaTimeoutSeconds
        if ($tar.ExitCode -ne 0) { throw 'empacotamento da sessao/uploads do WhatsApp falhou' }
        $cpTar = Invoke-Docker @('cp', "$($wa.Name):$tarContainerPath", (Join-Path $target 'whatsapp\session-and-uploads.tgz')) 120
        if ($cpTar.ExitCode -ne 0) { throw 'copia do tar do WhatsApp falhou' }
        $waTarFiles = @('whatsapp/session-and-uploads.tgz')
    }

    # Configuracoes nao secretas.
    $repoRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
    $configFiles = @()
    foreach ($rel in @('docker-compose.prod.yml', 'docker-compose.homeserver.yml', 'docker-compose.home-server.yml', 'deploy/home-server/Caddyfile')) {
        $src = Join-Path $repoRoot $rel
        if (Test-Path -LiteralPath $src) {
            $leaf = Split-Path $src -Leaf
            Copy-Item -LiteralPath $src -Destination (Join-Path $target "config\$leaf") -Force
            $configFiles += "config/$leaf"
        }
    }
    if ($configFiles.Count -eq 0) { throw 'nenhum arquivo de configuracao encontrado no repositorio' }

    # Certificado publico da CA interna do Caddy (sem chave privada).
    $caddyId = $null
    $caddyRes = Invoke-Docker @('ps', '-q',
        '--filter', "label=com.docker.compose.project=$ComposeProject",
        '--filter', 'label=com.docker.compose.service=caddy') 30
    $caddyCaIncluded = $false
    if ($caddyRes.ExitCode -eq 0) {
        $caddyId = @($caddyRes.Output -split "`r?`n" | Where-Object { $_.Trim() -ne '' }) | Select-Object -First 1
        if ($caddyId) {
            $caddyNameRes = Invoke-Docker @('inspect', '--format', '{{.Name}}', $caddyId) 30
            if ($caddyNameRes.ExitCode -eq 0) {
                $caddyName = $caddyNameRes.Output.TrimStart('/')
                $caRes = Invoke-Docker @('cp', "${caddyName}:/data/caddy/pki/authorities/local/root.crt", (Join-Path $target 'caddy\root-ca.crt')) 30
                if ($caRes.ExitCode -eq 0 -and (Test-Path (Join-Path $target 'caddy\root-ca.crt'))) {
                    $caddyCaIncluded = $true
                }
            }
        }
    }

    # Inventario de arquivos, hashes e manifesto.
    $fileEntries = @()
    $allFiles = @(Get-ChildItem -Path $target -Recurse -File | Sort-Object FullName)
    foreach ($f in $allFiles) {
        $rel = $f.FullName.Substring($target.Length + 1).Replace('\', '/')
        $hash = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        $fileEntries += [ordered]@{
            path   = $rel
            bytes  = [int64]$f.Length
            sha256 = $hash
        }
    }

    $finishedAt = (Get-Date).ToString('o')
    $manifest = [ordered]@{
        schema             = 'gasflow-official-backup/v2'
        bundle_id          = $stamp
        host               = $env:COMPUTERNAME
        git_commit         = (Get-GitCommit)
        started_at         = $startedAt
        finished_at        = $finishedAt
        postgres           = [ordered]@{
            server_version = $pgVersion
            database       = $pgDb
            user           = $pgUser
            alembic        = $alembic
            container      = $pg.Name
            image_id       = $pg.ImageId
            format         = 'pg_dump -Fc -Z 9'
            restore_list   = 'postgres/postgres.restore-list.txt'
        }
        whatsapp           = [ordered]@{
            container     = $wa.Name
            image_id      = $wa.ImageId
            engine        = 'baileys'
            snapshot      = 'whatsapp/app.db (VACUUM INTO)'
            quick_check   = $quickCheck
            session_tar   = if ($waTarFiles.Count -gt 0) { 'whatsapp/session-and-uploads.tgz' } else { $null }
            baileys_empty = $null
        }
        caddy_public_ca    = if ($caddyCaIncluded) { 'caddy/root-ca.crt' } else { $null }
        config_files       = $configFiles
        files              = $fileEntries
        exclusions         = @(
            'whatsapp/wwebjs_auth (legado descontinuado)',
            'whatsapp/export (relatorios com PII; nao e estado operacional)',
            'node_modules, caches e temporarios',
            '.env* e segredos (incluidos apenas se cifrados em artefato separado)',
            'chaves privadas da CA do Caddy (tratadas como segredo)',
            'Redis (cache descartavel)'
        )
        encryption         = [ordered]@{ enabled = $false; mode = 'none' }
        status             = 'COMPLETO'
    }

    $baileysEmpty = $true
    if ($dirs -contains 'baileys_auth') {
        $cnt = Invoke-Docker @('exec', $wa.Name, 'sh', '-c', 'find /app/baileys_auth -mindepth 1 -maxdepth 1 | head -n 1') 30
        if ($cnt.ExitCode -eq 0 -and $cnt.Output.Trim() -ne '') { $baileysEmpty = $false }
    }
    $manifest.whatsapp.baileys_empty = $baileysEmpty

    $manifestPath = Join-Path $target 'manifest.json'
    Write-TextFile $manifestPath (($manifest | ConvertTo-Json -Depth 8) + "`n")

    $sumLines = @()
    foreach ($f in @(Get-ChildItem -Path $target -Recurse -File | Sort-Object FullName)) {
        $rel = $f.FullName.Substring($target.Length + 1).Replace('\', '/')
        if ($rel -eq 'SHA256SUMS' -or $rel -eq 'MANIFEST.sha256' -or $rel -eq 'STATUS') { continue }
        $hash = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        $sumLines += ("{0}  {1}" -f $hash, $rel)
    }
    Write-TextFile (Join-Path $target 'SHA256SUMS') (($sumLines -join "`n") + "`n")
    $manifestHash = (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-TextFile (Join-Path $target 'MANIFEST.sha256') ("{0}  manifest.json`n" -f $manifestHash)

    $status = 'COMPLETO'
    Write-TextFile (Join-Path $target 'STATUS') "COMPLETO`n"
    $exitCode = 0
}
catch {
    $failReason = $_.Exception.Message
    if (Test-Path $target) {
        Write-TextFile (Join-Path $target 'STATUS') ("FALHOU`n{0}`n" -f $failReason)
    }
    $exitCode = 1
}
finally {
    ## Remove temporarios criados por esta execucao dentro dos containers.
    foreach ($item in $tmpInContainer) {
        try {
            Invoke-Docker @('exec', $item[0], 'rm', '-f', $item[1]) 20 | Out-Null
        } catch { }
    }
    if ($lockHeld) {
        Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    }
    $finishedAt = (Get-Date).ToString('o')
    $history = [ordered]@{
        bundle_id   = $stamp
        status      = $status
        exit_code   = $exitCode
        started_at  = $startedAt
        finished_at = $finishedAt
        local_path  = $target
        reason      = $failReason
        encryption  = 'none'
    }
    try { Add-RunHistory $StateDir $history } catch { }
    if ($status -eq 'COMPLETO') {
        Write-Output "BACKUP=$target"
        Write-Output 'BACKUP_STATE=COMPLETO'
        Write-Output 'LOCAL=OK'
    }
    else {
        Write-Output "BACKUP_STATE=FALHOU"
        Write-Output "DETAIL=$failReason"
    }
}
exit $exitCode
