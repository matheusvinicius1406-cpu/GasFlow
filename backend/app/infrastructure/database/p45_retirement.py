"""Aposentadoria lógica e auditável do P45 (catálogo principal).

Aplica a mesma regra no Alembic (PostgreSQL/SQLite versionado) e na migração
leve do boot SQLite/Desktop:

- localiza produtos cujo código/nome/tipo casam com o termo obrigatório P45
  (token exato: ``P45`` casa com ``Gás P45``/``GLP-P45``, mas não ``P450``);
- marca ``ativo = False`` preservando linha, PK, código ``000003``, preço,
  estoque, movimentações, pedidos, devoluções e demais históricos;
- registra auditoria em ``auth_audit_log`` (snapshot antes/depois);
- grava o marcador idempotente ``p45_retirement_v1`` em ``system_settings``;
- recusa explicitamente schema inesperado (tabela/coluna obrigatória ausente);
- rollback restaura apenas as linhas desativadas por este marcador, sem tocar
  no histórico.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from app.domain.product.retired import matches_p45_term

MARKER_ID = "p45_retirement_v1"
ACTION_RETIRE = "catalog.p45_retirement"
ACTION_ROLLBACK = "catalog.p45_retirement.rollback"
ACTOR_ID = "system:p45-retirement"
RESOURCE = "product"

_products = sa.table(
    "products",
    sa.column("id", sa.Integer),
    sa.column("tenant_id", sa.String),
    sa.column("codigo", sa.String),
    sa.column("nome", sa.String),
    sa.column("tipo", sa.String),
    sa.column("ativo", sa.Boolean),
    sa.column("updated_at", sa.DateTime),
)

_system_settings = sa.table(
    "system_settings",
    sa.column("id", sa.String),
    sa.column("category", sa.String),
    sa.column("value", sa.JSON),
    sa.column("description", sa.String),
    sa.column("is_editable", sa.Boolean),
    sa.column("updated_by", sa.String),
    sa.column("updated_at", sa.DateTime),
)

_auth_audit_log = sa.table(
    "auth_audit_log",
    sa.column("id", sa.String),
    sa.column("actor_id", sa.String),
    sa.column("actor_type", sa.String),
    sa.column("tenant_id", sa.String),
    sa.column("action", sa.String),
    sa.column("resource", sa.String),
    sa.column("resource_id", sa.String),
    sa.column("result", sa.String),
    sa.column("timestamp", sa.DateTime),
    sa.column("ip_address", sa.String),
    sa.column("user_agent", sa.String),
    sa.column("correlation_id", sa.String),
    sa.column("details", sa.JSON),
    sa.column("before_json", sa.JSON),
    sa.column("after_json", sa.JSON),
    sa.column("platform", sa.String),
)

_REQUIRED_SCHEMA: dict[str, set[str]] = {
    "products": {"id", "tenant_id", "codigo", "nome", "tipo", "ativo", "updated_at"},
    "system_settings": {
        "id",
        "category",
        "value",
        "description",
        "is_editable",
        "updated_by",
        "updated_at",
    },
    "auth_audit_log": {
        "id",
        "actor_id",
        "actor_type",
        "tenant_id",
        "action",
        "resource",
        "resource_id",
        "result",
        "timestamp",
        "ip_address",
        "user_agent",
        "correlation_id",
        "details",
        "before_json",
        "after_json",
        "platform",
    },
}

logger = logging.getLogger("gasflow.p45_retirement")


def _validate_schema(conn: Connection) -> None:
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    missing_tables = sorted(table for table in _REQUIRED_SCHEMA if table not in tables)
    missing_columns: List[str] = []
    for table, required in _REQUIRED_SCHEMA.items():
        if table in missing_tables:
            continue
        existing = {col["name"] for col in inspector.get_columns(table)}
        for column in sorted(required - existing):
            missing_columns.append(f"{table}.{column}")
    if missing_tables or missing_columns:
        parts = []
        if missing_tables:
            parts.append("tabelas ausentes: " + ", ".join(missing_tables))
        if missing_columns:
            parts.append("colunas ausentes: " + ", ".join(missing_columns))
        raise RuntimeError(
            "Schema inesperado para aposentadoria do P45 — abortando sem alterar dados ("
            + "; ".join(parts)
            + ")"
        )


def _decode_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _parse_dt(value: Any) -> Any:
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
            return parsed
        except ValueError:
            return None
    return None


def _audit_row(
    *,
    tenant_id: str,
    action: str,
    resource_id: str,
    details: Dict[str, Any],
    before: Any,
    after: Any,
    source: str,
    platform: str,
    now: datetime,
) -> Dict[str, Any]:
    return {
        "id": str(uuid4()),
        "actor_id": ACTOR_ID,
        "actor_type": "SYSTEM",
        "tenant_id": tenant_id,
        "action": action,
        "resource": RESOURCE,
        "resource_id": resource_id,
        "result": "SUCCESS",
        "timestamp": now,
        "ip_address": "",
        "user_agent": f"p45-retirement:{source}",
        "correlation_id": details.get("batch_id"),
        "details": details,
        "before_json": before,
        "after_json": after,
        "platform": platform,
    }


def _platform(conn: Connection) -> str:
    return "desktop" if conn.dialect.name == "sqlite" else "web"


def _retire(conn: Connection, *, source: str) -> Dict[str, Any]:
    _validate_schema(conn)
    marker = conn.execute(
        sa.select(_system_settings.c.id).where(_system_settings.c.id == MARKER_ID)
    ).first()
    if marker is not None:
        return {"applied": False, "reason": "already_applied", "marker": MARKER_ID}

    now = datetime.utcnow()
    batch_id = str(uuid4())
    rows = conn.execute(
        sa.select(
            _products.c.id,
            _products.c.tenant_id,
            _products.c.codigo,
            _products.c.nome,
            _products.c.tipo,
            _products.c.ativo,
            _products.c.updated_at,
        ).order_by(_products.c.id.asc())
    ).fetchall()

    deactivated: List[Dict[str, Any]] = []
    for row in rows:
        if not matches_p45_term(row.codigo, row.nome, row.tipo):
            continue
        if not bool(row.ativo):
            continue
        before = {
            "id": row.id,
            "tenant_id": row.tenant_id,
            "codigo": row.codigo,
            "nome": row.nome,
            "tipo": row.tipo,
            "ativo": bool(row.ativo),
            "updated_at": _iso(row.updated_at),
        }
        conn.execute(
            sa.update(_products)
            .where(sa.and_(_products.c.id == row.id, _products.c.ativo == True))  # noqa: E712
            .values(ativo=False, updated_at=now)
        )
        conn.execute(
            _auth_audit_log.insert().values(
                **_audit_row(
                    tenant_id=str(row.tenant_id or "default"),
                    action=ACTION_RETIRE,
                    resource_id=str(row.id),
                    details={
                        "source": source,
                        "migration": MARKER_ID,
                        "batch_id": batch_id,
                        "codigo": row.codigo,
                        "nome": row.nome,
                        "tenant_id": row.tenant_id,
                    },
                    before=before,
                    after={"ativo": False, "updated_at": _iso(now)},
                    source=source,
                    platform=_platform(conn),
                    now=now,
                )
            )
        )
        deactivated.append(
            {
                "id": row.id,
                "tenant_id": row.tenant_id,
                "codigo": row.codigo,
                "nome": row.nome,
                "updated_at_before": _iso(row.updated_at),
            }
        )

    marker_value = {
        "done": True,
        "version": 1,
        "batch_id": batch_id,
        "source": source,
        "executed_at": now.isoformat(),
        "deactivated_count": len(deactivated),
        "deactivated": deactivated,
    }
    conn.execute(
        _system_settings.insert().values(
            id=MARKER_ID,
            category="operations",
            value=marker_value,
            description="Aposentadoria logica do P45 (inativo, historico preservado)",
            is_editable=False,
            updated_by=ACTOR_ID,
            updated_at=now,
        )
    )
    logger.warning(
        "p45.retirement.applied",
        extra={"source": source, "deactivated": len(deactivated), "batch_id": batch_id},
    )
    return {
        "applied": True,
        "marker": MARKER_ID,
        "batch_id": batch_id,
        "deactivated": deactivated,
        "deactivated_count": len(deactivated),
    }


def _rollback(conn: Connection, *, source: str) -> Dict[str, Any]:
    _validate_schema(conn)
    row = conn.execute(
        sa.select(_system_settings.c.value).where(_system_settings.c.id == MARKER_ID)
    ).first()
    if row is None:
        return {"applied": False, "reason": "marker_missing", "marker": MARKER_ID}

    marker_value = _decode_json(row.value)
    entries = marker_value.get("deactivated", []) if isinstance(marker_value, dict) else []
    if not isinstance(entries, list):
        raise RuntimeError("Marcador p45_retirement_v1 inválido — rollback abortado")

    now = datetime.utcnow()
    batch_id = str(uuid4())
    restored: List[Dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        product_id = entry.get("id")
        codigo = entry.get("codigo")
        tenant_id = entry.get("tenant_id")
        current = conn.execute(
            sa.select(
                _products.c.id,
                _products.c.tenant_id,
                _products.c.codigo,
                _products.c.nome,
                _products.c.tipo,
                _products.c.ativo,
                _products.c.updated_at,
            ).where(_products.c.id == product_id)
        ).first()
        if current is None:
            continue
        if str(current.codigo or "") != str(codigo or ""):
            continue
        if bool(current.ativo):
            continue
        previous_updated_at = _parse_dt(entry.get("updated_at_before"))
        conn.execute(
            sa.update(_products)
            .where(sa.and_(_products.c.id == product_id, _products.c.ativo == False))  # noqa: E712
            .values(ativo=True, updated_at=previous_updated_at or now)
        )
        conn.execute(
            _auth_audit_log.insert().values(
                **_audit_row(
                    tenant_id=str(tenant_id or current.tenant_id or "default"),
                    action=ACTION_ROLLBACK,
                    resource_id=str(product_id),
                    details={
                        "source": source,
                        "migration": MARKER_ID,
                        "batch_id": batch_id,
                        "codigo": current.codigo,
                        "nome": current.nome,
                        "tenant_id": tenant_id or current.tenant_id,
                    },
                    before={
                        "id": current.id,
                        "codigo": current.codigo,
                        "nome": current.nome,
                        "tipo": current.tipo,
                        "ativo": bool(current.ativo),
                        "updated_at": _iso(current.updated_at),
                    },
                    after={"ativo": True, "updated_at": _iso(previous_updated_at or now)},
                    source=source,
                    platform=_platform(conn),
                    now=now,
                )
            )
        )
        restored.append(
            {
                "id": product_id,
                "tenant_id": tenant_id or current.tenant_id,
                "codigo": current.codigo,
                "nome": current.nome,
            }
        )

    conn.execute(sa.delete(_system_settings).where(_system_settings.c.id == MARKER_ID))
    logger.warning(
        "p45.retirement.rolled_back",
        extra={"source": source, "restored": len(restored), "batch_id": batch_id},
    )
    return {
        "applied": True,
        "marker": MARKER_ID,
        "batch_id": batch_id,
        "restored": restored,
        "restored_count": len(restored),
    }


def _with_bind(bind: Connection | Engine, fn):
    if isinstance(bind, Engine):
        with bind.begin() as conn:
            return fn(conn)
    return fn(bind)


def retire_p45_products(bind: Connection | Engine, *, source: str = "migration") -> Dict[str, Any]:
    """Desativa logicamente produtos P45, audita e grava o marcador idempotente."""
    return _with_bind(bind, lambda conn: _retire(conn, source=source))


def rollback_p45_products(bind: Connection | Engine, *, source: str = "rollback") -> Dict[str, Any]:
    """Reativa apenas os produtos desativados pelo lote do marcador p45_retirement_v1."""
    return _with_bind(bind, lambda conn: _rollback(conn, source=source))
