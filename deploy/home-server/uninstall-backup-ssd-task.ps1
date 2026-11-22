# =====================================================================
# GasFlow — remove a tarefa agendada do backup no SSD.
#
# Remove APENAS o agendamento e o wrapper gerado. NAO apaga:
#   - nenhum bundle em <SSD>\GasFlow-Backups
#   - alerts.log / alerts.jsonl / LAST_STATUS / logs de execucao
#
# Uso:
#   powershell -ExecutionPolicy Bypass -File uninstall-backup-ssd-task.ps1
#   powershell -ExecutionPolicy Bypass -File uninstall-backup-ssd-task.ps1 -KeepWrapper
# =====================================================================
param(
  [string]$TaskName = 'GasFlow Backup SSD',
  [switch]$KeepWrapper
)

$ErrorActionPreference = 'Stop'

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $task) {
  Write-Host "Nada a fazer: tarefa '$TaskName' nao existe."
} else {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
  Write-Host "OK: tarefa '$TaskName' removida."
}

$wrapper = Join-Path $env:USERPROFILE '.gasflow\backup-state\run-scheduled-backup.sh'
if ((-not $KeepWrapper) -and (Test-Path $wrapper)) {
  Remove-Item -LiteralPath $wrapper -Force
  Write-Host "Wrapper removido: $wrapper"
} elseif (Test-Path $wrapper) {
  Write-Host "Wrapper preservado (-KeepWrapper): $wrapper"
}

Write-Host "Preservados: backups no SSD, logs e arquivos de estado em $env:USERPROFILE\.gasflow\backup-state"
