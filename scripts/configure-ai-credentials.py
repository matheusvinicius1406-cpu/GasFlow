#!/usr/bin/env python3
"""Configuração segura das credenciais do GasFlow AI no Home Server.

Regras de segurança aplicadas por este script:

- O destino **não** é escolhido livremente: precisa ser exatamente o arquivo de
  ambiente que a instalação ativa do Home Server carrega. A prova é feita lendo
  a unidade systemd da stack, o script de inicialização que ela executa e a
  diretiva ``--env-file`` usada no ``docker compose``.
- Não cria arquivo por padrão e não sobrescreve credencial já preenchida.
- Entrada sempre oculta (``getpass``); ENTER vazio pula a credencial.
- Gravação atômica no mesmo diretório, com permissão 0600 e dono preservado.
- Nenhum valor é impresso, registrado ou passado por argumento de linha de
  comando.
- Não realiza nenhuma chamada aos provedores: configurar não é homologar.

Uso no Home Server (WSL2, distribuição GasFlow-HS, como root):

    python3 scripts/configure-ai-credentials.py --check
    python3 scripts/configure-ai-credentials.py --env-file <caminho provado>

O script recusa execução sem terminal interativo e recusa qualquer caminho que
a configuração ativa não comprove.
"""

import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Segredos: sempre com entrada oculta, nesta ordem.
SECRETS = [
    ("OPENROUTER_API_KEY", "OpenRouter API Key"),
    ("GEMINI_API_KEY", "Google Gemini API Key"),
    ("CLOUDFLARE_API_TOKEN", "Cloudflare API Token"),
    ("SAMBANOVA_API_KEY", "SambaNova API Key"),
    ("GROQ_API_KEY", "GroqCloud API Key"),
    ("COHERE_API_KEY", "Cohere API Key"),
    ("ZAI_API_KEY", "Z.AI API Key"),
]

NON_SECRET_KEYS = (
    "CLOUDFLARE_ACCOUNT_ID",
    "CLOUDFLARE_AI_WORKER_URL",
    "ZAI_MODEL",
)

SYSTEMD_UNIT = "gasflow-lab-stack.service"


class ConfigError(RuntimeError):
    """Falha de configuração: interrompe antes de qualquer gravação."""


# ---------------------------------------------------------------- descoberta


def _run(cmd: list[str]) -> str:
    """Executa um comando local sem shell e devolve stdout (sem revelar env)."""
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ConfigError(f"não foi possível executar {' '.join(cmd)}: {exc}") from exc
    if completed.returncode != 0:
        raise ConfigError(f"comando falhou ({completed.returncode}): {' '.join(cmd)}")
    return completed.stdout


def _unit_text() -> str:
    if shutil.which("systemctl") is None:
        raise ConfigError(
            "systemctl não encontrado: rode este script na distribuição WSL2 do "
            "Home Server (GasFlow-HS), não no Windows."
        )
    try:
        return _run(["systemctl", "cat", SYSTEMD_UNIT])
    except ConfigError as exc:
        raise ConfigError(
            f"unidade {SYSTEMD_UNIT} não encontrada nesta instalação; não é "
            "possível provar qual arquivo de ambiente a stack usa."
        ) from exc


def _resolve_repo_root(
    unit: str, script_path: Path, evidence: list[str]
) -> Path | None:
    match = re.search(
        r"^Environment=\"?GASFLOW_REPO_ROOT=([^\"\n]+)\"?", unit, re.MULTILINE
    )
    if match:
        repo_root = Path(match.group(1).strip())
        evidence.append(f"systemd: GASFLOW_REPO_ROOT={repo_root}")
        return repo_root
    candidate = script_path.parent.parent
    if (candidate / "docker-compose.prod.yml").exists():
        evidence.append(f"script: raiz deduzida={candidate}")
        return candidate
    return None


def _resolve_env_file(script: str, repo_root: Path | None, evidence: list[str]) -> Path:
    env_line = re.search(r"^ENV_FILE=\"?([^\"\n]+)\"?", script, re.MULTILINE)
    if not env_line:
        raise ConfigError(
            "o script de inicialização não define ENV_FILE; não há como provar "
            "o destino."
        )
    raw_env_file = env_line.group(1).strip()
    if "$REPO_ROOT" in raw_env_file:
        if repo_root is None:
            raise ConfigError(
                "ENV_FILE usa $REPO_ROOT, mas a raiz do repositório não foi "
                "definida em GASFLOW_REPO_ROOT."
            )
        env_path = Path(raw_env_file.replace("$REPO_ROOT", str(repo_root)))
    else:
        env_path = Path(raw_env_file)
    evidence.append(f"script: ENV_FILE={env_path}")

    if '--env-file "$ENV_FILE"' not in script:
        raise ConfigError(
            'o script de inicialização não passa --env-file "$ENV_FILE" ao '
            "docker compose; o arquivo não pode ser comprovado."
        )
    evidence.append('script: docker compose usa --env-file "$ENV_FILE"')
    if not env_path.is_absolute():
        raise ConfigError(f"ENV_FILE não é absoluto: {env_path}")
    return env_path


def discover_active_env_file() -> tuple[Path, list[str]]:
    """Descobre o arquivo de ambiente realmente usado pela stack ativa."""
    evidence: list[str] = [f"systemd: unidade {SYSTEMD_UNIT} existe"]
    unit = _unit_text()

    exec_start = re.search(r"^ExecStart=(.+)$", unit, re.MULTILINE)
    if not exec_start:
        raise ConfigError(f"{SYSTEMD_UNIT} não declara ExecStart.")
    script_path = Path(exec_start.group(1).strip().split()[0])
    if not script_path.is_absolute() or not script_path.exists():
        raise ConfigError(f"script de inicialização não encontrado: {script_path}")
    evidence.append(f"systemd: ExecStart={script_path}")

    script = script_path.read_text(encoding="utf-8", errors="replace")
    repo_root = _resolve_repo_root(unit, script_path, evidence)
    env_path = _resolve_env_file(script, repo_root, evidence)

    real = Path(os.path.realpath(env_path))
    if env_path.resolve(strict=False) != real:
        evidence.append(f"realpath: {real}")
    return real, evidence


# ------------------------------------------------------------------ arquivo


def _read_raw(path: Path) -> tuple[list[str], str]:
    if not path.exists():
        return [], "\n"
    raw = path.read_text(encoding="utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    return raw.splitlines(), newline


def current_value(lines: list[str], key: str) -> str:
    prefix = f"{key}="
    for line in lines:
        if line.startswith(prefix):
            return line[len(prefix) :].strip().strip("\"'")
    return ""


def set_value(lines: list[str], key: str, value: str) -> None:
    prefix = f"{key}="
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            lines[index] = f"{key}={value}"
            return
    lines.append(f"{key}={value}")


def write_atomic(path: Path, lines: list[str], newline: str) -> None:
    """Grava com 0600, dono preservado e troca atômica no mesmo diretório."""
    stat = path.stat() if path.exists() else None
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    payload = newline.join(lines).rstrip("\r\n") + newline
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if stat is not None and hasattr(os, "chown"):
            try:
                os.chown(tmp, stat.st_uid, stat.st_gid)
            except PermissionError:
                pass
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.chmod(path, 0o600)


# ------------------------------------------------------------------ entrada


def _require_tty() -> None:
    if not sys.stdin.isatty():
        raise ConfigError(
            "este script exige terminal interativo. Não execute por pipe, "
            "redirecionamento, CI ou automação. Nada foi gravado."
        )
    if os.name == "posix":
        try:
            fd = os.open("/dev/tty", os.O_RDWR)
        except OSError as exc:
            raise ConfigError(
                "terminal sem /dev/tty: entrada oculta indisponível. Nada foi gravado."
            ) from exc
        else:
            os.close(fd)


def _ask_secret(label: str) -> str:
    try:
        return getpass.getpass(f"{label} (entrada oculta; ENTER para pular): ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nEntrada interrompida. Nada foi gravado.")
        raise SystemExit(130) from None


def _ask_text(prompt: str) -> str:
    try:
        return input(f"{prompt}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nEntrada interrompida. Nada foi gravado.")
        raise SystemExit(130) from None


# ------------------------------------------------------------------- coleta


def _prompt_secrets(
    lines: list[str],
) -> tuple[set[str], list[str], list[str]]:
    provided: set[str] = set()
    skipped: list[str] = []
    already: list[str] = []
    for key, label in SECRETS:
        if current_value(lines, key):
            already.append(key)
            print(f"{label}: já configurada (preservada)")
            continue
        value = _ask_secret(label)
        if not value:
            skipped.append(key)
            continue
        set_value(lines, key, value)
        provided.add(key)
    return provided, skipped, already


def _prompt_non_secret(lines: list[str], provided: set[str]) -> None:
    if not provided:
        return
    if "ZAI_API_KEY" in provided and not current_value(lines, "ZAI_MODEL"):
        model = _ask_text(
            "Z.AI — modelo gratuito (glm-4.7-flash / glm-4.6v-flash / "
            "glm-4.5-flash; ENTER para deixar padrão)"
        )
        if model:
            set_value(lines, "ZAI_MODEL", model)
            provided.add("ZAI_MODEL")
    has_target = bool(
        current_value(lines, "CLOUDFLARE_ACCOUNT_ID")
        or current_value(lines, "CLOUDFLARE_AI_WORKER_URL")
    )
    if "CLOUDFLARE_API_TOKEN" not in provided or has_target:
        return
    account = _ask_text("Cloudflare — Account ID (ENTER se usar Worker URL)")
    if account:
        set_value(lines, "CLOUDFLARE_ACCOUNT_ID", account)
        provided.add("CLOUDFLARE_ACCOUNT_ID")
        return
    worker = _ask_text("Cloudflare — URL do Worker existente")
    if worker:
        set_value(lines, "CLOUDFLARE_AI_WORKER_URL", worker)
        provided.add("CLOUDFLARE_AI_WORKER_URL")


def collect(env_path: Path, allow_create: bool) -> int:
    lines, newline = _read_raw(env_path)
    if not env_path.exists() and not allow_create:
        raise ConfigError(
            f"{env_path} não existe. Confirme a instalação ativa ou use "
            "--create conscientemente. Nada foi gravado."
        )

    print()
    print("GASFlow AI — Configuração segura dos provedores")
    print("A instalação do Home Server foi identificada. Agora vamos configurar")
    print("somente as credenciais que estão faltando.")
    print("ENTER vazio pula. Nenhum valor será exibido.")
    print()

    provided, skipped, already = _prompt_secrets(lines)
    _prompt_non_secret(lines, provided)

    if provided:
        write_atomic(env_path, lines, newline)

    print()
    print("Resumo (apenas presença, nunca valores):")
    for key, _label in SECRETS:
        if key in already:
            state = "já configurada (preservada)"
        elif key in provided:
            state = "configurada agora"
        elif key in skipped:
            state = "ausente (pulada)"
        else:
            state = "ausente"
        print(f"  {key}: {state}")
    for key in NON_SECRET_KEYS:
        if key in provided:
            print(f"  {key}: configurada agora")

    print()
    print(f"Arquivo: {env_path}")
    print("Nenhuma chamada aos provedores foi feita; nenhum provedor foi ativado.")
    return 0


def check(env_path: Path) -> int:
    lines, _ = _read_raw(env_path)
    print(f"Arquivo: {env_path}")
    print(f"Existe: {'sim' if env_path.exists() else 'não'}")
    print("Estado (apenas presença, nunca valores):")
    for key, _label in SECRETS:
        value = current_value(lines, key)
        print(f"  {key}: {'PRESENTE' if value else 'AUSENTE'}")
    for key in NON_SECRET_KEYS:
        value = current_value(lines, key)
        print(f"  {key}: {'PRESENTE' if value else 'AUSENTE'}")
    for key in ("AI_ZERO_COST_ONLY", "AI_ALLOW_PAID_MODELS"):
        value = current_value(lines, key)
        print(f"  {key}: {value or 'AUSENTE (default seguro no código)'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Coleta credenciais do GasFlow AI com entrada oculta."
    )
    parser.add_argument(
        "--env-file",
        help="arquivo de ambiente provado pela configuração ativa do Home Server",
    )
    parser.add_argument(
        "--create",
        action="store_true",
        help="cria o arquivo comprovado se ele ainda não existir",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="apenas audita presença das variáveis; não lê nem grava credenciais",
    )
    args = parser.parse_args()

    try:
        active_path, evidence = discover_active_env_file()
        print("Configuração ativa do Home Server (evidências, sem segredos):")
        for item in evidence:
            print(f"  - {item}")
        print(f"  => arquivo de ambiente real: {active_path}")

        if args.env_file:
            informed = Path(os.path.realpath(Path(args.env_file)))
            if informed != active_path:
                raise ConfigError(
                    "caminho informado não é o arquivo usado pela instalação "
                    f"ativa ({informed} != {active_path}). Recusado; nada foi "
                    "gravado."
                )
        else:
            if args.create:
                raise ConfigError("--create exige --env-file explícito.")

        if args.check:
            return check(active_path)

        _require_tty()
        return collect(active_path, allow_create=args.create)
    except ConfigError as exc:
        print(f"\nERRO: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
