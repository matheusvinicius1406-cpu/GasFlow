"""Store e política do sistema próprio de atualizações do GasFlow.

A fonte de verdade do store é o diretório `updates/` na raiz do repositório:

    updates/
      manifest.json          -> último release publicado por componente/canal
      versions.json          -> histórico de versões publicadas
      changelog.json         -> notas de release por versão
      releases/stable/...    -> instaladores/APKs publicados
      releases/beta/...
      releases/archive/...

O backend lê o primeiro diretório existente nesta ordem:
1. `UPDATES_DIR` (override explícito em runtime/testes);
2. `app/presentation/api/updates_store/` (espelho embutido na imagem Docker);
3. `<repo>/updates/` (dev/testes a partir do checkout).

Nunca há chamada de rede aqui: a consulta é servida pelo próprio GasFlow.
Manifesto ausente/corrompido é um estado tratado (`unavailable`), nunca um
500 que derrube o cliente.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from app.core.config import settings

Component = Literal["desktop", "mobile"]
Channel = Literal["stable", "beta"]

SUPPORTED_COMPONENTS = ("desktop", "mobile")
SUPPORTED_CHANNELS = ("stable", "beta")

_APP_DIR = Path(__file__).resolve().parents[2]
_SHIPPED_DIR = _APP_DIR / "presentation" / "api" / "updates_store"
_REPO_DIR = Path(__file__).resolve().parents[4] / "updates"

STATUS_UP_TO_DATE = "up_to_date"
STATUS_UPDATE_AVAILABLE = "update_available"
STATUS_MANDATORY = "mandatory_update"
STATUS_UNAVAILABLE = "unavailable"
STATUS_INCOMPATIBLE = "incompatible"
STATUS_INVALID_PACKAGE = "invalid_package"


def updates_dir() -> Path:
    """Diretório efetivo do store de atualizações."""
    override = (os.getenv("UPDATES_DIR") or "").strip()
    if override:
        return Path(override)
    for candidate in (_SHIPPED_DIR, _REPO_DIR):
        if (candidate / "manifest.json").is_file():
            return candidate
    # Preferência pelo espelho embutido mesmo vazio: o erro fica explícito
    # (manifest_not_found) em vez de vazar um caminho de checkout.
    return _SHIPPED_DIR if _SHIPPED_DIR.is_dir() else _REPO_DIR


def _read_json(path: Path) -> Optional[dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            parsed = json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def load_manifest_store() -> Optional[dict[str, Any]]:
    return _read_json(updates_dir() / "manifest.json")


def load_versions_store() -> Optional[dict[str, Any]]:
    return _read_json(updates_dir() / "versions.json")


def load_changelog_store() -> Optional[dict[str, Any]]:
    return _read_json(updates_dir() / "changelog.json")


def get_release(component: str, channel: str) -> Optional[dict[str, Any]]:
    store = load_manifest_store()
    if not store:
        return None
    components = store.get("components")
    if not isinstance(components, dict):
        return None
    by_channel = components.get(component)
    if not isinstance(by_channel, dict):
        return None
    release = by_channel.get(channel)
    if not isinstance(release, dict):
        return None
    merged = dict(release)
    merged.setdefault("component", component)
    merged.setdefault("channel", channel)
    return merged


def _parse_semver(value: Any) -> Optional[tuple[int, ...]]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text[:1] in ("v", "V"):
        text = text[1:]
    core = text.split("-", 1)[0].split("+", 1)[0]
    parts = core.split(".")
    if not 1 <= len(parts) <= 4 or any(not p.isdigit() for p in parts):
        return None
    nums = [int(p) for p in parts]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def compare_versions(a: Any, b: Any) -> Optional[int]:
    """Retorna -1/0/1 comparando versões semver; None se inválidas."""
    left = _parse_semver(a)
    right = _parse_semver(b)
    if left is None or right is None:
        return None
    width = max(len(left), len(right))
    left = left + (0,) * (width - len(left))
    right = right + (0,) * (width - len(right))
    if left < right:
        return -1
    if left > right:
        return 1
    return 0


def _as_positive_int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    return None


def _is_valid_sha256(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    cleaned = value.replace(" ", "").lower()
    return len(cleaned) == 64 and all(ch in "0123456789abcdef" for ch in cleaned)


def _package_valid(release: dict[str, Any]) -> bool:
    sha = release.get("sha256")
    size = release.get("size_bytes")
    url = release.get("url")
    if not _is_valid_sha256(sha):
        return False
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        return False
    if not isinstance(url, str) or not url:
        return False
    if url.startswith("/"):
        return not url.startswith("//") and "\\" not in url
    return url.lower().startswith("https://") and "\\" not in url


def _rollout_eligible(release: dict[str, Any], client_id: Optional[str]) -> bool:
    rollout = release.get("rollout")
    percentage: Any = 100
    if isinstance(rollout, dict):
        percentage = rollout.get("percentage", 100)
    if isinstance(percentage, bool) or not isinstance(percentage, (int, float)):
        return False
    if percentage >= 100:
        return True
    if percentage <= 0:
        return False
    if not client_id:
        # Sem identidade estável não há como sortear coorte: uma versão em
        # rollout parcial só é oferecida a quem pode ser elegível.
        return False
    digest = hashlib.sha256(
        f"{release.get('component')}:{release.get('channel')}:{release.get('version')}:{client_id}".encode()
    ).hexdigest()
    bucket = int(digest[:8], 16) % 100
    return bucket < percentage


def _public_release(release: dict[str, Any]) -> dict[str, Any]:
    rollout = release.get("rollout")
    percentage = 100
    if isinstance(rollout, dict):
        raw_percentage = rollout.get("percentage", 100)
        if isinstance(raw_percentage, (int, float)) and not isinstance(raw_percentage, bool):
            percentage = max(0, min(100, int(raw_percentage)))
    notes = release.get("notes")
    if not isinstance(notes, list):
        notes = []
    result: dict[str, Any] = {
        "component": release.get("component"),
        "channel": release.get("channel"),
        "version": release.get("version"),
        "build_id": release.get("build_id"),
        "release_date": release.get("release_date"),
        "published_at": release.get("published_at"),
        "status": release.get("status", "published"),
        "mandatory": bool(release.get("mandatory", False)),
        "minimum_supported_version": release.get("minimum_supported_version"),
        "sha256": release.get("sha256"),
        "size_bytes": release.get("size_bytes"),
        "url": release.get("url"),
        "notes": notes,
        "rollout": {"percentage": percentage},
    }
    for key in (
        "minimum_supported_version_code",
        "runtime_version",
        "minimum_supported_android",
        "platforms",
        "signature",
    ):
        if release.get(key) is not None:
            result[key] = release[key]
    return result


def _unavailable(component: str, channel: str, current_version: Any, reason: str) -> dict[str, Any]:
    return {
        "status": STATUS_UNAVAILABLE,
        "component": component,
        "channel": channel,
        "current_version": current_version,
        "latest_version": None,
        "mandatory": False,
        "reason": reason,
        "message": "Não foi possível verificar atualizações agora. Tente novamente mais tarde.",
        "release": None,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def check_update(  # noqa: C901 - decisão única com ramos explícitos por componente/estado
    *,
    component: str,
    channel: str,
    current_version: Optional[str] = None,
    current_version_code: Optional[int] = None,
    platform: Optional[str] = None,
    runtime_version: Optional[str] = None,
    android_sdk: Optional[int] = None,
    client_id: Optional[str] = None,
    allow_downgrade: bool = False,
) -> dict[str, Any]:
    """Decide o estado da atualização para um cliente.

    Nunca lança para manifesto ausente/inválido: devolve `unavailable`, que o
    cliente trata como falha transitória de verificação (sem bloquear o app).
    """
    component = (component or "desktop").strip().lower()
    channel = (channel or "stable").strip().lower()
    if component not in SUPPORTED_COMPONENTS:
        return {
            **_unavailable(component, channel, current_version, "component_unsupported"),
            "status": STATUS_INCOMPATIBLE,
            "message": "Componente não suportado por este servidor de atualizações.",
        }
    if channel not in SUPPORTED_CHANNELS:
        return {
            **_unavailable(component, channel, current_version, "channel_unsupported"),
            "status": STATUS_INCOMPATIBLE,
            "message": "Canal de atualização não suportado.",
        }

    store = load_manifest_store()
    if store is None:
        return _unavailable(component, channel, current_version, "manifest_not_found")

    release = get_release(component, channel)
    if release is None:
        return _unavailable(component, channel, current_version, "release_not_found")

    status = str(release.get("status") or "published").lower()
    if status not in ("published", "active"):
        return _unavailable(component, channel, current_version, "release_not_published")

    if not _package_valid(release):
        return {
            **_unavailable(component, channel, current_version, "package_invalid"),
            "status": STATUS_INVALID_PACKAGE,
            "latest_version": release.get("version"),
            "message": "O pacote desta atualização está inválido ou incompleto.",
            "release": _public_release(release),
        }

    latest_version = release.get("version")
    minimum_supported = release.get("minimum_supported_version")

    # Compatibilidade de runtime/plataforma: não oferecer pacote que o cliente
    # não consegue instalar/executar.
    release_runtime = release.get("runtime_version")
    if component == "mobile" and runtime_version and release_runtime and runtime_version != release_runtime:
        return {
            "status": STATUS_INCOMPATIBLE,
            "component": component,
            "channel": channel,
            "current_version": current_version,
            "latest_version": latest_version,
            "mandatory": False,
            "reason": "runtime_incompatible",
            "message": "Esta atualização não é compatível com o aplicativo instalado.",
            "release": _public_release(release),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
    min_android = release.get("minimum_supported_android")
    if component == "mobile" and android_sdk is not None and isinstance(min_android, int) and android_sdk < min_android:
        return {
            "status": STATUS_INCOMPATIBLE,
            "component": component,
            "channel": channel,
            "current_version": current_version,
            "latest_version": latest_version,
            "mandatory": False,
            "reason": "android_unsupported",
            "message": "Esta atualização exige uma versão mais nova do Android.",
            "release": _public_release(release),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
    platforms = release.get("platforms")
    if platform and isinstance(platforms, list) and platforms and platform not in platforms:
        return {
            "status": STATUS_INCOMPATIBLE,
            "component": component,
            "channel": channel,
            "current_version": current_version,
            "latest_version": latest_version,
            "mandatory": False,
            "reason": "platform_unsupported",
            "message": "Esta atualização não é compatível com esta plataforma.",
            "release": _public_release(release),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    checked_at = datetime.now(timezone.utc).isoformat()

    # Mobile usa version_code como autoridade; desktop usa semver.
    if component == "mobile":
        code = _as_positive_int(release.get("version_code"))
        current_code = _as_positive_int(current_version_code)
        if code is not None and current_code is not None:
            if current_code >= code and not (allow_downgrade and current_code > code):
                return {
                    "status": STATUS_UP_TO_DATE,
                    "component": component,
                    "channel": channel,
                    "current_version": current_version,
                    "latest_version": latest_version,
                    "mandatory": False,
                    "reason": "up_to_date" if current_code == code else "client_ahead",
                    "message": "Seu aplicativo já está atualizado.",
                    "release": None,
                    "checked_at": checked_at,
                }
        elif current_version is not None:
            cmp = compare_versions(current_version, latest_version)
            if cmp is None:
                return _unavailable(component, channel, current_version, "current_version_invalid")
            if cmp >= 0 and not (allow_downgrade and cmp > 0):
                return {
                    "status": STATUS_UP_TO_DATE,
                    "component": component,
                    "channel": channel,
                    "current_version": current_version,
                    "latest_version": latest_version,
                    "mandatory": False,
                    "reason": "up_to_date" if cmp == 0 else "client_ahead",
                    "message": "Seu aplicativo já está atualizado.",
                    "release": None,
                    "checked_at": checked_at,
                }
        min_code = _as_positive_int(release.get("minimum_supported_version_code"))
        mandatory = bool(release.get("mandatory", False)) or (
            current_code is not None and min_code is not None and current_code < min_code
        )
        if not mandatory:
            minimum_name = minimum_supported
            if isinstance(minimum_name, str) and current_version:
                cmp_min = compare_versions(current_version, minimum_name)
                if cmp_min is not None and cmp_min < 0:
                    mandatory = True
    else:
        if not current_version:
            return {
                "status": STATUS_UPDATE_AVAILABLE,
                "component": component,
                "channel": channel,
                "current_version": None,
                "latest_version": latest_version,
                "mandatory": bool(release.get("mandatory", False)),
                "reason": "current_version_unknown",
                "message": "Há uma nova versão disponível.",
                "release": _public_release(release),
                "checked_at": checked_at,
            }
        cmp = compare_versions(current_version, latest_version)
        if cmp is None:
            return _unavailable(component, channel, current_version, "current_version_invalid")
        if cmp >= 0 and not (allow_downgrade and cmp > 0):
            return {
                "status": STATUS_UP_TO_DATE,
                "component": component,
                "channel": channel,
                "current_version": current_version,
                "latest_version": latest_version,
                "mandatory": False,
                "reason": "up_to_date" if cmp == 0 else "client_ahead",
                "message": "Seu aplicativo já está atualizado.",
                "release": None,
                "checked_at": checked_at,
            }
        mandatory = bool(release.get("mandatory", False))
        if isinstance(minimum_supported, str):
            cmp_min = compare_versions(current_version, minimum_supported)
            if cmp_min is not None and cmp_min < 0:
                mandatory = True

    # Rollout gradual: versão obrigatória ignora coorte; opcional respeita %.
    if not mandatory and not _rollout_eligible(release, client_id):
        return {
            "status": STATUS_UP_TO_DATE,
            "component": component,
            "channel": channel,
            "current_version": current_version,
            "latest_version": latest_version,
            "mandatory": False,
            "reason": "rollout_pending",
            "message": "Seu aplicativo já está atualizado.",
            "release": None,
            "checked_at": checked_at,
        }

    if allow_downgrade and current_version and latest_version:
        cmp_final = compare_versions(current_version, latest_version)
        if cmp_final is not None and cmp_final > 0:
            mandatory = False

    return {
        "status": STATUS_MANDATORY if mandatory else STATUS_UPDATE_AVAILABLE,
        "component": component,
        "channel": channel,
        "current_version": current_version,
        "latest_version": latest_version,
        "mandatory": mandatory,
        "reason": (
            "mandatory"
            if mandatory
            else (
                "rollback"
                if allow_downgrade
                and current_version
                and latest_version
                and (compare_versions(current_version, latest_version) or 0) > 0
                else "new_version"
            )
        ),
        "message": (
            "Esta atualização é obrigatória para continuar usando o GasFlow."
            if mandatory
            else "Há uma nova versão disponível."
        ),
        "release": _public_release(release),
        "checked_at": checked_at,
    }


def get_manifest_payload(component: Optional[str], channel: Optional[str]) -> Optional[dict[str, Any]]:
    """Manifesto completo (sem filtro) ou o release de um componente/canal."""
    store = load_manifest_store()
    if store is None:
        return None
    if not component:
        return store
    component = component.strip().lower()
    channel = (channel or "stable").strip().lower()
    release = get_release(component, channel)
    if release is None:
        return None
    return {
        "schema_version": store.get("schema_version", 1),
        "generated_at": store.get("generated_at"),
        "component": component,
        "channel": channel,
        "release": _public_release(release),
    }


def get_history(component: Optional[str], channel: Optional[str], limit: int = 50) -> dict[str, Any]:
    store = load_versions_store()
    if store is None:
        return {"available": False, "component": component, "channel": channel, "count": 0, "versions": []}
    raw_versions = store.get("versions")
    if not isinstance(raw_versions, list):
        raw_versions = []
    items: list[dict[str, Any]] = []
    for entry in raw_versions:
        if not isinstance(entry, dict):
            continue
        if component and str(entry.get("component", "")).lower() != component.strip().lower():
            continue
        if channel and str(entry.get("channel", "")).lower() != channel.strip().lower():
            continue
        items.append(_public_release(entry))
    items.sort(key=lambda item: (str(item.get("published_at") or ""), str(item.get("version") or "")), reverse=True)
    limit = max(1, min(int(limit), 200))
    items = items[:limit]
    return {
        "available": True,
        "component": component,
        "channel": channel,
        "count": len(items),
        "versions": items,
    }


def server_version_payload() -> dict[str, Any]:
    """Versão do servidor + versão declarada no manifesto (quando houver)."""
    store = load_manifest_store()
    return {
        "product": "GasFlow",
        "version": settings.app_version,
        "api_version": "v1",
        "environment": settings.environment,
        "channel": "stable",
        "updates_manifest_available": store is not None,
        "updates_generated_at": store.get("generated_at") if store else None,
        "components": {
            "backend": settings.app_version,
        },
    }
