"""API pública do sistema próprio de versão e atualizações do GasFlow.

Endpoints (todos sem autenticação, como os demais endpoints de update):

- ``GET /api/v1/system/version``
- ``GET /api/v1/system/health``
- ``GET /api/v1/system/updates/check``
- ``GET /api/v1/system/updates/manifest``
- ``GET /api/v1/system/updates/history``

E o serviço estático dos artefatos publicados em ``updates/``:

- ``GET /updates/manifest.json``
- ``GET /updates/versions.json``
- ``GET /updates/changelog.json``
- ``GET /updates/mobile/{channel}.json``
- ``GET /updates/releases/{channel}/{arquivo}``

Nunca há chamada de rede aqui: o servidor GasFlow é a fonte da atualização.
Manifesto ausente ou corrompido vira estado tratado (``unavailable`` ou 404),
nunca um 500.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from app.application.system import updates_service

router = APIRouter(prefix="/system", tags=["System Updates"])
updates_static_router = APIRouter(prefix="/updates", tags=["Updates Static"])


@router.get("/version")
async def system_version() -> dict:
    """Versão do servidor e disponibilidade do store de atualizações."""
    return updates_service.server_version_payload()


@router.get("/health")
async def system_health() -> dict:
    """Health check público do servidor e do subsistema de atualizações."""
    store = updates_service.load_manifest_store()
    version = updates_service.server_version_payload()
    components = 0
    if store and isinstance(store.get("components"), dict):
        for by_channel in store["components"].values():
            if isinstance(by_channel, dict):
                components += len(by_channel)
    return {
        "status": "ok",
        "service": "gasflow",
        "version": version.get("version"),
        "api_version": "v1",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "updates": {
            "available": store is not None,
            "generated_at": store.get("generated_at") if store else None,
            "releases": components,
        },
    }


@router.get("/updates/check")
async def check_update(
    component: str = Query("desktop"),
    channel: str = Query("stable"),
    current_version: Optional[str] = Query(None),
    current_version_code: Optional[int] = Query(None, ge=0),
    platform: Optional[str] = Query(None),
    runtime_version: Optional[str] = Query(None),
    android_sdk: Optional[int] = Query(None, ge=1),
    client_id: Optional[str] = Query(None, max_length=128),
    allow_downgrade: bool = Query(False),
) -> dict:
    """Consulta não bloqueante: sempre responde 200 com um estado explícito."""
    return updates_service.check_update(
        component=component,
        channel=channel,
        current_version=current_version,
        current_version_code=current_version_code,
        platform=platform,
        runtime_version=runtime_version,
        android_sdk=android_sdk,
        client_id=client_id,
        allow_downgrade=allow_downgrade,
    )


@router.get("/updates/manifest")
async def get_update_manifest(
    component: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
) -> dict:
    payload = updates_service.get_manifest_payload(component, channel)
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail={
                "status": "unavailable",
                "reason": "manifest_not_found",
                "message": "Manifesto de atualizações indisponível.",
            },
        )
    return payload


@router.get("/updates/history")
async def get_update_history(
    component: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    return updates_service.get_history(component, channel, limit=limit)


def _safe_updates_path(relative_path: str) -> Optional[Path]:
    root = updates_service.updates_dir().resolve()
    candidate = (root / relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


@updates_static_router.get("/{file_path:path}", include_in_schema=False)
async def serve_updates_file(file_path: str) -> FileResponse:
    """Serve artefatos e manifestos de ``updates/`` sem permitir path traversal."""
    safe = _safe_updates_path(file_path)
    if safe is None:
        raise HTTPException(status_code=404, detail="Not Found")
    media_type = None
    suffix = safe.suffix.lower()
    if suffix == ".json":
        media_type = "application/json"
    elif suffix == ".apk":
        media_type = "application/vnd.android.package-archive"
    elif suffix == ".exe":
        media_type = "application/vnd.microsoft.portable-executable"
    elif suffix in (".txt", ".sha256"):
        media_type = "text/plain; charset=utf-8"
    return FileResponse(
        path=str(safe),
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )
