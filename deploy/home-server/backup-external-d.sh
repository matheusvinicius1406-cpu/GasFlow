#!/usr/bin/env bash
# =====================================================================
# GasFlow LAB - copia externa verificavel para o SSD D: (M2.17-B)
#
# Produz um "bundle" recuperavel em /mnt/d/GasFlow-Backups/<timestamp>:
#   - dump logico do PostgreSQL (pg_dump -Fc), gerado DENTRO do container;
#   - configuracao Docker Compose + Caddyfile + scripts de backup/restore;
#   - configuracao de monitoramento (prometheus/grafana/alertmanager);
#   - arquivo de ambiente do LAB (chmod 600; segredos sinteticos);
#   - MANIFEST.sha256 + OK (marcador de bundle completo e verificado).
#
# Regras de seguranca:
#   - nunca copia diretorio ativo de PostgreSQL/Redis (so dump consistente);
#   - confere espaco livre antes de escrever;
#   - nao apaga bundles antigos por padrao (KEEP=0);
#   - falha com exit != 0 se qualquer etapa nao for comprovada;
#   - nao tenta "consertar" o SSD: se /mnt/d sumir, aborta e registra.
#
# Uso:
#   bash deploy/home-server/backup-external-d.sh --dry-run
#   bash deploy/home-server/backup-external-d.sh
#
# Env:
#   DEST_ROOT=/mnt/d/GasFlow-Backups   KEEP=0   MIN_FREE_MB=512
#   ENV_FILE=deploy/home-server/.env.lab
# =====================================================================
set -euo pipefail

# Os caminhos abaixo (compose, .env.lab, docs) sao relativos a raiz do
# repositorio. Ancorar na localizacao do proprio script evita gerar um bundle
# incompleto quando ele e chamado de outro diretorio (ex.: `bash /opt/gasflow/...`
# a partir de /root), que e justamente como a unit o executa.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

DEST_ROOT="${DEST_ROOT:-/mnt/d/GasFlow-Backups}"
KEEP="${KEEP:-0}"
MIN_FREE_MB="${MIN_FREE_MB:-512}"
ENV_FILE="${ENV_FILE:-deploy/home-server/.env.lab}"
PG_CONTAINER="${PG_CONTAINER:-gasflow-hs-lab-postgres}"
# Precisa ser uma variavel do proprio script: `VAR=x cmd` (prefixo inline) nao
# deixa VAR definida para as linhas seguintes, e com `set -u` o script morria
# em "$BACKUP_ROOT" logo apos gerar o dump.
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/gasflow-lab}"
export BACKUP_ROOT
DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

STAMP="$(date +%Y%m%d_%H%M%S)"
BUNDLE="$DEST_ROOT/$STAMP"
LOG_DIR="${LOG_DIR:-/var/log}"
LOG="$LOG_DIR/gasflow-external-backup.log"

say() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG" 2>/dev/null || printf '%s %s\n' "$(date -Is)" "$*"; }
die() { say "ERRO: $*"; exit 1; }

[[ "$PG_CONTAINER" == *-lab-* ]] || die "container '$PG_CONTAINER' nao e do LAB"

# 1) Destino existe e e gravavel? (drvfs some se o SSD desconectar)
[[ -d /mnt/d ]] || die "D: nao esta montado em /mnt/d (SSD desconectado?)"
touch /mnt/d/.gasflow-probe 2>/dev/null || die "D: sem permissao de escrita"
rm -f /mnt/d/.gasflow-probe

FREE_MB="$(df -Pm /mnt/d | awk 'NR==2 {print $4}')"
[[ "${FREE_MB:-0}" -ge "$MIN_FREE_MB" ]] || die "espaco livre em D: insuficiente (${FREE_MB}MB < ${MIN_FREE_MB}MB)"

docker inspect "$PG_CONTAINER" >/dev/null 2>&1 || die "container $PG_CONTAINER inexistente"
[[ "$(docker inspect -f '{{.State.Health.Status}}' "$PG_CONTAINER" 2>/dev/null || true)" == "healthy" ]] \
  || die "PostgreSQL do LAB nao esta healthy"

say "destino=$BUNDLE livre=${FREE_MB}MB dry_run=$DRY_RUN"
[ "$DRY_RUN" = "1" ] && { say "dry-run: nada foi escrito"; exit 0; }

mkdir -p "$BUNDLE"/{dump,config,docs}
chmod 700 "$DEST_ROOT" "$BUNDLE" || true

# 2) Dump logico consistente (fluxo oficial do backup-lab.sh, com hash/TOC)
bash "$(dirname "$0")/backup-lab.sh" || die "backup-lab.sh falhou"

LATEST_DUMP="$(ls -1t "$BACKUP_ROOT"/daily/gasflow_lab_*.dump 2>/dev/null | head -1 || true)"
[[ -n "$LATEST_DUMP" && -s "$LATEST_DUMP" ]] || die "nenhum dump encontrado em $BACKUP_ROOT/daily"
[[ -f "$LATEST_DUMP.sha256" ]] || die "dump sem hash .sha256"

cp -f "$LATEST_DUMP" "$BUNDLE/dump/" || die "copia do dump falhou (SSD desconectou?)"
cp -f "$LATEST_DUMP.sha256" "$BUNDLE/dump/" || die "copia do hash falhou"
(cd "$BUNDLE/dump" && sha256sum -c "$(basename "$LATEST_DUMP").sha256") \
  || die "hash do dump NAO confere no destino"

# 3) Configuracao necessaria para reconstruir o ambiente
for f in docker-compose.prod.yml docker-compose.homeserver.yml \
         docker-compose.homeserver.lab.yml docker-compose.homeserver.lab.tls.yml \
         docker-compose.homeserver.lan.yml docker-compose.homeserver.tunnel.yml \
         deploy/home-server/Caddyfile deploy/home-server/backup-lab.sh \
         deploy/home-server/restore-verify-lab.sh deploy/home-server/install-lab-backup-timer.sh \
         deploy/home-server/systemd/gasflow-lab-backup.service \
         deploy/home-server/systemd/gasflow-lab-backup.timer \
         monitoring/prometheus.lab.yml monitoring/prometheus.yml monitoring/rules.yml \
         monitoring/alertmanager.yml; do
  [[ -f "$f" ]] || { say "AVISO: ausente, ignorado: $f"; continue; }
  mkdir -p "$BUNDLE/config/$(dirname "$f")"
  cp -f "$f" "$BUNDLE/config/$f" || die "copia de $f falhou"
done
if [[ -d monitoring/grafana ]]; then
  mkdir -p "$BUNDLE/config/monitoring"
  cp -a monitoring/grafana "$BUNDLE/config/monitoring/" || die "copia do Grafana falhou"
fi

# 4) Ambiente do LAB (segredos sinteticos) - nunca legivel por outros usuarios
if [[ -f "$ENV_FILE" ]]; then
  cp -f "$ENV_FILE" "$BUNDLE/config/env.lab" || die "copia do env falhou"
  chmod 600 "$BUNDLE/config/env.lab"
else
  say "AVISO: $ENV_FILE ausente - bundle seguira sem env"
fi

# 5) Runbooks de recuperacao (texto, sem segredos)
for f in docs/home-server/HOME_SERVER_NETWORK.md docs/home-server/OPERATIONS.md \
         docs/m2-campaign/M2_HOME_SERVER_LAB.md docs/m2-campaign/M2_16_CHECKPOINT_REPORT.md; do
  [[ -f "$f" ]] || continue
  mkdir -p "$BUNDLE/docs/$(dirname "$f")"
  cp -f "$f" "$BUNDLE/docs/$f" || die "copia de $f falhou"
done

# 6) Manifesto + verificacao integral
(cd "$BUNDLE" && find . -type f ! -name MANIFEST.sha256 ! -name OK -print0 \
  | sort -z | xargs -0 sha256sum > MANIFEST.sha256) || die "geracao do manifesto falhou"
(cd "$BUNDLE" && sha256sum -c MANIFEST.sha256 >/dev/null) || die "manifesto NAO confere"

TABLES="$(docker exec "$PG_CONTAINER" sh -lc \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select count(*) from information_schema.tables where table_schema='"'"'public'"'"'"')"
{
  printf 'bundle=%s\n' "$STAMP"
  printf 'created=%s\n' "$(date -Is)"
  printf 'host=%s\n' "$(hostname)"
  printf 'tables=%s\n' "$TABLES"
} > "$BUNDLE/OK"

say "OK bundle=$(basename "$BUNDLE") dump=$(basename "$LATEST_DUMP") size=$(stat -c %s "$BUNDLE/dump/$(basename "$LATEST_DUMP")") sha256=$(cut -d' ' -f1 "$BUNDLE/dump/$(basename "$LATEST_DUMP").sha256")"

# 7) Retencao OPCIONAL: so remove bundles com OK + manifesto valido.
if [[ "$KEEP" -gt 0 ]]; then
  mapfile -t bundles < <(ls -1dt "$DEST_ROOT"/*/ 2>/dev/null || true)
  total="${#bundles[@]}"
  if (( total > KEEP )); then
    for ((i = KEEP; i < total; i++)); do
      b="${bundles[$i]}"
      if [[ -f "${b}OK" ]] && (cd "$b" && sha256sum -c MANIFEST.sha256 >/dev/null 2>&1); then
        rm -rf -- "$b" && say "retencao: removido $(basename "$b")"
      else
        say "retencao: preservado $(basename "$b") (sem OK/manifesto valido)"
      fi
    done
  fi
else
  say "retencao=desativada (KEEP=0): nenhum bundle antigo foi removido"
fi

say "fim: copia externa verificada"
