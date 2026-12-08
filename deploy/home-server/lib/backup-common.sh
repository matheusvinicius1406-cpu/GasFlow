#!/usr/bin/env bash
# =====================================================================
# GasFlow — biblioteca comum de backup (P0-A)
#
# Fornece:
#   - log padronizado e helpers de erro;
#   - SHA-256 + sidecars `arquivo.sha256` (formato `sha256sum -c`);
#   - verificação que NÃO depende do nome gravado no sidecar (backups
#     semanais antigos tinham o nome do diário dentro do sidecar);
#   - reparo de sidecar ausente/inválido em modo simulação por padrão;
#   - escrita atômica (tmp + fsync + mv) para nunca publicar meia cópia;
#   - lock com detecção de processo morto (lock abandonado);
#   - manifesto determinístico e verificação do diretório inteiro;
#   - retenção conservadora: só remove o que tem hash válido, nunca o
#     mais novo e nunca abaixo do mínimo protegido.
#
# Uso:
#   source "$(dirname "$0")/lib/backup-common.sh"
#
# Variáveis opcionais:
#   BK_LOG          arquivo de log (append). Vazio = só stdout.
#   BK_MIN_KEEP     piso absoluto de artefatos preservados (default 3)
# =====================================================================

# Guarda contra dupla carga (scripts que carregam outra lib que carrega esta).
if [[ -n "${GASFLOW_BACKUP_COMMON_LOADED:-}" ]]; then
  return 0 2>/dev/null || true
fi
GASFLOW_BACKUP_COMMON_LOADED=1

BK_MIN_KEEP="${BK_MIN_KEEP:-3}"

bk_now() { date -Is; }

bk_log() {
  local line
  line="$(bk_now) $*"
  printf '%s\n' "$line"
  if [[ -n "${BK_LOG:-}" ]]; then
    mkdir -p "$(dirname "$BK_LOG")" 2>/dev/null || true
    printf '%s\n' "$line" >> "$BK_LOG" 2>/dev/null || true
  fi
}

bk_warn() { bk_log "AVISO: $*"; }

bk_die() {
  local code="${2:-1}"
  bk_log "ERRO: $*"
  exit "$code"
}

# ── SHA-256 e sidecars ──────────────────────────────────────────────

bk_sha256() {
  # Lê o arquivo em streaming: funciona com nomes contendo espaços/quebras.
  sha256sum -- "$1" | awk '{print $1}'
}

bk_sidecar_path() { printf '%s.sha256' "$1"; }

# Grava o sidecar de forma atômica e com o basename correto do arquivo.
# `sha256sum -c` continua funcionando: o conteúdo é `<hash>  <basename>`.
bk_write_sidecar() {
  local file="$1" name="${2:-}" side tmp hash
  [[ -f "$file" ]] || return 1
  name="${name:-$(basename -- "$file")}"
  side="$(bk_sidecar_path "$file")"
  hash="$(bk_sha256 "$file")" || return 1
  tmp="$side.tmp.$$"
  printf '%s  %s\n' "$hash" "$name" > "$tmp" || return 1
  chmod 600 "$tmp" 2>/dev/null || true
  sync -- "$tmp" 2>/dev/null || sync 2>/dev/null || true
  mv -f -- "$tmp" "$side" || return 1
  printf '%s' "$hash"
}

# Hash registrado no sidecar (primeiro campo). Vazio quando ausente/ilegível.
bk_sidecar_hash() {
  local side="$1"
  [[ -f "$side" ]] || return 1
  awk 'NR==1 {print $1}' "$side" 2>/dev/null | grep -E '^[0-9a-f]{64}$' || return 1
}

# Nome gravado no sidecar (segundo campo). Pode divergir do basename real.
bk_sidecar_name() {
  local side="$1"
  [[ -f "$side" ]] || return 1
  awk 'NR==1 {$1=""; sub(/^[ \t]+/,""); print}' "$side" 2>/dev/null
}

# Verifica o ARQUIVO contra o hash do sidecar, ignorando o nome registrado.
# É o que corrige o defeito dos sidecars semanais (hash do diário copiado
# para o diretório semanal): o hash é do conteúdo, não do nome.
bk_verify_sidecar() {
  local file="$1" side expected actual
  [[ -f "$file" ]] || return 1
  side="$(bk_sidecar_path "$file")"
  expected="$(bk_sidecar_hash "$side")" || return 1
  actual="$(bk_sha256 "$file")" || return 1
  [[ "$actual" == "$expected" ]]
}

# Saída detalhada: ok | missing-sidecar | invalid-hash | hash-mismatch | missing-file
bk_artifact_state() {
  local file="$1" side expected actual
  [[ -f "$file" ]] || { printf 'missing-file'; return; }
  side="$(bk_sidecar_path "$file")"
  if [[ ! -f "$side" ]]; then printf 'missing-sidecar'; return; fi
  if ! expected="$(bk_sidecar_hash "$side")"; then printf 'invalid-hash'; return; fi
  if ! actual="$(bk_sha256 "$file")"; then printf 'unreadable'; return; fi
  if [[ "$actual" != "$expected" ]]; then printf 'hash-mismatch'; return; fi
  printf 'ok'
}

# Reparo de sidecar. Sem BK_REPAIR_APPLY=1 é SIMULAÇÃO (dry-run).
# - sidecar ausente/inválido  → regrava hash atual do arquivo
# - sidecar válido mas com nome errado → corrige o nome (hash preservado)
# - hash divergente           → NUNCA "conserta": o arquivo pode estar
#   corrompido; apenas reporta para decisão humana.
bk_repair_sidecar() {
  local file="$1" apply="${2:-${BK_REPAIR_APPLY:-0}}" state side name
  state="$(bk_artifact_state "$file")"
  case "$state" in
    ok)
      side="$(bk_sidecar_path "$file")"
      name="$(bk_sidecar_name "$side")"
      if [[ "$name" != "$(basename -- "$file")" ]]; then
        if [[ "$apply" == "1" ]]; then
          bk_write_sidecar "$file" >/dev/null && bk_log "sidecar: nome corrigido em $(basename -- "$file")"
        else
          bk_log "sidecar: SIMULACAO corrigiria nome de $(basename -- "$file") (registrado '$name')"
        fi
      fi
      ;;
    missing-sidecar|invalid-hash)
      if [[ "$apply" == "1" ]]; then
        bk_write_sidecar "$file" >/dev/null && bk_log "sidecar: regravado para $(basename -- "$file") ($state)"
      else
        bk_log "sidecar: SIMULACAO regravaria $(basename -- "$file") ($state)"
      fi
      ;;
    hash-mismatch)
      bk_warn "sidecar: $(basename -- "$file") tem hash divergente — NAO reparado (arquivo pode estar corrompido)"
      return 2
      ;;
    *)
      bk_warn "sidecar: $(basename -- "$file") estado=$state — nada a fazer"
      ;;
  esac
  return 0
}

# ── cópia atômica ───────────────────────────────────────────────────

bk_atomic_copy() {
  local src="$1" dst="$2" tmp
  [[ -f "$src" ]] || return 1
  mkdir -p "$(dirname -- "$dst")" || return 1
  tmp="$dst.partial.$$"
  if ! cp -f -- "$src" "$tmp"; then rm -f -- "$tmp"; return 1; fi
  sync -- "$tmp" 2>/dev/null || sync 2>/dev/null || true
  mv -f -- "$tmp" "$dst" || { rm -f -- "$tmp"; return 1; }
  return 0
}

# Grava dump/sidecar como par consistente no destino.
bk_publish_with_sidecar() {
  local src="$1" destdir="$2" base
  base="$(basename -- "$src")"
  bk_atomic_copy "$src" "$destdir/$base" || return 1
  bk_write_sidecar "$destdir/$base" "$base" >/dev/null || return 1
  return 0
}

# ── lock (execução única, lock abandonado) ──────────────────────────

BK_LOCK_DIR=""
bk_lock_acquire() {
  local dir="$1" pidfile other
  BK_LOCK_DIR="$dir"
  if mkdir -- "$dir" 2>/dev/null; then
    printf '%s\n' "$$" > "$dir/pid"
    return 0
  fi
  pidfile="$dir/pid"
  other="$(cat "$pidfile" 2>/dev/null || echo 0)"
  if [[ "$other" =~ ^[0-9]+$ ]] && (( other > 0 )) && kill -0 "$other" 2>/dev/null; then
    bk_log "lock: outra execucao em andamento (pid=$other)"
    return 1
  fi
  bk_warn "lock: abandonado (pid=$other inexistente) — recuperando"
  rm -rf -- "$dir"
  mkdir -- "$dir" 2>/dev/null || return 1
  printf '%s\n' "$$" > "$dir/pid"
  return 0
}

bk_lock_release() {
  if [[ -n "$BK_LOCK_DIR" && -d "$BK_LOCK_DIR" ]]; then
    rm -rf -- "$BK_LOCK_DIR"
  fi
  BK_LOCK_DIR=""
}

# ── manifesto ───────────────────────────────────────────────────────

# Gera MANIFEST.sha256 determinístico do diretório, excluindo o próprio
# manifesto e arquivos temporários. Nomes com espaço são preservados.
bk_write_manifest() {
  local dir="$1" out="${1%/}/MANIFEST.sha256" tmp
  tmp="$out.tmp.$$"
  (
    cd "$dir" || exit 1
    find . -type f ! -name 'MANIFEST.sha256' ! -name '*.partial.*' ! -name '*.tmp' -print0 \
      | LC_ALL=C sort -z \
      | xargs -0 -r sha256sum --
  ) > "$tmp" || { rm -f -- "$tmp"; return 1; }
  mv -f -- "$tmp" "$out" || return 1
  return 0
}

bk_verify_manifest() {
  local dir="$1"
  [[ -f "$dir/MANIFEST.sha256" ]] || return 1
  ( cd "$dir" && sha256sum -c MANIFEST.sha256 >/dev/null 2>&1 )
}

# ── retenção conservadora ───────────────────────────────────────────

# bk_retention <dir> <keep> <glob> [min_keep]
# Regras:
#   - mais novo sempre preservado;
#   - só remove artefato com sidecar válido;
#   - nunca deixa menos que max(keep, BK_MIN_KEEP) válidos no diretório;
#   - removidos vão para o log, um a um;
#   - arquivos sem hash válido são PRESERVADOS e reportados.
bk_retention() {
  local dir="$1" keep="$2" pattern="$3" min_keep="${4:-$BK_MIN_KEEP}"
  [[ -d "$dir" ]] || { bk_log "retencao: diretorio inexistente $dir (nada a fazer)"; return 0; }
  [[ "$keep" =~ ^[0-9]+$ ]] || { bk_warn "retencao: keep invalido '$keep'"; return 0; }
  (( keep > 0 )) || { bk_log "retencao: keep=0 em $dir (desativada)"; return 0; }

  local -a files=()
  local f
  while IFS= read -r f; do files+=("$f"); done < <(
    find "$dir" -maxdepth 1 -type f -name "$pattern" -printf '%T@ %p\n' 2>/dev/null \
      | LC_ALL=C sort -rn | cut -d' ' -f2-
  )
  local total="${#files[@]}"
  (( total > keep )) || return 0

  local valid=0 i
  for f in "${files[@]}"; do
    [[ "$(bk_artifact_state "$f")" == "ok" ]] && valid=$((valid + 1))
  done

  local floor="$keep"
  (( min_keep > floor )) && floor="$min_keep"
  if (( valid <= floor )); then
    bk_log "retencao: $dir tem $valid valido(s) <= piso $floor — nenhuma remocao"
    return 0
  fi

  local budget=$(( valid - floor ))
  for (( i = keep; i < total && budget > 0; i++ )); do
    f="${files[$i]}"
    if [[ "$(bk_artifact_state "$f")" != "ok" ]]; then
      bk_warn "retencao: preservado $(basename -- "$f") (hash ausente/invalido)"
      continue
    fi
    rm -f -- "$f" "$(bk_sidecar_path "$f")" || { bk_warn "retencao: falha ao remover $(basename -- "$f")"; continue; }
    bk_log "retencao: removido $(basename -- "$f") (diretorio mantem $((budget + floor - 1)) validos)"
    budget=$((budget - 1))
  done
  return 0
}

# ── utilidades ──────────────────────────────────────────────────────

bk_human_mb() {
  local mb="$1"
  if [[ ! "$mb" =~ ^[0-9]+$ ]]; then printf '?'; return; fi
  if (( mb >= 1024 )); then printf '%dGB' $((mb / 1024)); else printf '%dMB' "$mb"; fi
}

# Percentual usado (inteiro) a partir de total/livre em MB.
bk_used_percent() {
  local total="$1" free="$2"
  [[ "$total" =~ ^[0-9]+$ && "$free" =~ ^[0-9]+$ ]] || { printf ''; return; }
  (( total > 0 )) || { printf ''; return; }
  printf '%d' $(( (total - free) * 100 / total ))
}

# Escreve JSON de status de forma atômica (nunca deixa arquivo pela metade).
bk_write_json() {
  local path="$1" content="$2" tmp
  mkdir -p "$(dirname -- "$path")" || return 1
  tmp="$path.tmp.$$"
  printf '%s\n' "$content" > "$tmp" || return 1
  sync -- "$tmp" 2>/dev/null || sync 2>/dev/null || true
  mv -f -- "$tmp" "$path"
}

# Conta ocorrências de um padrão no log de um script (para watchdog).
bk_count_lines() {
  local file="$1" pattern="$2"
  [[ -f "$file" ]] || { printf '0'; return; }
  grep -cE "$pattern" "$file" 2>/dev/null || printf '0'
}
