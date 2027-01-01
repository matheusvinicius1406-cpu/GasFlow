"""
GasFlow — Sistema operacional para depósitos de gás e água.

Arquitetura: Domain-Driven Design (DDD)
- Domain: Entidades e interfaces de repositório
- Application: Casos de uso (Use Cases)
- Infrastructure: Implementações SQLAlchemy
- Presentation: API Routes e Schemas
"""

import asyncio
import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.infrastructure.database.init_db import init_db
from app.presentation.api.core.health import router as health_router
from app.presentation.api.core.discovery import router as discovery_router
from app.presentation.api.clients import router as client_router
from app.presentation.api.clients_extras import router as crm_extras_router
from app.presentation.api.orders import router as orders_router
from app.presentation.api.catalog.products import router as products_router
from app.presentation.api.logistics.delivery import router as delivery_router
from app.presentation.api.whatsapp.accounts import router as whatsapp_router
from app.presentation.api.catalog.inventory import router as inventory_router
from app.presentation.api.catalog.stock_control import router as stock_control_router
from app.presentation.api.finance.finance import router as finance_router
from app.presentation.api.ai import router as ai_router
from app.presentation.api.whatsapp.gateway import router as whatsapp_gateway_router
from app.presentation.api.audio import router as audio_router
from app.presentation.api.voice_call_ws import router as voice_call_router
from app.presentation.api.automation import router as automation_router
from app.presentation.api.core.auth import router as auth_router
from app.presentation.api.logistics.delivery_ops import router as delivery_ops_router
from app.presentation.api.core.dashboard import router as dashboard_router
from app.presentation.api.logistics.driver_api import router as driver_api_router
from app.presentation.api.logistics.driver_mobile_auth import router as driver_mobile_router
from app.presentation.api.logistics.driver_self import router as driver_self_router
from app.presentation.api.printer import router as printer_router
from app.presentation.api.finance.payments import router as payments_router
from app.presentation.api.finance.reports import router as reports_router
from app.presentation.api.core.settings import router as settings_router
from app.presentation.api.core.commercial_settings import router as commercial_settings_router
from app.presentation.api.core.admin import router as admin_router
from app.presentation.api.core.guardian import router as guardian_router
from app.presentation.api.core.server_overview import router as server_overview_router
from app.presentation.api.backup_ops import (
    retention_router as whatsapp_retention_router,
    router as backup_ops_router,
)
from app.presentation.api.coupons import router as coupons_router
from app.presentation.api.public_signup import router as public_signup_router
from app.presentation.api.public_tracking import router as public_tracking_router
from app.presentation.api.public_catalog import router as public_catalog_router
from app.presentation.api.site_operations import router as site_operations_router
from app.presentation.api.public_orders import router as public_orders_router
from app.presentation.api.public_contact import router as public_contact_router
from app.presentation.api.leads import router as leads_router
from app.presentation.api.lgpd import router as lgpd_router
from app.presentation.api.integrations import router as integrations_router
from app.presentation.api.whatsapp.contacts import router as contacts_crm_router
from app.presentation.api.purchase_notes import router as purchase_notes_router
from app.presentation.api.logistics.dispatch import router as dispatch_router
from app.presentation.api.operations import router as operations_router
from app.presentation.api.communication import router as communication_router
from app.presentation.api.segmentation import router as segmentation_router
from app.presentation.api.reorder import router as reorder_router
from app.presentation.api.whatsapp.automation import router as whatsapp_automation_router
from app.presentation.api.mobile_version import router as mobile_version_router
from app.presentation.api.release_manifest import router as release_manifest_router
from app.presentation.api.system_updates import (
    router as system_updates_router,
    updates_static_router,
)
from app.api.v1.router import api_v1_router
from app.core.config import env_flag, settings
from app.core.logging import LoggingMiddleware, setup_logging
from app.core.security_headers import SecurityHeadersMiddleware, apply_security_headers
from app.core.rate_limit import RateLimitMiddleware
from app.core.metrics import MetricsMiddleware, render_metrics

# Setup structured logging
logger = setup_logging(settings.log_level)


def _resolve_spa_file(dist: Path, full_path: str) -> Optional[Path]:
    """Resolve a file inside the SPA dist root, blocking traversal/symlink escape.

    Usa ``Path.is_relative_to`` (n��o compara��ǜo de prefixo textual): um
    diret��rio irm��o como ``dist-backup/secret.txt`` compartilha o prefixo
    ``dist`` mas nǜo pertence ao build.
    """
    if not full_path:
        return None
    root = dist.resolve()
    candidate = (root / full_path).resolve()
    if not candidate.is_relative_to(root):
        return None
    return candidate if candidate.is_file() else None


def _iniciar_ws_listener():
    if settings.realtime_backend != "redis":
        return None
    from app.infrastructure.realtime.websocket import start_cross_worker_listener

    task, _ = start_cross_worker_listener(url=settings.realtime_redis_url)
    return task


# ── Snapshot diário de estoque (P0 3.7) ─────────────────
# Garante o snapshot do dia no boot (idempotente) e agenda o job
# diário. Usa o mesmo intervalo do poller de automação (o job é
# no-op se já existir snapshot do dia). Desligado em TESTING.
def _inicializar_snapshot_diario() -> None:
    if os.getenv("TESTING"):
        return
    try:
        import sqlalchemy.orm

        from app.application.inventory.snapshot_service import StockDailySnapshotService
        from app.infrastructure.database.init_db import engine as _snap_engine

        _snap_session = sqlalchemy.orm.Session(bind=_snap_engine)
        try:
            _snap_count = StockDailySnapshotService(_snap_session, "default").ensure_initial_snapshot()
            if _snap_count:
                logger.info(
                    f"snapshot diário de estoque criado ({_snap_count} produtos)",
                    extra={"service": "gasflow-backend"},
                )
        finally:
            _snap_session.close()
    except Exception as exc:  # pragma: no cover — nunca derruba a API
        logger.warning(f"snapshot diário de estoque falhou no boot: {exc}")


# ── LGPD: purge de localizações antigas (App do Entregador) ──
# Retenção de 90 dias (driver_locations + offline_sync_log). Idempotente,
# roda no boot e depois 1x/dia junto do loop de snapshots.
def _inicializar_purge_lgpd() -> None:
    if os.getenv("TESTING"):
        return
    try:
        import sqlalchemy.orm

        from app.application.delivery.driver_location_service import purge_old_locations
        from app.infrastructure.database.init_db import engine as _purge_engine

        _purge_session = sqlalchemy.orm.Session(bind=_purge_engine)
        try:
            _purged = purge_old_locations(_purge_session)
            if _purged:
                logger.info(f"LGPD purge: {_purged} localizações antigas removidas")
        finally:
            _purge_session.close()
    except Exception as exc:  # pragma: no cover — nunca derruba a API
        logger.warning(f"purge de localizações falhou no boot: {exc}")


async def _snapshot_poller(poll_seconds: int) -> None:
    import sqlalchemy.orm

    from app.application.inventory.snapshot_service import StockDailySnapshotService
    from app.infrastructure.database.init_db import engine as _snap_engine

    while True:
        try:
            session = sqlalchemy.orm.Session(bind=_snap_engine)
            try:
                StockDailySnapshotService(session, "default").run_daily_snapshot()
            finally:
                session.close()
        except Exception as exc:  # pragma: no cover — nunca derruba a API
            logger.warning(f"snapshot poller falhou: {exc}")
        await asyncio.sleep(poll_seconds)


def _criar_poller_snapshot(poll_seconds: int):
    if poll_seconds <= 0 or os.getenv("TESTING"):
        return None
    task = asyncio.create_task(_snapshot_poller(poll_seconds))
    logger.info(
        f"snapshot poller iniciado (intervalo={poll_seconds}s)",
        extra={"service": "gasflow-backend"},
    )
    return task


# ── Executor de automações em background (opt-in) ────────
# Processa executions PENDING/APPROVED (incl. reativação) sem depender de
# chamada manual a POST /whatsapp-automation/process-pending. Desligado
# por padrão (AUTOMATION_POLL_SECONDS=0) — compose/cron externo continua
# sendo alternativa. Em multi-worker, qualquer worker pode processar:
# as executions são marcadas antes do envio (sem duplo envio).
async def _automation_poller(poll_seconds: int) -> None:
    import sqlalchemy.orm

    from app.infrastructure.database.init_db import engine as _poll_engine
    from app.infrastructure.repositories.whatsapp_automation_repository import (
        SQLAlchemyAutomationRepository,
    )
    from app.application.whatsapp_automation.executor import ExecutionProcessor

    from app.application.guardian.service import is_shedding

    while True:
        try:
            if is_shedding():
                # Prioridade da Missão C: sob sobrecarga crítica, o primeiro
                # a ceder é o não essencial. A execução fica na fila do banco
                # (nada é descartado); o poller só pausa o processamento.
                logger.info("automation poller pausado pelo Guardian (shedding não crítico)")
            else:
                session = sqlalchemy.orm.Session(bind=_poll_engine)
                try:
                    repo = SQLAlchemyAutomationRepository(session, "default")
                    processor = ExecutionProcessor(repo)
                    await processor.process_pending_executions(limit=10)
                finally:
                    session.close()
        except Exception as exc:  # pragma: no cover — nunca derruba a API
            logger.warning(f"automation poller falhou: {exc}")
        await asyncio.sleep(poll_seconds)


def _criar_poller_automacao(poll_seconds: int):
    if poll_seconds <= 0 or os.getenv("TESTING"):
        return None
    task = asyncio.create_task(_automation_poller(poll_seconds))
    logger.info(
        f"automation poller iniciado (intervalo={poll_seconds}s)",
        extra={"service": "gasflow-backend"},
    )
    return task


# ── Guardian: autorregulação determinística (Missão C) ────
# Ciclo periódico em thread (coleta /proc + sondas) com decisões somente
# leitura: registra incidente, publica métrica e sinaliza shedding do NÃO
# essencial. Nunca reinicia serviço, nunca roda migration, nunca apaga dado.
# Desligado em testes e por GUARDIAN_ENABLED=0; intervalo em
# GUARDIAN_INTERVAL_SECONDS (default 60s).
def _criar_poller_guardian(interval_seconds: int):
    if os.getenv("TESTING") or settings.environment in ("test", "testing"):
        return None
    if not env_flag("GUARDIAN_ENABLED", True):
        logger.info("guardian desligado (GUARDIAN_ENABLED=0)")
        return None
    if interval_seconds <= 0:
        return None
    from app.application.guardian.service import run_forever

    task = asyncio.create_task(run_forever(float(interval_seconds)))
    logger.info(
        f"guardian iniciado (intervalo={interval_seconds}s)",
        extra={"service": "gasflow-backend"},
    )
    return task


async def _encerrar_tarefa(task) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Application lifespan: startup and shutdown."""
    setup_realtime_bridge()
    _ws_listener_task = _iniciar_ws_listener()
    _automation_poll_seconds = int(os.getenv("AUTOMATION_POLL_SECONDS", "0"))
    _guardian_poll_seconds = int(os.getenv("GUARDIAN_INTERVAL_SECONDS", "60"))
    _inicializar_snapshot_diario()
    _inicializar_purge_lgpd()
    _snapshot_poll_task = _criar_poller_snapshot(_automation_poll_seconds)
    _automation_poll_task = _criar_poller_automacao(_automation_poll_seconds)
    _guardian_poll_task = _criar_poller_guardian(_guardian_poll_seconds)
    yield
    await _encerrar_tarefa(_ws_listener_task)
    await _encerrar_tarefa(_automation_poll_task)
    await _encerrar_tarefa(_snapshot_poll_task)
    await _encerrar_tarefa(_guardian_poll_task)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Sistema operacional para depósitos de gás e água — API + WhatsApp Automation",
    lifespan=lifespan,
    # Swagger/ReDoc/OpenAPI públicos vazam o mapa completo da API:
    # fora em produção (settings.docs_enabled; DOCS_ENABLED=1 reabre).
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

# CORS (adicionado primeiro = mais interno)
# F10.4: a página pública de cadastro (Vercel) chama a API direto do
# navegador — a origem dela entra junto (PUBLIC_SIGNUP_ORIGINS), sem
# precisar abrir CORS_ORIGINS do admin. Dedup para não repetir entrada.
_cors_origins = list(dict.fromkeys([*settings.cors_origins, *settings.public_signup_origins]))
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=settings.cors_methods,
    allow_headers=settings.cors_headers,
)

# Rate limiting
app.add_middleware(RateLimitMiddleware)

# Request logging
app.add_middleware(LoggingMiddleware)

# Prometheus metrics (requisições + latência)
app.add_middleware(MetricsMiddleware)

# Security headers — adicionado por último = mais externo. Assim, respostas
# curtas geradas por CORS (preflight) e rate limit (429/503) também recebem
# os headers. Em Starlette, o último `add_middleware` fica no topo da pilha.
app.add_middleware(SecurityHeadersMiddleware)

# Initialize database (creates tables if not using migrations)
init_db()

logger.info(f"GasFlow backend starting — env={settings.environment}", extra={"service": "gasflow-backend"})


def _metrics_allowed(request: Request) -> bool:
    """GET /metrics é infraestrutura, não API de produto.

    Antes da matriz de rotas (2026-10-09) era anônimo e anunciava volume de
    requisições/erros por rota a qualquer um que varresse a porta. Hoje:
      * METRICS_PUBLIC=1 → liberado (rede interna do compose/monitoração);
      * senão → só com a chave de serviço (X-GasFlow-Key ou Bearer);
      * sem as duas → 401 (sem credenciais ≠ sem permissão).
    """
    if settings.metrics_public:
        return True
    # Credencial dedicada (METRICS_KEY) tem precedência. Sem ela, mantém a
    # chave de serviço atual para compatibilidade (rotação é decisão do dono).
    key = settings.metrics_key or settings.whatsapp_service_key
    if not key:
        return False
    supplied = request.headers.get("X-GasFlow-Key")
    if not supplied:
        auth = request.headers.get("Authorization") or ""
        supplied = auth[7:] if auth.startswith("Bearer ") else None
    return bool(supplied) and hmac.compare_digest(key, supplied)


@app.get("/metrics")
def metrics_endpoint(request: Request):
    """Prometheus metrics (formato text/plain)."""
    if not _metrics_allowed(request):
        raise HTTPException(status_code=401, detail="Metrics disabled (METRICS_PUBLIC=0 ou chave de serviço)")
    body, content_type = render_metrics()
    return Response(content=body, media_type=content_type)


@app.get("/")
def root():
    # Desktop: FRONTEND_DIST setado → a raiz serve o app React original.
    if _frontend_dist and (_Path(_frontend_dist) / "index.html").is_file():
        return _FileResponse(_Path(_frontend_dist) / "index.html")
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "online",
        "architecture": "Domain-Driven Design (DDD)",
        "services": {
            "api": "http://localhost:8000",
            "whatsapp": "http://localhost:3001",
            "whatsapp_connect": "http://localhost:3001/connect",
            **({"docs": "http://localhost:8000/docs"} if settings.docs_enabled else {}),
        },
    }


# Root-level routers (backward compatibility)
app.include_router(health_router)
# Descoberta de servidor (independência de IP): /.well-known/gasflow-server.json
app.include_router(discovery_router)

# Lista única dos routers de módulos da API. A mesma lista alimenta a raiz
# (compatibilidade) e o espelho /api do modo embutido (FRONTEND_DIST). Manter
# uma lista só evita drift entre as duas superfícies.
_root_api_routers = [
    client_router,
    # P1 §9 — CRM completo: endereços alternativos, tags manuais, VIP e preço por
    # segmento. Prefixo próprio (`/crm`) para não colidir com `GET /clients/{codigo}`.
    crm_extras_router,
    orders_router,
    products_router,
    delivery_router,
    whatsapp_router,
    # stock_control_router antes de inventory_router: as rotas estáticas
    # /inventory/conferences e /inventory/returns não podem ser capturadas por
    # GET /inventory/{product_codigo} (declarado no inventory_router).
    stock_control_router,
    inventory_router,
    finance_router,
    ai_router,
    whatsapp_gateway_router,
    audio_router,
    voice_call_router,
    automation_router,
    auth_router,
    delivery_ops_router,
    driver_api_router,
    driver_mobile_router,
    driver_self_router,
    printer_router,
    payments_router,
    reports_router,
    dashboard_router,
    dispatch_router,
    operations_router,
    communication_router,
    segmentation_router,
    reorder_router,
    whatsapp_automation_router,
    settings_router,
    commercial_settings_router,
    admin_router,
    guardian_router,
    server_overview_router,
    backup_ops_router,
    site_operations_router,
    whatsapp_retention_router,
    coupons_router,
    public_signup_router,
    public_tracking_router,
    public_catalog_router,
    public_orders_router,
    public_contact_router,
    leads_router,
    lgpd_router,
    integrations_router,
    contacts_crm_router,
    purchase_notes_router,
    mobile_version_router,
    release_manifest_router,
    system_updates_router,
]
for _r in _root_api_routers:
    app.include_router(_r)

# Store próprio de atualizações (manifestos, checksums e pacotes).
app.include_router(updates_static_router)

# Seed das configurações padrão (idempotente)
from sqlalchemy.orm import Session as DBSession
from app.infrastructure.database.init_db import engine as _engine
from app.application.settings.settings_service import SettingsService as _SettingsSvc

_settings_seed_session = _SettingsSvc(DBSession(bind=_engine))
try:
    _created = _settings_seed_session.seed_defaults()
    if _created:
        logger.info(f"system_settings seeded: {_created} defaults criados")
except Exception as _e:  # pragma: no cover
    logger.warning(f"settings seed skipped: {_e}")

# WebSocket realtime
from app.infrastructure.realtime.websocket import router as realtime_ws_router, setup_realtime_bridge

app.include_router(realtime_ws_router)

# Unified v1 API (same routers, /api/v1 prefix)
app.include_router(api_v1_router)

# ── Frontend embutido (GasFlow Desktop) ─────────────────
# Quando FRONTEND_DIST aponta para o build do React (frontend/dist), o
# backend serve o frontend na raiz e espelha TODOS os routers raiz sob
# /api (mesmo contrato do proxy do vite: baseURL '/api' → path sem /api).
# Desligado por padrão — docker/nginx continuam como estavam.
from pathlib import Path as _Path
from fastapi.staticfiles import StaticFiles as _StaticFiles
from fastapi.responses import FileResponse as _FileResponse

_frontend_dist = os.getenv("FRONTEND_DIST", "")
if _frontend_dist and _Path(_frontend_dist).is_dir():
    for _r in _root_api_routers:
        app.include_router(_r, prefix="/api")

    _dist = _Path(_frontend_dist)

    # ── Fallback de navegação do SPA ──────────────────────────────
    # Várias rotas do React Router têm o mesmo caminho de rotas de API
    # (/orders, /products, /finance, /whatsapp/*), e essas rotas de API são
    # registradas na raiz e vêm antes do catch-all: um F5 em /orders devolvia
    # JSON/401 no navegador em vez do app. Navegação de browser
    # (Accept: text/html) passa a receber o shell antes do roteamento;
    # chamadas de API (axios/OkHttp mandam Accept JSON) seguem o fluxo normal.
    # Só existe quando FRONTEND_DIST está configurado.
    _spa_nav_exclude = (
        "/api",
        "/ws",
        "/metrics",
        "/health",
        "/ready",
        "/docs",
        "/openapi.json",
        "/redoc",
        "/payments/webhook",
        "/updates",
        "/system",
    )

    def _spa_path_excluded(path: str) -> bool:
        # Exclui o prefixo exato ou subcaminhos (`/api`, `/api/...`), nunca
        # prefixos parciais como `/apiX` (que poderiam escapar da regra).
        return any(path == prefix or path.startswith(prefix + "/") for prefix in _spa_nav_exclude)

    @app.middleware("http")
    async def _spa_navigation_fallback(request: Request, call_next):
        accept = (request.headers.get("accept") or "").lower()
        if (
            request.method == "GET"
            and "text/html" in accept
            and not _spa_path_excluded(request.url.path)
            and (_dist / "index.html").is_file()
        ):
            # Este middleware é mais externo que o de cabeçalhos de segurança:
            # a resposta curto-circuitada precisa dos mesmos headers (inclusive
            # o CSP do shell, que aqui é HTML).
            return apply_security_headers(_FileResponse(_dist / "index.html"))
        return await call_next(request)

    if (_dist / "assets").is_dir():
        app.mount("/assets", _StaticFiles(directory=str(_dist / "assets")), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def _spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            from fastapi import HTTPException as _HTTPException

            raise _HTTPException(status_code=404, detail="Not Found")
        candidate = _resolve_spa_file(_dist, full_path)
        # segurança: nunca servir fora de dist/
        if candidate is not None:
            return _FileResponse(candidate)
        return _FileResponse(_dist / "index.html")
