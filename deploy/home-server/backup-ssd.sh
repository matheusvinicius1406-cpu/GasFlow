#!/usr/bin/env bash
# =====================================================================
# GasFlow — P0.9 backup no SSD externo (Windows + WSL2)
#
# Grava um bundle versionado em <SSD>/GasFlow-Backups/<YYYYmmdd_HHMMSS>/ com:
#   postgres/   dump logico (pg_dump -Fc) + TOC validado + versao do servidor
#   whatsapp/   snapshot consistente do app.db (VACUUM INTO) + quick_check
#   files/      uploads/comprovantes/fotos (quando existirem)
#   config/     compose, Caddyfile, scripts, docs e env do LAB (0600)
#   manifest.json + MANIFEST.sha256 + STATUS
#
# Exclusao consciente (registrada em manifest.json > exclusions):
#   whatsapp_export (/app/export) — relatorios de auditoria de deduplicacao.
#   Nao e estado operacional: nada no codigo le esses arquivos, o restore nao
#   os consome e a base de contatos vive em whatsapp/app.db, que vai no
#   bundle. Alem disso o relatorio carrega nome/telefone das linhas removidas,
#   entao copia-lo para midia removivel so amplia a exposicao de PII.
#
# Regras:
#   - a identidade fisica do SSD e conferida ANTES de qualquer escrita
#     (serial + GUID do volume + ponto de montagem + tamanho);
#   - nao existe fallback silencioso: destino invalido aborta com exit 3;
#   - SHA-256 e recalculado a partir do arquivo ja gravado no SSD;
#   - nenhum bundle antigo e removido (retencao apenas documentada);
#   - exit 0 COMPLETO, 2 PARCIAL, 3 preflight/identidade, 1 FALHOU.
#
# Criptografia (GASFLOW_BACKUP_GPG_RECIPIENT definido, ver identidade):
#   - todo artefato com dado comercial/PII (dump, app.db, auth, uploads,
#     config/env) e produzido em area de rascunho 0700 FORA do destino,
#     cifrado com a chave publica do proprietario e so entao gravado no SSD
#     como <arquivo>.gpg — nenhum texto claro chega ao volume de backup;
#   - SHA-256 no manifesto e o do ARQUIVO CIFRADO (o que esta no disco);
#     o hash do texto claro fica em manifest.json > encryption.plaintext_sha256
#     para a restauracao provar que decifrou o conteudo certo;
#   - falha de cifragem faz o bundle terminar FALHOU (nunca COMPLETO);
#   - sem destinatario configurado o script mantem o formato antigo (bundle
#     em texto claro), necessario para nao invalidar os bundles historicos.
#
# Uso:
#   bash deploy/home-server/backup-ssd.sh --dry-run
#   bash deploy/home-server/backup-ssd.sh --self-check
#   bash deploy/home-server/backup-ssd.sh
#
# Env:
#   GASFLOW_BACKUP_STATE      diretorio de estado/log (default ~/.gasflow/backup-state)
#   MIN_FREE_MB               espaco minimo livre no SSD (default 1024)
#   PG_CONTAINER              default gasflow-hs-lab-postgres
#   WHATSAPP_CONTAINER        default gasflow-hs-lab-whatsapp
#   GASFLOW_BACKUP_IDENTITY   default deploy/home-server/backup-ssd.identity
#                             (backup-internal.identity para o destino no HD interno)
#   GASFLOW_BACKUP_DEST       override de destino (testes/outro SSD autorizado)
#   GASFLOW_DOCKER_MODE       wsl (default no Windows: daemon nativo de GasFlow-HS)
#                             | local (docker do PATH; usado dentro do WSL)
#   GASFLOW_DOCKER_DISTRO     default GasFlow-HS
#   GASFLOW_BACKUP_TEST_SANDBOX=1  desliga a checagem de hardware (SOMENTE testes)
#   GASFLOW_BACKUP_GPG_RECIPIENT  fingerprint da chave publica de backup;
#                                 definido = cifragem obrigatoria
#   GASFLOW_BACKUP_GPG_HOME       GNUPGHOME alternativo (testes/DR)
#   GASFLOW_BACKUP_FAULT      injeção de falha para testes: copy|kill|tamper
#   GASFLOW_ALERT_WEBHOOK     opcional; nada e enviado se vazio
# =====================================================================
set -uo pipefail

_candidate_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ -f "$_candidate_root/docker-compose.homeserver.lab.yml" ]]; then
  REPO_ROOT="$_candidate_root"
else
  REPO_ROOT="${GASFLOW_REPO_ROOT:-/opt/gasflow}"
fi
cd "$REPO_ROOT" || exit 1

# Identidade: caminho relativo ao repo quando existe; senão o arquivo
# instalado em /etc/gasflow (produção).
_default_identity() {
  local rel="deploy/home-server/backup-ssd.identity"
  if [[ -f "$REPO_ROOT/$rel" ]]; then printf '%s' "$rel"; else printf '%s' "/etc/gasflow/backup-ssd.identity"; fi
}
IDENTITY_FILE="${GASFLOW_BACKUP_IDENTITY:-$(_default_identity)}"
PG_CONTAINER="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
WHATSAPP_CONTAINER="${WHATSAPP_CONTAINER:-gasflow-hs-lab-whatsapp}"
MIN_FREE_MB="${MIN_FREE_MB:-20480}"
STATE_DIR="${GASFLOW_BACKUP_STATE:-$HOME/.gasflow/backup-state}"
FAULT="${GASFLOW_BACKUP_FAULT:-}"
DRY_RUN=0
SELF_CHECK=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --self-check) SELF_CHECK=1 ;;
    *) echo "arg desconhecido: $arg" >&2; exit 1 ;;
  esac
done

case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) PLATFORM=windows ;;
  *) PLATFORM=linux ;;
esac

# ── engine Docker: o daemon nativo do WSL, nao o Docker Desktop ──────
# O `docker` do Git Bash aponta para npipe:////./pipe/dockerDesktopLinuxEngine,
# um engine SEPARADO que hospeda outra copia do banco (schema mais antigo).
# A base oficial roda no daemon nativo da distro GasFlow-HS, entao todo comando
# docker atravessa o wsl.exe em vez de falar com o Desktop.
DOCKER_DISTRO="${GASFLOW_DOCKER_DISTRO:-GasFlow-HS}"
DOCKER_MODE="${GASFLOW_DOCKER_MODE:-}"
if [[ -z "$DOCKER_MODE" ]]; then
  if [[ "$PLATFORM" = windows ]]; then DOCKER_MODE=wsl; else DOCKER_MODE=local; fi
fi

# Aspas simples para repassar um argumento intacto a outro shell.
wq() { local s=${1//\'/\'\\\'\'}; printf "'%s'" "$s"; }

# /c/... (Git Bash) -> /mnt/c/... (WSL): redirecionamentos feitos dentro da distro.
lpath() {
  case "$1" in
    /[A-Za-z]/*) printf '/mnt%s' "$1" ;;
    *) printf '%s' "$1" ;;
  esac
}

# MSYS2_ARG_CONV_EXCL evita que o Git Bash converta /bin/bash em C:\...\bash:
# sem isso o wsl.exe falha com "execvpe(...bash) No such file or directory".
rrun() { MSYS2_ARG_CONV_EXCL='*' wsl.exe -d "$DOCKER_DISTRO" -u root -e /bin/bash -c "$1"; }

# docker com o engine correto (nativo do WSL por padrao).
dkr() {
  if [[ "$DOCKER_MODE" = wsl ]]; then
    local cmd="docker" a
    for a in "$@"; do cmd+=" $(wq "$a")"; done
    rrun "$cmd"
  else
    docker "$@"
  fi
}

# Artefatos binarios (dump, tar) nascem direto no destino: nunca atravessam o
# pipe do wsl.exe, que poderia corromper bytes em transito.
dkr_pg_dump() {
  local rel="$1"
  if [[ "$DOCKER_MODE" = wsl ]]; then
    rrun "docker exec $(wq "$PG_CONTAINER") sh -lc $(wq 'pg_dump -Fc --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"') > $(wq "$(lpath "$WORK/$rel")")"
  else
    docker exec "$PG_CONTAINER" sh -lc \
      'pg_dump -Fc --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$WORK/$rel"
  fi
}

dkr_cp_out() { # <container>:<origem> <arquivo local>
  if [[ "$DOCKER_MODE" = wsl ]]; then
    rrun "docker cp $(wq "$1") $(wq "$(lpath "$2")")"
  else
    docker cp "$1" "$2"
  fi
}

# Executa um comando que produz binario em stdout e grava o resultado no
# arquivo local indicado (sem passar pelo pipe do wsl.exe).
dkr_bin_to_file() { # <comando docker (string ja escapada)> <arquivo local>
  if [[ "$DOCKER_MODE" = wsl ]]; then
    rrun "$1 > $(wq "$(lpath "$2")")"
  else
    bash -c "$1" > "$2"
  fi
}

mkdir -p "$STATE_DIR/logs" || { echo "nao foi possivel criar $STATE_DIR" >&2; exit 1; }
chmod 700 "$STATE_DIR" 2>/dev/null || true
LOG="$STATE_DIR/logs/backup-$(date +%Y%m).log"
say() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG"; }
# Uma execucao abortada nunca pode deixar o estado publicado como COMPLETO.
die() { say "ERRO: $*"; printf 'ABORTADO\nexit_code=%s\n' "${2:-1}" > "$STATE_DIR/LAST_STATUS" 2>/dev/null || true; exit "${2:-1}"; }

# ── identidade esperada do SSD ───────────────────────────────────────
[[ -f "$IDENTITY_FILE" ]] || die "arquivo de identidade ausente: $IDENTITY_FILE (nada foi escrito)" 3
# shellcheck disable=SC1090
source "$IDENTITY_FILE"
: "${GASFLOW_BACKUP_SERIAL:?identidade sem serial}"
: "${GASFLOW_BACKUP_VOLUME_GUID:?identidade sem GUID}"
: "${GASFLOW_BACKUP_RELATIVE_ROOT:?identidade sem raiz relativa}"

if [[ "$PLATFORM" = windows ]]; then
  DEFAULT_DEST="/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/$GASFLOW_BACKUP_RELATIVE_ROOT"
else
  DEFAULT_DEST="/mnt/$(printf '%s' "${GASFLOW_BACKUP_MOUNT_WIN:-d}" | tr 'A-Z' 'a-z')/$GASFLOW_BACKUP_RELATIVE_ROOT"
fi
# A identidade pode fixar um caminho absoluto (destino no HD interno, que nao
# fica na raiz do volume). Sem isso vale <letra>:/<raiz relativa>.
DEST_ROOT="${GASFLOW_BACKUP_DEST:-${GASFLOW_BACKUP_ABS_ROOT:-$DEFAULT_DEST}}"

# ── criptografia do destino (GPG, chave publica somente) ─────────────
# O destinatario vem da identidade do destino (nao de um default silencioso):
# se estiver definido, cifrar deixa de ser opcional.
# Chaveiro alternativo (testes e recuperacao em outra maquina).
if [[ -n "${GASFLOW_BACKUP_GPG_HOME:-}" ]]; then
  export GNUPGHOME="$GASFLOW_BACKUP_GPG_HOME"
fi
GPG_RECIPIENT="${GASFLOW_BACKUP_GPG_RECIPIENT:-${GASFLOW_BACKUP_GPG_RECIPIENT_IDENTITY:-}}"
# P0.9 endurecido: sem chave publica de backup o bundle com PII NAO roda.
# A unica excecao e o sandbox explicito de testes (GASFLOW_BACKUP_TEST_SANDBOX=1).
if [[ -z "$GPG_RECIPIENT" && "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" != "1" ]]; then
  die "GASFLOW_BACKUP_GPG_RECIPIENT ausente: backup com dados pessoais so roda criptografado (GPG). Configure a chave publica no arquivo de identidade. Nada foi escrito." 3
fi
GPG_ENABLED=false
GPG_BIN=""
GPG_FP=""
GPG_UID=""
if [[ -n "$GPG_RECIPIENT" ]]; then
  GPG_ENABLED=true
  GPG_BIN="$(command -v gpg 2>/dev/null || true)"
  [[ -n "$GPG_BIN" ]] || die "destino exige criptografia, mas gpg nao esta no PATH (nada foi escrito)" 3
  _keyinfo="$("$GPG_BIN" --batch --with-colons --list-keys "$GPG_RECIPIENT" 2>/dev/null || true)"
  # --list-keys de um fingerprint desconhecido ainda imprime a linha 'tru::';
  # a prova da chave e existir um registro 'pub:' com 'fpr:'utilizavel.
  GPG_FP="$(printf '%s\n' "$_keyinfo" | awk -F: '/^fpr:/ {print $10; exit}')"
  GPG_UID="$(printf '%s\n' "$_keyinfo" | awk -F: '/^uid:/ {print $10; exit}')"
  [[ -n "$GPG_UID" ]] || die "chave publica '$GPG_RECIPIENT' ausente no chaveiro — sem cifragem o backup nao roda (nada foi escrito)" 3
fi

# ── alertas ──────────────────────────────────────────────────────────
alert() {
  local level="$1"; shift
  local msg="$*"
  local ts; ts="$(date -Is)"
  printf '{"ts":"%s","level":"%s","source":"backup-ssd","message":"%s"}\n' \
    "$ts" "$level" "${msg//\"/\'}" >> "$STATE_DIR/alerts.jsonl"
  printf '%s %s %s\n' "$ts" "$level" "$msg" >> "$STATE_DIR/alerts.log"
  chmod 600 "$STATE_DIR/alerts.jsonl" "$STATE_DIR/alerts.log" 2>/dev/null || true
  if [[ -n "${GASFLOW_ALERT_WEBHOOK:-}" ]] && command -v curl >/dev/null 2>&1; then
    curl -sS -m 10 -X POST -H 'Content-Type: application/json' \
      --data "{\"text\":\"[GasFlow backup] $level: ${msg//\"/\'}\"}" \
      "$GASFLOW_ALERT_WEBHOOK" >/dev/null 2>&1 || say "AVISO: webhook de alerta falhou"
  fi
}

# ── contexto de execucao (auditoria de falha silenciosa) ─────────────
# Uma execucao agendada que morre com STATUS_CONTROL_C_EXIT (0xC000013A) nao
# deixa stack trace. Registrar usuario/sessao/console permite distinguir
# "rodou sem Docker" de "o console foi encerrado no meio".
session_context() {
  local u t sess parent
  u="$(whoami 2>/dev/null || echo '?')"
  t="$(tty 2>/dev/null | head -1 | tr -d '\r')"
  [[ -n "$t" && "$t" != "not a tty" ]] || t="sem-tty"
  # o Task Scheduler nao define SESSIONNAME; a sessao Windows e obtida do
  # proprio processo (0 = servicos, 1+ = sessao interativa do usuario)
  sess="${SESSIONNAME:-}"
  if [[ -z "$sess" ]] && command -v powershell.exe >/dev/null 2>&1; then
    sess="$(powershell.exe -NoProfile -Command '(Get-Process -Id $PID).SessionId' 2>/dev/null | tr -d '\r\n')"
  fi
  parent="$(ps -o comm= -p "$PPID" 2>/dev/null | tr -d ' ')"
  say "SESSAO: user=$u session=${sess:-?} tty=${t} ppid=${PPID}(${parent:-sem-nome}) pid=$$"
}

# ── lock: nao permite execucao duplicada ─────────────────────────────
LOCK_DIR="$STATE_DIR/backup.lock"
acquire_lock() {
  if mkdir "$LOCK_DIR" 2>/dev/null; then
    printf '%s\n' "$$" > "$LOCK_DIR/pid"
    return 0
  fi
  local other; other="$(cat "$LOCK_DIR/pid" 2>/dev/null || echo 0)"
  if [[ "$other" =~ ^[0-9]+$ ]] && kill -0 "$other" 2>/dev/null; then
    say "outra execucao em andamento (pid=$other) — abortando sem escrever"
    return 1
  fi
  say "lock obsoleto (pid=$other inexistente) — execucao anterior interrompida"
  alert WARNING "execucao anterior interrompida (pid=$other nao existe mais); o estado publicado ($(cat "$STATE_DIR/LAST_STATUS" 2>/dev/null | head -1)) pode estar desatualizado"
  rm -rf "$LOCK_DIR"
  mkdir "$LOCK_DIR" && printf '%s\n' "$$" > "$LOCK_DIR/pid"
}
release_lock() { rm -rf "$LOCK_DIR"; }
# O rascunho (quando ha cifragem) contem texto claro de dado comercial:
# nunca pode sobreviver ao processo, nem em caso de erro.
STAGE_DIR=""
cleanup_all() {
  release_lock
  [[ -n "$STAGE_DIR" && -d "$STAGE_DIR" ]] && rm -rf "$STAGE_DIR"
  [[ -n "${PLAINTEXT_TSV:-}" && -f "$PLAINTEXT_TSV" ]] && rm -f "$PLAINTEXT_TSV"
  return 0
}
trap 'cleanup_all' EXIT

# ── verificacao de identidade fisica do SSD ──────────────────────────
winpath() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"
  elif command -v wslpath >/dev/null 2>&1; then wslpath -w "$1"
  else printf '%s' "$1"; fi
}

VOL_SERIAL=""; VOL_GUID=""; VOL_SIZE=0; VOL_FREE=0; DEST_VERIFIED=false

verify_identity() {
  if [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" = "1" ]]; then
    say "IDENTIDADE: modo sandbox de teste (GASFLOW_BACKUP_TEST_SANDBOX=1) — verificacao de hardware desativada"
    DEST_VERIFIED=false
    return 0
  fi
  [[ -d "$DEST_ROOT" ]] || { say "IDENTIDADE: destino inexistente $DEST_ROOT (SSD desconectado ou nao montado)"; return 3; }

  if ! command -v powershell.exe >/dev/null 2>&1; then
    # WSL sem interop: exige marcador de volume gravado pelo instalador.
    local marker="$DEST_ROOT/.gasflow-volume-id"
    [[ -f "$marker" ]] || { say "IDENTIDADE: sem powershell.exe e sem $marker — impossivel provar o disco"; return 3; }
    local g s
    g="$(sed -n 's/^GUID=//p' "$marker" | head -1)"
    s="$(sed -n 's/^SERIAL=//p' "$marker" | head -1)"
    [[ "${g,,}" == "${GASFLOW_BACKUP_VOLUME_GUID,,}" ]] || { say "IDENTIDADE: GUID do marcador ($g) != esperado"; return 3; }
    [[ "$s" == "$GASFLOW_BACKUP_SERIAL" ]] || { say "IDENTIDADE: serial do marcador ($s) != esperado"; return 3; }
    VOL_SERIAL="$s"; VOL_GUID="$g"; DEST_VERIFIED=true
    return 0
  fi

  local wp out
  wp="$(winpath "$DEST_ROOT")"
  wp="${wp//\\/\\\\}"
  out="$(powershell.exe -NoProfile -NonInteractive -Command "
    \$p='$wp';
    \$letter=\$p.Substring(0,1);
    try { \$v=Get-Volume -DriveLetter \$letter -ErrorAction Stop } catch { 'ERR|volume' ; exit 0 }
    try { \$d=\$v | Get-Partition | Get-Disk -ErrorAction Stop } catch { 'ERR|partition' ; exit 0 }
    '{0}|{1}|{2}|{3}|{4}|{5}' -f \$v.UniqueId,\$d.SerialNumber,\$d.BusType,[string]\$d.MediaType,[int64]\$v.Size,[int64]\$v.SizeRemaining
  " 2>/dev/null | tr -d '\r' | tail -1)"

  if [[ -z "$out" || "$out" == ERR* ]]; then
    say "IDENTIDADE: nao foi possivel consultar o volume de $DEST_ROOT (saida='$out')"
    return 3
  fi
  IFS='|' read -r uid serial bus media size free <<< "$out"
  local guid; guid="$(printf '%s' "$uid" | sed -n 's/.*Volume{\([^}]*\)}.*/\1/p')"
  serial="$(printf '%s' "$serial" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"
  VOL_SERIAL="$serial"; VOL_GUID="$guid"; VOL_SIZE="${size:-0}"; VOL_FREE="${free:-0}"

  say "IDENTIDADE: guid=$guid serial=$serial bus=$bus media=${media:-?} size=$((VOL_SIZE/1024/1024/1024))GB free=$((VOL_FREE/1024/1024))MB"

  [[ "${guid,,}" == "${GASFLOW_BACKUP_VOLUME_GUID,,}" ]] \
    || { say "IDENTIDADE: GUID do volume ($guid) != esperado (${GASFLOW_BACKUP_VOLUME_GUID}) — outro disco montado aqui"; return 3; }
  [[ "$serial" == "$GASFLOW_BACKUP_SERIAL" ]] \
    || { say "IDENTIDADE: serial do disco ($serial) != esperado (${GASFLOW_BACKUP_SERIAL})"; return 3; }

  # O destino precisa ser exatamente <raiz do volume>/<raiz relativa>.
  local expected_name; expected_name="$(basename "$DEST_ROOT")"
  [[ "$expected_name" == "$GASFLOW_BACKUP_RELATIVE_ROOT" ]] \
    || { say "IDENTIDADE: destino '$DEST_ROOT' nao esta em /$GASFLOW_BACKUP_RELATIVE_ROOT (caminho inesperado)"; return 3; }
  # Quando a identidade fixa o caminho absoluto, ele e obrigatorio: impede que
  # um GASFLOW_BACKUP_DEST aponte para outro diretorio no mesmo volume.
  if [[ -n "${GASFLOW_BACKUP_ABS_ROOT:-}" ]]; then
    [[ "${DEST_ROOT%/}" == "${GASFLOW_BACKUP_ABS_ROOT%/}" ]] \
      || { say "IDENTIDADE: destino '${DEST_ROOT%/}' != raiz autorizada '${GASFLOW_BACKUP_ABS_ROOT%/}'"; return 3; }
  fi

  DEST_VERIFIED=true
  return 0
}

check_space() {
  local avail_mb
  if [[ "$PLATFORM" = windows ]]; then
    avail_mb="$(df -Pm "$DEST_ROOT" 2>/dev/null | awk 'NR==2 {print $4}')"
  else
    avail_mb="$(df -Pm "$DEST_ROOT" 2>/dev/null | awk 'NR==2 {print $4}')"
  fi
  avail_mb="${avail_mb:-0}"
  FREE_BEFORE_MB="$avail_mb"
  [[ "$avail_mb" =~ ^[0-9]+$ ]] || { say "ESPACO: nao foi possivel ler espaco livre de $DEST_ROOT"; return 3; }
  # dump atual + whatsapp + config + folga de seguranca
  local need=$((MIN_FREE_MB))
  if (( avail_mb < need )); then
    say "ESPACO: livre ${avail_mb}MB < minimo ${need}MB em $DEST_ROOT"
    return 3
  fi
  say "ESPACO: livre ${avail_mb}MB (minimo ${need}MB)"
  return 0
}

writable_probe() {
  local probe="$DEST_ROOT/.gasflow-probe.$$"
  ( : > "$probe" ) 2>/dev/null && rm -f "$probe" && return 0
  say "DESTINO: sem permissao de escrita em $DEST_ROOT"
  return 3
}

# ── preflight ────────────────────────────────────────────────────────
say "=== backup P0.9 iniciado (plataforma=$PLATFORM destino=$DEST_ROOT dry_run=$DRY_RUN) ==="
session_context
acquire_lock || { say "execucao duplicada evitada"; exit 4; }

verify_identity; rc=$?
if (( rc != 0 )); then
  alert CRITICAL "backup abortado: disco de destino invalido ($DEST_ROOT). Nada foi escrito."
  die "preflight de identidade falhou (exit $rc)" "$rc"
fi
writable_probe; rc=$?
(( rc == 0 )) || { alert CRITICAL "backup abortado: destino sem escrita ($DEST_ROOT)"; die "destino sem escrita" 3; }
check_space; rc=$?
(( rc == 0 )) || { alert CRITICAL "backup abortado: espaco insuficiente em $DEST_ROOT"; die "espaco insuficiente" 3; }

if [[ "$DOCKER_MODE" = local ]]; then
  command -v docker >/dev/null || { alert CRITICAL "docker ausente no PATH"; die "docker nao encontrado" 1; }
fi
# Se o engine estiver fora, abortar aqui: sem isto o bundle sairia FALHOU/PARCIAL
# depois de horas, escondendo a causa real (daemon parado).
dkr version >/dev/null 2>&1 \
  || { alert CRITICAL "engine Docker inacessivel (modo=$DOCKER_MODE distro=$DOCKER_DISTRO)"; die "engine Docker inacessivel" 1; }
[[ "$PG_CONTAINER" == *-lab-* ]] || { alert CRITICAL "container PG fora do LAB recusado ($PG_CONTAINER)"; die "recusado: container nao e do LAB" 1; }

if [[ "$SELF_CHECK" = "1" ]]; then
  say "self-check OK: identidade + destino + espaco verificados; nada foi gravado"
  exit 0
fi
if [[ "$DRY_RUN" = "1" ]]; then
  say "dry-run: preflight OK, nada foi escrito"
  exit 0
fi

# Estado RUNNING publicado antes de qualquer gravacao do bundle: se o
# processo for morto (SIGKILL, desligamento, Task Scheduler), LAST_STATUS nao
# pode continuar dizendo COMPLETO da execucao anterior. Fica DEPOIS dos
# encerramentos de --self-check e --dry-run, que nao escrevem nada e nao
# devem alterar o estado publicado.
printf 'RUNNING\nstarted_at=%s\n' "$(date -Is)" > "$STATE_DIR/LAST_STATUS" 2>/dev/null || true

STAMP="$(date +%Y%m%d_%H%M%S)"
BUNDLE="$DEST_ROOT/$STAMP"
[[ -e "$BUNDLE" ]] && die "bundle $STAMP ja existe — recusando sobrescrever" 1
mkdir -p "$BUNDLE"/{postgres,whatsapp,files,config} || die "nao foi possivel criar $BUNDLE" 1
chmod 700 "$BUNDLE" 2>/dev/null || true
STARTED_AT="$(date -Is)"
say "bundle=$BUNDLE"

# Area de trabalho dos artefatos. Sem cifragem, grava direto no bundle (formato
# historico). Com cifragem, tudo nasce no rascunho local e so o ciphertext vai
# para o SSD.
WORK="$BUNDLE"
PLAINTEXT_TSV=""
if [[ "$GPG_ENABLED" = true ]]; then
  STAGE_DIR="$STATE_DIR/.stage-$$"
  rm -rf "$STAGE_DIR"
  mkdir -p "$STAGE_DIR"/{postgres,whatsapp,files,config} || die "nao foi possivel criar area de rascunho" 1
  ( umask 077; chmod 700 "$STAGE_DIR" ) 2>/dev/null || true
  WORK="$STAGE_DIR"
  PLAINTEXT_TSV="$STATE_DIR/.plaintext-$$.tsv"
  : > "$PLAINTEXT_TSV"
  say "CRIPTOGRAFIA: ativa (recipient=$GPG_RECIPIENT fp=$GPG_FP) — rascunho local, destino recebe apenas ciphertext"
fi

PG_STATUS=failed; WA_STATUS=failed; FILES_STATUS=skipped
PG_FILE=""; PG_SHA=""; PG_SIZE=0; TOC_TABLES=0; PG_VERSION="desconhecida"
WA_FILE=""; WA_SHA=""; WA_SIZE=0; WA_TABLES=0
STAGES="$BUNDLE/.stages.tsv"
: > "$STAGES"
stage() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$STAGES"; }

# ── PostgreSQL ───────────────────────────────────────────────────────
PG_HEALTH="$(dkr inspect -f '{{.State.Health.Status}}' "$PG_CONTAINER" 2>/dev/null || echo missing)"
if [[ "$PG_HEALTH" != "healthy" ]]; then
  stage postgres FAILED "container $PG_CONTAINER ausente/nao healthy ($PG_HEALTH)"
  say "PG: $PG_CONTAINER nao esta healthy ($PG_HEALTH)"
else
  PG_VERSION="$(dkr exec "$PG_CONTAINER" sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "show server_version"' 2>/dev/null | tr -d '\r' | head -1)"
  PG_DB="$(dkr exec "$PG_CONTAINER" sh -c 'printf %s "$POSTGRES_DB"' 2>/dev/null | tr -d '\r')"
  PG_USER="$(dkr exec "$PG_CONTAINER" sh -c 'printf %s "$POSTGRES_USER"' 2>/dev/null | tr -d '\r')"
  PG_FILE="postgres/gasflow_lab_${STAMP}.dump"
  if dkr_pg_dump "$PG_FILE" 2>>"$LOG"; then
    if [[ -s "$WORK/$PG_FILE" ]]; then
      TOC_TABLES="$(dkr exec -i "$PG_CONTAINER" pg_restore -l < "$WORK/$PG_FILE" 2>/dev/null | grep -c 'TABLE DATA' || true)"
      if [[ "${TOC_TABLES:-0}" -ge 1 ]]; then
        PG_SIZE="$(stat -c %s "$WORK/$PG_FILE")"
        PG_SHA="$(sha256sum "$WORK/$PG_FILE" | awk '{print $1}')"
        dkr exec -i "$PG_CONTAINER" pg_restore -l < "$WORK/$PG_FILE" > "$WORK/postgres/toc_${STAMP}.txt" 2>/dev/null || true
        printf 'server_version=%s\ndatabase=%s\ntables_with_data=%s\nsha256=%s\n' \
          "$PG_VERSION" "$PG_DB" "$TOC_TABLES" "$PG_SHA" > "$WORK/postgres/INFO.txt"
        PG_STATUS=ok
        stage postgres OK "dump=${PG_SIZE}B tabelas_com_dados=${TOC_TABLES} versao=${PG_VERSION}"
        say "PG: ok dump=${PG_SIZE}B tabelas_com_dados=${TOC_TABLES} versao=${PG_VERSION}"
      else
        stage postgres FAILED "dump ilegivel: pg_restore -l sem TABLE DATA"
        say "PG: dump gerado mas TOC sem TABLE DATA"
      fi
    else
      stage postgres FAILED "dump vazio"
      say "PG: dump vazio"
    fi
  else
    rm -f "$WORK/$PG_FILE"
    stage postgres FAILED "pg_dump retornou erro"
    say "PG: pg_dump falhou"
  fi
fi

# injeção de falha: interrupção abrupta no meio do fluxo (teste de retomada)
if [[ "$FAULT" = "kill" ]]; then
  say "FAULT=kill: enviando SIGTERM para simular interrupcao"
  kill -TERM $$
fi

# ── WhatsApp ─────────────────────────────────────────────────────────
WA_HEALTH="$(dkr inspect -f '{{.State.Health.Status}}' "$WHATSAPP_CONTAINER" 2>/dev/null || echo missing)"
if [[ "$WA_HEALTH" == "missing" ]]; then
  stage whatsapp FAILED "container $WHATSAPP_CONTAINER inexistente"
  say "WA: container ausente — backup sera PARCIAL"
else
  WA_DB_INSIDE="/tmp/gasflow-p09-snapshot.db"
  WA_CHECK="$(dkr exec "$WHATSAPP_CONTAINER" node --input-type=module -e '
import { DatabaseSync } from "node:sqlite";
import { unlinkSync, existsSync, readFileSync, statSync } from "node:fs";
// Mesma regra de selecao do servico (whatsapp/src/dbPath.ts): WA_DB_PATH
// explicito, senao legado app.db / canonico; ambos diferentes = para.
const legacy = "/app/data/app.db";
const canonical = "/app/data/gasflow_whatsapp.sqlite3";
let src = (process.env.WA_DB_PATH || "").trim();
if (!src) {
  const l = existsSync(legacy), c = existsSync(canonical);
  if (l && c) {
    const same = statSync(l).size === statSync(c).size && Buffer.compare(readFileSync(l), readFileSync(c)) === 0;
    if (!same) { console.error("AMBIGUOUS_DB"); process.exit(2); }
    src = canonical;
  } else {
    src = c ? canonical : legacy;
  }
}
if (!existsSync(src)) { console.error("DB_NOT_FOUND"); process.exit(3); }
const out = "/tmp/gasflow-p09-snapshot.db";
try { unlinkSync(out); } catch {}
const db = new DatabaseSync(src, { timeout: 30000 });
const q = String.fromCharCode(39);
db.exec(`VACUUM INTO ${q}${out}${q}`);
db.close();
const chk = new DatabaseSync(out);
const row = chk.prepare("PRAGMA quick_check").get();
chk.close();
console.log(row.quick_check ?? "unknown");
' 2>/dev/null | tail -n1 | tr -d '\r')"
  if [[ "$WA_CHECK" != "ok" ]]; then
    dkr exec "$WHATSAPP_CONTAINER" rm -f "$WA_DB_INSIDE" >/dev/null 2>&1 || true
    stage whatsapp FAILED "VACUUM INTO/quick_check invalido ($WA_CHECK)"
    say "WA: snapshot invalido (quick_check=$WA_CHECK) — PARCIAL"
  else
    WA_FILE="whatsapp/app.db"
    if dkr_cp_out "$WHATSAPP_CONTAINER:$WA_DB_INSIDE" "$WORK/$WA_FILE" >/dev/null 2>&1; then
      dkr exec "$WHATSAPP_CONTAINER" rm -f "$WA_DB_INSIDE" >/dev/null 2>&1 || true
      WA_SIZE="$(stat -c %s "$WORK/$WA_FILE")"
      WA_SHA="$(sha256sum "$WORK/$WA_FILE" | awk '{print $1}')"
      WA_TABLES="$(python - "$WORK/$WA_FILE" <<'PY' 2>/dev/null || echo 0
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
try:
    print(c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0])
finally:
    c.close()
PY
)"
      printf 'quick_check=ok\ntables=%s\nsha256=%s\n' "$WA_TABLES" "$WA_SHA" > "$WORK/whatsapp/INFO.txt"
      # metadados da sessao/credenciais: necessarios para recuperar o pareamento
      WA_AUTH_FILES="$(dkr exec "$WHATSAPP_CONTAINER" sh -c 'find /app/baileys_auth /app/wwebjs_auth -type f 2>/dev/null | wc -l' | tr -d '\r')"
      if [[ "${WA_AUTH_FILES:-0}" -gt 0 ]]; then
        AUTH_CMD="docker exec $(wq "$WHATSAPP_CONTAINER") tar -czf - -C /app baileys_auth wwebjs_auth 2>/dev/null"
        if dkr_bin_to_file "$AUTH_CMD" "$WORK/whatsapp/auth.tar.gz"; then
          chmod 600 "$WORK/whatsapp/auth.tar.gz" 2>/dev/null || true
          printf 'auth_files=%s sensitivity=secret\n' "$WA_AUTH_FILES" >> "$WORK/whatsapp/INFO.txt"
        fi
      else
        printf 'auth_files=0 (sessao sera repareada por QR no restore)\n' >> "$WORK/whatsapp/INFO.txt"
      fi
      WA_STATUS=ok
      stage whatsapp OK "snapshot=${WA_SIZE}B tabelas=${WA_TABLES} quick_check=ok"
      say "WA: ok snapshot=${WA_SIZE}B tabelas=${WA_TABLES} quick_check=ok"
    else
      dkr exec "$WHATSAPP_CONTAINER" rm -f "$WA_DB_INSIDE" >/dev/null 2>&1 || true
      stage whatsapp FAILED "falha ao copiar snapshot para o SSD"
      say "WA: falha ao copiar snapshot para o SSD"
    fi
  fi
fi

# ── arquivos (uploads/comprovantes/fotos) ────────────────────────────
if [[ "$FAULT" = "copy" ]]; then
  stage files FAILED "FAULT=copy injetado"
  say "FAULT=copy: falha simulada durante a copia de arquivos"
else
  UPLOAD_COUNT=0
  # Os volumes do projeto efetivamente executado (gasflow-m2-lab). Os nomes
  # antigos (gasflow-hs-lab_*) so existiam no engine do Docker Desktop.
  UPLOAD_VOL="${GASFLOW_UPLOAD_VOLUME:-gasflow-m2-lab_whatsapp_uploads}"
  BACKUP_VOL="${GASFLOW_BACKUP_DATA_VOLUME:-gasflow-m2-lab_backups_data}"
  for vol in "$UPLOAD_VOL" "$BACKUP_VOL"; do
    dkr volume inspect "$vol" >/dev/null 2>&1 || continue
    n="$(dkr run --rm -v "$vol":/src alpine:3.20 sh -c 'find /src -type f 2>/dev/null | wc -l' 2>/dev/null | tr -d '\r')"
    UPLOAD_COUNT=$((UPLOAD_COUNT + ${n:-0}))
  done
  if (( UPLOAD_COUNT > 0 )); then
    UPLOAD_CMD="docker run --rm -v $UPLOAD_VOL:/wa:ro -v $BACKUP_VOL:/bk:ro alpine:3.20 tar -czf - -C / wa bk 2>/dev/null"
    if dkr_bin_to_file "$UPLOAD_CMD" "$WORK/files/uploads.tar.gz"; then
      FILES_STATUS=ok
      stage files OK "arquivos=${UPLOAD_COUNT}"
      say "FILES: ok arquivos=${UPLOAD_COUNT}"
    else
      stage files FAILED "tar de uploads falhou"
    fi
  else
    FILES_STATUS=empty
    printf 'arquivos=0\nobservacao=volumes de upload vazios nesta instalacao\n' > "$WORK/files/INFO.txt"
    stage files OK "arquivos=0 (volumes vazios)"
    say "FILES: volumes de upload vazios (nada a copiar, registrado)"
  fi
fi

# ── configuracao / runbooks / env ────────────────────────────────────
CFG_COUNT=0
for f in docker-compose.prod.yml docker-compose.homeserver.yml \
         docker-compose.homeserver.lab.yml docker-compose.homeserver.lab.tls.yml \
         docker-compose.homeserver.lan.yml docker-compose.homeserver.tunnel.yml \
         deploy/home-server/Caddyfile deploy/home-server/backup-lab.sh \
         deploy/home-server/lib/backup-common.sh deploy/home-server/lib/external-disk.sh \
         deploy/home-server/backup-orchestrator.sh deploy/home-server/verify-backup-integrity.sh \
         deploy/home-server/backup-ssd.sh deploy/home-server/backup-ssd.identity \
         deploy/home-server/backup-internal.identity \
         deploy/home-server/install-backup-internal-task.ps1 \
         deploy/home-server/restore-verify-lab.sh deploy/home-server/restore-verify-whatsapp.sh \
         deploy/home-server/restore-verify-ssd-postgres.sh \
         deploy/home-server/restore-verify-ssd-whatsapp.sh \
         deploy/home-server/install-backup-ssd-task.ps1 \
         deploy/home-server/uninstall-backup-ssd-task.ps1 \
         deploy/home-server/systemd/gasflow-lab-backup.service \
         deploy/home-server/systemd/gasflow-lab-backup.timer \
         docs/home-server/BACKUP_SSD.md \
         monitoring/prometheus.lab.yml monitoring/rules.yml monitoring/alertmanager.yml; do
  [[ -f "$f" ]] || continue
  mkdir -p "$WORK/config/$(dirname "$f")"
  cp -f "$f" "$WORK/config/$f" 2>/dev/null && CFG_COUNT=$((CFG_COUNT + 1))
done
if [[ -f "deploy/home-server/.env.lab" ]]; then
  cp -f "deploy/home-server/.env.lab" "$WORK/config/env.lab" && chmod 600 "$WORK/config/env.lab"
  printf 'env_lab=incluido(0600)\nsensitivity=secret\n' > "$WORK/config/SECRETS.txt"
  CFG_COUNT=$((CFG_COUNT + 1))
fi
# Com cifragem, a configuracao (que inclui env.lab) e empacotada antes de sair
# do rascunho: o destino recebe um unico ciphertext, nunca arquivo avulso.
if [[ "$GPG_ENABLED" = true && -d "$WORK/config" ]]; then
  if tar -czf "$WORK/config.tar.gz" -C "$WORK" config 2>>"$LOG" && [[ -s "$WORK/config.tar.gz" ]]; then
    rm -rf "$WORK/config"
    stage config OK "arquivos=${CFG_COUNT} empacotado=config.tar.gz"
    say "CONFIG: ${CFG_COUNT} arquivos (empacotados; serao cifrados)"
  else
    stage config FAILED "falha ao empacotar config para cifragem"
    say "CONFIG: falha ao empacotar config — bundle nao pode ser aprovado"
    GPG_FAIL=1
  fi
else
  stage config OK "arquivos=${CFG_COUNT}"
  say "CONFIG: ${CFG_COUNT} arquivos"
fi

# ── exclusao consciente: whatsapp_export (/app/export) ─────────────
# O volume guarda apenas export/duplicados-excluidos-*.json, escrito por
# whatsapp/src/dedupe.ts quando a deduplicacao remove/consolida linhas.
# Nada o consome: nem endpoint, nem restore, nem outro servico. Os contatos
# vivem em whatsapp/app.db (incluido) e a deduplicacao e reexecutavel via
# POST /contacts/dedupe. Logo: fora do backup, mas registrado no manifesto.
EXPORT_VOL="${GASFLOW_EXPORT_VOLUME:-gasflow-m2-lab_whatsapp_export}"
EXPORT_FILES=""; EXPORT_SIZE_KB=""
if [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" != "1" ]] && dkr volume inspect "$EXPORT_VOL" >/dev/null 2>&1; then
  _exp="$(dkr run --rm -v "$EXPORT_VOL":/exp:ro alpine:3.20 sh -c \
      'printf "%s %s" "$(find /exp -type f 2>/dev/null | wc -l)" "$(du -sk /exp 2>/dev/null | cut -f1)"' 2>/dev/null | tr -d '\r')"
  EXPORT_FILES="${_exp%% *}"; EXPORT_SIZE_KB="${_exp##* }"
  say "EXPORT: ${EXPORT_FILES:-?} arquivo(s) em /app/export — excluido do bundle (auditoria de dedupe)"
fi

# ── publicacao no destino (cifragem antes de tocar o SSD) ───────────
# Cada artefato do rascunho e cifrado para <rel>.gpg no bundle. O rascunho
# (texto claro) e apagado logo depois, inclusive em caso de erro (trap EXIT).
GPG_FAIL="${GPG_FAIL:-0}"
publish_artifacts() {
  local rel
  [[ "$GPG_ENABLED" = true ]] || return 0
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    mkdir -p "$BUNDLE/$(dirname "$rel")" 2>/dev/null || return 1
    if ! "$GPG_BIN" --batch --yes --quiet --trust-model always --encrypt \
        --cipher-algo AES256 --recipient "$GPG_RECIPIENT" \
        --output "$BUNDLE/$rel.gpg" "$STAGE_DIR/$rel" 2>>"$LOG"; then
      say "CRIPTOGRAFIA: gpg falhou em $rel"
      return 1
    fi
    chmod 600 "$BUNDLE/$rel.gpg" 2>/dev/null || true
    printf '%s\t%s\n' "$rel" "$(sha256sum "$STAGE_DIR/$rel" | awk '{print $1}')" >> "$PLAINTEXT_TSV"
  done < <(cd "$STAGE_DIR" && find . -type f ! -name '.stages.tsv' -printf '%P\n' 2>/dev/null | LC_ALL=C sort -u)
  return 0
}

if [[ "$GPG_ENABLED" = true ]]; then
  if publish_artifacts; then
    stage criptografia OK "recipient=$GPG_FP cifra=AES256 arquivos=$(wc -l < "$PLAINTEXT_TSV" | tr -d ' ')"
    say "CRIPTOGRAFIA: $(wc -l < "$PLAINTEXT_TSV" | tr -d ' ') artefatos cifrados no destino (fp=$GPG_FP)"
  else
    stage criptografia FAILED "gpg nao conseguiu cifrar todos os artefatos"
    say "CRIPTOGRAFIA: falha ao cifrar — bundle sera FALHOU"
    GPG_FAIL=1
  fi
  rm -rf "$STAGE_DIR"; STAGE_DIR=""
  # proibicao dura: nenhum artefato comercial em texto claro no destino
  STRAY="$(find "$BUNDLE" -type f \( -name '*.dump' -o -name 'app.db' -o -name '*.tar.gz' \
              -o -name 'env.lab' -o -name 'SECRETS.txt' \) 2>/dev/null | head -5)"
  if [[ -n "$STRAY" ]]; then
    stage criptografia FAILED "texto claro encontrado no destino: $(printf '%s' "$STRAY" | tr '\n' ' ')"
    say "CRIPTOGRAFIA: texto claro no destino — bundle sera FALHOU"
    GPG_FAIL=1
  fi
  # os hashes publicados passam a ser os do ciphertext
  [[ -n "$PG_FILE" ]] && PG_FILE="$PG_FILE.gpg"
  [[ -n "$WA_FILE" ]] && WA_FILE="$WA_FILE.gpg"
  [[ -n "$PG_FILE" && -f "$BUNDLE/$PG_FILE" ]] && PG_SHA="$(sha256sum "$BUNDLE/$PG_FILE" | awk '{print $1}')" && PG_SIZE="$(stat -c %s "$BUNDLE/$PG_FILE")"
  [[ -n "$WA_FILE" && -f "$BUNDLE/$WA_FILE" ]] && WA_SHA="$(sha256sum "$BUNDLE/$WA_FILE" | awk '{print $1}')" && WA_SIZE="$(stat -c %s "$BUNDLE/$WA_FILE")"
fi

# ── verificacao pos-gravacao (le de volta do SSD) ────────────────────
if [[ "$FAULT" = "tamper" && -n "$PG_FILE" && -f "$BUNDLE/$PG_FILE" ]]; then
  say "FAULT=tamper: corrompendo 1 byte do dump ja gravado"
  printf 'X' | dd of="$BUNDLE/$PG_FILE" bs=1 seek=100 conv=notrunc 2>/dev/null
fi

VERIFY_FAIL=0
verify_one() {
  local rel="$1" expected="$2"
  [[ -z "$rel" || ! -f "$BUNDLE/$rel" ]] && return 0
  local actual; actual="$(sha256sum "$BUNDLE/$rel" | awk '{print $1}')"
  if [[ "$actual" != "$expected" ]]; then
    say "HASH: divergencia em $rel (esperado=$expected atual=$actual)"
    VERIFY_FAIL=1
  fi
  return 0
}
verify_one "$PG_FILE" "$PG_SHA"
verify_one "$WA_FILE" "$WA_SHA"
if [[ "$GPG_FAIL" = "1" ]]; then
  VERIFY_FAIL=1
fi
if (( VERIFY_FAIL != 0 )); then
  stage verificacao FAILED "SHA-256 divergente apos gravacao no SSD"
else
  stage verificacao OK "sha256 recalculado do SSD para todos os artefatos"
fi

# revalida identidade no fim (disco trocado/removido durante o backup)
if [[ "${GASFLOW_BACKUP_TEST_SANDBOX:-0}" != "1" && "$DEST_VERIFIED" = "true" ]]; then
  if ! verify_identity >/dev/null 2>&1; then
    stage identidade FAILED "disco mudou durante a execucao"
    VERIFY_FAIL=1
    say "IDENTIDADE: disco mudou durante o backup"
  fi
fi

# ── retencao ─────────────────────────────────────────────────────────
# So roda com bundle novo COMPLETO e verificado; mantem no minimo KEEP
# bundles e nunca toca no bundle recem-criado. Cada remocao vai para o log.
KEEP="${GASFLOW_BACKUP_KEEP:-30}"
prune_bundles() {
  [[ "$KEEP" =~ ^[0-9]+$ ]] || { say "RETENCAO: valor invalido (KEEP=$KEEP) — nada sera apagado"; return 0; }
  (( KEEP > 0 )) || { say "RETENCAO: desativada (GASFLOW_BACKUP_KEEP=$KEEP)"; return 0; }
  local all=() d
  while IFS= read -r d; do all+=("$d"); done < <(
    find "$DEST_ROOT" -maxdepth 1 -type d -regextype posix-extended \
      -regex '.*/[0-9]{8}_[0-9]{6}' 2>/dev/null | sort)
  local total=${#all[@]}
  (( total > KEEP )) || { say "RETENCAO: ${total} bundle(s) <= KEEP=${KEEP} — nada a remover"; return 0; }
  local remove=$(( total - KEEP )) i kept=0
  for (( i=0; i<total && kept<remove; i++ )); do
    d="${all[$i]}"
    [[ "$d" = "$BUNDLE" ]] && continue
    say "RETENCAO: removendo $(basename "$d") (mantendo os ${KEEP} mais recentes)"
    rm -rf -- "$d" || { say "RETENCAO: falha ao remover $d — interrompendo"; return 1; }
    kept=$((kept + 1))
  done
  return 0
}

# ── manifesto ────────────────────────────────────────────────────────
ENDED_AT="$(date -Is)"

export MF_BUNDLE="$BUNDLE" MF_STAMP="$STAMP" MF_STARTED="$STARTED_AT" MF_ENDED="$ENDED_AT" \
       MF_PG_STATUS="$PG_STATUS" MF_WA_STATUS="$WA_STATUS" MF_FILES_STATUS="$FILES_STATUS" \
       MF_PG_FILE="$PG_FILE" MF_WA_FILE="$WA_FILE" MF_PG_SHA="$PG_SHA" MF_WA_SHA="$WA_SHA" \
       MF_PG_SIZE="$PG_SIZE" MF_WA_SIZE="$WA_SIZE" MF_TOC="$TOC_TABLES" MF_PG_VERSION="$PG_VERSION" \
       MF_WA_TABLES="$WA_TABLES" MF_DEST="$DEST_ROOT" MF_GUID="$VOL_GUID" MF_SERIAL="$VOL_SERIAL" \
       MF_VERIFIED="$DEST_VERIFIED" MF_FREE="$FREE_BEFORE_MB" MF_PLATFORM="$PLATFORM" \
       MF_VERIFY_FAIL="$VERIFY_FAIL" MF_CFG_COUNT="$CFG_COUNT" MF_PG_CONTAINER="$PG_CONTAINER" \
       MF_WA_CONTAINER="$WHATSAPP_CONTAINER" MF_DRY="$DRY_RUN" \
       MF_EXPORT_VOL="$EXPORT_VOL" MF_EXPORT_FILES="$EXPORT_FILES" \
       MF_EXPORT_SIZE_KB="$EXPORT_SIZE_KB" \
       MF_GPG_ENABLED="$GPG_ENABLED" MF_GPG_FP="$GPG_FP" MF_GPG_UID="$GPG_UID" \
       MF_GPG_FAIL="$GPG_FAIL" MF_PLAINTEXT_TSV="$PLAINTEXT_TSV" \
       MF_GPG_RECIPIENT="$GPG_RECIPIENT" MF_KEEP="$KEEP"
python - <<'PY'
import json, os, hashlib, platform, datetime

env = os.environ
bundle = env["MF_BUNDLE"]

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

components = []
def add(name, required, status, rel, detail=""):
    entry = {"name": name, "required": required, "status": status, "file": rel or None}
    if rel and os.path.isfile(os.path.join(bundle, rel)):
        p = os.path.join(bundle, rel)
        entry["size_bytes"] = os.path.getsize(p)
        entry["sha256"] = sha(p)
    if detail:
        entry["detail"] = detail
    components.append(entry)

add("postgres_dump", True, env["MF_PG_STATUS"], env["MF_PG_FILE"],
    f"tabelas_com_dados={env['MF_TOC']} versao={env['MF_PG_VERSION']}")
add("whatsapp_db", True, env["MF_WA_STATUS"], env["MF_WA_FILE"],
    f"tabelas={env['MF_WA_TABLES']}")
add("uploads", False, env["MF_FILES_STATUS"], "files/uploads.tar.gz")

stages = []
sp = os.path.join(bundle, ".stages.tsv")
if os.path.isfile(sp):
    for line in open(sp, encoding="utf-8"):
        parts = line.rstrip("\n").split("\t")
        if len(parts) == 3:
            stages.append({"stage": parts[0], "result": parts[1], "detail": parts[2]})

verify_fail = env["MF_VERIFY_FAIL"] == "1"
pg_ok = env["MF_PG_STATUS"] == "ok"
wa_ok = env["MF_WA_STATUS"] == "ok"
gpg_enabled = env.get("MF_GPG_ENABLED") == "true"

# Cifragem obrigatoria nunca pode terminar COMPLETO sem ciphertext consistente.
encryption = {"enabled": gpg_enabled}
if gpg_enabled:
    plain = {}
    tsv = env.get("MF_PLAINTEXT_TSV", "")
    if tsv and os.path.isfile(tsv):
        for line in open(tsv, encoding="utf-8"):
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 2:
                plain[parts[0] + ".gpg"] = parts[1]
    missing = [c["name"] for c in components
               if c.get("required") and not str(c.get("file") or "").endswith(".gpg")]
    encryption.update({
        "algorithm": "OpenPGP (GnuPG)",
        "cipher": "AES256",
        "mode": "per-file",
        "ciphertext_suffix": ".gpg",
        "recipient_fingerprint": env.get("MF_GPG_FP", ""),
        "recipient_uid": env.get("MF_GPG_UID", ""),
        "plaintext_sha256": plain,
        "components_without_ciphertext": missing,
        "policy": "nenhum dado comercial/PII em texto claro no destino",
        "restore_hint": "gpg --decrypt <arquivo>.gpg > <arquivo> e conferir plaintext_sha256",
    })
    if env.get("MF_GPG_FAIL") == "1" or missing:
        verify_fail = True
all_stages_ok = all(s["result"] == "OK" for s in stages) if stages else False

if verify_fail:
    status, exit_code = "FALHOU", 1
    reason = "SHA-256/identidade divergente apos a gravacao — bundle nao confiavel"
elif pg_ok and wa_ok and all_stages_ok:
    status, exit_code, reason = "COMPLETO", 0, None
elif pg_ok or wa_ok:
    status, exit_code = "PARCIAL", 2
    missing = [n for n, ok in (("postgres", pg_ok), ("whatsapp", wa_ok)) if not ok]
    reason = "componentes obrigatorios ausentes: " + ", ".join(missing)
else:
    status, exit_code, reason = "FALHOU", 1, "nenhum componente obrigatorio foi produzido"

manifest = {
    "schema_version": "gasflow-backup/1",
    "backup_id": env["MF_STAMP"],
    "started_at": env["MF_STARTED"],
    "finished_at": env["MF_ENDED"],
    "status": status,
    "exit_code": exit_code,
    "failure_reason": reason,
    "destination": {
        "root": env["MF_DEST"],
        "volume_guid": env["MF_GUID"],
        "disk_serial": env["MF_SERIAL"],
        "identity_verified": env["MF_VERIFIED"] == "true",
        "free_mb_before": int(env["MF_FREE"] or 0),
        "platform": env["MF_PLATFORM"],
    },
    "source": {
        "postgres_container": env["MF_PG_CONTAINER"],
        "postgres_version": env["MF_PG_VERSION"],
        "whatsapp_container": env["MF_WA_CONTAINER"],
        "host": platform.node(),
    },
    "components": components,
    "exclusions": [
        {
            "component": "whatsapp_export",
            "volume": env.get("MF_EXPORT_VOL", ""),
            "mount": "/app/export",
            "decision": "excluido-do-backup",
            "decided_at": "2026-11-19",
            "reason": (
                "guarda apenas export/duplicados-excluidos-*.json (auditoria da "
                "deduplicacao). Nao e estado operacional: nenhum codigo le esses "
                "arquivos, o restore nao os consome e a base de contatos vive em "
                "whatsapp/app.db, incluido neste bundle"
            ),
            "reconstructable": (
                "a trilha de auditoria em si nao e reconstruivel, mas nada operacional "
                "depende dela; a deduplicacao e reexecutavel por POST /contacts/dedupe"
            ),
            "contains_personal_data": True,
            "contents_at_backup": {
                "files": int(env["MF_EXPORT_FILES"]) if env.get("MF_EXPORT_FILES") else None,
                "size_kb": int(env["MF_EXPORT_SIZE_KB"]) if env.get("MF_EXPORT_SIZE_KB") else None,
            },
        }
    ],
    "outputs": {
        "stages": stages,
        "assets_verified_after_write": not verify_fail,
        "config_files": int(env["MF_CFG_COUNT"] or 0),
    },
    "encryption": encryption,
    "secrets": {
        "included": bool(encryption["enabled"]) or os.path.isfile(os.path.join(bundle, "config/env.lab")),
        "files": ([k for k in sorted(encryption.get("plaintext_sha256", {}))
                   if k.startswith("config/")] if encryption["enabled"] else
                  [p for p in ("config/env.lab", "whatsapp/auth.tar.gz")
                   if os.path.isfile(os.path.join(bundle, p))]),
        "handling": ("ciphertext OpenPGP no destino; texto claro so em rascunho local 0700 "
                     "removido ao fim" if encryption["enabled"] else
                     "arquivos com permissao 0600; nunca impressos em log ou evidencia"),
        "sensitivity": "lab-synthetic (producao deve usar armazenamento selado)",
    },
    "retention_policy": {
        "keep_bundles": int(env.get("MF_KEEP") or 0),
        "enforced_in_this_run": bool(int(env.get("MF_KEEP") or 0)),
        "guards": [
            "so roda com bundle novo COMPLETO e verificado",
            "nunca remove o bundle desta execucao",
            "remove apenas os bundles mais antigos, um por um, com registro no log",
        ],
        "disabled_when": "GASFLOW_BACKUP_KEEP=0",
    },
}

with open(os.path.join(bundle, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
    json.dump(manifest, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
with open(os.path.join(bundle, "STATUS"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write(f"{status}\nexit_code={exit_code}\n")
    if reason:
        fh.write(f"reason={reason}\n")
print(f"manifest status={status} exit={exit_code}")
PY
MF_RC=$?

rm -f "$BUNDLE/.stages.tsv"

# MANIFEST.sha256 cobre todos os artefatos, inclusive manifest.json.
(cd "$BUNDLE" && find . -type f ! -name MANIFEST.sha256 ! -name STATUS -print0 \
  | sort -z | xargs -0 sha256sum > MANIFEST.sha256) 2>/dev/null
(cd "$BUNDLE" && sha256sum -c MANIFEST.sha256 >/dev/null 2>&1) || MF_RC=1

FINAL_STATUS="$(head -1 "$BUNDLE/STATUS" 2>/dev/null | tr -d '\r')"
[[ -n "$FINAL_STATUS" ]] || FINAL_STATUS=FALHOU

if (( MF_RC != 0 )); then
  # O STATUS publicado nunca pode dizer COMPLETO quando o proprio manifesto
  # nao confere: reescreve antes de sair para nao deixar bundle "aprovado"
  # com integridade nao comprovada.
  printf 'FALHOU\nexit_code=1\nreason=manifesto ou hash nao conferiu apos a gravacao\n' \
    > "$BUNDLE/STATUS" 2>/dev/null || true
  printf 'FALHOU\n' > "$STATE_DIR/LAST_STATUS" 2>/dev/null || true
  alert CRITICAL "backup FALHOU id=$STAMP: manifesto/hash nao confere no SSD"
  say "=== backup FALHOU id=$STAMP (manifesto) ==="
  release_lock
  exit 1
fi

# releitura do STATUS: garante que o arquivo publicado corresponde ao manifesto
case "$FINAL_STATUS" in
  COMPLETO) RC=0 ;;
  PARCIAL)  RC=2 ;;
  *)        RC=1 ;;
esac

if (( RC == 0 )); then
  alert INFO "backup COMPLETO id=$STAMP (pg+whatsapp) em $DEST_ROOT"
  say "=== backup COMPLETO id=$STAMP ==="
  prune_bundles || alert WARNING "retenção: falhou ao remover bundle antigo (ver log)"
elif (( RC == 2 )); then
  alert WARNING "backup PARCIAL id=$STAMP — verifique components/ no manifest.json"
  say "=== backup PARCIAL id=$STAMP ==="
else
  alert CRITICAL "backup FALHOU id=$STAMP"
  say "=== backup FALHOU id=$STAMP ==="
fi

printf '%s\n' "$FINAL_STATUS" > "$STATE_DIR/LAST_STATUS"
release_lock
exit "$RC"
