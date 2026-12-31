"""
Payment Service — GasFlow

Manages payment lifecycle with tenant isolation.
Each operation is tenant-scoped.

Architecture:
    API → PaymentService → PaymentRepository → Database
"""

from typing import Dict, List, Optional
from datetime import datetime
import logging
import threading
import time

from app.domain.money import money_to_json_number, non_negative_money, rate, sum_money
from app.domain.payment.models import (
    Payment,
    PaymentMethod,
    PixConfig,
    PaymentReport,
    PaymentStatus,
    PaymentType,
    PixKeyType,
)
from app.domain.payment.pix_service import (
    PixService,
    _sanitize_txid,
)

logger = logging.getLogger("gasflow.payment")


class PaymentService:
    """Payment service with database persistence.

    Supports two modes:
    - DB mode: when db session is provided, uses SQLAlchemy repositories
    - In-memory mode: fallback for tests
    """

    def __init__(self, db=None):
        self._db = db
        self._use_db = db is not None
        # In-memory fallback (for tests)
        self._payments: Dict[str, Payment] = {}
        self._methods: Dict[str, PaymentMethod] = {}
        self._pix_configs: Dict[str, PixConfig] = {}
        self._webhook_events: Dict[str, Dict[str, str]] = {}
        self._lock = threading.Lock()

    # ── DB Helpers ──────────────────────────────────────

    def _get_method_repo(self):
        from app.infrastructure.repositories.payment_repository import SQLAlchemyPaymentMethodRepository

        return SQLAlchemyPaymentMethodRepository(self._db)

    def _get_pix_repo(self):
        from app.infrastructure.repositories.payment_repository import SQLAlchemyPixConfigRepository

        return SQLAlchemyPixConfigRepository(self._db)

    def _get_payment_repo(self):
        from app.infrastructure.repositories.payment_repository import SQLAlchemyServicePaymentRepository

        return SQLAlchemyServicePaymentRepository(self._db)

    def _get_webhook_repo(self):
        from app.infrastructure.repositories.payment_repository import SQLAlchemyPixWebhookEventRepository

        return SQLAlchemyPixWebhookEventRepository(self._db)

    def _get_report_repo(self):
        from app.infrastructure.repositories.payment_repository import SQLAlchemyPaymentReportRepository

        return SQLAlchemyPaymentReportRepository(self._db)

    def _method_model_to_domain(self, model) -> PaymentMethod:
        return PaymentMethod(
            id=model.id,
            tenant_id=model.tenant_id,
            code=model.code,
            name=model.name,
            payment_type=PaymentType(model.payment_type),
            enabled=model.enabled,
            display_order=model.display_order,
            requires_confirmation=model.requires_confirmation,
            description=model.description,
            fee_type=model.fee_type,
            fee_value=model.fee_value,
            discount_type=model.discount_type,
            discount_value=model.discount_value,
            created_at=model.created_at.isoformat() if model.created_at else "",
            updated_at=model.updated_at.isoformat() if model.updated_at else "",
        )

    def _pix_model_to_domain(self, model) -> PixConfig:
        return PixConfig(
            id=model.id,
            tenant_id=model.tenant_id,
            key=model.key,
            key_type=PixKeyType(model.key_type),
            holder_name=model.holder_name,
            holder_document=model.holder_document,
            institution=model.institution,
            city=model.city,
            copy_paste_code=model.copy_paste_code,
            active=model.active,
            created_at=model.created_at.isoformat() if model.created_at else "",
            updated_at=model.updated_at.isoformat() if model.updated_at else "",
        )

    def _payment_model_to_domain(self, model) -> Payment:
        return Payment(
            id=model.id,
            tenant_id=model.tenant_id,
            order_id=model.order_id,
            order_codigo=model.order_codigo,
            customer_codigo=model.customer_codigo,
            amount=model.amount,
            method_code=model.method_code,
            method_name=model.method_name,
            status=PaymentStatus(model.status),
            pix_key_used=model.pix_key_used,
            pix_copy_paste=model.pix_copy_paste,
            confirmed_by=model.confirmed_by,
            confirmed_at=model.confirmed_at.isoformat() if model.confirmed_at else None,
            confirmation_notes=model.confirmation_notes,
            refunded_at=model.refunded_at.isoformat() if model.refunded_at else None,
            refund_reason=model.refund_reason,
            provider=model.provider,
            external_id=model.external_id,
            provider_status=model.provider_status,
            created_at=model.created_at.isoformat() if model.created_at else "",
            updated_at=model.updated_at.isoformat() if model.updated_at else "",
        )

    # ── Payment Methods ────────────────────────────────

    def get_methods(self, tenant_id: str) -> List[PaymentMethod]:
        """Get all payment methods for a tenant."""
        if self._use_db:
            models = self._get_method_repo().list_by_tenant(tenant_id)
            return [self._method_model_to_domain(m) for m in models]
        return [m for m in self._methods.values() if m.tenant_id == tenant_id]

    def get_enabled_methods(self, tenant_id: str) -> List[PaymentMethod]:
        """Get enabled payment methods for a tenant."""
        if self._use_db:
            models = self._get_method_repo().list_by_tenant(tenant_id, enabled_only=True)
            return [self._method_model_to_domain(m) for m in models]
        return [m for m in self._methods.values() if m.tenant_id == tenant_id and m.enabled]

    def get_method(self, method_id: str, tenant_id: str) -> Optional[PaymentMethod]:
        """Get a specific payment method (tenant-scoped)."""
        if self._use_db:
            model = self._get_method_repo().get_by_id(method_id)
            if model and model.tenant_id == tenant_id:
                return self._method_model_to_domain(model)
            return None
        method = self._methods.get(method_id)
        if method and method.tenant_id == tenant_id:
            return method
        return None

    def get_method_by_code(self, code: str, tenant_id: str) -> Optional[PaymentMethod]:
        """Get payment method by code (tenant-scoped)."""
        if self._use_db:
            model = self._get_method_repo().get_by_tenant_and_code(tenant_id, code)
            return self._method_model_to_domain(model) if model else None
        for m in self._methods.values():
            if m.tenant_id == tenant_id and m.code == code:
                return m
        return None

    def create_method(
        self, tenant_id: str, code: str, name: str, payment_type: str = "CUSTOM", **kwargs
    ) -> PaymentMethod:
        """Create a payment method for a tenant."""
        # Valida ANTES de persistir: no caminho DB o domínio só era
        # construído depois do commit, então fee/discount negativo gravava
        # linha envenenada e toda listagem seguinte quebrava na leitura.
        for key in ("fee_value", "discount_value"):
            if kwargs.get(key) is not None:
                kwargs[key] = rate(kwargs[key])
                if kwargs[key] < 0:
                    raise ValueError(f"{key} não pode ser negativo")
        if kwargs.get("discount_type") == "PERCENTAGE" and kwargs.get(
            "discount_value", 0
        ) > 100:
            raise ValueError("desconto percentual não pode exceder 100%")
        if self._use_db:
            model = self._get_method_repo().create(
                tenant_id=tenant_id,
                code=code,
                name=name,
                payment_type=payment_type,
                **kwargs,
            )
            return self._method_model_to_domain(model)
        method = PaymentMethod(
            tenant_id=tenant_id,
            code=code,
            name=name,
            payment_type=PaymentType(payment_type),
            **kwargs,
        )
        with self._lock:
            self._methods[method.id] = method
        return method

    def update_method(self, method_id: str, tenant_id: str, **kwargs) -> Optional[PaymentMethod]:
        """Update a payment method."""
        for key in ("fee_value", "discount_value"):
            if kwargs.get(key) is not None:
                kwargs[key] = rate(kwargs[key])
                if kwargs[key] < 0:
                    raise ValueError(f"{key} não pode ser negativo")
        existing = self.get_method(method_id, tenant_id)
        if existing is None:
            return None
        merged_discount_type = kwargs.get("discount_type", existing.discount_type)
        merged_discount_value = kwargs.get("discount_value", existing.discount_value)
        if merged_discount_type == "PERCENTAGE" and merged_discount_value > 100:
            raise ValueError("desconto percentual não pode exceder 100%")
        if self._use_db:
            model = self._get_method_repo().update(method_id, **kwargs)
            return self._method_model_to_domain(model) if model else None
        method = existing
        if not method:
            return None
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(method, key):
                    setattr(method, key, value)
            method.updated_at = datetime.utcnow().isoformat()
        return method

    def toggle_method(self, method_id: str, tenant_id: str) -> Optional[PaymentMethod]:
        """Enable/disable a payment method."""
        method = self.get_method(method_id, tenant_id)
        if not method:
            return None
        new_enabled = not method.enabled
        if self._use_db:
            model = self._get_method_repo().update(method_id, enabled=new_enabled)
            return self._method_model_to_domain(model) if model else None
        with self._lock:
            method.enabled = new_enabled
            method.updated_at = datetime.utcnow().isoformat()
        return method

    def delete_method(self, method_id: str, tenant_id: str) -> bool:
        """Delete a payment method."""
        method = self.get_method(method_id, tenant_id)
        if not method:
            return False
        if self._use_db:
            return self._get_method_repo().delete(method_id)
        with self._lock:
            del self._methods[method_id]
        return True

    # ── PIX Configuration ──────────────────────────────

    def get_pix_config(self, tenant_id: str) -> Optional[PixConfig]:
        """Get PIX configuration for a tenant."""
        if self._use_db:
            model = self._get_pix_repo().get_active_by_tenant(tenant_id)
            return self._pix_model_to_domain(model) if model else None
        for pc in self._pix_configs.values():
            if pc.tenant_id == tenant_id and pc.active:
                return pc
        return None

    def get_pix_configs(self, tenant_id: str) -> List[PixConfig]:
        """Get all PIX configurations for a tenant."""
        if self._use_db:
            models = self._get_pix_repo().list_by_tenant(tenant_id)
            return [self._pix_model_to_domain(m) for m in models]
        return [pc for pc in self._pix_configs.values() if pc.tenant_id == tenant_id]

    def _static_copy_paste(self, key: str, key_type: str, holder_name: str = "", city: str = "") -> str:
        """BR Code estático (sem valor) para a config — '' se chave inválida."""
        if not key:
            return ""
        try:
            from app.domain.payment.pix_service import build_pix_copy_paste

            return build_pix_copy_paste(
                key=key,
                key_type=key_type,
                merchant_name=holder_name or "GasFlow",
                merchant_city=city or "SAO PAULO",
            )
        except ValueError:
            return ""

    def create_pix_config(
        self, tenant_id: str, key: str, key_type: str = "RANDOM", holder_name: str = "", **kwargs
    ) -> PixConfig:
        """Create PIX configuration for a tenant."""
        copy_paste = self._static_copy_paste(key, key_type, holder_name, kwargs.get("city", ""))
        if self._use_db:
            model = self._get_pix_repo().create(
                tenant_id=tenant_id,
                key=key,
                key_type=key_type,
                holder_name=holder_name,
                copy_paste_code=copy_paste,
                **kwargs,
            )
            return self._pix_model_to_domain(model)
        config = PixConfig(
            tenant_id=tenant_id,
            key=key,
            key_type=PixKeyType(key_type),
            holder_name=holder_name,
            copy_paste_code=copy_paste,
            **kwargs,
        )
        with self._lock:
            self._pix_configs[config.id] = config
        return config

    def update_pix_config(self, config_id: str, tenant_id: str, **kwargs) -> Optional[PixConfig]:
        """Update PIX configuration."""
        if self._use_db:
            model = self._get_pix_repo().get_by_id(config_id)
            if not model or model.tenant_id != tenant_id:
                return None
            # Recompute static BR Code when key/holder/city changed.
            new_key = kwargs.get("key", model.key)
            new_type = kwargs.get("key_type", model.key_type)
            new_holder = kwargs.get("holder_name", model.holder_name)
            new_city = kwargs.get("city", model.city)
            kwargs["copy_paste_code"] = self._static_copy_paste(
                new_key,
                new_type,
                new_holder,
                new_city,
            )
            updated = self._get_pix_repo().update(config_id, **kwargs)
            return self._pix_model_to_domain(updated) if updated else None
        config = self._pix_configs.get(config_id)
        if not config or config.tenant_id != tenant_id:
            return None
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(config, key):
                    setattr(config, key, value)
            config.copy_paste_code = self._static_copy_paste(
                config.key,
                config.key_type.value,
                config.holder_name,
                config.city,
            )
            config.updated_at = datetime.utcnow().isoformat()
        return config

    def delete_pix_config(self, config_id: str, tenant_id: str) -> bool:
        """Delete PIX configuration."""
        if self._use_db:
            model = self._get_pix_repo().get_by_id(config_id)
            if not model or model.tenant_id != tenant_id:
                return False
            return self._get_pix_repo().delete(config_id)
        config = self._pix_configs.get(config_id)
        if not config or config.tenant_id != tenant_id:
            return False
        with self._lock:
            del self._pix_configs[config_id]
        return True

    # ── Payments ───────────────────────────────────────

    def _pix_txid(self, order_codigo: str) -> str:
        """TXID determinístico para um pedido (máx 25 alfanumérico)."""
        if order_codigo:
            txid = _sanitize_txid(f"GAS{order_codigo}")
            if txid:
                return txid
        return _sanitize_txid(f"GAS{int(time.time() * 1000)}")

    def generate_pix_payload(
        self, tenant_id: str, amount, description: str = "", order_codigo: str = ""
    ) -> Optional[dict]:
        """Gera payload PIX (BR Code + QR) com a config ativa do tenant.

        Retorna None se o tenant não tem chave PIX ativa configurada.
        Lança ValueError se amount <= 0.
        """
        amount = non_negative_money(amount)
        if amount <= 0:
            raise ValueError("Valor do PIX deve ser maior que zero")
        config = self.get_pix_config(tenant_id)
        if not config or not config.key:
            return None
        service = PixService()
        return service.generate_payload(
            amount=amount,
            description=description,
            key=config.key,
            key_type=config.key_type.value,
            merchant_name=config.holder_name or "GasFlow",
            merchant_city=config.city or "SAO PAULO",
            txid=self._pix_txid(order_codigo),
        )

    def create_payment(  # noqa: C901
        self,
        tenant_id: str,
        order_id: str,
        order_codigo: str,
        customer_codigo: str,
        amount,
        method_code: str,
        commit: bool = True,
        **kwargs,
    ) -> Payment:
        """Create a payment for an order."""
        amount = non_negative_money(amount)
        if amount <= 0:
            raise ValueError("Valor do pagamento deve ser maior que zero")
        method = self.get_method_by_code(method_code, tenant_id)
        method_name = method.name if method else method_code

        pix_key_used = ""
        pix_copy_paste = ""
        if method_code in ("PIX", "PIX_DYNAMIC"):
            pix_config = self.get_pix_config(tenant_id)
            if pix_config and pix_config.key:
                pix_key_used = pix_config.key
                try:
                    payload = self.generate_pix_payload(
                        tenant_id,
                        amount,
                        order_codigo=order_codigo,
                    )
                    if payload:
                        pix_copy_paste = payload["br_code"]
                except ValueError:
                    pass
            elif pix_config:
                pix_key_used = pix_config.key
                pix_copy_paste = pix_config.copy_paste_code

        extra = dict(kwargs)
        extra_pix_key = extra.pop("pix_key_used", None)
        if extra_pix_key and not pix_key_used:
            pix_key_used = extra_pix_key
        if method_code in ("PIX", "PIX_DYNAMIC"):
            if not extra.get("external_id"):
                extra["external_id"] = self._pix_txid(order_codigo)
            if not extra.get("provider"):
                extra["provider"] = "static_brcode"

        if self._use_db:
            model = self._get_payment_repo().create(
                commit=commit,
                tenant_id=tenant_id,
                order_id=order_id,
                order_codigo=order_codigo,
                customer_codigo=customer_codigo,
                amount=amount,
                method_code=method_code,
                method_name=method_name,
                status="PENDING",
                pix_key_used=pix_key_used,
                pix_copy_paste=pix_copy_paste,
                **extra,
            )
            return self._payment_model_to_domain(model)

        payment = Payment(
            tenant_id=tenant_id,
            order_id=order_id,
            order_codigo=order_codigo,
            customer_codigo=customer_codigo,
            amount=amount,
            method_code=method_code,
            method_name=method_name,
            pix_key_used=pix_key_used,
            pix_copy_paste=pix_copy_paste,
            **extra,
        )
        with self._lock:
            self._payments[payment.id] = payment
        return payment

    def get_payment(self, payment_id: str, tenant_id: str) -> Optional[Payment]:
        """Get a specific payment (tenant-scoped)."""
        if self._use_db:
            model = self._get_payment_repo().get_by_id(payment_id)
            if model and model.tenant_id == tenant_id:
                return self._payment_model_to_domain(model)
            return None
        payment = self._payments.get(payment_id)
        if payment and payment.tenant_id == tenant_id:
            return payment
        return None

    def get_payments_for_order(self, order_id: str, tenant_id: str) -> List[Payment]:
        """Get all payments for an order."""
        if self._use_db:
            models = self._get_payment_repo().list_by_order(order_id, tenant_id)
            return [self._payment_model_to_domain(m) for m in models]
        return [p for p in self._payments.values() if p.order_id == order_id and p.tenant_id == tenant_id]

    def get_payments_for_tenant(self, tenant_id: str, status: Optional[str] = None, limit: int = 50) -> List[Payment]:
        """Get payments for a tenant."""
        if self._use_db:
            models = self._get_payment_repo().list_by_tenant(tenant_id, status, limit)
            return [self._payment_model_to_domain(m) for m in models]
        payments = [p for p in self._payments.values() if p.tenant_id == tenant_id]
        if status:
            payments = [p for p in payments if p.status.value == status]
        payments.sort(key=lambda p: p.created_at, reverse=True)
        return payments[:limit]

    def confirm_payment(
        self, payment_id: str, tenant_id: str, confirmed_by: str = "", notes: str = ""
    ) -> Optional[Payment]:
        """Confirm a payment."""
        payment = self.get_payment(payment_id, tenant_id)
        if not payment:
            return None
        if payment.status != PaymentStatus.PENDING:
            return None
        if self._use_db:
            now = datetime.utcnow()
            updated = self._get_payment_repo().update(
                payment_id,
                status="CONFIRMED",
                confirmed_by=confirmed_by,
                confirmed_at=now,
                confirmation_notes=notes,
            )
            return self._payment_model_to_domain(updated) if updated else None
        with self._lock:
            if not payment.confirm(by=confirmed_by, notes=notes):
                return None
        return payment

    def cancel_payment(self, payment_id: str, tenant_id: str, reason: str = "") -> Optional[Payment]:
        """Cancel a payment."""
        payment = self.get_payment(payment_id, tenant_id)
        if not payment:
            return None
        if payment.status in (PaymentStatus.CONFIRMED, PaymentStatus.REFUNDED):
            return None
        if self._use_db:
            updated = self._get_payment_repo().update(payment_id, status="CANCELLED")
            return self._payment_model_to_domain(updated) if updated else None
        with self._lock:
            if not payment.cancel(reason):
                return None
        return payment

    def refund_payment(self, payment_id: str, tenant_id: str, reason: str = "") -> Optional[Payment]:
        """Refund a payment."""
        payment = self.get_payment(payment_id, tenant_id)
        if not payment:
            return None
        if payment.status != PaymentStatus.CONFIRMED:
            return None
        # Estorno LOCAL (não é confirmação de estorno pelo PSP). A API bloqueia
        # PIX/PSP; para dinheiro/cartão manual registra a baixa local.
        if self._use_db:
            now = datetime.utcnow()
            updated = self._get_payment_repo().update(
                payment_id,
                status="REFUNDED",
                refunded_at=now,
                refund_reason=reason,
                provider_status="LOCAL_REFUND",
            )
            return self._payment_model_to_domain(updated) if updated else None
        with self._lock:
            if not payment.refund(reason):
                return None
            payment.provider_status = "LOCAL_REFUND"
        return payment

    def get_payment_by_txid(self, txid: str) -> Optional[Payment]:
        """Find a payment by PIX txid (external_id or copy-paste reference).

        Used by the PSP webhook — the caller (bank) does not know the tenant,
        so the lookup is tenant-agnostic. External ids are unique per payment.
        """
        if not txid:
            return None
        if self._use_db:
            model = self._get_payment_repo().find_by_external_id(txid)
            if model:
                return self._payment_model_to_domain(model)
            # Fallback: BR Code copy-paste embeds the txid (payments created
            # before the external_id convention).
            model = self._get_payment_repo().find_by_copy_paste(txid)
            if model:
                return self._payment_model_to_domain(model)
            return None
        with self._lock:
            for payment in self._payments.values():
                if payment.external_id == txid or (payment.pix_copy_paste and txid in payment.pix_copy_paste):
                    return payment
        return None

    # ── Webhook inbox (idempotência persistente por event_id) ──────────

    def webhook_event_seen(self, event_id: str) -> bool:
        """Retorna True se o event_id já foi processado."""
        if not event_id:
            return False
        if self._use_db:
            return self._get_webhook_repo().exists(event_id)
        with self._lock:
            return event_id in self._webhook_events

    def record_webhook_event(
        self,
        event_id: str,
        txid: str,
        payment_id: str = "",
        tenant_id: str = "",
        payload_hash: str = "",
        outcome: str = "PROCESSED",
    ) -> bool:
        """Registra o evento do webhook. Retorna False se já existia."""
        if not event_id:
            return False
        if self._use_db:
            return self._get_webhook_repo().insert_once(
                event_id=event_id,
                txid=txid,
                payment_id=payment_id,
                tenant_id=tenant_id,
                payload_hash=payload_hash,
                outcome=outcome,
            )
        with self._lock:
            if event_id in self._webhook_events:
                return False
            self._webhook_events[event_id] = {
                "txid": txid,
                "payment_id": payment_id,
                "tenant_id": tenant_id,
                "payload_hash": payload_hash,
                "outcome": outcome,
            }
            return True

    # ── Payment Reports (manual PIX declaration) ───────

    def _report_model_to_domain(self, model) -> PaymentReport:
        from decimal import Decimal

        return PaymentReport(
            id=model.id,
            tenant_id=model.tenant_id,
            payment_id=model.payment_id,
            order_id=model.order_id,
            order_codigo=model.order_codigo,
            declared_sender_name=model.declared_sender_name or "",
            declared_origin_bank=model.declared_origin_bank or "",
            declared_amount_cents=Decimal(str(model.declared_amount or 0)),
            declared_reference=model.declared_reference or "",
            destination_account_id=model.destination_account_id or "",
            submitted_at=model.submitted_at.isoformat() if model.submitted_at else "",
            review_status=model.review_status or "PENDING",
            verified_sender_name=model.verified_sender_name or "",
            verified_amount_cents=(
                Decimal(str(model.verified_amount)) if model.verified_amount is not None else None
            ),
            verified_destination_account_id=model.verified_destination_account_id or "",
            verified_reference=model.verified_reference or "",
            verified_at=model.verified_at.isoformat() if model.verified_at else None,
            verified_by_admin_id=model.verified_by_admin_id or "",
            rejection_reason=model.rejection_reason or "",
            audit_metadata=model.audit_metadata or "",
        )

    def create_payment_report(
        self,
        tenant_id: str,
        payment_id: str,
        order_id: str,
        order_codigo: str,
        declared_sender_name: str,
        declared_origin_bank: str = "",
        declared_amount = 0,
        declared_reference: str = "",
        destination_account_id: str = "",
    ) -> PaymentReport:
        """Create a client's declaration of a PIX transfer (pending admin review)."""
        from app.domain.money import non_negative_money

        declared_amount = non_negative_money(declared_amount)
        # Validate payment exists and is in a reviewable state
        payment = self.get_payment(payment_id, tenant_id)
        if not payment:
            raise ValueError("Pagamento não encontrado")
        if payment.order_codigo and order_codigo and payment.order_codigo != order_codigo:
            raise ValueError("Pagamento não pertence ao pedido informado")
        if payment.status not in (
            PaymentStatus.PENDING,
            PaymentStatus.REVIEW_REJECTED,
            PaymentStatus.AWAITING_MANUAL_REVIEW,
        ):
            raise ValueError("Pagamento não pode receber declaração neste estado")

        # Set payment to awaiting review (transação única: pagamento + alocação
        # PIX + declaração).
        if self._use_db:
            from app.domain.payment.models import AllocationStatus

            try:
                self._get_payment_repo().update(
                    payment_id,
                    commit=False,
                    status="AWAITING_MANUAL_REVIEW",
                )
                # Reflete o estado na alocação PIX ligada (quando existir).
                for rec in self._get_allocation_repo().list_by_order(order_codigo, tenant_id):
                    if rec.payment_id == payment_id and rec.status != AllocationStatus.CONFIRMED.value:
                        self._get_allocation_repo().update(
                            rec.id,
                            commit=False,
                            status=AllocationStatus.AWAITING_MANUAL_REVIEW.value,
                        )
                model = self._get_report_repo().create(
                    commit=False,
                    tenant_id=tenant_id,
                    payment_id=payment_id,
                    order_id=order_id,
                    order_codigo=order_codigo,
                    declared_sender_name=declared_sender_name,
                    declared_origin_bank=declared_origin_bank,
                    declared_amount=float(declared_amount),
                    declared_reference=declared_reference,
                    destination_account_id=destination_account_id,
                    review_status="PENDING",
                )
                self._db.commit()
                self._db.refresh(model)
                return self._report_model_to_domain(model)
            except Exception:
                self._db.rollback()
                raise
        else:
            payment.status = PaymentStatus.AWAITING_MANUAL_REVIEW

        report = PaymentReport(
            tenant_id=tenant_id,
            payment_id=payment_id,
            order_id=order_id,
            order_codigo=order_codigo,
            declared_sender_name=declared_sender_name,
            declared_origin_bank=declared_origin_bank,
            declared_amount_cents=declared_amount,
            declared_reference=declared_reference,
            destination_account_id=destination_account_id,
            review_status="PENDING",
        )
        return report

    def list_payment_reports(
        self, tenant_id: str, status: Optional[str] = None, limit: int = 50
    ) -> List[PaymentReport]:
        """List payment reports (declarations) for a tenant."""
        if self._use_db:
            models = self._get_report_repo().list_by_tenant(tenant_id, status, limit)
            return [self._report_model_to_domain(m) for m in models]
        return []

    def get_payment_reports_for_payment(self, payment_id: str, tenant_id: str) -> List[PaymentReport]:
        """Get all reports for a specific payment."""
        if self._use_db:
            models = self._get_report_repo().list_by_payment(payment_id, tenant_id)
            return [self._report_model_to_domain(m) for m in models]
        return []

    def confirm_payment_report(  # noqa: C901
        self,
        report_id: str,
        tenant_id: str,
        admin_id: str,
        verified_destination_account_id: str,
        verified_amount,
        verified_sender_name: str,
        verified_reference: str = "",
        notes: str = "",
    ) -> Optional[PaymentReport]:
        """Confirm a payment report after admin verifies the credit in the bank.

        Validates that the verified amount matches the payment's expected amount,
        checks for duplicate references, and updates the payment to CONFIRMED.
        """
        from app.domain.money import money

        report = None
        if self._use_db:
            model = self._get_report_repo().get_by_id(report_id)
            if not model or model.tenant_id != tenant_id:
                return None
            report = self._report_model_to_domain(model)

        if not report:
            return None

        payment = self.get_payment(report.payment_id, tenant_id)
        if not payment:
            return None

        if payment.status not in (
            PaymentStatus.AWAITING_MANUAL_REVIEW,
            PaymentStatus.PENDING,
        ):
            return None

        # Validate verified amount matches expected
        verified_amount = money(verified_amount)
        if verified_amount != payment.amount:
            raise ValueError(
                f"Valor verificado (R$ {verified_amount}) diverge do valor devido (R$ {payment.amount})"
            )

        # Check for duplicate reference
        if verified_reference:
            if self._use_db:
                if self._get_report_repo().exists_verified_reference(
                    verified_reference, tenant_id, exclude_report_id=report_id
                ):
                    raise ValueError("Referência bancária já utilizada em outro pagamento")

        # Update the report (uma única transação: declaração + pagamento +
        # alocação PIX + baixa no financeiro). Qualquer falha reverte tudo.
        now = datetime.utcnow()
        if self._use_db:
            try:
                updated_model = self._get_report_repo().update(
                    report_id,
                    commit=False,
                    review_status="CONFIRMED",
                    verified_sender_name=verified_sender_name,
                    verified_amount=float(verified_amount),
                    verified_destination_account_id=verified_destination_account_id,
                    verified_reference=verified_reference,
                    verified_at=now,
                    verified_by_admin_id=admin_id,
                )
                if not updated_model:
                    self._db.rollback()
                    return None

                # Update payment to CONFIRMED
                self._get_payment_repo().update(
                    report.payment_id,
                    commit=False,
                    status="CONFIRMED",
                    confirmed_by=admin_id,
                    confirmed_at=now,
                    confirmation_notes=notes,
                )

                # Confirma a alocação PIX ligada e faz a baixa financeira do componente
                self._confirm_pix_allocation_for_report(
                    tenant_id=tenant_id,
                    report=report,
                    payment_id=report.payment_id,
                    admin_id=admin_id,
                    reference=verified_reference,
                )
                self._db.commit()
                self._db.refresh(updated_model)
                return self._report_model_to_domain(updated_model)
            except Exception:
                self._db.rollback()
                raise

        return report

    def reject_payment_report(
        self,
        report_id: str,
        tenant_id: str,
        admin_id: str,
        rejection_reason: str,
    ) -> Optional[PaymentReport]:
        """Reject a payment report."""
        if self._use_db:
            from app.domain.payment.models import AllocationStatus

            try:
                model = self._get_report_repo().get_by_id(report_id)
                if not model or model.tenant_id != tenant_id:
                    self._db.rollback()
                    return None
                updated_model = self._get_report_repo().update(
                    report_id,
                    commit=False,
                    review_status="REJECTED",
                    rejection_reason=rejection_reason,
                    verified_by_admin_id=admin_id,
                    verified_at=datetime.utcnow(),
                )
                if not updated_model:
                    self._db.rollback()
                    return None

                # Set payment back to PENDING (allow new declaration)
                self._get_payment_repo().update(
                    model.payment_id,
                    commit=False,
                    status="PENDING",
                )
                # Alocação PIX volta a aguardar nova declaração.
                for rec in self._get_allocation_repo().list_by_order(model.order_codigo, tenant_id):
                    if (
                        rec.payment_id == model.payment_id
                        and rec.status == AllocationStatus.AWAITING_MANUAL_REVIEW.value
                    ):
                        self._get_allocation_repo().update(
                            rec.id, commit=False, status=AllocationStatus.PENDING.value
                        )
                self._db.commit()
                self._db.refresh(updated_model)
                return self._report_model_to_domain(updated_model)
            except Exception:
                self._db.rollback()
                raise
        return None

    # ── Payment Plans & Allocations (split / per-method) ────

    def _get_plan_repo(self):
        from app.infrastructure.repositories.payment_repository import SQLAlchemyPaymentPlanRepository

        return SQLAlchemyPaymentPlanRepository(self._db)

    def _get_allocation_repo(self):
        from app.infrastructure.repositories.payment_repository import SQLAlchemyPaymentAllocationRepository

        return SQLAlchemyPaymentAllocationRepository(self._db)

    def _plan_model_to_domain(self, model):
        from app.domain.payment.models import PaymentPlan, PaymentPlanStatus
        from decimal import Decimal

        return PaymentPlan(
            id=model.id,
            tenant_id=model.tenant_id,
            order_codigo=model.order_codigo,
            pricing_plan=model.pricing_plan,
            installment_count=model.installment_count,
            base_total_cents=Decimal(model.base_total_cents or 0) / Decimal("100"),
            total_due_cents=Decimal(model.total_due_cents or 0) / Decimal("100"),
            currency=model.currency or "BRL",
            pricing_snapshot=model.pricing_snapshot or "",
            status=PaymentPlanStatus(model.status),
            created_at=model.created_at.isoformat() if model.created_at else "",
            updated_at=model.updated_at.isoformat() if model.updated_at else "",
        )

    def _alloc_model_to_domain(self, model):
        from app.domain.payment.models import (
            AllocationMethod,
            AllocationStatus,
            PaymentAllocation,
        )
        from decimal import Decimal

        return PaymentAllocation(
            id=model.id,
            tenant_id=model.tenant_id,
            plan_id=model.plan_id,
            order_codigo=model.order_codigo,
            method=AllocationMethod(model.method),
            amount_cents=Decimal(model.amount_cents or 0) / Decimal("100"),
            installments=model.installments or 1,
            status=AllocationStatus(model.status),
            payment_id=model.payment_id or "",
            received_at=model.received_at.isoformat() if model.received_at else None,
            received_by=model.received_by or "",
            settlement_reference=model.settlement_reference or "",
            created_at=model.created_at.isoformat() if model.created_at else "",
            updated_at=model.updated_at.isoformat() if model.updated_at else "",
        )

    def _load_order_with_items(self, order_codigo: str, tenant_id: str):
        from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository
        from app.infrastructure.repositories.order_item_repository import SQLAlchemyOrderItemRepository

        order_repo = SQLAlchemyOrderRepository(self._db, tenant_id)
        order = order_repo.buscar_por_codigo(order_codigo)
        if not order:
            return None
        item_repo = SQLAlchemyOrderItemRepository(self._db, tenant_id)
        order.items = item_repo.listar_por_pedido(order_codigo)
        return order

    def _product_lookup(self, tenant_id: str):
        from app.infrastructure.repositories.product_repository import SQLAlchemyProductRepository

        repo = SQLAlchemyProductRepository(self._db, tenant_id)

        def _lookup(codigo: str):
            return repo.buscar_por_codigo(codigo)

        return _lookup

    def _find_receivable(self, order_codigo: str):
        from app.infrastructure.repositories.financial_models import ReceivableModel

        return (
            self._db.query(ReceivableModel)
            .filter(ReceivableModel.order_codigo == order_codigo)
            .first()
        )

    def _has_confirmed_receipts(self, order_codigo: str, tenant_id: str) -> bool:
        """Existe qualquer recebimento/baixa confirmado para o pedido?"""
        from app.domain.money import quantize_money
        from app.infrastructure.repositories.order_model import OrderModel
        from app.infrastructure.repositories.payment_model import (
            PaymentAllocationRecord,
            PaymentReportRecord,
        )

        if (
            self._db.query(PaymentAllocationRecord)
            .filter(
                PaymentAllocationRecord.tenant_id == tenant_id,
                PaymentAllocationRecord.order_codigo == order_codigo,
                PaymentAllocationRecord.status == "CONFIRMED",
            )
            .first()
        ):
            return True
        if (
            self._db.query(PaymentReportRecord)
            .filter(
                PaymentReportRecord.tenant_id == tenant_id,
                PaymentReportRecord.order_codigo == order_codigo,
                PaymentReportRecord.review_status == "CONFIRMED",
            )
            .first()
        ):
            return True
        receivable = self._find_receivable(order_codigo)
        if receivable is not None and quantize_money(receivable.paid_amount or 0) > 0:
            return True
        order_model = (
            self._db.query(OrderModel)
            .filter(OrderModel.tenant_id == tenant_id, OrderModel.codigo == order_codigo)
            .first()
        )
        return order_model is not None and str(order_model.payment_status or "").upper() in (
            "PARTIAL",
            "PAID",
        )

    def _reconcile_order_with_quote(  # noqa: C901
        self, order, tenant_id: str, quote: Dict
    ) -> None:
        """Alinha pedido, snapshot e recebível ao total do plano ANTES de baixar.

        A fonte de verdade do total devido passa a ser o plano comercial
        calculado pelo backend. Se o pedido já estava persistido com outro
        total (ex.: preço-base 120 e plano cartão 2x 130), o total do pedido,
        os itens congelados e o recebível são atualizados na mesma transação,
        com o histórico da reconciliação no `pricing_snapshot`. Depois de
        qualquer recebimento confirmado, a alteração é bloqueada.
        """
        from datetime import datetime as _dt
        from decimal import Decimal as _D

        from app.application.financial.use_cases import CreateReceivableUseCase
        from app.domain.financial.ledger import FinancialLedgerEntry, LedgerEventType
        from app.domain.money import quantize_money
        from app.infrastructure.repositories.financial_repositories import (
            SQLAlchemyFinancialLedgerRepository,
            SQLAlchemyReceivableRepository,
        )
        from app.infrastructure.repositories.order_item_model import OrderItemModel
        from app.infrastructure.repositories.order_model import OrderModel

        order_codigo = str(getattr(order, "codigo", None) or "")
        if not order_codigo:
            raise ValueError("Pedido não encontrado")
        order_model = (
            self._db.query(OrderModel)
            .filter(OrderModel.tenant_id == tenant_id, OrderModel.codigo == order_codigo)
            .first()
        )
        if not order_model:
            raise ValueError("Pedido não encontrado")
        if str(order_model.status or "").upper() == "CANCELLED":
            raise ValueError("Pedido cancelado não pode receber plano de pagamento")

        total_due = quantize_money(quote["total_due"])
        subtotal = quantize_money(quote["subtotal"])
        snapshot = quote.get("pricing_snapshot")
        old_order_total = quantize_money(order_model.total or 0)
        receivable = self._find_receivable(order_codigo)
        old_rec_total = (
            quantize_money(receivable.original_amount or 0) if receivable is not None else None
        )
        rec_paid = (
            quantize_money(receivable.paid_amount or 0) if receivable is not None else _D("0.00")
        )

        order_changed = old_order_total != total_due
        rec_changed = receivable is not None and old_rec_total != total_due
        if (order_changed or rec_changed) and self._has_confirmed_receipts(
            order_codigo, tenant_id
        ):
            raise ValueError(
                "Pedido já possui recebimento confirmado; total não pode ser alterado"
            )

        now = _dt.utcnow()
        if order_changed or rec_changed:
            if isinstance(snapshot, dict):
                snapshot["reconciliation"] = {
                    "previous_order_total": str(old_order_total),
                    "previous_receivable_total": (
                        str(old_rec_total) if old_rec_total is not None else None
                    ),
                    "new_total_due": str(total_due),
                    "reconciled_at": now.isoformat(),
                }
        if order_changed:
            order_model.subtotal = subtotal
            order_model.total = total_due
            order_model.installments = int(quote.get("installment_count") or 1)
            order_model.updated_at = now
            rows = (
                self._db.query(OrderItemModel)
                .filter(
                    OrderItemModel.tenant_id == tenant_id,
                    OrderItemModel.order_codigo == order_codigo,
                )
                .order_by(OrderItemModel.id.asc())
                .all()
            )
            priced_items = quote.get("items") or []
            if rows and len(rows) == len(priced_items):
                for row, item in zip(rows, priced_items):
                    row.unit_price = quantize_money(_D(str(item["unit_price"])))
                    row.subtotal = quantize_money(_D(str(item["subtotal"])))

        if receivable is None:
            CreateReceivableUseCase(
                receivable_repo=SQLAlchemyReceivableRepository(self._db, tenant_id),
                ledger_repo=SQLAlchemyFinancialLedgerRepository(self._db, tenant_id),
            ).execute(
                order_codigo,
                getattr(order_model, "client_codigo", "") or "",
                total_due,
                commit=False,
            )
        elif rec_changed:
            if rec_paid > 0:
                raise ValueError("Recebível já possui pagamento; total não pode ser alterado")
            diff = quantize_money(total_due - (old_rec_total or _D("0.00")))
            receivable.original_amount = total_due
            receivable.status = "OPEN"
            receivable.settled_at = None
            if diff != 0:
                SQLAlchemyFinancialLedgerRepository(self._db, tenant_id).create(
                    FinancialLedgerEntry(
                        event_type=LedgerEventType.RECEIVABLE_ADJUSTED,
                        amount=diff,
                        reference_type="RECEIVABLE",
                        reference_id=str(receivable.id),
                        description=(
                            f"Ajuste de total do pedido #{order_codigo} para o plano "
                            f"{quote.get('pricing_plan')}"
                        ),
                        created_at=now,
                    ),
                    commit=False,
                )

    def _ensure_totals_aligned(self, order_codigo: str, tenant_id: str, plan_record) -> None:
        """Bloqueia a baixa se pedido, plano e recebível não concordarem."""
        from decimal import Decimal as _D

        from app.domain.money import quantize_money

        order = self._load_order_with_items(order_codigo, tenant_id)
        if not order:
            raise ValueError("Pedido não encontrado")
        receivable = self._find_receivable(order_codigo)
        if receivable is None:
            raise ValueError("Recebível ausente para o pedido")
        plan_total = quantize_money(_D(int(plan_record.total_due_cents or 0)) / _D("100"))
        order_total = quantize_money(order.total or 0)
        rec_total = quantize_money(receivable.original_amount or 0)
        if not (order_total == plan_total == rec_total):
            raise ValueError(
                "Totais divergentes entre pedido, plano e recebível; baixa bloqueada "
                f"(pedido={order_total}, plano={plan_total}, recebível={rec_total})"
            )

    def quote_payment_plan(
        self,
        order_codigo: str,
        tenant_id: str,
        *,
        plan,
        installments=None,
        pix_amount=None,
    ) -> Dict:
        """Calcula a cotação oficial do plano a partir do pedido persistido."""
        from app.domain.payment.plan_pricing import build_quote, quote_to_json

        order = self._load_order_with_items(order_codigo, tenant_id)
        if not order:
            raise ValueError("Pedido não encontrado")
        quote = build_quote(
            order,
            self._product_lookup(tenant_id),
            plan=plan,
            installments=installments,
            pix_amount=pix_amount,
        )
        return quote_to_json(quote)

    def create_payment_plan(
        self,
        order_codigo: str,
        tenant_id: str,
        *,
        plan,
        installments=None,
        pix_amount=None,
    ) -> Dict:
        """Cria o plano e suas alocações (idempotente por order_codigo)."""
        from app.domain.payment.plan_pricing import build_quote
        from app.domain.payment.models import (
            AllocationMethod,
            PaymentPlan,
            PaymentPlanStatus,
            PaymentAllocation,
        )
        import json as _json

        if not self._use_db:
            raise ValueError("Plano de pagamento requer persistência (DB)")

        existing = self._get_plan_repo().get_by_order(order_codigo, tenant_id)
        if existing:
            existing_plan = self.get_plan_for_order(order_codigo, tenant_id)
            if existing_plan is None:
                raise ValueError("Plano de pagamento não encontrado")
            return existing_plan

        order = self._load_order_with_items(order_codigo, tenant_id)
        if not order:
            raise ValueError("Pedido não encontrado")

        quote = build_quote(
            order,
            self._product_lookup(tenant_id),
            plan=plan,
            installments=installments,
            pix_amount=pix_amount,
        )

        try:
            # Uma única transação: reconciliar totais, criar plano, alocações
            # e o service_payment PIX (quando houver).
            self._reconcile_order_with_quote(order, tenant_id, quote)
            plan_domain = PaymentPlan(
                tenant_id=tenant_id,
                order_codigo=order_codigo,
                pricing_plan=quote["pricing_plan"],
                installment_count=quote["installment_count"],
                base_total_cents=quote["base_total"],
                total_due_cents=quote["total_due"],
                currency=quote["currency"],
                pricing_snapshot=_json.dumps(quote["pricing_snapshot"], ensure_ascii=False),
                status=PaymentPlanStatus.PENDING,
            )
            plan_record = self._get_plan_repo().create(plan_domain, commit=False)

            for alloc in quote["allocations"]:
                allocation = PaymentAllocation(
                    tenant_id=tenant_id,
                    plan_id=plan_record.id,
                    order_codigo=order_codigo,
                    method=alloc.method,
                    amount_cents=alloc.amount_cents,
                    installments=alloc.installments,
                    status=alloc.status,
                )
                # PIX gera um service_payment para o fluxo de declaração manual.
                if alloc.method == AllocationMethod.PIX:
                    pix_payment = self.create_payment(
                        tenant_id=tenant_id,
                        order_id=str(order.id or order_codigo),
                        order_codigo=order_codigo,
                        customer_codigo=getattr(order, "client_codigo", "") or "",
                        amount=alloc.amount_cents,
                        method_code="PIX",
                        commit=False,
                    )
                    allocation.payment_id = pix_payment.id
                self._get_allocation_repo().create(allocation, commit=False)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

        created_plan = self.get_plan_for_order(order_codigo, tenant_id)
        if created_plan is None:
            raise ValueError("Plano de pagamento não encontrado")
        return created_plan

    def get_plan_for_order(self, order_codigo: str, tenant_id: str) -> Optional[Dict]:
        """Plano + alocações + totais recebidos e saldo restante."""
        if not self._use_db:
            return None
        plan_record = self._get_plan_repo().get_by_order(order_codigo, tenant_id)
        if not plan_record:
            return None
        alloc_records = self._get_allocation_repo().list_by_plan(plan_record.id, tenant_id)
        allocations = [self._alloc_model_to_domain(r) for r in alloc_records]
        return self._plan_payload(plan_record, allocations)

    def _plan_payload(self, plan_record, allocations) -> Dict:
        from app.domain.payment.models import AllocationStatus
        from app.domain.money import money_to_json_number, quantize_money, sum_money
        from decimal import Decimal as _Decimal

        total_due = _Decimal(plan_record.total_due_cents or 0) / _Decimal("100")
        received = sum_money(
            a.amount_cents for a in allocations if a.status == AllocationStatus.CONFIRMED
        )
        remaining = quantize_money(total_due - received)
        return {
            "plan": self._plan_model_to_domain(plan_record).to_dict(),
            "allocations": [a.to_dict() for a in allocations],
            "total_due": money_to_json_number(total_due),
            "received_total": money_to_json_number(received),
            "remaining_balance": money_to_json_number(remaining),
            "fully_paid": remaining <= 0,
        }

    def _refresh_plan_status(
        self, plan_id: str, _tenant_id: str, allocations, commit: bool = True
    ) -> None:
        from app.domain.payment.models import AllocationStatus, PaymentPlanStatus

        confirmed = [a for a in allocations if a.status == AllocationStatus.CONFIRMED]
        if not confirmed:
            new_status = PaymentPlanStatus.PENDING
        elif len(confirmed) == len(allocations) and allocations:
            new_status = PaymentPlanStatus.PAID
        else:
            new_status = PaymentPlanStatus.PARTIALLY_PAID
        self._get_plan_repo().update(plan_id, commit=commit, status=new_status.value)

    def _financial_writeoff(
        self,
        tenant_id: str,
        order_codigo: str,
        method_value: str,
        amount,
        allocation_id: str,
        actor_id: str = "",
    ) -> Optional[Dict]:
        """Baixa financeira por componente via RegisterPaymentUseCase (idempotente)."""
        if not self._use_db:
            return None
        from app.application.financial.use_cases import RegisterPaymentUseCase
        from app.infrastructure.repositories.financial_repositories import (
            SQLAlchemyPaymentRepository,
            SQLAlchemyReceivableRepository,
            SQLAlchemyCashMovementRepository,
            SQLAlchemyFinancialLedgerRepository,
        )
        from app.infrastructure.repositories.order_repository import SQLAlchemyOrderRepository

        # A baixa só é permitida quando pedido, plano e recebível concordam.
        plan_record = self._get_plan_repo().get_by_order(order_codigo, tenant_id)
        if not plan_record:
            raise ValueError("Plano de pagamento não encontrado para o pedido")
        self._ensure_totals_aligned(order_codigo, tenant_id, plan_record)

        uc = RegisterPaymentUseCase(
            payment_repo=SQLAlchemyPaymentRepository(self._db, tenant_id),
            receivable_repo=SQLAlchemyReceivableRepository(self._db, tenant_id),
            cash_repo=SQLAlchemyCashMovementRepository(self._db, tenant_id),
            ledger_repo=SQLAlchemyFinancialLedgerRepository(self._db, tenant_id),
            order_repo=SQLAlchemyOrderRepository(self._db, tenant_id),
        )
        method_map = {
            "PIX": "PIX",
            "CASH": "CASH",
            "CARD": "CARD",
            "DINHEIRO": "CASH",
            "CREDITO": "CARD",
            "CREDITO_1X": "CARD",
            "CREDITO_2X": "CARD",
        }
        fin_method = method_map.get(str(method_value).upper(), "OTHER")
        # commit=False: a baixa participa da transação aberta pelo chamador.
        result = uc.execute(
            {
                "order_codigo": order_codigo,
                "amount": amount,
                "method": fin_method,
                "idempotency_key": f"allocation:{allocation_id}",
                "reference": f"allocation:{allocation_id}",
                "notes": f"Baixa do componente {allocation_id} ({actor_id})",
            },
            commit=False,
        )
        return result

    def settle_allocation(
        self,
        allocation_id: str,
        tenant_id: str,
        *,
        actor_id: str = "",
        settlement_reference: str = "",
    ) -> Optional[Dict]:
        """Confirma um componente CARD/CASH recebido pelo fluxo autorizado.

        PIX não é confirmado aqui (exige conferência administrativa do
        relatório PIX). A confirmação gera baixa financeira única.
        """
        from app.domain.payment.models import AllocationMethod, AllocationStatus
        from datetime import datetime as _dt

        if not self._use_db:
            return None
        # Transação única: baixa (pagamento + recebível + caixa + ledger +
        # pedido) e confirmação da alocação/plano são commitadas juntas.
        try:
            record = self._get_allocation_repo().get_by_id(allocation_id, for_update=True)
            if not record or record.tenant_id != tenant_id:
                self._db.rollback()
                return None
            allocation = self._alloc_model_to_domain(record)
            if allocation.method == AllocationMethod.PIX:
                self._db.rollback()
                raise ValueError("PIX deve ser confirmado pelo fluxo de conferência manual")
            if allocation.status == AllocationStatus.CONFIRMED:
                # Idempotente: devolve estado atual sem nova baixa.
                self._db.rollback()
                return self.get_plan_for_order(allocation.order_codigo, tenant_id)
            if allocation.status not in (
                AllocationStatus.PENDING_EXTERNAL_COLLECTION,
                AllocationStatus.PENDING_COLLECTION,
                AllocationStatus.PENDING,
                AllocationStatus.CREATED,
            ):
                self._db.rollback()
                raise ValueError("Componente não pode ser confirmado neste estado")

            self._financial_writeoff(
                tenant_id=tenant_id,
                order_codigo=allocation.order_codigo,
                method_value=allocation.method.value,
                amount=allocation.amount_cents,
                allocation_id=allocation.id,
                actor_id=actor_id,
            )
            self._get_allocation_repo().update(
                allocation_id,
                commit=False,
                status=AllocationStatus.CONFIRMED.value,
                received_at=_dt.utcnow(),
                received_by=actor_id,
                settlement_reference=settlement_reference,
            )
            plan_records = self._get_allocation_repo().list_by_plan(allocation.plan_id, tenant_id)
            allocations = [self._alloc_model_to_domain(r) for r in plan_records]
            self._refresh_plan_status(allocation.plan_id, tenant_id, allocations, commit=False)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise
        return self.get_plan_for_order(allocation.order_codigo, tenant_id)

    def _confirm_pix_allocation_for_report(
        self, tenant_id: str, report, payment_id: str, admin_id: str, reference: str = ""
    ):
        """Confirma a alocação PIX ligada ao service_payment e faz a baixa."""
        from app.domain.payment.models import AllocationMethod, AllocationStatus
        from datetime import datetime as _dt

        if not self._use_db:
            return None
        alloc_records = self._get_allocation_repo().list_by_order(report.order_codigo, tenant_id)
        target = None
        for rec in alloc_records:
            if rec.method == AllocationMethod.PIX.value and (
                rec.payment_id == payment_id or not rec.payment_id
            ):
                target = rec
                break
        if not target:
            return None
        if target.status == AllocationStatus.CONFIRMED.value:
            return self._alloc_model_to_domain(target)
        allocation = self._alloc_model_to_domain(target)
        self._financial_writeoff(
            tenant_id=tenant_id,
            order_codigo=allocation.order_codigo,
            method_value="PIX",
            amount=allocation.amount_cents,
            allocation_id=allocation.id,
            actor_id=admin_id,
        )
        self._get_allocation_repo().update(
            allocation.id,
            commit=False,
            status=AllocationStatus.CONFIRMED.value,
            received_at=_dt.utcnow(),
            received_by=admin_id,
            settlement_reference=reference,
            payment_id=payment_id,
        )
        plan_records = self._get_allocation_repo().list_by_plan(allocation.plan_id, tenant_id)
        allocations = [self._alloc_model_to_domain(r) for r in plan_records]
        self._refresh_plan_status(allocation.plan_id, tenant_id, allocations, commit=False)
        return allocation

    def get_order_total_paid(self, order_id: str, tenant_id: str):
        """Total pago do pedido em Decimal (pagamentos parciais somam exato)."""
        if self._use_db:
            return self._get_payment_repo().sum_confirmed_by_order(order_id, tenant_id)
        payments = self.get_payments_for_order(order_id, tenant_id)
        return sum_money(p.amount for p in payments if p.status == PaymentStatus.CONFIRMED)

    def get_payment_summary(self, tenant_id: str) -> Dict:
        """Get payment summary for dashboard."""
        if self._use_db:
            return self._get_payment_repo().summary_by_tenant(tenant_id)
        payments = [p for p in self._payments.values() if p.tenant_id == tenant_id]
        confirmed = [p for p in payments if p.status == PaymentStatus.CONFIRMED]
        pending = [p for p in payments if p.status == PaymentStatus.PENDING]
        # Agrega em Decimal; float só no dict de saída (contrato JSON).
        total_received = sum_money(p.amount for p in confirmed)
        total_pending = sum_money(p.amount for p in pending)
        by_method: Dict[str, Dict] = {}
        for p in confirmed:
            method = p.method_code or "UNKNOWN"
            if method not in by_method:
                by_method[method] = {"count": 0, "total": sum_money([])}
            by_method[method]["count"] += 1
            by_method[method]["total"] = sum_money([by_method[method]["total"], p.amount])
        for entry in by_method.values():
            entry["total"] = money_to_json_number(entry["total"])
        return {
            "total_received": money_to_json_number(total_received),
            "total_pending": money_to_json_number(total_pending),
            "total_payments": len(payments),
            "confirmed_count": len(confirmed),
            "pending_count": len(pending),
            "by_method": by_method,
        }


# Singleton
_payment_service: Optional[PaymentService] = None
_lock = threading.Lock()


def get_payment_service(db=None) -> PaymentService:
    """Cria o PaymentService com a sessão da requisição (isolada).

    A API injeta `db=Depends(get_db)`; não existe mais sessão global
    compartilhada entre requisições. Sem `db` (uso legado/testes), cria uma
    sessão própria e isolada a partir do SessionLocal.
    """
    if db is not None:
        return PaymentService(db=db)
    try:
        from app.infrastructure.database.connection import SessionLocal

        return PaymentService(db=SessionLocal())
    except Exception:
        logger.debug("payment.service_fallback", exc_info=True)
        return PaymentService()
