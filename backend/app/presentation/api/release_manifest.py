"""Manifesto central de release do GasFlow.

Endpoint público (sem auth) que descreve a versão do produto, a versão de cada
componente, a compatibilidade mínima, os serviços exigidos e os artefatos
publicados.

Fonte de verdade: `version.json` na raiz do repositório. O manifesto é gerado
por `scripts/version/generate-release-manifest.mjs`, que grava duas cópias:

- `release-manifest.json` (raiz, dev/testes);
- `backend/app/presentation/api/release_manifest.json` (embutido na imagem do
  backend, cujo contexto de build é `./backend`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/release", tags=["release-manifest"])

_SHIPPED_FILE = Path(__file__).with_name("release_manifest.json")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            parsed = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _candidate_files() -> list[Path]:
    candidates: list[Path] = []
    override = os.getenv("RELEASE_MANIFEST_FILE")
    if override:
        candidates.append(Path(override))
    candidates.append(_SHIPPED_FILE)
    repo_root = Path(__file__).resolve().parents[4]
    candidates.append(repo_root / "release-manifest.json")
    return candidates


def build_manifest() -> dict[str, Any]:
    for path in _candidate_files():
        data = _read_json(path)
        if data is not None:
            return data
    return {"schema_version": 1, "product": "GasFlow", "version": "", "components": {}}


@router.get("/manifest")
async def get_release_manifest() -> dict[str, Any]:
    """Retorna o manifesto oficial da versão em execução."""
    return build_manifest()
