"""Mobile version endpoint — check for APK updates.

Endpoint publico (sem auth) que o app mobile consulta no boot.

Fonte de verdade do contrato: `mobile/version.json` (o mesmo que o Gradle le
para `versionName`/`versionCode`). Dele sao gerados dois espelhos por
`mobile/scripts/sync-version.mjs`:

- `backend/app/presentation/api/mobile_version.json` — embutido na imagem do
  backend (o contexto de build e `./backend`);
- `mobile_version.json` na raiz do repositorio — compatibilidade com quem roda
  o backend a partir do checkout (dev/testes).

O endpoint nunca anuncia uma versao diferente da canonica: le o primeiro
espelho existente. Antes desta resolucao o container nao enxergava nenhum dos
dois arquivos (o contexto de build e `./backend`), caia no `_DEFAULT_VERSION`
e anunciava 1.2.1 enquanto o app era 1.2.3.

O caminho principal de OTA e o store proprio do GasFlow
(`https://.../updates/mobile/stable.json` e `/updates/releases/...`), sem
GitHub Releases/Pages. Este endpoint continua como contrato legado, apontando
para a mesma URL propria e a mesma integridade do store.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/mobile", tags=["mobile-update"])

APPLICATION_ID = "com.gasflowdriver"

_LEGACY_FILENAME = "mobile_version.json"
_CANONICAL_RELPATH = Path("mobile") / "version.json"

# Arquivo embutido na imagem: fica ao lado deste modulo.
_SHIPPED_FILE = Path(__file__).with_name(_LEGACY_FILENAME)


class MobileVersionResponse(BaseModel):
    # ── Contrato legado ───────────────────────────────────────────
    # O app ate 1.2.3 le exatamente estes cinco campos (todos string).
    latest_version: str
    download_url: str
    changelog: str
    min_required: str
    release_date: str

    # ── Contrato de integridade (aditivo) ─────────────────────────
    # Cliente antigo ignora chaves novas; cliente novo valida com elas.
    # `version_code` e a autoridade (semver sozinho nunca decide), como em
    # `mobile/src/logic/updateManifest.ts`.
    schema_version: int = 1
    application_id: str = APPLICATION_ID
    version_code: int = 0
    minimum_supported_version_code: int = 0
    channel: Literal["stable", "beta"] = "stable"
    runtime_version: str = ""
    mandatory: bool = False
    apk_sha256: str | None = None
    apk_size_bytes: int | None = None


# Ultimo recurso: so e usado quando nenhum espelho existe (imagem quebrada).
# Nunca deve ser servido em producao — `tests/test_mobile_version.py` garante
# que o espelho embutido existe e casa com `mobile/version.json`.
_DEFAULT_VERSION: dict[str, object] = {
    "latest_version": "1.2.1",
    "download_url": "",
    "changelog": "Identidade visual unificada e app do entregador no tema escuro.",
    "min_required": "1.0.0",
    "release_date": "2026-10-21",
}

_STRING_FIELDS = ("latest_version", "download_url", "changelog", "min_required", "release_date")


def _read_json(path: Path) -> dict[str, object] | None:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            parsed = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _candidate_files() -> list[Path]:
    """Arquivos em ordem de precedencia.

    1. env `MOBILE_VERSION_FILE` (override explicito em runtime);
    2. espelho embutido na imagem (producao);
    3. espelho da raiz do repositorio (dev/testes);
    4. `mobile/version.json` canonico (dev/testes).
    """
    candidates: list[Path] = []
    override = os.getenv("MOBILE_VERSION_FILE")
    if override:
        candidates.append(Path(override))
    candidates.append(_SHIPPED_FILE)
    repo_root = Path(__file__).resolve().parents[4]
    candidates.append(repo_root / _LEGACY_FILENAME)
    candidates.append(repo_root / _CANONICAL_RELPATH)
    return candidates


def _pick(file_data: dict[str, object], snake: str, camel: str) -> object:
    """Aceita tanto o espelho (snake_case) quanto o `version.json` (camelCase)."""
    return file_data.get(snake, file_data.get(camel))


def _as_version_code(value: object) -> int | None:
    """versionCode valido: inteiro >= 0 (bool nao conta como inteiro)."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value >= 0 else None
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _merge_version_text(data: dict[str, object], file_data: dict[str, object]) -> None:
    for target, (snake, camel) in {
        "latest_version": ("latest_version", "versionName"),
        "min_required": ("min_required", "minimumSupportedVersionName"),
        "runtime_version": ("runtime_version", "runtimeVersion"),
    }.items():
        value = _pick(file_data, snake, camel)
        if isinstance(value, str) and value:
            data[target] = value

    channel = _pick(file_data, "channel", "releaseChannel")
    if channel in ("stable", "beta"):
        data["channel"] = channel

    mandatory = file_data.get("mandatory")
    if isinstance(mandatory, bool):
        data["mandatory"] = mandatory


def _merge_version_codes(data: dict[str, object], file_data: dict[str, object]) -> None:
    for target, (snake, camel) in {
        "version_code": ("version_code", "versionCode"),
        "minimum_supported_version_code": (
            "minimum_supported_version_code",
            "minimumSupportedVersionCode",
        ),
    }.items():
        code = _as_version_code(_pick(file_data, snake, camel))
        if code is not None:
            data[target] = code


def _merge_apk_metadata(data: dict[str, object], file_data: dict[str, object]) -> None:
    sha = file_data.get("apk_sha256")
    if isinstance(sha, str) and len(sha) == 64:
        data["apk_sha256"] = sha
    size = file_data.get("apk_size_bytes")
    if isinstance(size, int) and not isinstance(size, bool) and size > 0:
        data["apk_size_bytes"] = size


def build_payload() -> dict[str, object]:
    """Monta a resposta a partir do primeiro arquivo de contrato existente."""
    data = dict(_DEFAULT_VERSION)
    for path in _candidate_files():
        file_data = _read_json(path)
        if file_data is None:
            continue
        _merge_version_text(data, file_data)
        _merge_version_codes(data, file_data)
        _merge_apk_metadata(data, file_data)
        for key in _STRING_FIELDS:
            value = file_data.get(key)
            if value is not None and value != "":
                data[key] = str(value)
        break
    return data


@router.get("/version", response_model=MobileVersionResponse)
async def get_mobile_version() -> MobileVersionResponse:
    """Retorna a versao publicada do APK para o app mobile."""
    # `model_validate` em vez de `**build_payload()`: o dict e heterogeneo
    # (`dict[str, object]`) e o mypy strict nao consegue casar as chaves com os
    # campos do modelo. A validacao continua sendo feita pelo Pydantic.
    return MobileVersionResponse.model_validate(build_payload())
