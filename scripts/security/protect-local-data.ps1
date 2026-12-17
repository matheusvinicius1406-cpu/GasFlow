<#
.SYNOPSIS
  Restringe ACLs dos bancos SQLite locais com dados pessoais (Windows).

.DESCRIPTION
  Remove a heranca de permissoes dos arquivos/diretorios de dados locais e
  concede acesso total apenas ao usuario atual, SYSTEM e Administrators.
  A operacao e reversivel com -Restore (volta a herdar do diretorio pai).

  NAO move, renomeia nem apaga bancos. Nao altera BitLocker.

  Uso:
    powershell -ExecutionPolicy Bypass -File scripts/security/protect-local-data.ps1
    powershell -ExecutionPolicy Bypass -File scripts/security/protect-local-data.ps1 -Restore
#>
param(
  [switch]$Restore
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

$files = @(
  'backend\gasflow.db',
  'backend\gasflow.db-wal',
  'backend\gasflow.db-shm',
  'whatsapp\data\app.db',
  'whatsapp\data\app.db-wal',
  'whatsapp\data\app.db-shm',
  'whatsapp\data\gasflow_whatsapp.sqlite3',
  'whatsapp\data\gasflow_whatsapp.sqlite3-wal',
  'whatsapp\data\gasflow_whatsapp.sqlite3-shm',
  'desktop\data\app.db'
)
$dirs = @(
  'backend\gasflow.db.backups',
  'whatsapp\data\backups',
  'whatsapp\data\gasflow_whatsapp.sqlite3.backups'
)

$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$systemSid = '*S-1-5-18'
$adminsSid = '*S-1-5-32-544'
$own = "*$sid"

function Apply-Acl([string]$path, [string]$kind) {
  if (-not (Test-Path -LiteralPath $path)) { return }
  if ($Restore) {
    & icacls $path /inheritance:e | Out-Null
    Write-Output "RESTORE $kind $path"
  } else {
    & icacls $path /inheritance:r /grant:r "${own}:(F)" "${systemSid}:(F)" "${adminsSid}:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls falhou para $path" }
    Write-Output "PROTECT $kind $path"
  }
}

foreach ($f in $files) { Apply-Acl (Join-Path $repo $f) 'file' }
foreach ($d in $dirs) {
  $full = Join-Path $repo $d
  if (Test-Path -LiteralPath $full) {
    if (-not $Restore) {
      & icacls $full /inheritance:r /grant:r "${own}:(OI)(CI)(F)" "${systemSid}:(OI)(CI)(F)" "${adminsSid}:(OI)(CI)(F)" /T | Out-Null
      if ($LASTEXITCODE -ne 0) { throw "icacls falhou para $full" }
      Write-Output "PROTECT dir $full"
    } else {
      & icacls $full /inheritance:e /T | Out-Null
      Write-Output "RESTORE dir $full"
    }
  }
}
