"""API de operações de backup e retenção (P0-A/P0-B/P0-C).

Fonte de verdade é o estado publicado pelo orquestrador no host
(``status.json``, ``runs.jsonl``, ``integrity.json``). O backend não
inventa estado: quando o diretório de estado não está montado, responde
``available: false`` com o motivo, em vez de mostrar zeros otimistas.

A única operação que executa processo é ``POST /ops/backup/verify``: roda
um comando FIXO (sem argumento vindo do cliente) de verificação somente
leitura, com timeout. Nada aqui apaga backup.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from app.application.whatsapp.retention_service import WhatsAppRetentionService
from app.domain.security.models import TenantContext
from app.domain.whatsapp.retention import RetentionPolicy
from app.infrastructure.database.init_db import engine
from app.presentation.dependencies import require_admin

router = APIRouter(prefix="/ops/backup", tags=["ops"])
retention_router = APIRouter(prefix="/ops/whatsapp/retention", tags=["ops"])

STATUS_DIR = Path(os.getenv("GASFLOW_BACKUP_STATUS_DIR", "/var/lib/gasflow/backup"))
VERIFY_CMD = os.getenv("GASFLOW_BACKUP_VERIFY_CMD", "/usr/local/sbin/gasflow-backup-verify.sh")
RETENTION_DAYS = int(os.getenv("WHATSAPP_RETENTION_DAYS", "7") or 7)
MAX_RUNS = 500


def _db() -> DBSession:
    return DBSession(bind=engine)


def _read_json(name: str) -> Optional[Dict[str, Any]]:
    path = STATUS_DIR / name
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except (FileNotFoundError, PermissionError, json.JSONDecodeError, OSError):
        return None


def _read_runs(limit: int) -> List[Dict[str, Any]]:
    path = STATUS_DIR / "runs.jsonl"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, PermissionError, OSError):
        return []
    runs: List[Dict[str, Any]] = []
    for line in lines[-min(limit, MAX_RUNS) :]:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            runs.append(item)
    return list(reversed(runs))


def _state_available() -> Dict[str, Any]:
    return {
        "directory": str(STATUS_DIR),
        "exists": STATUS_DIR.is_dir(),
        "readable": os.access(STATUS_DIR, os.R_OK),
    }


@router.get("/status")
def backup_status(_ctx: TenantContext = Depends(require_admin)) -> Dict[str, Any]:
    """Estado atual do backup (local + SSD + segunda cópia)."""
    status = _read_json("status.json")
    integrity = _read_json("integrity.json")
    if status is None:
        return {
            "available": False,
            "reason": "estado do backup não publicado neste host",
            "storage_state": _state_available(),
            "integrity": integrity,
        }
    return {
        "available": True,
        "status": status,
        "integrity": integrity,
        "storage_state": _state_available(),
    }


@router.get("/history")
def backup_history(
    limit: int = Query(30, ge=1, le=200),
    _ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    runs = _read_runs(limit)
    return {"available": bool(runs), "count": len(runs), "runs": runs}


@router.get("/integrity")
def backup_integrity(_ctx: TenantContext = Depends(require_admin)) -> Dict[str, Any]:
    report = _read_json("integrity.json")
    if report is None:
        return {"available": False, "reason": "nenhuma verificação de integridade publicada"}
    return {"available": True, "report": report}


@router.post("/verify")
def backup_verify(_ctx: TenantContext = Depends(require_admin)) -> Dict[str, Any]:
    """Executa a verificação de integridade (somente leitura)."""
    if not os.path.isfile(VERIFY_CMD):
        raise HTTPException(status_code=503, detail="verificador de integridade não instalado")
    try:
        proc = subprocess.run(  # noqa: S603 — caminho fixo, sem input do cliente
            ["/bin/bash", VERIFY_CMD],
            capture_output=True,
            text=True,
            timeout=120,
            env={
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "GASFLOW_BACKUP_STATE": str(STATUS_DIR),
                "LC_ALL": "C",
            },
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="verificação excedeu 120s") from exc
    return {
        "exit_code": proc.returncode,
        "ok": proc.returncode == 0,
        "stdout": (proc.stdout or "")[-4000:],
        "stderr": (proc.stderr or "")[-2000:],
        "checked_at": datetime.utcnow().isoformat(timespec="seconds"),
        "report": _read_json("integrity.json"),
    }


@router.get("/retention-policy")
def retention_policy(_ctx: TenantContext = Depends(require_admin)) -> Dict[str, Any]:
    return {
        "whatsapp_conversations": {
            "days": RETENTION_DAYS,
            "mode": "arquivar-e-remover (reversível por lote)",
            "automatic": True,
            "requires_confirmation": True,
        },
        "local_backups": {
            "daily_keep": int(os.getenv("GASFLOW_DAILY_KEEP", "7")),
            "weekly_keep": int(os.getenv("GASFLOW_WEEKLY_KEEP", "4")),
            "minimum_protected": int(os.getenv("GASFLOW_MIN_KEEP", "3")),
        },
        "external_bundles": {
            "keep": int(os.getenv("GASFLOW_BACKUP_KEEP", "30")),
        },
        "replicas_required": [
            item for item in os.getenv("GASFLOW_REQUIRED_REPLICAS", "ssd,secondary").split(",") if item
        ],
    }


# ── Retenção de conversas do WhatsApp ───────────────────────────────


class RetentionRunRequest(BaseModel):
    confirm: str = Field(..., description="token de confirmação: PRUNE")
    reason: str = Field("retenção manual pelo administrador", max_length=200)
    conversation_ids: Optional[List[int]] = None


class RetentionRestoreRequest(BaseModel):
    batch_id: str = Field(..., min_length=8, max_length=64)
    confirm: str = Field(..., description="token de confirmação: PRUNE")


@retention_router.get("/preview")
def whatsapp_retention_preview(_ctx: TenantContext = Depends(require_admin)) -> Dict[str, Any]:
    db = _db()
    try:
        service = WhatsAppRetentionService(db, _ctx.tenant_id, RetentionPolicy(days=RETENTION_DAYS))
        return service.preview()
    finally:
        db.close()


@retention_router.get("/batches")
def whatsapp_retention_batches(
    limit: int = Query(20, ge=1, le=100),
    _ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    db = _db()
    try:
        service = WhatsAppRetentionService(db, _ctx.tenant_id, RetentionPolicy(days=RETENTION_DAYS))
        batches = service.batches(limit=limit)
        return {"available": True, "count": len(batches), "batches": batches}
    finally:
        db.close()


@retention_router.post("/run")
def whatsapp_retention_run(
    payload: RetentionRunRequest,
    ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    db = _db()
    try:
        service = WhatsAppRetentionService(db, ctx.tenant_id, RetentionPolicy(days=RETENTION_DAYS))
        try:
            return service.apply(
                confirm=payload.confirm,
                actor_id=ctx.user_id,
                reason=payload.reason,
                conversation_ids=payload.conversation_ids,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        db.close()


@retention_router.post("/restore")
def whatsapp_retention_restore(
    payload: RetentionRestoreRequest,
    ctx: TenantContext = Depends(require_admin),
) -> Dict[str, Any]:
    if payload.confirm != "PRUNE":
        raise HTTPException(status_code=400, detail="confirmação obrigatória: PRUNE")
    db = _db()
    try:
        service = WhatsAppRetentionService(db, ctx.tenant_id, RetentionPolicy(days=RETENTION_DAYS))
        return service.restore(batch_id=payload.batch_id, actor_id=ctx.user_id)
    finally:
        db.close()
