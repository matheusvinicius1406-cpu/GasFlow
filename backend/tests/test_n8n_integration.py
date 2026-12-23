"""Etapa 4 — validação estática da stack n8n e dos workflows exportáveis.

Não sobe container nem executa workflow. Garante:
- o n8n fica em compose separado, com versão pinada, banco próprio e sem
  exposição pública (porta apenas em 127.0.0.1);
- segredos não estão versionados em workflows nem no example;
- os workflows são JSON válidos, inativos, somente leitura na API do GasFlow
  e não contêm webhook público/credenciais em texto;
- a documentação/runbook existe.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE = REPO_ROOT / "docker-compose.n8n.yml"
ENV_EXAMPLE = REPO_ROOT / ".env.n8n.example"
WORKFLOW_DIR = REPO_ROOT / "automations" / "n8n" / "workflows"
DOC = REPO_ROOT / "docs" / "architecture" / "N8N_INTEGRATION.md"

SECRET_PATTERN = re.compile(
    r"(?i)(password|passwd|secret|token|api[_-]?key|encryption[_-]?key)\s*[:=]\s*['\"]?(?!CHANGE_ME|\$\{|<)[A-Za-z0-9_\-./+=]{12,}"
)
BEARER_PATTERN = re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-./+=]{10,}")


def _read(path: Path) -> str:
    assert path.exists(), f"{path.name} ausente"
    return path.read_text(encoding="utf-8")


def _workflows() -> list[tuple[Path, dict]]:
    files = sorted(WORKFLOW_DIR.glob("*.json"))
    assert files, "nenhum workflow exportável encontrado"
    result = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:  # pragma: no cover - mensagem explícita
            pytest.fail(f"workflow inválido {path.name}: {exc}")
        result.append((path, data))
    return result


# ── Compose ─────────────────────────────────────────────────────────


def test_compose_pins_exact_n8n_version() -> None:
    compose = _read(COMPOSE)
    assert "docker.n8n.io/n8nio/n8n:${N8N_VERSION:-3.7.4}" in compose
    env = _read(ENV_EXAMPLE)
    assert "N8N_VERSION=3.7.4" in env
    assert ":latest" not in compose and ":stable" not in compose


def test_compose_requires_encryption_key_and_db_password() -> None:
    compose = _read(COMPOSE)
    assert "N8N_ENCRYPTION_KEY:?" in compose
    assert "N8N_POSTGRES_PASSWORD:?" in compose
    env = _read(ENV_EXAMPLE)
    assert "N8N_ENCRYPTION_KEY=CHANGE_ME" in env
    assert "N8N_POSTGRES_PASSWORD=CHANGE_ME" in env


def _service_block(compose: str, name: str) -> str:
    match = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [A-Za-z0-9_.-]+:|\Z)", compose, re.M | re.S)
    assert match, f"service {name!r} ausente no compose"
    return match.group(0)


def test_n8n_admin_port_is_local_only() -> None:
    compose = _read(COMPOSE)
    n8n_block = _service_block(compose, "n8n")
    assert '"127.0.0.1:5678:5678"' in n8n_block
    assert '"5678:5678"' not in n8n_block.replace('"127.0.0.1:5678:5678"', "")
    assert '"0.0.0.0:' not in compose
    # O compose do n8n não declara proxy público (Caddy/nginx).
    assert not re.search(r"^  caddy:\s*$", compose, re.M)
    assert "reverse_proxy" not in compose


def test_n8n_has_own_postgres_and_isolation() -> None:
    compose = _read(COMPOSE)
    assert "n8n-postgres:" in compose
    assert "postgres:16-alpine" in compose
    assert "gasflow-home-server_internal" in compose
    assert "internal: true" in compose
    assert "n8n_postgres_data" in compose
    assert "n8n_data:/home/node/.n8n" in compose
    assert "no-new-privileges:true" in compose
    assert "privileged:" not in compose
    assert "/var/run/docker.sock" not in compose
    assert "N8N_BLOCK_ENV_ACCESS_IN_NODE=true" in compose
    assert "N8N_DIAGNOSTICS_ENABLED=false" in compose
    assert "security_opt:" in compose
    assert "depends_on:" in compose
    assert "condition: service_healthy" in compose


def test_n8n_resource_limits_fit_home_server() -> None:
    compose = _read(COMPOSE)
    limits = [int(m) * (1024 if u == "G" else 1) for m, u in re.findall(r"memory:\s*(\d+)([MG])", compose)]
    assert len(limits) == 2, "n8n e n8n-postgres precisam de limite explícito"
    assert sum(limits) <= 1024, "stack n8n deve caber em ~1 GB"


def test_n8n_compose_config_is_valid() -> None:
    if shutil.which("docker") is None:
        pytest.skip("docker indisponível neste host")
    res = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "--env-file",
            str(ENV_EXAMPLE),
            "config",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, f"docker compose config falhou: {res.stderr[:500]}"
    assert "127.0.0.1:5678:5678" in res.stdout or "host_ip: 127.0.0.1" in res.stdout


# ── Workflows ───────────────────────────────────────────────────────


def test_workflows_are_valid_inactive_and_have_connections() -> None:
    for path, data in _workflows():
        assert data.get("name"), f"{path.name}: name obrigatório"
        assert data.get("active") is False, f"{path.name}: workflow precisa iniciar inativo"
        nodes = data.get("nodes") or []
        assert len(nodes) >= 3, f"{path.name}: fluxo incompleto"
        names = {node["name"] for node in nodes}
        for node in nodes:
            assert node.get("type", "").startswith("n8n-nodes-base."), f"{path.name}: tipo inesperado"
            assert node.get("type") != "n8n-nodes-base.webhook", f"{path.name}: webhook público proibido"
            assert node.get("type") != "n8n-nodes-base.executeCommand", f"{path.name}: shell proibido"
        connections = data.get("connections") or {}
        assert connections, f"{path.name}: sem conexões"
        for source, output in connections.items():
            assert source in names, f"{path.name}: conexão de nó inexistente {source}"
            for branch in output.get("main", []):
                for target in branch:
                    assert target["node"] in names, f"{path.name}: destino inexistente {target['node']}"


def test_workflows_have_no_secrets_and_no_public_webhook() -> None:
    for path, data in _workflows():
        text = json.dumps(data, ensure_ascii=False)
        assert not SECRET_PATTERN.search(text), f"{path.name}: possível segredo embutido"
        assert not BEARER_PATTERN.search(text), f"{path.name}: Bearer token embutido"
        assert "http://backend:8000" in text, f"{path.name}: deve usar backend pela rede interna"
        assert "http://" not in text.replace("http://backend:8000", ""), f"{path.name}: URL externa inesperada"
        # Credenciais são referências por nome/id, sem valor.
        for node in data["nodes"]:
            creds = node.get("credentials") or {}
            for cred in creds.values():
                assert isinstance(cred.get("name"), str) and cred["name"], "credencial sem nome"
                assert "value" not in cred and "data" not in cred


def test_workflows_use_expected_readonly_endpoints() -> None:
    by_name = {path.name: data for path, data in _workflows()}
    urls = {
        name: [
            node.get("parameters", {}).get("url", "")
            for node in data["nodes"]
            if node.get("type") == "n8n-nodes-base.httpRequest"
        ]
        for name, data in by_name.items()
    }
    assert urls["01-service-health-alert.json"] == ["http://backend:8000/ready"]
    assert urls["02-low-stock-alert.json"] == ["http://backend:8000/inventory/?stock_status=LOW_STOCK"]
    assert urls["03-daily-operations-digest.json"] == ["http://backend:8000/dashboard"]
    # Somente GET (sem nenhum método de escrita).
    for _, data in by_name.items():
        for node in data["nodes"]:
            if node.get("type") == "n8n-nodes-base.httpRequest":
                assert node.get("parameters", {}).get("method", "GET").upper() == "GET"


def test_workflows_require_credentials_by_reference() -> None:
    token_workflows = {"02-low-stock-alert.json", "03-daily-operations-digest.json"}
    for path, data in _workflows():
        if path.name not in token_workflows:
            continue
        http_nodes = [n for n in data["nodes"] if n.get("type") == "n8n-nodes-base.httpRequest"]
        assert http_nodes
        node = http_nodes[0]
        assert node["parameters"].get("authentication") == "genericCredentialType"
        assert node["parameters"].get("genericAuthType") == "httpHeaderAuth"
        assert "httpHeaderAuth" in node.get("credentials", {})


# ── Documentação / runbook ─────────────────────────────────────────


def test_n8n_documentation_has_required_sections() -> None:
    text = _read(DOC)
    for marker in (
        "Arquitetura",
        "Segurança",
        "Backup e restauração",
        "Runbook",
        "Limitações",
        "não implantados",
    ):
        assert marker.lower() in text.lower(), f"documento sem seção/conteúdo: {marker}"
    assert "CHANGE_ME" in text or "Change_me" in text
