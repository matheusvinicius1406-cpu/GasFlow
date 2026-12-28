from typing import cast

from sqlalchemy import Table

from app.infrastructure.database.base import Base  # noqa: F401
from app.infrastructure.database.connection import SessionLocal, engine

# Importa todos os modelos para criar as tabelas.
# Os imports abaixo são side-effect: registrar a classe no módulo faz o
# SQLAlchemy registrar a tabela no Base.metadata. Por isso F401 é ignorado
# de propósito (os nomes não são usados diretamente aqui).

# Models adicionais usados em runtime (importados via routers em main.py).
# Mantidos aqui explicitamente para que init_db() e as migrations Alembic
# reflitam o MESMO conjunto de tabelas do app (evita drift de schema).
from app.infrastructure.repositories.client_model import ClientModel  # noqa: F401
from app.infrastructure.repositories.order_model import OrderModel  # noqa: F401
from app.infrastructure.repositories.order_item_model import OrderItemModel  # noqa: F401
from app.infrastructure.repositories.service_credential_model import ServiceCredentialModel  # noqa: F401
from app.infrastructure.repositories.product_model import ProductModel  # noqa: F401
from app.infrastructure.repositories.delivery_model import DeliveryDriverModel  # noqa: F401
from app.infrastructure.repositories.driver_stock_model import (  # noqa: F401 — F7
    DriverStockModel,
    DriverStockEventModel,
)
from app.infrastructure.repositories.vehicle_model import (  # noqa: F401
    VehicleModel,
    VehicleCapacityModel,
    VehicleLoadModel,
)
from app.infrastructure.repositories.whatsapp_model import (  # noqa: F401
    WhatsAppConversationModel,
    WhatsAppMessageModel,
)
from app.infrastructure.repositories.whatsapp_retention_repository import (  # noqa: F401 — P0 retenção
    WhatsAppMessageArchiveModel,
)
from app.infrastructure.repositories.inventory_model import (  # noqa: F401
    InventoryModel,
    StockMovementModel,
    StockReservationModel,
)
from app.infrastructure.repositories.financial_models import (  # noqa: F401
    PaymentModel,
    ReceivableModel,
    ExpenseModel,
    CashMovementModel,
    FinancialLedgerModel,
    FinanceBudgetModel,
    FinanceSavedReportModel,
)
from app.infrastructure.ai.models import (  # noqa: F401
    ConversationModel,
    AIMessageModel,
    AIAuditLogModel,
    AIUsageEventModel,
    AIToolExecutionModel,
    AIActionModel,
)
from app.infrastructure.repositories.delivery_persistence_model import (  # noqa: F401
    DeliveryRecord,
    DriverLocationRecord,
    OutboxEntry,
    DriverSessionRecord,
    IdempotencyKeyRecord,
)
from app.infrastructure.repositories.auth_model import (  # noqa: F401
    AuthUserModel,
    AuthSessionModel,
    AuthTenantModel,
    AuthRoleModel,
    AuthMembershipModel,
    AuthAuditModel,
)
from app.infrastructure.repositories.payment_model import (  # noqa: F401
    PaymentMethodRecord,
    PixConfigRecord,
    PaymentServiceRecord,
)
from app.infrastructure.repositories.route_model import (  # noqa: F401
    RouteRecord,
    RouteStopRecord,
)
from app.infrastructure.repositories.route_plan_model import RoutePlanRecord  # noqa: F401 — A4
from app.infrastructure.repositories.whatsapp_automation_model import (  # noqa: F401
    AutomationRuleModel,
    AutomationExecutionModel,
)
from app.infrastructure.repositories.segmentation_model import SegmentModel  # noqa: F401
from app.infrastructure.repositories.settings_model import SystemSettingModel  # noqa: F401
from app.infrastructure.repositories.coupon_model import (  # noqa: F401
    CouponModel,
    CouponRedemptionModel,
)
from app.infrastructure.repositories.lead_model import LeadModel  # noqa: F401
from app.infrastructure.repositories.integration_model import (  # noqa: F401
    IntegrationModel,
    ImportedOrderModel,
    SyncLogModel,
)
from app.infrastructure.repositories.rbac_model import (  # noqa: F401
    PermissionModel,
    RolePermissionModel,
    UserPermissionOverrideModel,
    StockDailySnapshotModel,
)
from app.infrastructure.repositories.purchase_note_model import (  # noqa: F401
    PurchaseNoteModel,
    PurchaseNoteItemModel,
)
from app.infrastructure.repositories.print_job_model import PrintJobModel  # noqa: F401 — F10.7
from app.infrastructure.repositories.geocode_cache_model import GeocodeCacheModel  # noqa: F401 — v7
from app.infrastructure.repositories.contact_job_model import ContactJobModel  # noqa: F401 — v8
from app.infrastructure.repositories.ibge_model import (  # noqa: F401 — v9
    CnefeEnderecoModel,
    LogradouroFaceModel,
    LogradouroNoModel,
)


def _ensure_sqlite_columns() -> None:
    """Migrations leves e idempotentes para SQLite em produção (app Desktop).

    `Base.metadata.create_all()` cria tabelas NOVAS, mas nunca altera tabelas
    já existentes — um banco criado por uma versão antiga do app fica sem as
    colunas novas (ex.: clients.has_name/is_whatsapp/last_interaction_at/
    last_sync_at/marketing_status), derrubando todo SELECT/INSERT da entidade
    com `OperationalError: no such column`.

    Aqui comparamos o schema real (PRAGMA table_info) com o metadata e
    adicionamos as colunas faltantes via ALTER TABLE. Tipos SQLite são
    permissivos; defaults aplicam-se a linhas novas (NULL para as antigas).

    **Somente SQLite**: `PRAGMA` é sintaxe exclusiva do SQLite e falha com
    `ProgrammingError` em PostgreSQL. Em outros dialetos o schema vem do
    Alembic (`alembic upgrade head`), então a operação vira no-op (R-1 do
    relatório runtime LAB-01→LAB-05).
    """
    from sqlalchemy import text

    if engine.url.get_backend_name() != "sqlite":
        return  # PRAGMA é SQLite-only; Alembic é a fonte de schema nos demais dialetos

    type_map = {str: "TEXT", bool: "BOOLEAN", int: "INTEGER", float: "REAL"}
    with engine.connect() as conn:
        for table in Base.metadata.sorted_tables:
            existing = {row[1] for row in conn.execute(text(f'PRAGMA table_info("{table.name}")')).fetchall()}
            if not existing:
                continue  # tabela ainda não existe — create_all cuida dela
            for column in table.columns:
                if column.name in existing:
                    continue
                col_type = type_map.get(column.type.python_type, "TEXT")
                default = ""
                if column.nullable is False:
                    default = " DEFAULT ''" if col_type == "TEXT" else " DEFAULT 0"
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}{default}'))
        conn.commit()


SCHEMA_VERSION = (
    10  # v10: aposentadoria lógica do P45 no catálogo principal (Desktop):
    # marca ativo=False sem apagar histórico, audita em auth_audit_log e grava
    # marcador idempotente p45_retirement_v1 (ver p45_retirement.py).
    # v9: IBGE — cnefe_endereco/logradouro_face/logradouro_no +
    # geocode_cache.intersecoes_provider (Fase 3, ADR-0008): "entre ruas" por
    # dado oficial do Censo 2022 em vez do Overpass público.
    # Consumido por infrastructure/geocoding/ibge_provider.py.
    # v8: contact_jobs — job persistido do renomeador em lote (Fase 2 §9 etapa 8).
    # Retomável por cursor keyset (codigo/id); consumido por application/contacts/jobs.py.
    # v7: geocode_cache — cache de geocoding por RUA (Fase 2 §6/§7, ADR-0004).
    # v6: geocoding de contatos (.vcf) — clients.cidade/uf/nome_importado
    # (Fase 2 §7). geocode_cache/contact_jobs entram com os consumidores.
    # v5: colunas de geocoding do renomeador de contatos (.vcf — ADR-0001):
    # clients.cep, entre_ruas, geocode_status, lat, lng (aditivas, nullable).
    # v4: Reorganização estrutural (docs/reorg-plan.md) — limpeza TOTAL do
    # banco (clients, whatsapp_conversations/messages, ai_conversations/messages)
    # + catálogo real (2 produtos: Água R$10, Gás P13 R$120 com cartão 1x/2x).
    # v3: Decisão B3(a) — débito de estoque movido do pedido CONFIRMED
    # para a entrega DELIVERED (reversão one-shot dos débitos prematuros;
    # ver _revert_premature_stock_debits e docs/migrations/2026-09-delivery-debit.md).
    # v2: colunas CRM de clients (has_name, is_whatsapp, last_interaction_at, last_sync_at, marketing_status)
)


def _backup_before_migration() -> None:
    """Backup automático do arquivo SQLite ANTES de qualquer migration (A.3).

    Roda só quando há migration pendente (versão gravada < SCHEMA_VERSION),
    antes do primeiro ALTER TABLE. Guarda até MAX_BACKUPS cópias em
    `<banco>.backups/gasflow-v<N>-<timestamp>.db` — se a migration corromper
    o banco, o dado do cliente é restaurável sem depender do usuário.
    Silenciosa em falha de backup? Não: loga e PROPAGA — melhor o app não
    migrar do que migrar sem rede de segurança.
    """
    import logging
    import shutil
    from datetime import datetime
    from pathlib import Path

    from sqlalchemy import text

    if engine.url.get_backend_name() != "sqlite":
        return  # backup de arquivo só faz sentido para SQLite

    # `engine.url.database` é o caminho já decodificado. NÃO usar
    # `str(engine.url)`: no Windows ele percent-encoda o caminho
    # (`C%3A%5CUsers\...`) e o arquivo "não existe", pulando o backup.
    database = engine.url.database
    if not database or database == ":memory:":
        return  # banco em memória — nada a proteger

    db_path = Path(database)
    if not db_path.is_absolute():
        db_path = db_path.resolve()
    if not db_path.exists():
        return  # banco novo — nada a proteger

    # Migration pendente? Compara versão gravada com a do código.
    pending = False
    try:
        with engine.connect() as conn:
            row = conn.execute(text("SELECT version FROM _schema_version WHERE id = 1")).fetchone()
            pending = (row[0] if row else 0) < SCHEMA_VERSION
    except Exception:
        # Tabela ausente/ilegível = banco pré-versionamento: tem migration a
        # fazer (a _ensure_schema_version criará a tabela) → backupear.
        logging.getLogger("gasflow.init_db").debug("init_db.schema_version_unreadable", exc_info=True)
        pending = True
    if not pending:
        return

    backups_dir = db_path.parent / f"{db_path.name}.backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backups_dir / f"{db_path.stem}-v{stamp}.db"
    shutil.copy2(db_path, dest)

    # Rotação: mantém só os MAX_BACKUPS mais recentes.
    MAX_BACKUPS = 5
    backups = sorted(backups_dir.glob(f"{db_path.stem}-v*.db"))
    for old in backups[:-MAX_BACKUPS]:
        old.unlink(missing_ok=True)

    logging.getLogger("gasflow.init_db").warning(
        "schema.backup.created",
        extra={"path": str(dest), "pending_version": True},
    )


def _retire_p45_catalog() -> None:
    """v10 (Desktop/SQLite): aposentadoria lógica e auditável do P45.

    Idempotente pelo marcador `p45_retirement_v1`; schema inesperado aborta
    explicitamente (RuntimeError) sem alterar dados. Roda depois de
    `_ensure_sqlite_columns()` para o schema mínimo existir.
    """
    import logging

    from app.infrastructure.database.p45_retirement import retire_p45_products

    result = retire_p45_products(engine, source="desktop_boot")
    if result.get("applied"):
        logging.getLogger("gasflow.init_db").warning(
            "p45.retirement.boot_applied",
            extra={"deactivated": result.get("deactivated_count", 0)},
        )


def _ensure_schema_version() -> None:
    """Grava a versão de schema aplicada — permite detectar drift em logs.

    Idempotente: a tabela só tem a linha id=1 e o upsert não cria duplicatas.
    Deve rodar DEPOIS de _ensure_sqlite_columns() (que migra o que falta).
    """
    import logging
    from datetime import datetime

    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(
            text(
                """CREATE TABLE IF NOT EXISTS _schema_version (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                version INTEGER NOT NULL,
                updated_at TEXT NOT NULL
            )"""
            )
        )
        row = conn.execute(text("SELECT version FROM _schema_version WHERE id = 1")).fetchone()
        current = row[0] if row else 0
        if current < SCHEMA_VERSION:
            logging.getLogger("gasflow.init_db").warning(
                "schema.version.migrated",
                extra={"from": current, "to": SCHEMA_VERSION},
            )
        conn.execute(
            text(
                """INSERT INTO _schema_version (id, version, updated_at)
                VALUES (1, :v, :ts)
                ON CONFLICT(id) DO UPDATE SET version = :v, updated_at = :ts"""
            ),
            {"v": SCHEMA_VERSION, "ts": datetime.utcnow().isoformat()},
        )


def _backfill_stock_full_empty() -> None:
    """P0 (Decisão A): backfill idempotente de cheios/vazios.

    Colunas novas criadas por create_all/_ensure_sqlite_columns chegam com 0;
    alinha quantity_full ao total apenas quando os dois detalhes estão
    zerados (primeiro boot após o upgrade) — não sobrescreve estado já
    gerenciado pela troca cheio→vazio da entrega (Decisão B2).
    """
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE inventory SET quantity_full = quantity WHERE quantity_full = 0 AND quantity_empty = 0")
        )


def _seed_rbac_if_needed() -> None:
    """P0 RBAC: popula catálogo/matriz/roles (idempotente).

    Cobre os caminhos onde a migration e4f7a9b1c3d5 não roda: bancos legados
    create_all (stampados no boot do exe) e dev/testes (create_all puro).
    """
    import logging

    from sqlalchemy import text

    from app.infrastructure.database.rbac_seed import seed_rbac

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS permissions ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "code VARCHAR(100) NOT NULL, description VARCHAR(200) NOT NULL, "
                "module VARCHAR(50) NOT NULL, created_at DATETIME NOT NULL, "
                "CONSTRAINT uq_permissions_code UNIQUE (code))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS role_permissions ("
                "role_id VARCHAR(36) NOT NULL, permission_id INTEGER NOT NULL, "
                "PRIMARY KEY (role_id, permission_id), "
                "CONSTRAINT uq_role_permissions_role_permission UNIQUE (role_id, permission_id))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS user_permissions_override ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "user_id VARCHAR(36) NOT NULL, permission_id INTEGER NOT NULL, "
                "granted BOOLEAN NOT NULL, created_by VARCHAR(36), "
                "created_at DATETIME NOT NULL, "
                "CONSTRAINT uq_user_perm_override_user_permission UNIQUE (user_id, permission_id))"
            )
        )
        stats = seed_rbac(conn)

    if stats["permissions_inserted"] or stats["matrix_rows_inserted"]:
        logging.getLogger("gasflow.init_db").info(
            "rbac.seed.applied",
            extra={**stats},
        )


def _seed_service_credentials_if_needed() -> None:
    """Registra as credenciais de serviço interno a partir do ambiente (idempotente).

    Identidades independentes do gateway WhatsApp (menor privilégio):

    - `print`  → escopo `printer.agent`  (agente de impressão do Desktop)
    - `relay`  → escopo `driver.relay`   (relay de localização)

    Contrato fail-closed:

    - sem `PRINTER_SERVICE_KEY`/`RELAY_SERVICE_KEY` no ambiente → NENHUMA
      credencial é criada (nada de chave default, nada de herdado do
      WHATSAPP_SERVICE_KEY);
    - chave já registrada → não regrava (o boot roda a cada início; trocar a
      chave exige rotação explícita, não restart);
    - o tenant da credencial vem de `SERVICE_CREDENTIAL_TENANT` (instalação
      single-tenant do Desktop usa `default`) — é configuração do SERVIDOR,
      nunca aceita da requisição.

    A tabela é criada se faltar (`checkfirst`): bancos SQLite legados criados
    por `create_all` antes desta revisão não passam pelo Alembic no boot.
    """
    import logging
    import os

    from app.domain.security.service_credential import (
        SCOPE_DRIVER_RELAY,
        SCOPE_INTEGRATION_AGENT,
        SCOPE_PRINTER_AGENT,
        verify_service_key,
    )
    from app.infrastructure.repositories.service_credential_repository import (
        SQLAlchemyServiceCredentialRepository,
    )

    log = logging.getLogger("gasflow.init_db")

    wanted = (
        ("print", "PRINTER_SERVICE_KEY", (SCOPE_PRINTER_AGENT,)),
        ("relay", "RELAY_SERVICE_KEY", (SCOPE_DRIVER_RELAY,)),
        ("agent", "AGENT_SERVICE_KEY", (SCOPE_INTEGRATION_AGENT,)),
    )
    configured = [(name, key, scopes) for name, env, scopes in wanted if (key := os.getenv(env, "").strip())]
    if not configured:
        log.info("service_credentials.seed.skipped reason=no_service_keys")
        return

    tenant_id = os.getenv("SERVICE_CREDENTIAL_TENANT", "default").strip() or "default"

    try:
        cast(Table, ServiceCredentialModel.__table__).create(bind=engine, checkfirst=True)
        # Banco SQLite existente (Desktop atualizado): `create_all` não altera
        # tabela já criada. O seed roda antes da cadeia leve de colunas, e a
        # janela de rotação precisa existir para o SELECT do repositório não
        # falhar com "no such column". Em PostgreSQL o Alembic cuida disso.
        if engine.url.get_backend_name() == "sqlite":
            from sqlalchemy import text

            with engine.begin() as conn:
                existing_columns = {
                    row[1] for row in conn.execute(text('PRAGMA table_info("service_credentials")')).fetchall()
                }
                for column_name in ("previous_key_hash", "previous_key_expires_at"):
                    if column_name not in existing_columns:
                        conn.execute(text(f'ALTER TABLE "service_credentials" ADD COLUMN "{column_name}" TEXT'))
        repo = SQLAlchemyServiceCredentialRepository(SessionLocal())
        for name, key, scopes in configured:
            existing = repo.find_by_name(name)
            if existing is not None:
                # Nunca sobrescreve: o boot não é canal de rotação. Mas ficar
                # em silêncio é o que transforma "cofre perdido" em 401
                # permanente sem diagnóstico — por isso o aviso explícito
                # (sem chave, sem hash) quando a env não corresponde.
                if not verify_service_key(key, existing.key_hash):
                    log.warning(
                        "service_credentials.seed.key_mismatch name=%s tenant=%s "
                        "reason=env_key_not_registered (rotacão/recuperação via "
                        "POST /admin/service-credentials/%s/rotate)",
                        name,
                        existing.tenant_id,
                        name,
                    )
                if not existing.is_active:
                    log.warning(
                        "service_credentials.seed.revoked name=%s tenant=%s (credencial revogada; o seed NÃO reativa)",
                        name,
                        existing.tenant_id,
                    )
                continue
            credential, _clear_key = repo.register(name=name, tenant_id=tenant_id, scopes=scopes, service_key=key)
            log.info(
                "service_credentials.seed.created name=%s tenant=%s scopes=%s prefix=%s",
                credential.name,
                credential.tenant_id,
                ",".join(sorted(credential.scopes)),
                credential.key_prefix,
            )
    except Exception:  # pragma: no cover — seed nunca derruba o boot
        log.exception("service_credentials.seed.failed")


def _revert_premature_stock_debits() -> None:
    """Decisão B3(a) v3: reverte débitos prematuros de pedidos CONFIRMED.

    A versão anterior debitava estoque no Order CONFIRMED (reserva). Com a
    mudança da regra (débito só na entrega DELIVERED), pedidos confirmados
    e ainda não entregues ficariam com estoque debitado para sempre.

    One-shot e idempotente (marca de controle em system_settings):
    1. Pedidos CONFIRMED (não CANCELLED/DELIVERED) com movimento SALE
       reference_type=ORDER e sem entrega DELIVERED:
       credita de volta quantity/quantity_full via movimento
       RESERVATION_REVERSAL (reference_id = `revert:<codigo>`).
    2. Pedidos DELIVERED sem entrega DELIVERED correspondente (finalizados
       pelo fluxo antigo do pedido): idem — a entrega real vai debitá-los
       de novo (SALE DELIVERY), sem duplo débito líquido.
    3. Pedidos CANCELLED com SALE ORDER sem RETURN correspondente:
       credita de volta (o fluxo antigo podia ter deixado débito órfão).
    4. Audit trail em auth_audit_log (SYSTEM/MIGRATION).
    5. Marca a execução — rodar 2x não faz nada.
    """
    import json
    import logging
    import uuid
    from datetime import datetime

    from sqlalchemy import text

    MARKER = "stock_debit_migration_v3"
    log = logging.getLogger("gasflow.init_db")

    with engine.begin() as conn:
        done = conn.execute(text("SELECT value FROM system_settings WHERE id = :id"), {"id": MARKER}).fetchone()
        if done:
            return

        # Uma linha por (order, product): a constraint de idempotência é
        # (reference_type, reference_id, product_codigo, type) — a SALE do
        # pedido antigo existe, o par de reversão usa type RESERVATION_REVERSAL.
        candidates = conn.execute(
            text(
                """
                SELECT m.reference_id AS order_codigo, m.product_codigo AS product_codigo,
                       m.quantity AS quantity
                FROM stock_movements m
                WHERE m.reference_type = 'ORDER'
                  AND m.type = 'SALE'
                  AND m.reference_id IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM stock_movements r
                      WHERE r.reference_type = 'RESERVATION_REVERSAL'
                        AND r.reference_id = m.reference_id
                        AND r.product_codigo = m.product_codigo
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM stock_movements r2
                      WHERE r2.reference_type = 'ORDER_RETURN'
                        AND r2.reference_id = m.reference_id
                        AND r2.product_codigo = m.product_codigo
                  )
                """
            )
        ).fetchall()

        reverted = 0
        skipped = 0
        for row in candidates:
            order_codigo = row.order_codigo
            product_codigo = row.product_codigo
            qty = int(row.quantity or 0)
            if qty <= 0:
                continue

            order = conn.execute(
                text("SELECT status FROM orders WHERE codigo = :codigo"),
                {"codigo": order_codigo},
            ).fetchone()
            if order is None:
                skipped += 1
                continue
            status = str(order.status or "")

            delivery_delivered = conn.execute(
                text("SELECT 1 FROM delivery_records WHERE order_id = :oid AND status = 'DELIVERED' LIMIT 1"),
                {"oid": order_codigo},
            ).fetchone()
            # CONFIRMED não entregue = débito prematuro.
            # DELIVERED sem entrega real = será debitado pela entrega —
            # reverter agora evita duplo débito líquido.
            premature = (status == "CONFIRMED" and not delivery_delivered) or (
                status == "DELIVERED" and not delivery_delivered
            )
            # CANCELLED com débito órfão (sem devolução) também reverte.
            orphan_cancel = status == "CANCELLED"
            if not (premature or orphan_cancel):
                skipped += 1
                continue

            inv = conn.execute(
                text("SELECT id FROM inventory WHERE product_codigo = :code LIMIT 1"),
                {"code": product_codigo},
            ).fetchone()
            if inv is None:
                skipped += 1
                continue

            balances = conn.execute(
                text(
                    "SELECT quantity, quantity_full, quantity_empty FROM inventory WHERE product_codigo = :code LIMIT 1"
                ),
                {"code": product_codigo},
            ).fetchone()
            if balances is None:
                skipped += 1
                continue
            balance_before = int(balances.quantity or 0)
            full_before = int(balances.quantity_full or 0)
            empty_before = int(balances.quantity_empty or 0)

            conn.execute(
                text(
                    "UPDATE inventory SET quantity = quantity + :qty, "
                    "quantity_full = quantity_full + :qty, updated_at = :now "
                    "WHERE product_codigo = :code"
                ),
                {"qty": qty, "now": datetime.utcnow(), "code": product_codigo},
            )
            conn.execute(
                text(
                    "INSERT INTO stock_movements (product_codigo, type, quantity, "
                    "quantity_full_delta, quantity_empty_delta, reason, reference_type, "
                    "reference_id, balance_before, balance_after, created_at) "
                    "VALUES (:code, 'RESERVATION_REVERSAL', :qty, :qty, 0, :reason, "
                    "'RESERVATION_REVERSAL', :ref, :bb, :ba, :now)"
                ),
                {
                    "code": product_codigo,
                    "qty": qty,
                    "reason": f"Migration v3 — reversão de débito prematuro do pedido #{order_codigo}",
                    "ref": f"revert:{order_codigo}",
                    "bb": balance_before,
                    "ba": balance_before + qty,
                    "now": datetime.utcnow(),
                },
            )

            conn.execute(
                text(
                    "INSERT INTO auth_audit_log (id, actor_id, actor_type, tenant_id, action, "
                    "resource, resource_id, result, timestamp, ip_address, user_agent, platform, details) "
                    "VALUES (:id, 'system', 'SYSTEM', 'default', 'stock.migration.revert', "
                    "'inventory', :ref, 'SUCCESS', :ts, '', '', 'desktop', :details)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "ref": f"revert:{order_codigo}",
                    "ts": datetime.utcnow(),
                    "details": json.dumps(
                        {
                            "order_codigo": order_codigo,
                            "product_codigo": product_codigo,
                            "quantity": qty,
                            "full_before": full_before,
                            "empty_before": empty_before,
                            "order_status": status,
                        }
                    ),
                },
            )
            reverted += 1

        conn.execute(
            text(
                "INSERT INTO system_settings (id, category, value, description, is_editable, updated_at) "
                "VALUES (:id, 'operations', :value, :description, 0, :ts)"
            ),
            {
                "id": MARKER,
                "value": json.dumps(
                    {
                        "reverted": reverted,
                        "skipped": skipped,
                        "executed_at": datetime.utcnow().isoformat(),
                    }
                ),
                "description": "Decisão B3(a): migração one-shot de débito de estoque (v3)",
                "ts": datetime.utcnow(),
            },
        )

    if reverted:
        log.warning(
            "stock.migration.v3.applied",
            extra={"reverted": reverted, "skipped": skipped},
        )


def _reorg_cleanup_enabled() -> bool:
    """Opt-in explícito da reorg v4 destrutiva. Desligado por padrão.

    A limpeza é one-shot de 15/09/2026 e já rodou nas bases reais (marcador
    `reorg_cleanup_v4`). Mantê-la armada no boot significa que um banco
    SQLite restaurado/clonado SEM o marcador perde clientes, conversas,
    cupons e catálogo no primeiro boot, sem confirmação. Por isso ela só
    executa com `GASFLOW_REORG_CLEANUP_V4=1` (ou true/yes/on) no ambiente
    do processo — decisão deliberada de quem opera, nunca efeito colateral
    de subir o app. A função continua chamável manualmente com a flag ligada.
    """
    import os

    return os.getenv("GASFLOW_REORG_CLEANUP_V4", "").strip().lower() in ("1", "true", "yes", "on")


def _reorg_cleanup() -> None:
    """v4 — Limpeza TOTAL do banco + catálogo real (docs/reorg-plan.md §2).

    Decisão do dono (15/09/2026): zerar clientes/conversas/dados de teste e
    recomeçar com números reais. One-shot e idempotente (marcador em
    system_settings). O backup do arquivo é feito por _backup_before_migration.

    Apaga: clients, whatsapp_conversations, whatsapp_messages,
    ai_conversations, ai_messages, ai_audit_log, site_leads, segments,
    coupons/coupon_redemptions, purchase_notes* (se existirem com dados).
    Re-seeda: catálogo com 2 produtos reais informados pelo dono.
    NUNCA toca: auth_*, permissions, role_permissions, system_settings.

    Gate: sem `GASFLOW_REORG_CLEANUP_V4=1` é no-op (ver
    `_reorg_cleanup_enabled`) — o boot nunca apaga dados por conta própria.
    """
    import logging
    from sqlalchemy import text

    MARKER = "reorg_cleanup_v4"
    logger = logging.getLogger("gasflow.init_db")

    if not _reorg_cleanup_enabled():
        logger.debug("reorg.v4.skipped reason=flag_off")
        return

    with engine.begin() as conn:
        try:
            row = conn.execute(text("SELECT value FROM system_settings WHERE id = :k"), {"k": MARKER}).fetchone()
        except Exception:
            # Fail-closed: marcador ilegível NÃO é "nunca rodou". Antes, este
            # caminho seguia para os DELETEs — um erro transitório de leitura
            # (ou tabela ausente num restore parcial) disparava a limpeza.
            logger.error("reorg.marker_unreadable — limpeza abortada sem apagar nada", exc_info=True)
            return
        if row:
            return  # já executada

        logger.warning("reorg.v4.cleanup_start")

        # Apaga dados de operação/teste (ordem respeita FKs lógicas).
        for table in (
            "whatsapp_messages",
            "whatsapp_conversations",
            "ai_messages",
            "ai_conversations",
            "ai_audit_logs",
            "site_leads",
            "segments",
            "coupon_redemptions",
            "coupons",
            "purchase_note_items",
            "purchase_notes",
            "clients",
            "products",
        ):
            try:
                conn.execute(text(f"DELETE FROM {table}"))
            except Exception:
                # Tabela pode não existir em bases novas — seguir.
                logger.debug("reorg.table_missing", extra={"table": table}, exc_info=True)
                pass

        # ── Catálogo REAL informado pelo dono ──
        # Água 20L: R$ 10,00 (dinheiro/pix/débito)
        # Gás P13:  R$ 120,00 (dinheiro/pix/débito) | cartão 1x R$ 125 | 2x R$ 130
        conn.execute(
            text(
                """INSERT INTO products
                (tenant_id, codigo, nome, tipo, preco, cartao_habilitado,
                 preco_cartao_1x, preco_cartao_2x, estoque, ativo, created_at, updated_at)
                VALUES
                ('default', '000001', 'Galao de Agua 20L', 'AGUA', 10.0, 0, NULL, NULL, 0, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
                ('default', '000002', 'Botijao de Gas P13 (13kg)', 'GAS', 120.0, 1, 125.0, 130.0, 0, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""
            )
        )

        conn.execute(
            text(
                """INSERT INTO system_settings (id, category, value, description, is_editable, updated_by, updated_at)
                VALUES (:k, 'operations', :v, :d, 0, 'migration', CURRENT_TIMESTAMP)"""
            ),
            {
                "k": MARKER,
                "v": '{"done": true, "date": "2026-09-15"}',
                "d": "Reorganizacao estrutural v4: limpeza total + catalogo real",
            },
        )
        logger.warning("reorg.v4.cleanup_done")


def _seed_catalog_if_needed() -> None:
    """Seed inicial do catálogo principal, separado da reorg destrutiva.

    O gate do PR #104 desligou o wipe do `_reorg_cleanup` no boot - correto,
    mas o INSERT do catálogo real (água 20L + gás P13) vivia dentro da mesma
    função: uma instalação SQLite nova passou a nascer sem nenhum produto.
    Este seed restaura a parte aditiva, sem apagar nada, e já nasce com o
    catálogo comercial canônico único da missão: água mineral 20 L e gás P13
    13 kg, cada um com linha em `inventory` de saldo ZERO (nenhuma quantidade
    física é presumida):

    - marcador próprio `catalog_seed_v1`: roda uma única vez; se o dono
      apagar os produtos depois, eles não ressuscitam no próximo boot;
    - banco que já passou pela reorg (`reorg_cleanup_v4` presente) não é
      re-seedado - só adota o marcador novo;
    - banco com qualquer produto do tenant `default` não é tocado (restore
      ou catálogo já montado à mão), só adota o marcador;
    - tabelas ausentes ou marcador ilegível: no-op com log (fail-closed),
      nunca derruba o boot nem bloqueia o seed RBAC seguinte da cadeia.

    Preços da água (10,00) e do P13 (120,00; cartão 125,00/130,00) são os
    mesmos do seed legado informado pelo dono. O P45 não é mais semeado em
    instalações novas: permanece apenas como registro histórico em bases que
    já o possuem, aposentado logicamente (inativo) e bloqueado para novas
    vendas pelo domínio. Nenhum valor comercial é inventado aqui.
    """
    import logging

    from sqlalchemy import inspect, text

    MARKER = "catalog_seed_v1"
    REORG_MARKER = "reorg_cleanup_v4"
    logger = logging.getLogger("gasflow.init_db")

    try:
        inspector = inspect(engine)
        if not inspector.has_table("products") or not inspector.has_table("system_settings"):
            logger.debug("catalog.seed.skipped reason=tables_missing")
            return

        with engine.begin() as conn:
            markers = {
                row[0]
                for row in conn.execute(
                    text("SELECT id FROM system_settings WHERE id IN (:a, :b)"),
                    {"a": MARKER, "b": REORG_MARKER},
                )
            }
            if MARKER in markers:
                return

            def _adopt_marker() -> None:
                conn.execute(
                    text(
                        """INSERT INTO system_settings
                        (id, category, value, description, is_editable, updated_by, updated_at)
                        VALUES (:k, 'operations', :v, :d, 0, 'migration', CURRENT_TIMESTAMP)"""
                    ),
                    {
                        "k": MARKER,
                        "v": '{"done": true, "version": 3}',
                        "d": "Seed inicial do catalogo principal (agua 20L + gas P13 + inventario zero), sem limpeza de dados",
                    },
                )

            if REORG_MARKER in markers:
                _adopt_marker()
                logger.debug("catalog.seed.skipped reason=reorg_already_done")
                return

            existing = conn.execute(
                text("SELECT count(*) FROM products WHERE tenant_id = 'default'")
            ).scalar_one()
            if existing:
                _adopt_marker()
                logger.debug("catalog.seed.skipped reason=catalog_not_empty")
                return

            conn.execute(
                text(
                    """INSERT INTO products
                    (tenant_id, codigo, nome, tipo, preco, cartao_habilitado,
                     preco_cartao_1x, preco_cartao_2x, estoque, ativo, created_at, updated_at)
                    VALUES
                    ('default', '000001', 'Água mineral — 20 litros', 'AGUA', 10.0, 0, NULL, NULL, 0, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
                    ('default', '000002', 'Gás P13 — 13 kg', 'GAS', 120.0, 1, 125.0, 130.0, 0, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""
                )
            )
            conn.execute(
                text(
                    """INSERT INTO inventory
                    (tenant_id, product_codigo, quantity, minimum_quantity,
                     quantity_full, quantity_empty, reserved_quantity,
                     in_transit_quantity, pending_inspection_quantity, updated_at)
                    VALUES
                    ('default', '000001', 0, 0, 0, 0, 0, 0, 0, CURRENT_TIMESTAMP),
                    ('default', '000002', 0, 0, 0, 0, 0, 0, 0, CURRENT_TIMESTAMP)"""
                )
            )
            _adopt_marker()
            logger.info("catalog.seed.applied products=2 inventory=2")
    except Exception:  # pragma: no cover — seed nunca derruba o boot
        logger.exception("catalog.seed.failed — catálogo não seedado neste boot")


def _alembic_boot_enabled() -> bool:
    """Alembic bootstrap do banco vazio no boot do backend (A3).

    Mesma fonte de schema que produção/Desktop (alembic upgrade head),
    eliminando o banco que nascia só por `create_all` sem `alembic_version`.

    Desligado em testes (ENVIRONMENT=test — schema efêmero e isolado) e por
    `GASFLOW_INIT_DB_ALEMBIC=0`. Ligado em dev/prod/Desktop.
    """
    import os

    if os.getenv("GASFLOW_INIT_DB_ALEMBIC", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    return os.getenv("ENVIRONMENT", "development").strip().lower() != "test"


def _database_is_empty() -> bool:
    """True quando o banco não tem nenhuma tabela (banco novo)."""
    from sqlalchemy import inspect

    return not inspect(engine).get_table_names()


def _run_alembic_upgrade(url: str, backend_dir=None) -> bool:
    """Aplica `alembic upgrade head` no banco do `url`. True se aplicou.

    Chamado para o bootstrap SQLite de banco vazio. A configuração e o env.py
    apontam o Alembic para a URL recebida; exceções de migration são propagadas.
    """
    import os
    from pathlib import Path

    if backend_dir is None:
        backend_dir = Path(__file__).resolve().parents[3]
    else:
        backend_dir = Path(backend_dir)
    ini = backend_dir / "alembic.ini"
    if not ini.is_file():
        return False
    try:
        from alembic import command
        from alembic.config import Config
    except Exception:  # pragma: no cover — alembic é dependência do projeto
        import logging

        logging.getLogger("gasflow.init_db").warning("init_db.alembic_unavailable", exc_info=True)
        return False

    cfg = Config(str(ini))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)

    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        command.upgrade(cfg, "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
    return True


def _assert_postgres_schema_current(backend_dir=None) -> None:
    """Recusa servir PostgreSQL vazio ou fora do Alembic head."""
    from pathlib import Path

    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from sqlalchemy import inspect, text

    if backend_dir is None:
        backend_dir = Path(__file__).resolve().parents[3]
    else:
        backend_dir = Path(backend_dir)
    ini = backend_dir / "alembic.ini"
    if not ini.is_file():
        raise RuntimeError("alembic.ini ausente; recusando iniciar PostgreSQL")

    cfg = Config(str(ini))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    expected_heads = set(ScriptDirectory.from_config(cfg).get_heads())
    with engine.connect() as conn:
        if not inspect(conn).has_table("alembic_version"):
            raise RuntimeError("schema PostgreSQL sem alembic_version; execute o gate de deploy")
        applied_heads = set(conn.execute(text("SELECT version_num FROM alembic_version")).scalars())
    if not expected_heads or applied_heads != expected_heads:
        raise RuntimeError("schema PostgreSQL fora do Alembic head; execute o gate de deploy")


def _bootstrap_schema() -> None:
    """Cria o schema de um banco novo pela fonte de verdade (Alembic).

    PostgreSQL fora de testes nunca cai para `create_all`: bancos vazios exigem
    Alembic; bancos existentes são atualizados pelo gate explícito de deploy.
    SQLite mantém o bootstrap legado do Desktop.
    """
    import os

    backend = engine.url.get_backend_name()

    if backend != "sqlite":
        if _alembic_boot_enabled():
            _assert_postgres_schema_current()
            return
        if os.getenv("ENVIRONMENT", "development").strip().lower() != "test":
            raise RuntimeError("Alembic está desabilitado para PostgreSQL")
        Base.metadata.create_all(bind=engine)
        return

    if _alembic_boot_enabled() and _database_is_empty():
        if _run_alembic_upgrade(str(engine.url)):
            return
    Base.metadata.create_all(bind=engine)


def _esperar_banco(
    budget_seconds: float | None = None,
    connect=None,
    sleep=None,
    clock=None,
) -> bool:
    """Espera o PostgreSQL terminar a subida antes de abrir o schema.

    Um Postgres desligado de forma suja faz crash recovery/file sync lento (aqui
    passou de 5 min) e responde `FATAL: the database system is starting up`.
    Como `init_db()` roda no import de `app.main`, o processo morria e o Docker
    reiniciava o container em ciclo — exatamente o que a política de healthcheck
    quer evitar. Aqui a espera é limitada (DB_BOOT_WAIT_SECONDS, padrão 180 s) e
    só para erros transitórios; depois disso o boot segue falhando como antes.

    Retorna True quando a conexão passou (ou quando não há espera a fazer).
    """
    import logging
    import os
    import time

    if budget_seconds is None:
        try:
            budget_seconds = float(os.getenv("DB_BOOT_WAIT_SECONDS", "180"))
        except ValueError:
            budget_seconds = 180.0
    if budget_seconds <= 0:
        return True

    connect = connect or _probe_database
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    deadline = clock() + budget_seconds
    delay = 1.0
    attempts = 0
    while True:
        attempts += 1
        try:
            connect()
            if attempts > 1:
                logging.getLogger("gasflow.init_db").warning(
                    "init_db.database_ready_after_wait", extra={"attempts": attempts}
                )
            return True
        except Exception as exc:  # noqa: BLE001 — reergue o que não for transitório
            if not _erro_transitorio_de_banco(exc):
                raise
            if clock() >= deadline:
                logging.getLogger("gasflow.init_db").error(
                    "init_db.database_unavailable",
                    extra={"attempts": attempts, "budget_seconds": budget_seconds},
                )
                raise
            sleep(min(delay, max(0.0, deadline - clock())))
            delay = min(delay * 2, 10.0)


def _probe_database() -> None:
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def _erro_transitorio_de_banco(exc: BaseException) -> bool:
    """Erro que só significa "o banco ainda está subindo" (vale a espera)."""
    from sqlalchemy.exc import DBAPIError, OperationalError

    if isinstance(exc, OperationalError):
        detail = str(getattr(exc, "orig", exc)).lower()
        marcadores = (
            "starting up",
            "starting",
            "does not exist yet",
            "could not connect",
            "connection refused",
            "timeout expired",
            "no route to host",
            "server closed the connection",
        )
        return any(m in detail for m in marcadores)
    # Alguns drivers embrulham o "starting up" em DBAPIError direto.
    return isinstance(exc, DBAPIError) and "starting up" in str(exc).lower()


def init_db():
    """Boot do schema + cadeia de migrações leves, selecionando o dialeto real.

     1. `_bootstrap_schema()`: PostgreSQL exige schema no Alembic head; SQLite
         mantém o bootstrap compatível com Desktop/testes.
    2. Cadeia de migrações leves: **exclusiva do SQLite** (Desktop/prod legado
       criado por `create_all`). Ela usa `PRAGMA` (`_ensure_sqlite_columns`),
       `AUTOINCREMENT` (`_seed_rbac_if_needed`) e a reorg one-shot do app
       (`_reorg_cleanup`) — nada disso é portável nem desejável em
       PostgreSQL, onde o Alembic já é a única fonte de schema e semente.

    Antes desta seleção por dialeto, o `PRAGMA` derrubava a cadeia inteira com
    um `ERROR` "schema migration leve falhou" a cada boot em PostgreSQL
    (R-1, relatório runtime LAB-01→LAB-05). Comportamento em SQLite: idêntico.
    """
    import logging

    _esperar_banco()
    _bootstrap_schema()
    # Credenciais de serviço (print/relay): roda em QUALQUER dialeto — é
    # seed de identidade, não migração de schema.
    _seed_service_credentials_if_needed()
    backend = engine.url.get_backend_name()
    if backend != "sqlite":
        logging.getLogger("gasflow.init_db").debug("init_db.light_migrations.skipped", extra={"backend": backend})
        return
    try:
        _backup_before_migration()
        _ensure_sqlite_columns()
        _retire_p45_catalog()
        _ensure_schema_version()
        _backfill_stock_full_empty()
        _revert_premature_stock_debits()
        _reorg_cleanup()
        _seed_catalog_if_needed()
        _seed_rbac_if_needed()
    except Exception:  # pragma: no cover — nunca derrubar o boot por migration
        logging.getLogger("gasflow.init_db").exception("schema migration leve falhou")
