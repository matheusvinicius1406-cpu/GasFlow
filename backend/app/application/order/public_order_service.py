"""Serviço de pedido público (Sprint 2.1 — single-company, tenant `default`).

Reutiliza o caso de uso interno (`CreateOrderUseCase`) como autoridade de
preço/estoque/itens e adiciona apenas o que a borda pública exige:

- cliente resolvido/criado por telefone normalizado (nunca aceita
  `client_codigo` vindo do corpo público);
- idempotência persistente (`idempotency_keys`) com reserva atômica,
  fingerprint do payload e TTL (`expires_at`);
- vínculo ao tenant `default`;
- prova de ciência do Aviso de Privacidade em `auth_audit_log`, sem PII;
- token opaco de acompanhamento em resposta mínima (sem PII).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.commerce.config import (
    load_commercial_config,
    now_in_timezone,
)
from app.application.commerce.rules import (
    PaymentRuleError,
    RouteUnavailableError,
    StreetRouteClient,
    apply_water_distance_rule,
    delivery_fee_for_distance,
    is_water_product,
    payment_method_canonical,
    resolve_depot_coordinates,
    split_installments,
    unit_price_for_payment,
    validate_payment_choice,
)
from app.application.order.use_cases import CreateOrderUseCase
from app.application.tracking.public_order_tracking import (
    DEFAULT_TTL_S,
    issue_public_order_tracking_token,
    verify_public_order_tracking_token,
)
from app.domain.client.entity import Client, normalize_phone
from app.domain.money import money_to_json_number
from app.domain.order.entity import Order
from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
from app.infrastructure.repositories.crm_extras_repository import SQLAlchemySegmentPriceRepository
from app.infrastructure.repositories.delivery_persistence_repository import (
    SQLAlchemyIdempotencyRepository,
)
from app.infrastructure.repositories.inventory_repository import SQLAlchemyInventoryRepository
from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository
from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository
from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

logger = logging.getLogger("gasflow.public_orders")

PUBLIC_TENANT_ID = "default"
PUBLIC_PRIVACY_NOTICE_VERSION = "1.0"
PUBLIC_ORDER_CHANNEL = "public_order"
IDEMPOTENCY_TTL_HOURS = 24
STALE_PROCESSING_SECONDS = 300


class PublicOrderError(Exception):
    """Erro de negócio/contrato da superfície pública de pedidos."""

    status_code = 422

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PublicOrderNotFoundError(PublicOrderError):
    status_code = 404


class PublicOrderIdempotencyConflictError(PublicOrderError):
    status_code = 409


class PublicOrderInProgressError(PublicOrderError):
    status_code = 409


class PublicOrderService:
    """Orquestra criação/consulta pública de pedidos no tenant `default`."""

    def __init__(self, db: Session, tenant_id: str = PUBLIC_TENANT_ID) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.order_repo = SQLAlchemyOrderRepository(db, tenant_id)
        self.order_item_repo = SQLAlchemyOrderItemRepository(db, tenant_id)
        self.client_repo = SQLAlchemyClientRepository(db, tenant_id)
        self.product_repo = SQLAlchemyProductRepository(db, tenant_id)
        self.inventory_repo = SQLAlchemyInventoryRepository(db, tenant_id)
        self.pricing_repo = SQLAlchemySegmentPriceRepository(db, tenant_id)
        self.idempotency_repo = SQLAlchemyIdempotencyRepository(db)

    # ── Helpers ────────────────────────────────────────────────

    @staticmethod
    def _fingerprint(payload: Dict[str, Any]) -> str:
        customer = payload.get("customer") or {}
        items = payload.get("items") or []
        normalized = {
            "customer": {
                "nome": str(customer.get("nome") or "").strip(),
                "telefone": normalize_phone(str(customer.get("telefone") or "")),
                "rua": str(customer.get("rua") or "").strip(),
                "numero": str(customer.get("numero") or "").strip(),
                "bairro": str(customer.get("bairro") or "").strip(),
                "complemento": str(customer.get("complemento") or "").strip() or None,
                "referencia": str(customer.get("referencia") or "").strip() or None,
            },
            "items": sorted(
                (
                    {
                        "product_codigo": str(i.get("product_codigo") or "").strip(),
                        "quantity": i.get("quantity"),
                    }
                    for i in items
                ),
                key=lambda i: (i["product_codigo"], str(i["quantity"])),
            ),
            "payment_method": str(payload.get("payment_method") or "").strip().upper() or None,
            "notes": str(payload.get("notes") or "").strip() or None,
        }
        raw = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _parse_dt(value: Any) -> Optional[datetime]:
        if isinstance(value, datetime):
            return value
        if not isinstance(value, str) or not value:
            return None
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    def _replay_or_raise(
        self,
        record: Any,
        fingerprint: str,
        now: datetime,
    ) -> Tuple[Dict[str, Any], bool]:
        stored = record.result_json if isinstance(record.result_json, dict) else {}
        if stored.get("_state") == "completed":
            if stored.get("fingerprint") != fingerprint:
                raise PublicOrderIdempotencyConflictError(
                    "Idempotency-Key já utilizada com dados diferentes."
                )
            response = stored.get("response")
            if not isinstance(response, dict):
                raise PublicOrderInProgressError(
                    "Pedido em processamento. Tente novamente em instantes."
                )
            return dict(response), True

        if stored.get("_state") == "processing":
            started = self._parse_dt(stored.get("started_at")) or record.created_at
            if started is not None and (now - started).total_seconds() > STALE_PROCESSING_SECONDS:
                self.idempotency_repo.delete(record.key, record.tenant_id)
                raise PublicOrderInProgressError(
                    "Processamento anterior expirou. Tente novamente."
                )
            raise PublicOrderInProgressError(
                "Pedido em processamento. Tente novamente em instantes."
            )

        raise PublicOrderInProgressError("Pedido em processamento. Tente novamente em instantes.")

    @staticmethod
    def _ensure_active(client: Client) -> Client:
        if not client.ativo:
            raise PublicOrderError("Cliente está desativado.")
        return client

    def _resolve_client(self, customer: Dict[str, Any]) -> Client:
        phone = normalize_phone(str(customer.get("telefone") or ""))
        if len(phone) < 10 or len(phone) > 13:
            raise PublicOrderError("Telefone inválido. Informe DDD + número.")

        existing = self.client_repo.buscar_por_telefone(phone)
        if existing is not None:
            return self._ensure_active(existing)

        fields = self._customer_fields(customer)
        return self._create_client_with_retry(phone, fields)

    @staticmethod
    def _customer_fields(customer: Dict[str, Any]) -> Dict[str, Optional[str]]:
        fields = {
            key: (str(customer.get(key) or "").strip() or None)
            for key in ("nome", "rua", "numero", "bairro", "complemento", "referencia")
        }
        if not all(fields[key] for key in ("nome", "rua", "numero", "bairro")):
            raise PublicOrderError("Nome e endereço de entrega são obrigatórios.")
        return fields

    def _create_client_with_retry(
        self, phone: str, fields: Dict[str, Optional[str]]
    ) -> Client:
        # Duas requisições concorrentes do mesmo telefone/último código podem
        # colidir em UNIQUE; reconsulta o telefone e tenta o próximo código.
        last_error: Optional[Exception] = None
        for _ in range(3):
            existing = self.client_repo.buscar_por_telefone(phone)
            if existing is not None:
                return self._ensure_active(existing)
            codigo = self.client_repo.proximo_codigo()
            try:
                return self.client_repo.criar(
                    Client(
                        codigo=codigo,
                        nome=fields["nome"] or "",
                        telefone=phone,
                        rua=fields["rua"] or "",
                        numero=fields["numero"] or "",
                        bairro=fields["bairro"] or "",
                        complemento=fields["complemento"],
                        referencia=fields["referencia"],
                        tipo="CONSUMER",
                        ativo=True,
                    )
                )
            except ValueError as exc:
                last_error = exc
                recovered = self.client_repo.buscar_por_telefone(phone)
                if recovered is not None:
                    return self._ensure_active(recovered)
            except Exception as exc:  # colisão de codigo/transação concorrente
                last_error = exc
                logger.warning("public_order.client_create_retry: %s", exc)
        raise PublicOrderError("Não foi possível cadastrar o cliente. Tente novamente.") from last_error

    def _cleanup_failed_idempotency(self, idempotency_key: str) -> None:
        """Remove a reserva "processing" órfã após falha da criação.

        Se a transação falhou (ex.: colisão de código), primeiro normaliza o
        estado da sessão; sem rollback, o próprio DELETE levantaria
        `PendingRollbackError` e deixaria a chave presa.
        """
        try:
            self.db.rollback()
        except Exception:
            logger.exception("public_order.rollback_after_failure_failed")
        try:
            self.idempotency_repo.delete(idempotency_key, self.tenant_id)
        except Exception:
            logger.exception("public_order.idempotency_cleanup_failed")

    def _create_order_with_code_retry(
        self,
        use_case: CreateOrderUseCase,
        order_data: Dict[str, Any],
    ) -> Order:
        """Executa o caso de uso tolerando colisão concorrente de código."""
        for attempt in range(3):
            try:
                return use_case.execute(order_data)
            except ValueError as exc:
                raise PublicOrderError(str(exc)) from exc
            except IntegrityError as exc:
                if attempt >= 2 or not self._is_order_code_collision(exc):
                    raise
                logger.warning(
                    "public_order.order_code_collision_retry attempt=%s",
                    attempt + 1,
                )
                self.db.rollback()
        raise PublicOrderError(
            "Não foi possível gerar o código do pedido. Tente novamente."
        )

    @staticmethod
    def _is_order_code_collision(exc: Exception) -> bool:
        """Reconhece violação da unicidade ``(tenant_id, codigo)`` em ordens.

        Cobre SQLite e PostgreSQL sem depender do nome do driver.
        """
        text = str(exc).lower()
        return "uq_order_tenant_codigo" in text or (
            "orders" in text
            and "codigo" in text
            and ("unique" in text or "duplicate key" in text)
        )

    @staticmethod
    def _format_address(customer: Dict[str, Any]) -> str:
        rua = str(customer.get("rua") or "").strip()
        numero = str(customer.get("numero") or "").strip()
        bairro = str(customer.get("bairro") or "").strip()
        complemento = str(customer.get("complemento") or "").strip()
        referencia = str(customer.get("referencia") or "").strip()
        address = f"{rua}, {numero} - {bairro}"
        if complemento:
            address += f" ({complemento})"
        if referencia:
            address += f" - Ref: {referencia}"
        return address

    def _record_privacy_ack(
        self,
        order_codigo: str,
        *,
        ip_address: str,
        user_agent: str,
    ) -> None:
        """Prova de ciência do Aviso de Privacidade (LGPD art. 9º), sem PII."""
        from app.infrastructure.repositories.auth_model import AuthAuditModel

        try:
            self.db.add(
                AuthAuditModel(
                    id=str(uuid.uuid4()),
                    actor_id="",
                    actor_type="CUSTOMER",
                    tenant_id=self.tenant_id,
                    action="LGPD_PRIVACY_NOTICE_ACK",
                    resource="order",
                    resource_id=order_codigo,
                    result="SUCCESS",
                    timestamp=datetime.utcnow(),
                    ip_address=(ip_address or "")[:50],
                    user_agent=(user_agent or "")[:500],
                    platform="web",
                    details={
                        "notice_version": PUBLIC_PRIVACY_NOTICE_VERSION,
                        "channel": PUBLIC_ORDER_CHANNEL,
                    },
                )
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            logger.exception("public_order.privacy_ack_failed", extra={"order": order_codigo})

    @staticmethod
    def _status_payload(order: Order) -> Dict[str, Any]:
        return {
            "order_codigo": order.codigo,
            "status": order.status.value,
            "payment_status": order.payment_status.value,
            "total": money_to_json_number(order.total),
            "created_at": order.created_at.isoformat() if order.created_at else None,
            "updated_at": order.updated_at.isoformat() if order.updated_at else None,
        }

    def public_commercial_config(self) -> Dict[str, Any]:
        """Configuração comercial exposta ao site (sem dados internos)."""
        return load_commercial_config(self.db, self.tenant_id).to_public_dict()

    # ── Operações ──────────────────────────────────────────────

    def create_order(
        self,
        payload: Dict[str, Any],
        *,
        idempotency_key: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> Tuple[Dict[str, Any], bool]:
        """Cria o pedido público. Devolve `(resposta, replayed)`."""
        fingerprint = self._fingerprint(payload)
        now = datetime.utcnow()

        for _ in range(2):
            existing = self.idempotency_repo.get_record(idempotency_key, self.tenant_id)
            if existing is None:
                break
            if existing.expires_at is not None and existing.expires_at <= now:
                self.idempotency_repo.delete(idempotency_key, self.tenant_id)
                continue
            stored = existing.result_json if isinstance(existing.result_json, dict) else {}
            if stored.get("_state") == "processing":
                started = self._parse_dt(stored.get("started_at")) or existing.created_at
                if started is not None and (now - started).total_seconds() > STALE_PROCESSING_SECONDS:
                    self.idempotency_repo.delete(idempotency_key, self.tenant_id)
                    continue
            return self._replay_or_raise(existing, fingerprint, now)

        reserved = self.idempotency_repo.reserve(
            idempotency_key,
            self.tenant_id,
            {"_state": "processing", "fingerprint": fingerprint, "started_at": now.isoformat()},
            expires_at=now + timedelta(hours=IDEMPOTENCY_TTL_HOURS),
        )
        if not reserved:
            existing = self.idempotency_repo.get_record(idempotency_key, self.tenant_id)
            if existing is not None:
                return self._replay_or_raise(existing, fingerprint, now)
            raise PublicOrderInProgressError(
                "Pedido em processamento. Tente novamente em instantes."
            )

        try:
            response = self._create_order_internal(
                payload,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            self.idempotency_repo.update_result(
                idempotency_key,
                self.tenant_id,
                {
                    "_state": "completed",
                    "fingerprint": fingerprint,
                    "response": response,
                },
            )
            return response, False
        except Exception:
            # Nunca deixa uma reserva "processing" órfã segurando a chave.
            self._cleanup_failed_idempotency(idempotency_key)
            raise

    def _depot_coordinates(self) -> Optional[Tuple[float, float]]:
        """Coordenadas oficiais do depósito (env ou settings); ausente = pendente."""
        env = resolve_depot_coordinates()
        if env is not None:
            return env
        try:
            from app.application.settings.settings_service import SettingsService

            service = SettingsService(self.db, self.tenant_id)
            lat = service.get_value("commerce.depot_latitude")
            lng = service.get_value("commerce.depot_longitude")
            if lat is None or lng is None:
                return None
            return float(lat), float(lng)
        except Exception:  # noqa: BLE001 — sem coordenadas não há regra de distância
            return None

    def _create_order_internal(  # noqa: C901
        self,
        payload: Dict[str, Any],
        *,
        ip_address: str,
        user_agent: str,
    ) -> Dict[str, Any]:
        customer = payload.get("customer") or {}
        items = payload.get("items") or []
        if not isinstance(customer, dict) or not items:
            raise PublicOrderError("Pedido inválido.")

        config = load_commercial_config(self.db, self.tenant_id)
        block_reason = config.block_reason()
        if block_reason:
            raise PublicOrderError(block_reason)

        bairro = str(customer.get("bairro") or "").strip()
        if not config.serves_neighborhood(bairro):
            if bairro:
                raise PublicOrderError(f"Não entregamos no bairro {bairro}.")
            raise PublicOrderError("Informe o bairro de entrega.")

        if not config.is_open_at(now_in_timezone(config.timezone)):
            raise PublicOrderError(
                "A loja está fechada neste horário. Tente novamente no horário de funcionamento."
            )

        raw_payment = str(payload.get("payment_method") or "").strip()
        if not raw_payment:
            raise PublicOrderError("Informe a forma de pagamento.")
        enabled_codes = [option.code for option in config.payment_methods]

        # Produtos do pedido: necessários para preço e para a regra de água.
        items_data = [
            {
                "product_codigo": str(item.get("product_codigo") or ""),
                "quantity": item.get("quantity"),
            }
            for item in items
        ]
        for item in items:
            # Preço é sempre recalculado pelo backend; qualquer preço
            # enviado pelo cliente é rejeitado explicitamente.
            if "unit_price" in item or "preco" in item:
                raise PublicOrderError("Preço não pode ser informado pelo cliente.")
        products: Dict[str, Any] = {}
        for entry in items_data:
            code = entry["product_codigo"]
            if not code:
                raise PublicOrderError("Produto inválido no pedido.")
            product = self.product_repo.buscar_por_codigo(code)
            if product is None:
                raise PublicOrderError(f"Produto {code} não encontrado")
            products[code] = product

        def _is_water(code: str) -> bool:
            return is_water_product(products[code])

        is_water_only = all(_is_water(entry["product_codigo"]) for entry in items_data)
        try:
            choice = validate_payment_choice(
                payload.get("payment_timing"),
                raw_payment,
                installments=payload.get("installments"),
                enabled_codes=enabled_codes,
                is_water_only=is_water_only,
            )
        except PaymentRuleError as exc:
            raise PublicOrderError(str(exc)) from exc
        payment_method = payment_method_canonical(raw_payment, enabled_codes)
        if payment_method is None:
            raise PublicOrderError("Forma de pagamento indisponível.")
        installments = int(choice["installments"])
        payment_timing = str(choice["timing"])

        # Distância/rota real por ruas (quando o depósito estiver configurado).
        warnings: List[str] = []
        route_distance_km: Optional[Decimal] = None
        depot = self._depot_coordinates()
        if depot is not None:
            lat = customer.get("latitude")
            lng = customer.get("longitude")
            if lat is None or lng is None:
                raise PublicOrderError(
                    "Informe a localização (latitude/longitude) do endereço de entrega."
                )
            try:
                route_distance_km = StreetRouteClient().route_distance_km(
                    depot, (float(lat), float(lng))
                )
            except (RouteUnavailableError, TypeError, ValueError) as exc:
                raise PublicOrderError(
                    str(exc) if isinstance(exc, RouteUnavailableError)
                    else "Localização de entrega inválida."
                ) from exc
            paired = [
                (products[entry["product_codigo"]], int(entry["quantity"] or 0))
                for entry in items_data
            ]
            kept, water_warnings = apply_water_distance_rule(route_distance_km, paired)
            warnings.extend(water_warnings)
            if not kept:
                raise PublicOrderError(
                    "Água não está disponível para entregas acima de 2,8 km. "
                    "Remova o item ou escolha outro endereço."
                )
            items_data = [
                {"product_codigo": product.codigo, "quantity": qty} for product, qty in kept
            ]
            delivery_fee = delivery_fee_for_distance(route_distance_km)
        else:
            delivery_fee = Decimal(str(config.delivery_fee or 0))

        # Preço recalculado no backend para o método/parcelamento escolhidos.
        priced_items_data = []
        for entry in items_data:
            product = products[entry["product_codigo"]]
            try:
                unit_price = unit_price_for_payment(
                    product,
                    method=payment_method,
                    installments=installments,
                    is_water=is_water_product(product),
                )
            except PaymentRuleError as exc:
                raise PublicOrderError(str(exc)) from exc
            if unit_price <= 0:
                raise PublicOrderError(f"Preço do produto {product.nome} não configurado para venda")
            priced_items_data.append(
                {
                    "product_codigo": entry["product_codigo"],
                    "quantity": entry["quantity"],
                    "unit_price": unit_price,
                }
            )

        use_case = CreateOrderUseCase(
            order_repo=self.order_repo,
            order_item_repo=self.order_item_repo,
            client_repo=self.client_repo,
            product_repo=self.product_repo,
            inventory_repo=self.inventory_repo,
            pricing_repo=self.pricing_repo,
            blocked_product_terms=config.blocked_product_terms,
            accept_item_price=True,
        )
        try:
            # Falha antes de criar cliente/qualquer efeito colateral.
            use_case.validate_items(priced_items_data)
        except ValueError as exc:
            raise PublicOrderError(str(exc)) from exc

        client = self._resolve_client(customer)

        # Subtotal recalculado com os preços do backend (itens já filtrados).
        subtotal = sum(
            (
                Decimal(str(entry["unit_price"])) * int(entry["quantity"] or 0)
                for entry in priced_items_data
            ),
            Decimal("0.00"),
        )
        if config.minimum_order is not None and subtotal < Decimal(str(config.minimum_order)):
            minimum = Decimal(str(config.minimum_order))
            raise PublicOrderError(
                f"Pedido mínimo de R$ {minimum:.2f}. Adicione mais itens para finalizar."
            )

        notes = (str(payload.get("notes") or "").strip() or None)
        if warnings:
            joined = " | ".join(warnings)
            notes = f"{notes} | {joined}" if notes else joined
        order_data: Dict[str, Any] = {
            "client_codigo": client.codigo,
            "address_snapshot": self._format_address(customer),
            "items": priced_items_data,
            "delivery_fee": delivery_fee,
            "payment_method": payment_method,
            "payment_timing": payment_timing,
            "installments": installments,
            "route_distance_km": route_distance_km,
            "source": "WEB",
            "notes": notes,
        }

        created = self._create_order_with_code_retry(use_case, order_data)

        self._record_privacy_ack(
            created.codigo,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        tracking_token = issue_public_order_tracking_token(
            tenant_id=self.tenant_id,
            order_codigo=created.codigo,
        )
        installment_amount = None
        if installments > 1:
            parts = split_installments(created.total, installments)
            installment_amount = money_to_json_number(parts[0])
        return {
            "order_codigo": created.codigo,
            "status": created.status.value,
            "payment_status": created.payment_status.value,
            "subtotal": money_to_json_number(created.subtotal),
            "delivery_fee": money_to_json_number(created.delivery_fee),
            "discount": money_to_json_number(created.discount),
            "total": money_to_json_number(created.total),
            "payment_method": created.payment_method,
            "payment_timing": created.payment_timing,
            "installments": created.installments,
            "installments_amount": installment_amount,
            "route_distance_km": (
                float(created.route_distance_km)
                if created.route_distance_km is not None
                else None
            ),
            "warnings": warnings,
            "created_at": created.created_at.isoformat() if created.created_at else None,
            "tracking_token": tracking_token,
            "tracking_expires_in": DEFAULT_TTL_S,
        }

    def track_by_token(self, token: str) -> Dict[str, Any]:
        """Consulta mínima de status a partir do token opaco."""
        payload = verify_public_order_tracking_token(token)
        if not payload:
            raise PublicOrderNotFoundError("Link inválido ou expirado.")
        tenant_id = str(payload.get("t"))
        if tenant_id != self.tenant_id:
            raise PublicOrderNotFoundError("Pedido não encontrado.")
        order_codigo = str(payload.get("o"))
        order = SQLAlchemyOrderRepository(self.db, tenant_id).buscar_por_codigo(order_codigo)
        if order is None:
            raise PublicOrderNotFoundError("Pedido não encontrado.")
        return self._status_payload(order)

    def track_by_credentials(self, order_codigo: str, telefone: str) -> Dict[str, Any]:
        """Consulta por código + telefone do titular, com resposta mínima."""
        normalized = normalize_phone(telefone)
        if len(normalized) < 10 or len(normalized) > 13:
            raise PublicOrderError("Telefone inválido.")
        order = self.order_repo.buscar_por_codigo(order_codigo.strip())
        if order is None:
            raise PublicOrderNotFoundError("Pedido não encontrado.")
        client = self.client_repo.buscar_por_codigo(order.client_codigo)
        if client is None or not hmac.compare_digest(
            normalize_phone(client.telefone),
            normalized,
        ):
            # Mesma resposta para pedido inexistente e telefone divergente:
            # não confirma existência/código a quem não é o titular.
            raise PublicOrderNotFoundError("Pedido não encontrado.")
        response = self._status_payload(order)
        response["tracking_token"] = issue_public_order_tracking_token(
            tenant_id=self.tenant_id,
            order_codigo=order.codigo,
        )
        response["tracking_expires_in"] = DEFAULT_TTL_S
        return response
