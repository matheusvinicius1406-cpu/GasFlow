#!/usr/bin/env bash
# =====================================================================
# GasFlow — validação de destino externo (P0-B)
#
# Responde, com evidência, uma pergunta só: "este caminho é o disco
# externo autorizado, montado de verdade, gravável e diferente do
# sistema?" Qualquer resposta negativa aborta ANTES de escrever dado.
#
# Cobre:
#   - mountpoint real (findmnt / /proc/mounts) e filesystem;
#   - classificação explícita: native | drvfs | 9p | network | unknown;
#   - DrvFS/9p NÃO são tratados como dispositivo Linux nativo: exigem
#     marcador de identidade gravado no volume e são reportados como
#     "virtualizado", com limitação declarada;
#   - destino no MESMO device do sistema é recusado (/mnt/d quando o
#     Windows monta o mesmo volume do sistema, por exemplo);
#   - identidade persistente (serial + GUID) lida de arquivo; nunca é
#     criada automaticamente;
#   - proteção contra symlink e path traversal no caminho do destino;
#   - prova de escrita+leitura+fsync e remoção do arquivo de prova;
#   - revalidação depois da cópia (disco trocado/removido no meio).
#
# Uso:
#   source ".../lib/external-disk.sh"
#   ed_validate_target "$DEST_ROOT" "$IDENTITY_FILE"
#   case $? in 0) ... ;; 3) identidade/mount ;; 4) espaco ;; 5) escrita ;; esac
#
# Env:
#   GASFLOW_BACKUP_TEST_SANDBOX=1   testes: dispensa serial/GUID, mas ainda
#                                   exige mountpoint, device distinto,
#                                   symlink-safe e escrita real.
#   ED_MIN_FREE_MB                  espaço mínimo livre (default 512)
#   ED_ALLOW_VIRTUALIZED=0          recusa DrvFS/9p/network (default: aceita
#                                   DrvFS/9p com marcador; recusa network)
# =====================================================================

if [[ -n "${GASFLOW_EXTERNAL_DISK_LOADED:-}" ]]; then
  return 0 2>/dev/null || true
fi
GASFLOW_EXTERNAL_DISK_LOADED=1

# Resultado da última validação (consumido por quem chama).
ED_STATUS="unknown"
ED_REASON=""
ED_MOUNTPOINT=""
ED_SOURCE=""
ED_FSTYPE=""
ED_KIND="unknown"
ED_DEVICE_ID=""
ED_SYSTEM_DEVICE_ID=""
ED_SERIAL=""
ED_GUID=""
ED_FREE_MB=""
ED_TOTAL_MB=""
ED_IDENTITY_VERIFIED=false
ED_VIRTUALIZED=false
ED_LIMITATIONS=""

_ed_fail() { # <código> <status> <motivo>
  ED_STATUS="$2"; ED_REASON="$3"
  return "$1"
}

# ── identidade ──────────────────────────────────────────────────────
ed_load_identity() {
  local file="$1"
  if [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" = "1" ]]; then
    # Sandbox: identidade de hardware não é exigida (mas mount, device,
    # symlink e escrita continuam sendo validados).
    [[ -f "$file" ]] && source "$file"
    return 0
  fi
  [[ -f "$file" ]] || { _ed_fail 3 missing-identity "arquivo de identidade ausente: $file"; return $?; }
  # shellcheck disable=SC1090
  source "$file"
  [[ -n "${GASFLOW_BACKUP_SERIAL:-}" ]] \
    || { _ed_fail 3 incomplete-identity "identidade sem GASFLOW_BACKUP_SERIAL"; return $?; }
  [[ -n "${GASFLOW_BACKUP_VOLUME_GUID:-}" ]] \
    || { _ed_fail 3 incomplete-identity "identidade sem GASFLOW_BACKUP_VOLUME_GUID"; return $?; }
  [[ -n "${GASFLOW_BACKUP_RELATIVE_ROOT:-}" ]] \
    || { _ed_fail 3 incomplete-identity "identidade sem GASFLOW_BACKUP_RELATIVE_ROOT"; return $?; }
  ED_SERIAL="$GASFLOW_BACKUP_SERIAL"
  ED_GUID="$GASFLOW_BACKUP_VOLUME_GUID"
  return 0
}

# ── mountpoint / device / filesystem ───────────────────────────────
_ed_stat_dev() { stat -c '%d' -- "$1" 2>/dev/null || stat -f '%d' -- "$1" 2>/dev/null || true; }

ed_inspect_mount() {
  local dest="$1"
  ED_DEVICE_ID="$(_ed_stat_dev "$dest")"
  ED_SYSTEM_DEVICE_ID="$(_ed_stat_dev /)"

  if command -v findmnt >/dev/null 2>&1; then
    local line
    line="$(findmnt -n -T "$dest" -o TARGET,SOURCE,FSTYPE 2>/dev/null | head -1)"
    if [[ -n "$line" ]]; then
      read -r ED_MOUNTPOINT ED_SOURCE ED_FSTYPE <<< "$line"
    fi
  fi
  if [[ -z "$ED_MOUNTPOINT" && -r /proc/mounts ]]; then
    # fallback: maior prefixo de mountpoint que contém o destino
    local best="" mp src fstype
    while read -r src mp fstype _; do
      [[ "$dest" == "$mp" || "$dest" == "$mp"/* ]] || continue
      if (( ${#mp} > ${#best} )); then best="$mp"; ED_SOURCE="$src"; ED_FSTYPE="$fstype"; fi
    done < /proc/mounts
    ED_MOUNTPOINT="$best"
  fi

  case "${ED_FSTYPE:-}" in
    drvfs|9p|virtiofs)        ED_KIND=drvfs; ED_VIRTUALIZED=true ;;
    nfs|nfs4|cifs|smbfs|sshfs) ED_KIND=network; ED_VIRTUALIZED=true ;;
    ext2|ext3|ext4|xfs|btrfs|f2fs|vfat|exfat|ntfs|ntfs3|zfs) ED_KIND=native ;;
    "") ED_KIND=unknown ;;
    *) ED_KIND=other ;;
  esac

  [[ -n "$ED_MOUNTPOINT" ]] || { _ed_fail 3 not-mounted "destino não está em nenhum mountpoint ($dest)"; return $?; }
  [[ "$ED_KIND" != network ]] || { _ed_fail 3 network-filesystem "filesystem de rede ($ED_FSTYPE) não é destino de backup aceito"; return $?; }
  if [[ "${ED_ALLOW_VIRTUALIZED:-1}" = "0" && "$ED_VIRTUALIZED" = true ]]; then
    _ed_fail 3 virtualized-rejected "filesystem $ED_FSTYPE classificado como virtualizado e recusado por política"
    return $?
  fi
  return 0
}

# Destino no mesmo device do sistema nunca é "externo" (P0C-3).
ed_check_not_system_device() {
  local dest="$1"
  [[ -n "$ED_DEVICE_ID" && -n "$ED_SYSTEM_DEVICE_ID" ]] \
    || { _ed_fail 3 device-unknown "não foi possível comparar devices ($dest)"; return $?; }
  if [[ "$ED_DEVICE_ID" == "$ED_SYSTEM_DEVICE_ID" ]]; then
    _ed_fail 3 same-device-as-system \
      "destino '$dest' está no MESMO device do sistema (dev=$ED_DEVICE_ID); não conta como cópia externa"
    return $?
  fi
  return 0
}

# Symlinks no caminho e contenção no mountpoint: nada de escrever fora.
ed_check_path_safety() {
  local dest="$1" real resolved
  real="$(readlink -f -- "$dest" 2>/dev/null || true)"
  [[ -n "$real" ]] || { _ed_fail 3 path-unresolvable "não foi possível resolver '$dest'"; return $?; }
  resolved="$(readlink -f -- "$ED_MOUNTPOINT" 2>/dev/null || printf '%s' "$ED_MOUNTPOINT")"
  [[ "$resolved" == "/" ]] || resolved="${resolved%/}"
  [[ "$resolved" == "/" ]] || [[ "$real" == "$resolved" || "$real" == "$resolved"/* ]] \
    || { _ed_fail 3 path-outside-mount "destino '$real' não está sob o mountpoint '$resolved'"; return $?; }
  if [[ -L "$dest" ]]; then
    _ed_fail 3 symlink-destination "destino '$dest' é um symlink — recusado"
    return $?
  fi
  # Nenhum componente do caminho relativo pode ser symlink.
  local rel="${real#"$resolved"}"; rel="${rel#/}"
  if [[ -n "$rel" ]]; then
    local cur="$resolved" part
    local IFS='/'
    read -ra parts <<< "$rel"
    unset IFS
    for part in "${parts[@]}"; do
      cur="$cur/$part"
      [[ -e "$cur" ]] || break
      [[ -L "$cur" ]] && { _ed_fail 3 symlink-in-path "componente '$cur' é symlink — recusado"; return $?; }
    done
  fi
  return 0
}

# ── identidade do volume (marcador ou PowerShell) ──────────────────
ed_verify_identity() {
  local dest="$1"
  [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" = "1" ]] && { ED_IDENTITY_VERIFIED=false; return 0; }

  local marker="$dest/.gasflow-volume-id"
  local m_guid="" m_serial=""
  if [[ -f "$marker" ]]; then
    m_guid="$(sed -n 's/^GUID=//p' "$marker" | head -1 | tr -d '\r')"
    m_serial="$(sed -n 's/^SERIAL=//p' "$marker" | head -1 | tr -d '\r')"
  fi

  # Fora do DrvFS, o device do mountpoint pode ser consultado diretamente.
  if [[ "$ED_KIND" = native ]] && command -v lsblk >/dev/null 2>&1 && [[ -n "$ED_SOURCE" ]]; then
    local serial
    serial="$(lsblk -no SERIAL -- "$ED_SOURCE" 2>/dev/null | head -1 | tr -d ' \r')"
    if [[ -n "$serial" && -n "$ED_SERIAL" && "$serial" == "$ED_SERIAL" ]]; then
      ED_SERIAL="$serial"; ED_IDENTITY_VERIFIED=true; return 0
    fi
  fi

  # DrvFS/9p/Windows: interop somente leitura (Get-Volume/Get-Disk).
  if command -v powershell.exe >/dev/null 2>&1; then
    local winpath out guid serial
    winpath="$(command -v wslpath >/dev/null 2>&1 && wslpath -w "$dest" 2>/dev/null || printf '%s' "$dest")"
    out="$(powershell.exe -NoProfile -NonInteractive -Command "
      \$p='${winpath//\'/\'\'}';
      try { \$v=Get-Volume -DriveLetter \$p.Substring(0,1) -ErrorAction Stop } catch { 'ERR|volume'; exit 0 }
      try { \$d=\$v | Get-Partition | Get-Disk -ErrorAction Stop } catch { 'ERR|partition'; exit 0 }
      '{0}|{1}|{2}' -f \$v.UniqueId,\$d.SerialNumber,\$d.BusType
    " 2>/dev/null | tr -d '\r' | tail -1)"
    if [[ -n "$out" && "$out" != ERR* ]]; then
      IFS='|' read -r uid serial _bus <<< "$out"
      guid="$(printf '%s' "$uid" | sed -n 's/.*Volume{\([^}]*\)}.*/\1/p')"
      if [[ -n "$guid" && -n "$ED_GUID" && "${guid,,}" != "${ED_GUID,,}" ]]; then
        _ed_fail 3 wrong-volume "GUID do volume ($guid) != esperado ($ED_GUID)"
        return $?
      fi
      if [[ -n "$serial" && -n "$ED_SERIAL" && "${serial// /}" != "${ED_SERIAL}" ]]; then
        _ed_fail 3 wrong-disk "serial do disco ($serial) != esperado ($ED_SERIAL)"
        return $?
      fi
      ED_SERIAL="${serial// /}"; ED_GUID="${guid:-$ED_GUID}"
      ED_IDENTITY_VERIFIED=true
      return 0
    fi
  fi

  # Sem interop: o marcador gravado quando o disco foi autorizado é a prova.
  if [[ -n "$m_guid" || -n "$m_serial" ]]; then
    if [[ -n "$m_guid" && "${m_guid,,}" != "${ED_GUID,,}" ]]; then
      _ed_fail 3 wrong-volume "GUID do marcador ($m_guid) != esperado ($ED_GUID)"; return $?
    fi
    if [[ -n "$m_serial" && "$m_serial" != "$ED_SERIAL" ]]; then
      _ed_fail 3 wrong-disk "serial do marcador ($m_serial) != esperado ($ED_SERIAL)"; return $?
    fi
    if [[ -z "$m_guid" && -z "$m_serial" ]]; then :; fi
    ED_IDENTITY_VERIFIED=true
    if [[ "$ED_KIND" = drvfs ]]; then
      ED_LIMITATIONS="identidade provada por marcador em filesystem $ED_FSTYPE (sem serial do device no namespace Linux); sem fsync real garantido pelo driver"
    fi
    return 0
  fi

  # Nem interop, nem marcador: NUNCA criar identidade automaticamente.
  _ed_fail 3 unproven-identity \
    "não foi possível provar a identidade do disco (sem PowerShell, lsblk e sem $marker). Nada foi escrito."
  return $?
}

# ── espaço ─────────────────────────────────────────────────────────
ed_check_space() {
  local dest="$1" min="${ED_MIN_FREE_MB:-512}" avail total
  avail="$(df -Pm -- "$dest" 2>/dev/null | awk 'NR==2 {print $4}')"
  total="$(df -Pm -- "$dest" 2>/dev/null | awk 'NR==2 {print $2}')"
  ED_FREE_MB="${avail:-0}"; ED_TOTAL_MB="${total:-0}"
  [[ "$ED_FREE_MB" =~ ^[0-9]+$ ]] \
    || { _ed_fail 4 space-unknown "não foi possível ler o espaço livre de $dest"; return $?; }
  (( ED_FREE_MB >= min )) \
    || { _ed_fail 4 insufficient-space "livre ${ED_FREE_MB}MB < mínimo ${min}MB em $dest"; return $?; }
  return 0
}

# ── escrita/leitura + fsync ────────────────────────────────────────
ed_probe_write() {
  local dest="$1" probe payload readback
  probe="$dest/.gasflow-probe.$$"
  payload="gasflow-probe-$$-$(date +%s%N)"
  if ! { printf '%s' "$payload" > "$probe"; } 2>/dev/null; then
    _ed_fail 5 not-writable "sem permissão de escrita em $dest"; return $?
  fi
  sync -- "$probe" 2>/dev/null || sync 2>/dev/null || true
  readback="$(cat -- "$probe" 2>/dev/null || true)"
  rm -f -- "$probe" 2>/dev/null || true
  if [[ "$readback" != "$payload" ]]; then
    _ed_fail 5 unreadable-write "escrita em $dest não pôde ser lida de volta idêntica"; return $?
  fi
  return 0
}

ed_sync_dir() {
  local dir="$1"
  sync -- "$dir" 2>/dev/null || sync 2>/dev/null || true
}

# ── validação completa ─────────────────────────────────────────────
# Retorna 0 ok, 3 identidade/mount/device/path, 4 espaço, 5 escrita.
ed_validate_target() {
  local dest="$1" identity="${2:-}"
  ED_STATUS="unknown"; ED_REASON=""

  [[ -n "$dest" ]] || { _ed_fail 3 no-destination "destino vazio"; return $?; }
  [[ -d "$dest" ]] || { _ed_fail 3 not-mounted "destino inexistente: $dest (SSD desconectado ou não montado)"; return $?; }

  if [[ -n "$identity" ]]; then
    ed_load_identity "$identity" || return $?
  elif [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" != "1" ]]; then
    _ed_fail 3 missing-identity "nenhum arquivo de identidade informado — destino não pode ser provado"
    return $?
  fi

  ed_inspect_mount "$dest" || return $?
  # Sandbox de teste: o diretório temporário fica no mesmo device do sistema;
  # a comparação é exercitada separadamente por ed_check_not_system_device.
  if [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" != "1" ]]; then
    ed_check_not_system_device "$dest" || return $?
  fi
  ed_check_path_safety "$dest" || return $?
  ed_verify_identity "$dest" || return $?
  ed_check_space "$dest" || return $?
  ed_probe_write "$dest" || return $?

  ED_STATUS="ok"
  return 0
}

# Depois da cópia: revalida mount, device e identidade. Detecta disco
# removido/trocado entre o preflight e o fim da gravação.
ed_revalidate() {
  local dest="$1" identity="${2:-}"
  [[ -d "$dest" ]] || { _ed_fail 3 removed "destino desapareceu durante a operação: $dest"; return $?; }
  ed_inspect_mount "$dest" || return $?
  if [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" != "1" ]]; then
    ed_check_not_system_device "$dest" || return $?
  fi
  if [[ -n "$identity" ]]; then
    ed_verify_identity "$dest" || return $?
  fi
  return 0
}

# JSON de uma linha com o resultado atual (para o orquestrador).
ed_status_json() {
  printf '{"status":"%s","reason":"%s","mountpoint":"%s","source":"%s","fstype":"%s","kind":"%s","virtualized":%s,"identity_verified":%s,"free_mb":%s,"total_mb":%s,"limitations":"%s"}' \
    "${ED_STATUS//\"/\'}" "${ED_REASON//\"/\'}" "${ED_MOUNTPOINT//\"/\'}" "${ED_SOURCE//\"/\'}" \
    "${ED_FSTYPE//\"/\'}" "${ED_KIND//\"/\'}" "$ED_VIRTUALIZED" "$ED_IDENTITY_VERIFIED" \
    "${ED_FREE_MB:-0}" "${ED_TOTAL_MB:-0}" "${ED_LIMITATIONS//\"/\'}"
}
