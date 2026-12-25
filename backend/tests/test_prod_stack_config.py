"""
OPS-01A — invariantes de configuração da stack de produção (compose/env/monitoring).

Validação ESTÁTICA (não sobe serviço, não usa Docker daemon):

- O1: todo valor exigido pelo `docker-compose.prod.yml` com `${VAR:?...}`
  existe no `.env.production.example` e é documentado;
- O2: `/metrics` sai autenticado (secret `metrics_key` + Bearer no Prometheus)
  e o nginx da borda responde 404; Alertmanager assina o webhook com secret;
- Perfis: serviços de observabilidade ficam atrás de `--profile observability`
  (perfil Home Server 12 GB — o `up` padrão só sobe o core);
- Limits: a soma dos `deploy.resources.limits` do core cabe em ~4 GB e da
  stack completa em ~5 GB (12 GB de RAM com folra para o SO/docker);
- Volumes: todo diretório gravável dos services tem volume declarado;
- Smoke: `scripts/smoke-test.sh` cobre as regressões M1/O2.

O `docker compose config` roda apenas se o binário `docker` existir no host
(senário de CI local/agent) — com skip explícito quando indisponível.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE = REPO_ROOT / "docker-compose.prod.yml"
OFFICIAL_COMPOSE = REPO_ROOT / "docker-compose.home-server.yml"
ENV_EXAMPLE = REPO_ROOT / ".env.production.example"
CADDYFILE = REPO_ROOT / "deploy" / "home-server" / "Caddyfile"
PROMETHEUS = REPO_ROOT / "monitoring" / "prometheus.yml"
ALERTMANAGER = REPO_ROOT / "monitoring" / "alertmanager.yml"
NGINX_CONF = REPO_ROOT / "frontend" / "nginx.conf"
SMOKE = REPO_ROOT / "scripts" / "smoke-test.sh"

CORE_SERVICES = ("postgres", "redis", "backend", "frontend", "whatsapp")
OBS_SERVICES = ("prometheus", "alertmanager", "grafana")

# 12 GB de RAM: core precisa caber em ~4 GB; a stack completa (core + obs)
# em ~5 GB, deixando ~7 GB para SO, Docker Desktop/Engine e headroom.
CORE_LIMIT_BUDGET_MB = 4096
TOTAL_LIMIT_BUDGET_MB = 5120


def _read(path: Path) -> str:
    assert path.exists(), f"{path.name} ausente"
    return path.read_text(encoding="utf-8")


def _env_vars(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip()
    return values


def _service_block(compose: str, name: str) -> str:
    match = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [A-Za-z0-9_.-]+:|\Z)", compose, re.M | re.S)
    assert match, f"service {name!r} ausente no compose"
    return match.group(0)


def _memory_limits(compose: str) -> dict[str, int]:
    limits: dict[str, int] = {}
    current: str | None = None
    for line in compose.splitlines():
        header = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if header:
            current = header.group(1)
            continue
        memory = re.match(r"^\s+memory:\s*(\d+)([MG])\s*$", line)
        if memory and current:
            limits[current] = int(memory.group(1)) * (1024 if memory.group(2) == "G" else 1)
    return limits


# ── O1: variáveis exigidas existem no example ───────────────────────


def test_env_example_declares_every_required_var() -> None:
    compose = _read(COMPOSE)
    required = set(re.findall(r"\$\{([A-Z0-9_]+):\?", compose))
    required.discard("VAR")
    env = _env_vars(_read(ENV_EXAMPLE))
    missing = sorted(var for var in required if var not in env)
    assert not missing, f"variáveis exigidas pelo compose ausentes no example: {missing}"


def test_env_example_metrics_and_passwords_defaults() -> None:
    env = _env_vars(_read(ENV_EXAMPLE))
    assert env["METRICS_PUBLIC"] == "false", "O2: METRICS_PUBLIC precisa ser false no example"
    assert env["ALERTS_WEBHOOK_SECRET"] == "", "segredo do Alertmanager vazio por padrão (fail-closed)"
    for var in ("POSTGRES_PASSWORD", "ADMIN_PASSWORD", "MARCOS_GAS_API_KEY", "GRAFANA_ADMIN_PASSWORD"):
        assert env.get(var, "").startswith("CHANGE_ME"), f"{var} precisa de placeholder CHANGE_ME_*"
    assert env["BACKEND_WORKERS"].isdigit(), "BACKEND_WORKERS documentado (2 workers no Home Server)"


# ── O2: métricas autenticadas na origem e bloqueadas na borda ───────


# ── IA: a configuração chega ao container do backend ───────────────


def test_backend_receives_ai_configuration() -> None:
    """Regressão: `--env-file` interpola o Compose, não popula o container.

    Sem o `environment:` explícito o backend cai no default `mock` e a IA
    fica desligada em produção sem nenhum aviso (defeito reportado: `.env.lab`
    tinha configuração de IA que nunca chegava ao processo).
    """
    backend = _service_block(_read(COMPOSE), "backend")
    # Ollama foi removido do produto (não há inferência local). A política
    # vigente é o orquestrador multi-provedor de custo zero: as chaves abaixo
    # são as que o backend realmente lê (`app/core/config.py`).
    for var in (
        "AI_PROVIDER",
        "AI_ENABLED",
        "AI_TIMEOUT_SECONDS",
        "AI_MAX_TOKENS",
        "AI_TEMPERATURE",
        "AI_ZERO_COST_ONLY",
        "AI_ALLOW_PAID_MODELS",
        "AI_PROVIDER_PRIORITY",
        "AI_MAX_OUTPUT_TOKENS",
        "AI_REASONING_MAX_TOKENS",
        "AI_GLOBAL_DAILY_LIMIT",
        "AI_USER_DAILY_LIMIT",
        "AI_GLOBAL_RPM_LIMIT",
        "AI_MAX_CONCURRENT_REQUESTS",
        "AI_MAX_TOOL_ROUNDS",
        "AI_MAX_TOOLS_PER_REQUEST",
        "AI_CROSS_MODEL_REVIEW",
        "AI_HISTORY_RETENTION_DAYS",
        "AI_CIRCUIT_FAILURE_THRESHOLD",
        "AI_CIRCUIT_COOLDOWN_SECONDS",
        "OPENROUTER_BASE_URL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_PRIMARY_MODEL",
        "OPENROUTER_ADVANCED_MODEL",
        "OPENROUTER_FREE_FALLBACK_MODELS",
        "OPENROUTER_REFERER",
        "OPENROUTER_APP_TITLE",
        "GEMINI_ENABLED",
        "GEMINI_FREE_VERIFIED",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "GEMINI_BASE_URL",
        "GEMINI_DAILY_LIMIT",
        "GEMINI_SUPPORTS_VISION",
        "CLOUDFLARE_ENABLED",
        "CLOUDFLARE_FREE_VERIFIED",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_AI_MODEL",
        "CLOUDFLARE_AI_WORKER_URL",
        "CLOUDFLARE_DAILY_LIMIT",
        "SAMBANOVA_ENABLED",
        "SAMBANOVA_FREE_VERIFIED",
        "SAMBANOVA_API_KEY",
        "SAMBANOVA_MODEL",
        "SAMBANOVA_BASE_URL",
        "SAMBANOVA_DAILY_LIMIT",
        "GROQ_ENABLED",
        "GROQ_FREE_VERIFIED",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "GROQ_BASE_URL",
        "GROQ_DAILY_LIMIT",
        "GROQ_RPM_LIMIT",
        "ZAI_ENABLED",
        "ZAI_FREE_VERIFIED",
        "ZAI_API_KEY",
        "ZAI_MODEL",
        "ZAI_BASE_URL",
        "ZAI_DAILY_LIMIT",
        "COHERE_ENABLED",
        "COHERE_FREE_VERIFIED",
        "COHERE_API_KEY",
        "COHERE_MODEL",
        "COHERE_BASE_URL",
        "COHERE_DAILY_LIMIT",
        "COHERE_TRIAL_EXPIRATION",
    ):
        assert f"- {var}=${{{var}" in backend, f"backend não recebe {var} via environment do Compose"


def test_env_example_declares_ai_configuration() -> None:
    env = _env_vars(_read(ENV_EXAMPLE))
    for var in (
        "AI_PROVIDER",
        "AI_ENABLED",
        "AI_ZERO_COST_ONLY",
        "AI_ALLOW_PAID_MODELS",
        "AI_PROVIDER_PRIORITY",
        "AI_MAX_OUTPUT_TOKENS",
        "AI_REASONING_MAX_TOKENS",
        "OPENROUTER_PRIMARY_MODEL",
        "OPENROUTER_ADVANCED_MODEL",
        "GROQ_ENABLED",
        "GROQ_FREE_VERIFIED",
        "ZAI_ENABLED",
        "ZAI_FREE_VERIFIED",
    ):
        assert var in env, f"{var} ausente no .env.production.example"


def test_compose_does_not_wire_paid_ai_providers() -> None:
    """Política de custo US$ 0,00: nada de provedor potencialmente pago.

    OpenAI e Hugging Face continuam implementados no backend, mas sem
    credencial no container a rota fica fail-closed (AI_PROVIDER=mock/ollama).
    """
    compose = _read(COMPOSE)
    assert "OPENAI_API_KEY" not in compose, "credencial de provedor pago não pode ser propagada"
    assert "HF_TOKEN" not in compose, "credencial de provedor pago não pode ser propagada"


def test_official_compose_has_caddy_and_official_volumes() -> None:
    compose = _read(OFFICIAL_COMPOSE)
    caddyfile = _read(CADDYFILE)
    assert "container_name: gasflow-caddy" in compose
    assert "0.0.0.0:80->80" not in compose
    assert "- \"80:80\"" in compose
    assert "- \"443:443\"" in compose
    assert "name: gasflow-home-server_postgres_data" in compose
    assert "name: gasflow-home-server_caddy_data" in compose
    assert "tls internal" in caddyfile
    assert "redir https://{host}{uri} permanent" in caddyfile


def test_network_failover_and_zrok_scripts_are_fail_closed() -> None:
    repo_root = REPO_ROOT / "deploy" / "home-server"
    network = (repo_root / "network-failover.ps1").read_text(encoding="utf-8")
    zrok = (repo_root / "configure-zrok.ps1").read_text(encoding="utf-8")
    startup = (repo_root / "start-official.ps1").read_text(encoding="utf-8")
    sync_ssd = (repo_root / "sync-official-ssd.ps1").read_text(encoding="utf-8")
    assert "start-official.lock" in startup
    assert "ja esta operacional" in startup
    assert "Get-Process -Id $lockPid" in startup
    assert "alternateWifiProfiles" in network
    assert "LOCAL_ONLY" in network
    assert "ZROK_STATUS=DISABLED_OR_NOT_CONFIGURED" in zrok
    assert "ValidateSet(\"enable\", \"status\")" in zrok
    # Contrato atual: identidade por GUID/serial + marcador, ausencia vira exit
    # nao zero e dados sensiveis nunca sao copiados sem cifragem.
    assert "volume_guid" in sync_ssd
    assert "Get-SsdTarget" in sync_ssd
    assert "State = 'ABSENT'" in sync_ssd
    assert "Write-State $target.State" in sync_ssd
    assert "$exitCode = 4" in sync_ssd
    assert "ENCRYPTION_REQUIRED" in sync_ssd
    assert "DEST_CONFLICT" in sync_ssd
    assert "Test-BundleIntegrity" in sync_ssd
    assert "Move-Item" in sync_ssd
    assert "Remove-Item -LiteralPath $destDir" not in sync_ssd
    assert "/MIR" not in sync_ssd and "/PURGE" not in sync_ssd


def test_zrok_supervisor_is_single_instance_foreground_and_never_deletes_share() -> None:
    repo_root = REPO_ROOT / "deploy" / "home-server"
    supervisor = (repo_root / "start-zrok-share.ps1").read_text(encoding="utf-8")
    assert "#requires -Version 5.1" in supervisor
    assert "http://127.0.0.1:80" in supervisor
    assert "public:gasflow-server" in supervisor
    for flag in (
        "--headless",
        "--subordinate",
        "--share-token",
        "--backend-mode",
        "proxy",
        "--name-selection",
    ):
        assert flag in supervisor
    # Reaproveita o share ativo do controller via worker --subordinate --share-token.
    assert "list shares --json" in supervisor
    assert "ATTACH_EXISTING_SHARE" in supervisor
    assert "NO_EXISTING_SHARE_CREATE" in supervisor
    assert "RedirectStandardInput = $true" in supervisor
    # Lock atomico com identidade do dono e recuperacao de lock obsoleto.
    assert "FileMode]::CreateNew" in supervisor
    assert "processStartFileTimeUtc" in supervisor
    assert "STALE_LOCK_RECOVERED" in supervisor
    # Inspeciona linha de comando e arvore de processos (nao apenas Get-Process).
    assert "Win32_Process" in supervisor
    assert "ParentProcessId" in supervisor
    assert "Get-DescendantProcessIds" in supervisor
    assert "DUPLICATE_DETECTED" in supervisor
    # zrok permanece como filho direto do supervisor (sem Start-Process destacado).
    assert "System.Diagnostics.ProcessStartInfo" in supervisor
    assert "Start-Process" not in supervisor
    # Nunca remove/recria o share nem a reserva do nome.
    assert " delete " not in supervisor.lower()
    assert "delete share" not in supervisor.lower()
    assert "--force-agent" not in supervisor
    # Recuperacao controlada com backoff e log rotativo.
    assert "MaxRestartDelaySeconds" in supervisor
    assert "RECOVERY_SCHEDULED" in supervisor
    assert "Invoke-LogRotation" in supervisor
    assert "MaxLogBytes" in supervisor
    # Segredos nunca chegam aos logs: redacao no Write-Log e reparo historico.
    assert "function Protect-LogText" in supervisor
    assert "function Repair-HistoricalLogs" in supervisor
    assert "$Message = Protect-LogText -Text $Message" in supervisor
    assert "Repair-HistoricalLogs" in supervisor
    assert "'--share-token" in supervisor or "--share-token(?:\\s+|=)" in supervisor
    assert "tokens\\s*=" in supervisor
    assert "token\\s*=" in supervisor
    assert "ActiveShareToken" in supervisor


def test_zrok_supervisor_redacts_secrets_in_powershell() -> None:
    """Executa Protect-LogText no Windows PowerShell real e confirma a redacao."""
    import shutil
    import subprocess

    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        pytest.skip("PowerShell indisponivel neste ambiente")
    supervisor = (REPO_ROOT / "deploy" / "home-server" / "start-zrok-share.ps1").read_text(
        encoding="utf-8"
    )
    start = supervisor.index("function Protect-LogText")
    end = supervisor.index("function Repair-HistoricalLogs")
    function_text = supervisor[start:end]
    script = (
        "$script:ActiveShareToken = 'tokKnown123'\n"
        + function_text
        + "\n"
        + "$line = 'ATTACH_EXISTING_SHARE token=abc123 frontends=[x] target=http://127.0.0.1:80'\n"
        + "$line2 = 'START_ZROK mode=attach args=share public http://127.0.0.1:80 --subordinate --share-token xyz789'\n"
        + "$line3 = 'MULTIPLE_ACTIVE_SHARES count=2 tokens=[aaa111,bbb222]'\n"
        + "$line4 = 'ZROK_OUT share token tokKnown123 emitted'\n"
        + "foreach ($l in @($line, $line2, $line3, $line4)) { Protect-LogText -Text $l }\n"
    )
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    out = result.stdout
    for leaked in ("abc123", "xyz789", "aaa111", "bbb222", "tokKnown123"):
        assert leaked not in out, f"token vazou no log: {leaked}\n{out}"
    assert "<redacted>" in out
    assert "http://127.0.0.1:80" in out
    assert "ATTACH_EXISTING_SHARE" in out


def test_zrok_task_installer_is_persistent_single_instance() -> None:
    installer = (REPO_ROOT / "deploy" / "home-server" / "install-zrok-share-task.ps1").read_text(encoding="utf-8")
    assert "GasFlow Official Zrok Share" in installer
    assert "-AtLogOn" in installer
    assert "MultipleInstances IgnoreNew" in installer
    assert "ExecutionTimeLimit ([TimeSpan]::Zero)" in installer
    assert "RestartCount 3" in installer
    assert "RestartInterval (New-TimeSpan -Minutes 1)" in installer
    assert "RepetitionInterval" not in installer
    assert "New-ScheduledTaskTrigger -Once" not in installer
    assert "start-zrok-share.ps1" in installer
    assert "Register-ScheduledTask" in installer


def test_zrok_watchdog_is_independent_and_never_creates_share() -> None:
    repo_root = REPO_ROOT / "deploy" / "home-server"
    watchdog = (repo_root / "watchdog-zrok-share.ps1").read_text(encoding="utf-8")
    installer = (repo_root / "install-zrok-watchdog-task.ps1").read_text(encoding="utf-8")
    assert "#requires -Version 5.1" in watchdog
    assert "GasFlow Official Zrok Share" in watchdog
    assert "function Test-SupervisorAlive" in watchdog
    assert "function Test-ManagedWorkerAlive" in watchdog
    assert "processStartFileTimeUtc" in watchdog
    assert "HungThresholdRuns" in watchdog
    assert "CooldownSeconds" in watchdog
    assert "RECOVERY_TRIGGER" in watchdog
    assert "RECOVERY_SKIPPED" in watchdog
    assert "function Protect-LogText" in watchdog
    assert "function Write-WatchdogLog" in watchdog
    # O watchdog nunca cria/recria share nem reserva; apenas aciona a tarefa existente.
    assert "Start-ScheduledTask -TaskName $SupervisorTaskName" in watchdog
    assert "--headless" not in watchdog
    assert "--name-selection" not in watchdog
    assert "delete share" not in watchdog.lower()
    # O instalador do watchdog e separado do instalador principal do supervisor.
    assert "GasFlow Official Zrok Watchdog" in installer
    assert "GasFlow Official Zrok Share" in installer
    assert "MultipleInstances IgnoreNew" in installer
    assert "RepetitionInterval" in installer
    assert "watchdog-zrok-share.ps1" in installer
    assert "Register-ScheduledTask" in installer
    # A tarefa principal continua proibida de usar gatilho de repeticao.
    main_installer = (repo_root / "install-zrok-share-task.ps1").read_text(encoding="utf-8")
    assert "RepetitionInterval" not in main_installer


def test_zrok_watchdog_scripts_parse_in_powershell() -> None:
    """Valida sintaxe PowerShell 5.1 real dos scripts do watchdog."""
    import shutil
    import subprocess

    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        pytest.skip("PowerShell indisponivel neste ambiente")
    repo_root = REPO_ROOT / "deploy" / "home-server"
    for script_name in ("watchdog-zrok-share.ps1", "install-zrok-watchdog-task.ps1"):
        script_path = repo_root / script_name
        command = (
            "$e=$null; "
            "[System.Management.Automation.Language.Parser]::ParseFile('"
            + str(script_path)
            + "',[ref]$null,[ref]$e) | Out-Null; "
            "if($e.Count -gt 0){$e | ForEach-Object { $_.Message }; exit 1} else { 'PARSER_OK' }"
        )
        result = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, f"{script_name}: {result.stdout}\n{result.stderr}"
        assert "PARSER_OK" in result.stdout


def test_caddy_public_zrok_block_terminates_tls_without_redirect_loop() -> None:
    caddyfile = _read(CADDYFILE)
    assert "auto_https disable_redirects" in caddyfile
    match = re.search(r"http://gasflow-server\.shares\.zrok\.io\s*\{(.*?)\n\}", caddyfile, re.S)
    assert match, "bloco publico do zrok ausente no Caddyfile"
    block = match.group(1)
    assert "redir" not in block
    assert "reverse_proxy frontend:80" in block
    assert "header_up X-Forwarded-Proto https" in block
    assert "header_up -X-Forwarded-For" in block
    assert ":443" not in block


def test_compose_wires_metrics_secret() -> None:
    compose = _read(COMPOSE)
    secrets = compose[compose.index("\nsecrets:") :]
    assert "metrics_key:" in secrets
    assert "environment: METRICS_KEY" in secrets
    prometheus = _service_block(compose, "prometheus")
    assert "- metrics_key" in prometheus, "prometheus precisa montar o secret de métricas"
    assert "METRICS_PUBLIC=${METRICS_PUBLIC:-false}" in compose, "default fail-closed no compose"


def test_prometheus_scrapes_with_bearer_credentials_file() -> None:
    text = _read(PROMETHEUS)
    jobs = re.findall(r"- job_name:\s*(\S+)", text)
    assert set(jobs) == {"gasflow-backend", "gasflow-whatsapp"}
    assert text.count("credentials_file: /run/secrets/metrics_key") == len(jobs)
    assert text.count("type: Bearer") == len(jobs)


def test_nginx_returns_404_for_metrics() -> None:
    from tests.test_nginx_routing import route

    conf = _read(NGINX_CONF)
    for url in ("/metrics", "/metrics/", "/api/metrics"):
        assert route(conf, url) == ("404", None), f"{url} precisa morrer na borda"


def test_alertmanager_webhook_secret_is_mounted() -> None:
    compose = _read(COMPOSE)
    alertmanager = _service_block(compose, "alertmanager")
    assert "- alerts_secret" in alertmanager
    secrets = compose[compose.index("\nsecrets:") :]
    assert "environment: ALERTS_WEBHOOK_SECRET" in secrets
    config = _read(ALERTMANAGER)
    assert "credentials_file: /run/secrets/alerts_secret" in config, "webhook assinado com Bearer (fail-closed)"
    assert "send_resolved: true" in config


# ── Perfil Home Server 12 GB ────────────────────────────────────────


def test_observability_behind_profile_observability() -> None:
    compose = _read(COMPOSE)
    for name in OBS_SERVICES:
        block = _service_block(compose, name)
        assert 'profiles: ["observability"]' in block, f"{name} precisa estar atrás do profile"


def test_core_services_have_no_profile() -> None:
    compose = _read(COMPOSE)
    for name in CORE_SERVICES:
        assert "profiles:" not in _service_block(compose, name), f"{name} deve subir no up padrão"


def test_memory_limits_fit_home_server() -> None:
    limits = _memory_limits(_read(COMPOSE))
    for name in (*CORE_SERVICES, *OBS_SERVICES):
        assert name in limits, f"{name} sem deploy.resources.limits"
    core = sum(limits[name] for name in CORE_SERVICES)
    total = sum(limits.values())
    assert core <= CORE_LIMIT_BUDGET_MB, f"core soma {core} MB (limite {CORE_LIMIT_BUDGET_MB} MB)"
    assert total <= TOTAL_LIMIT_BUDGET_MB, f"stack soma {total} MB (limite {TOTAL_LIMIT_BUDGET_MB} MB)"


# ── Persistência: todo diretório gravável tem volume ────────────────

STATEFUL_MOUNTS = {
    "postgres": {"postgres_data": "/var/lib/postgresql/data"},
    "backend": {"backups_data": "/app/backups"},
    "whatsapp": {
        "whatsapp_data": "/app/data",
        "baileys_auth": "/app/baileys_auth",
        "whatsapp_uploads": "/app/uploads",
        "whatsapp_export": "/app/export",
    },
}


def test_stateful_dirs_have_declared_volumes() -> None:
    compose = _read(COMPOSE)
    declared = set(re.findall(r"^  ([a-z0-9_]+):\n    driver: local", compose, re.M))
    for service, mounts in STATEFUL_MOUNTS.items():
        block = _service_block(compose, service)
        for volume, container_path in mounts.items():
            assert f"- {volume}:{container_path}" in block, f"{service}: {container_path} sem volume"
            assert volume in declared, f"volume {volume} não declarado no topo do compose"


def test_legacy_wwebjs_auth_is_not_mounted() -> None:
    """Baileys é o único motor: o serviço não pode voltar a montar a sessão WWebJS."""
    compose = _read(COMPOSE)
    block = _service_block(compose, "whatsapp")
    assert "wwebjs_auth:/app" not in block, "mount legado wwebjs_auth reintroduzido no serviço"


def test_uploads_and_session_dirs_excluded_from_image() -> None:
    """Nada de mídia/sessão do host dentro da imagem (whatsapp/.dockerignore)."""
    dockerignore = _read(REPO_ROOT / "whatsapp" / ".dockerignore")
    for entry in ("data/", "baileys_auth/", "wwebjs_auth/", "uploads/", "export/"):
        assert entry in dockerignore, f"{entry} fora do .dockerignore vai para a imagem"


# ── Smoke pós-deploy cobre M1/O2 ────────────────────────────────────


def test_smoke_script_covers_edge_regressions() -> None:
    text = _read(SMOKE)
    expected = (
        (r'"\$BASE_URL/auth/me"\s+401', "M1: /auth/me raiz responde 401 (não a SPA)"),
        (r'"\$BASE_URL/driver/me"\s+401', "M1: /driver/me raiz responde 401 (não a SPA)"),
        (r'"\$BASE_URL/metrics"\s+404', "O2: /metrics bloqueado na borda"),
        (r'"\$BASE_URL/ready"\s+200', "M1: /ready de readiness via nginx"),
        (r'"\$BASE_URL/api/v1/health"\s+200', "M1: /api/v1/* sem strip no nginx"),
        (r'"\$BASE_URL/api/whatsapp/health"\s+401', "whatsapp /health exige Bearer (antes esperava 200)"),
    )
    for pattern, why in expected:
        assert re.search(pattern, text), f"smoke sem o check: {why}"
    assert '"$BASE_URL/docs"' not in text, "/docs é 404 em produção (DOCS_ENABLED=0) — quebrava o smoke"


# ── Validação real do compose (docker CLI disponível) ───────────────


@pytest.mark.parametrize("args", [(), ("--profile", "observability")])
def test_docker_compose_config_valid(args: tuple[str, ...]) -> None:
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("docker CLI indisponível no host")
    version = subprocess.run([docker, "compose", "version"], capture_output=True, text=True, timeout=60)
    if version.returncode != 0:
        pytest.skip("plugin docker compose indisponível")
    if not ENV_EXAMPLE.exists():
        pytest.skip(".env.production.example ausente")
    proc = subprocess.run(
        [docker, "compose", "-f", str(COMPOSE), "--env-file", str(ENV_EXAMPLE), *args, "config", "--quiet"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, f"docker compose config falhou:\n{proc.stdout}\n{proc.stderr}"
