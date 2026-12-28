"""Módulo "Site e Vendas Online" — API administrativa (Onda 5).

Duas responsabilidades separadas, com fonte única de verdade cada uma:

- **Operação comercial** (`/site/operations/overview`, `/reprocess`): visão do
  catálogo público, pedidos originados do site (`source=WEB`), versão do
  catálogo e sinais de prontidão. Nenhum dado comercial é criado aqui.
- **Técnica** (`/site/operations/integration`, `/test-connection`): URL pública
  e teste de conexão. A configuração vive somente no backend
  (`system_settings`); o renderer nunca recebe segredos.

A integração do Site GasFlow é same-origin (o site público é servido pelo
mesmo backend), portanto não existe token compartilhado a distribuir ao
cliente. Qualquer credencial que venha a ser necessária fica exclusivamente
no backend. O teste de conexão usa validação de URL e timeout curto.
"""

from __future__ import annotations

import ipaddress
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.application.commerce.config import load_commercial_config, product_matches_blocked_terms
from app.domain.security.models import TenantContext
from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_model import OrderModel
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository
from app.infrastructure.repositories.settings_model import SystemSettingModel
from app.presentation.api.public_catalog import _catalog_version
from app.presentation.dependencies import require_admin

router = APIRouter(prefix="/site/operations", tags=["Site Operations"])

PUBLIC_TENANT_ID = "default"
SCHEMA_VERSION = "site-integration/v1"
PROBE_TIMEOUT_S = 5.0

SETTING_BASE_URL = "site.public_base_url"
SETTING_ENABLED = "site.enabled"
SETTING_LAST_TEST_AT = "site.last_test_at"
SETTING_LAST_TEST_STATUS = "site.last_test_status"
SETTING_LAST_TEST_MESSAGE = "site.last_test_message"
SETTING_LAST_TEST_LATENCY_MS = "site.last_test_latency_ms"
SETTING_LAST_SYNC_AT = "site.last_sync_at"
SETTING_LAST_SYNC_VERSION = "site.last_sync_version"

_SITE_SETTING_KEYS = (
    SETTING_BASE_URL,
    SETTING_ENABLED,
    SETTING_LAST_TEST_AT,
    SETTING_LAST_TEST_STATUS,
    SETTING_LAST_TEST_MESSAGE,
    SETTING_LAST_TEST_LATENCY_MS,
    SETTING_LAST_SYNC_AT,
    SETTING_LAST_SYNC_VERSION,
)


class SiteIntegrationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_base_url: Optional[str] = None
    enabled: Optional[bool] = None
    clear_base_url: bool = False


class SiteIntegrationOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_base_url: Optional[str] = None
    configured: bool
    enabled: bool
    status: str
    last_test_at: Optional[str] = None
    last_test_status: Optional[str] = None
    last_test_message: Optional[str] = None
    last_test_latency_ms: Optional[int] = None


class SiteCatalogOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_products: int
    public_products: int
    out_of_stock_public: int
    blocked_mention_products: int
    is_empty: bool
    version: str
    ordering_enabled: bool
    ordering_block_reason: Optional[str] = None
    missing_config: List[str] = []


class SiteOrdersOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_web_orders: int
    by_status: Dict[str, int]
    last_order_at: Optional[str] = None


class SiteOverviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str
    generated_at: str
    catalog: SiteCatalogOverview
    orders: SiteOrdersOverview
    integration: SiteIntegrationOut
    last_sync_at: Optional[str] = None
    last_sync_version: Optional[str] = None


class SiteConnectionTestOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    status_code: Optional[int] = None
    latency_ms: int
    message: str
    tested_url: Optional[str] = None
    checked_at: str


class SiteReprocessOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    version: str
    changed: bool
    synced_at: str


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_setting(db: Session, key: str) -> SystemSettingModel:
    row = db.get(SystemSettingModel, key)
    if row is None:
        row = SystemSettingModel(
            id=key,
            category="site",
            value=None,
            description=f"Site GasFlow — {key}",
            is_editable=True,
            updated_by="system:seed",
        )
        db.add(row)
        db.flush()
    return row


def _get_value(db: Session, key: str) -> Any:
    row = db.get(SystemSettingModel, key)
    return row.value if row is not None else None


def _set_value(db: Session, key: str, value: Any, actor: str) -> None:
    row = _ensure_setting(db, key)
    row.value = value
    row.updated_by = actor


def _audit(
    db: Session,
    ctx: TenantContext,
    action: str,
    resource_id: str,
    before: Dict[str, Any],
    after: Dict[str, Any],
) -> None:
    SQLAlchemyAuditRepository(db).create(
        actor_id=str(ctx.user_id or ""),
        tenant_id=ctx.tenant_id,
        action=action,
        resource="site_integration",
        resource_id=resource_id,
        before_json=before,
        after_json=after,
        platform="desktop",
        commit=False,
    )


def _validate_public_url_host(host: str) -> None:
    if not host:
        raise HTTPException(status_code=422, detail="URL sem host válido.")
    if host in ("169.254.169.254", "metadata.google.internal"):
        raise HTTPException(status_code=422, detail="Destino de metadados não é permitido.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        raise HTTPException(status_code=422, detail="Endereço IP não permitido para integração.")


def _normalize_public_url(raw: str) -> str:
    """Valida a URL pública do site e devolve forma canônica sem barra final.

    Regras mínimas de segurança (SSRF): apenas http/https, sem credenciais na
    URL, sem query/fragment e sem destinos link-local/metadata.
    """
    value = raw.strip()
    if not value:
        raise HTTPException(status_code=422, detail="Informe a URL pública do site.")
    if len(value) > 300:
        raise HTTPException(status_code=422, detail="URL pública muito longa.")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(status_code=422, detail="Use uma URL http:// ou https://.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="Não inclua usuário/senha na URL.")
    if parsed.query or parsed.fragment:
        raise HTTPException(status_code=422, detail="A URL base não deve conter query ou fragmento.")
    _validate_public_url_host((parsed.hostname or "").strip().lower())
    if parsed.port is not None and not (1 <= parsed.port <= 65535):
        raise HTTPException(status_code=422, detail="Porta inválida.")
    return value.rstrip("/")


def _probe_public_site(base_url: str, *, transport: Optional[httpx.BaseTransport] = None) -> SiteConnectionTestOut:
    """Executa GET no catálogo público configurado, sem seguir redirecionamentos."""
    checked_at = _now_iso()
    target = f"{base_url}/api/v1/public/catalog/config"
    started = time.perf_counter()
    try:
        with httpx.Client(
            timeout=PROBE_TIMEOUT_S,
            follow_redirects=False,
            transport=transport,
        ) as client:
            response = client.get(target, headers={"accept": "application/json"})
        latency_ms = int((time.perf_counter() - started) * 1000)
        if 200 <= response.status_code < 300:
            try:
                payload = response.json()
                valid = isinstance(payload, dict) and "ordering_enabled" in payload
            except ValueError:
                valid = False
            if not valid:
                return SiteConnectionTestOut(
                    ok=False,
                    status_code=response.status_code,
                    latency_ms=latency_ms,
                    message="Resposta inesperada do site (contrato do catálogo inválido).",
                    tested_url=target,
                    checked_at=checked_at,
                )
            return SiteConnectionTestOut(
                ok=True,
                status_code=response.status_code,
                latency_ms=latency_ms,
                message="Site público respondeu com o contrato do catálogo.",
                tested_url=target,
                checked_at=checked_at,
            )
        return SiteConnectionTestOut(
            ok=False,
            status_code=response.status_code,
            latency_ms=latency_ms,
            message=f"Site respondeu HTTP {response.status_code}.",
            tested_url=target,
            checked_at=checked_at,
        )
    except httpx.TimeoutException:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return SiteConnectionTestOut(
            ok=False,
            status_code=None,
            latency_ms=latency_ms,
            message="Tempo esgotado ao conectar ao site público.",
            tested_url=target,
            checked_at=checked_at,
        )
    except httpx.HTTPError:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return SiteConnectionTestOut(
            ok=False,
            status_code=None,
            latency_ms=latency_ms,
            message="Não foi possível conectar ao site público.",
            tested_url=target,
            checked_at=checked_at,
        )


def _catalog_overview(db: Session) -> SiteCatalogOverview:
    product_repo = SQLAlchemyProductRepository(db, PUBLIC_TENANT_ID)
    inventory_repo = SQLAlchemyInventoryRepository(db, PUBLIC_TENANT_ID)
    config = load_commercial_config(db, PUBLIC_TENANT_ID)
    products = product_repo.listar_todos()
    public_products = 0
    out_of_stock = 0
    for product in products:
        if product_matches_blocked_terms(product, config.blocked_product_terms):
            continue
        public_products += 1
        inventory = inventory_repo.get_by_product(product.codigo)
        available = int(inventory.available_quantity) if inventory is not None else 0
        if available <= 0:
            out_of_stock += 1
    blocked_count = sum(
        1 for product in products if product_matches_blocked_terms(product, config.blocked_product_terms)
    )
    return SiteCatalogOverview(
        active_products=len(products),
        public_products=public_products,
        out_of_stock_public=out_of_stock,
        blocked_mention_products=blocked_count,
        is_empty=public_products == 0,
        version=_catalog_version(db),
        ordering_enabled=bool(config.ordering_enabled),
        ordering_block_reason=config.block_reason(),
        missing_config=list(config.missing_config),
    )


def _orders_overview(db: Session, tenant_id: str) -> SiteOrdersOverview:
    base = db.query(OrderModel).filter(
        OrderModel.tenant_id == tenant_id,
        OrderModel.source == "WEB",
    )
    total = base.count()
    rows = (
        db.query(OrderModel.status, func.count(OrderModel.id))
        .filter(OrderModel.tenant_id == tenant_id, OrderModel.source == "WEB")
        .group_by(OrderModel.status)
        .all()
    )
    by_status = {str(status): int(count) for status, count in rows}
    last = (
        db.query(func.max(OrderModel.created_at))
        .filter(OrderModel.tenant_id == tenant_id, OrderModel.source == "WEB")
        .scalar()
    )
    return SiteOrdersOverview(
        total_web_orders=total,
        by_status=by_status,
        last_order_at=last.isoformat() if last is not None else None,
    )


def _integration_out(db: Session) -> SiteIntegrationOut:
    base_url = _get_value(db, SETTING_BASE_URL)
    enabled = bool(_get_value(db, SETTING_ENABLED) or False)
    last_status = _get_value(db, SETTING_LAST_TEST_STATUS)
    last_message = _get_value(db, SETTING_LAST_TEST_MESSAGE)
    last_latency = _get_value(db, SETTING_LAST_TEST_LATENCY_MS)
    configured = bool(base_url)
    if not configured:
        status = "not_configured"
    elif last_status == "ok":
        status = "ok"
    elif last_status:
        status = "error"
    else:
        status = "unverified"
    return SiteIntegrationOut(
        public_base_url=base_url,
        configured=configured,
        enabled=enabled,
        status=status,
        last_test_at=_get_value(db, SETTING_LAST_TEST_AT),
        last_test_status=last_status,
        last_test_message=last_message,
        last_test_latency_ms=int(last_latency) if last_latency is not None else None,
    )


@router.get("/overview", response_model=SiteOverviewOut)
def site_overview(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> SiteOverviewOut:
    return SiteOverviewOut(
        schema_version=SCHEMA_VERSION,
        generated_at=_now_iso(),
        catalog=_catalog_overview(db),
        orders=_orders_overview(db, ctx.tenant_id),
        integration=_integration_out(db),
        last_sync_at=_get_value(db, SETTING_LAST_SYNC_AT),
        last_sync_version=_get_value(db, SETTING_LAST_SYNC_VERSION),
    )


@router.get("/integration", response_model=SiteIntegrationOut)
def get_site_integration(
    db: Session = Depends(get_db),
    _ctx: TenantContext = Depends(require_admin),
) -> SiteIntegrationOut:
    return _integration_out(db)


@router.put("/integration", response_model=SiteIntegrationOut)
def update_site_integration(
    body: SiteIntegrationUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> SiteIntegrationOut:
    before = _integration_out(db).model_dump()
    if body.clear_base_url:
        _set_value(db, SETTING_BASE_URL, None, str(ctx.user_id or ""))
        _set_value(db, SETTING_LAST_TEST_STATUS, None, str(ctx.user_id or ""))
        _set_value(db, SETTING_LAST_TEST_AT, None, str(ctx.user_id or ""))
        _set_value(db, SETTING_LAST_TEST_MESSAGE, None, str(ctx.user_id or ""))
        _set_value(db, SETTING_LAST_TEST_LATENCY_MS, None, str(ctx.user_id or ""))
    elif body.public_base_url is not None:
        normalized = _normalize_public_url(body.public_base_url)
        current = _get_value(db, SETTING_BASE_URL)
        if normalized != current:
            _set_value(db, SETTING_BASE_URL, normalized, str(ctx.user_id or ""))
            # URL mudou: o resultado de teste anterior deixa de valer.
            _set_value(db, SETTING_LAST_TEST_STATUS, None, str(ctx.user_id or ""))
            _set_value(db, SETTING_LAST_TEST_AT, None, str(ctx.user_id or ""))
            _set_value(db, SETTING_LAST_TEST_MESSAGE, None, str(ctx.user_id or ""))
            _set_value(db, SETTING_LAST_TEST_LATENCY_MS, None, str(ctx.user_id or ""))
    if body.enabled is not None:
        _set_value(db, SETTING_ENABLED, bool(body.enabled), str(ctx.user_id or ""))
    if body.public_base_url is None and not body.clear_base_url and body.enabled is None:
        raise HTTPException(status_code=422, detail="Nenhuma alteração informada.")
    after = _integration_out(db).model_dump()
    _audit(db, ctx, "site.integration.update", "site", before, after)
    db.commit()
    return _integration_out(db)


@router.post("/test-connection", response_model=SiteConnectionTestOut)
def test_site_connection(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> SiteConnectionTestOut:
    base_url = _get_value(db, SETTING_BASE_URL)
    if not base_url:
        raise HTTPException(
            status_code=422,
            detail="Configure a URL pública do site antes de testar a conexão.",
        )
    result = _probe_public_site(str(base_url))
    actor = str(ctx.user_id or "")
    _set_value(db, SETTING_LAST_TEST_AT, result.checked_at, actor)
    _set_value(db, SETTING_LAST_TEST_STATUS, "ok" if result.ok else "error", actor)
    _set_value(db, SETTING_LAST_TEST_MESSAGE, result.message, actor)
    _set_value(db, SETTING_LAST_TEST_LATENCY_MS, result.latency_ms, actor)
    _audit(
        db,
        ctx,
        "site.integration.test",
        "site",
        {},
        {"ok": result.ok, "status_code": result.status_code, "latency_ms": result.latency_ms},
    )
    db.commit()
    return result


@router.post("/reprocess", response_model=SiteReprocessOut)
def reprocess_site_catalog(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_admin),
) -> SiteReprocessOut:
    """Recalcula a versão pública do catálogo e registra a sincronização.

    Idempotente: chamadas repetidas com o mesmo catálogo devolvem a mesma
    versão (`changed=False`); nenhum produto ou pedido é criado/alterado.
    """
    version = _catalog_version(db)
    previous = _get_value(db, SETTING_LAST_SYNC_VERSION)
    synced_at = _now_iso()
    _set_value(db, SETTING_LAST_SYNC_AT, synced_at, str(ctx.user_id or ""))
    _set_value(db, SETTING_LAST_SYNC_VERSION, version, str(ctx.user_id or ""))
    _audit(
        db,
        ctx,
        "site.catalog.reprocess",
        "catalog",
        {"version": previous},
        {"version": version},
    )
    db.commit()
    return SiteReprocessOut(
        ok=True,
        version=version,
        changed=previous != version,
        synced_at=synced_at,
    )
