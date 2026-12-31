"""
Payment Service Persistence Repository — SQLAlchemy implementation.

Replaces in-memory PaymentService storage with database persistence.
Single source of truth for payment methods, PIX config, and payments.
"""

from typing import Optional, List, Dict
from datetime import datetime
from sqlalchemy.orm import Session

from app.domain.money import money_to_json_number, quantize_money, sum_money
from app.infrastructure.repositories.payment_model import (
    PaymentMethodRecord,
    PixConfigRecord,
    PaymentServiceRecord,
    PixWebhookEventRecord,
    PaymentReportRecord,
    PaymentPlanRecord,
    PaymentAllocationRecord,
)


def _legacy_float_columns(kwargs: dict, fields: tuple) -> dict:
    """Colunas Float legadas (fee/discount/amount): Decimal só vira float
    na escrita; a leitura volta por rate()/money() no domínio. Trocar a
    coluna para Numeric é passo seguinte documentado, não migration aqui.
    """
    kwargs = dict(kwargs)
    for field in fields:
        if kwargs.get(field) is not None:
            kwargs[field] = float(kwargs[field])
    return kwargs


class SQLAlchemyPaymentMethodRepository:
    """Repository for payment methods — replaces in-memory _methods dict."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, method_id: str) -> Optional[PaymentMethodRecord]:
        return self.db.query(PaymentMethodRecord).filter(PaymentMethodRecord.id == method_id).first()

    def get_by_tenant_and_code(self, tenant_id: str, code: str) -> Optional[PaymentMethodRecord]:
        return (
            self.db.query(PaymentMethodRecord)
            .filter(
                PaymentMethodRecord.tenant_id == tenant_id,
                PaymentMethodRecord.code == code,
            )
            .first()
        )

    def list_by_tenant(self, tenant_id: str, enabled_only: bool = False) -> List[PaymentMethodRecord]:
        q = self.db.query(PaymentMethodRecord).filter(PaymentMethodRecord.tenant_id == tenant_id)
        if enabled_only:
            q = q.filter(PaymentMethodRecord.enabled == True)
        return q.order_by(PaymentMethodRecord.display_order).all()

    def create(self, **kwargs) -> PaymentMethodRecord:
        import uuid as _uuid

        kwargs = _legacy_float_columns(kwargs, ("fee_value", "discount_value"))
        if "id" not in kwargs or not kwargs["id"]:
            kwargs["id"] = str(_uuid.uuid4())
        model = PaymentMethodRecord(**kwargs)
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def update(self, method_id: str, **kwargs) -> Optional[PaymentMethodRecord]:
        kwargs = _legacy_float_columns(kwargs, ("fee_value", "discount_value"))
        model = self.get_by_id(method_id)
        if not model:
            return None
        for key, value in kwargs.items():
            if hasattr(model, key):
                setattr(model, key, value)
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return model

    def delete(self, method_id: str) -> bool:
        model = self.get_by_id(method_id)
        if not model:
            return False
        self.db.delete(model)
        self.db.commit()
        return True


class SQLAlchemyPixConfigRepository:
    """Repository for PIX configs — replaces in-memory _pix_configs dict."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, config_id: str) -> Optional[PixConfigRecord]:
        return self.db.query(PixConfigRecord).filter(PixConfigRecord.id == config_id).first()

    def get_active_by_tenant(self, tenant_id: str) -> Optional[PixConfigRecord]:
        return (
            self.db.query(PixConfigRecord)
            .filter(
                PixConfigRecord.tenant_id == tenant_id,
                PixConfigRecord.active == True,
            )
            .first()
        )

    def list_by_tenant(self, tenant_id: str) -> List[PixConfigRecord]:
        return self.db.query(PixConfigRecord).filter(PixConfigRecord.tenant_id == tenant_id).all()

    def create(self, **kwargs) -> PixConfigRecord:
        import uuid as _uuid

        if "id" not in kwargs or not kwargs["id"]:
            kwargs["id"] = str(_uuid.uuid4())
        model = PixConfigRecord(**kwargs)
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def update(self, config_id: str, **kwargs) -> Optional[PixConfigRecord]:
        model = self.get_by_id(config_id)
        if not model:
            return None
        for key, value in kwargs.items():
            if hasattr(model, key):
                setattr(model, key, value)
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return model

    def delete(self, config_id: str) -> bool:
        model = self.get_by_id(config_id)
        if not model:
            return False
        self.db.delete(model)
        self.db.commit()
        return True


class SQLAlchemyServicePaymentRepository:
    """Repository for payments — replaces in-memory _payments dict."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, payment_id: str) -> Optional[PaymentServiceRecord]:
        return self.db.query(PaymentServiceRecord).filter(PaymentServiceRecord.id == payment_id).first()

    def list_by_tenant(
        self, tenant_id: str, status: Optional[str] = None, limit: int = 50
    ) -> List[PaymentServiceRecord]:
        q = self.db.query(PaymentServiceRecord).filter(PaymentServiceRecord.tenant_id == tenant_id)
        if status:
            q = q.filter(PaymentServiceRecord.status == status)
        return q.order_by(PaymentServiceRecord.created_at.desc()).limit(limit).all()

    def list_by_order(self, order_id: str, tenant_id: str) -> List[PaymentServiceRecord]:
        return (
            self.db.query(PaymentServiceRecord)
            .filter(
                PaymentServiceRecord.order_id == order_id,
                PaymentServiceRecord.tenant_id == tenant_id,
            )
            .all()
        )

    def find_by_external_id(self, external_id: str) -> Optional[PaymentServiceRecord]:
        """Tenant-agnostic lookup by PSP external id (webhook confirmation)."""
        return self.db.query(PaymentServiceRecord).filter(PaymentServiceRecord.external_id == external_id).first()

    def find_by_copy_paste(self, txid: str) -> Optional[PaymentServiceRecord]:
        """Tenant-agnostic lookup by txid embedded in the BR Code copy-paste.

        Fallback for payments created before the external_id convention.
        """
        return self.db.query(PaymentServiceRecord).filter(PaymentServiceRecord.pix_copy_paste.like(f"%{txid}%")).first()

    def create(self, commit: bool = True, **kwargs) -> PaymentServiceRecord:
        import uuid as _uuid

        kwargs = _legacy_float_columns(kwargs, ("amount",))
        if "id" not in kwargs or not kwargs["id"]:
            kwargs["id"] = str(_uuid.uuid4())
        model = PaymentServiceRecord(**kwargs)
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return model

    def update(self, payment_id: str, commit: bool = True, **kwargs) -> Optional[PaymentServiceRecord]:
        kwargs = _legacy_float_columns(kwargs, ("amount",))
        model = self.get_by_id(payment_id)
        if not model:
            return None
        for key, value in kwargs.items():
            if hasattr(model, key):
                setattr(model, key, value)
        model.updated_at = datetime.utcnow()
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return model

    def sum_confirmed_by_order(self, order_id: str, tenant_id: str):
        from sqlalchemy import func

        result = (
            self.db.query(func.sum(PaymentServiceRecord.amount))
            .filter(
                PaymentServiceRecord.order_id == order_id,
                PaymentServiceRecord.tenant_id == tenant_id,
                PaymentServiceRecord.status == "CONFIRMED",
            )
            .scalar()
        )
        # SUM sobre coluna Float legada: quantiza em centavos na leitura.
        return quantize_money(result or 0)

    def summary_by_tenant(self, tenant_id: str) -> Dict:
        all_payments = self.db.query(PaymentServiceRecord).filter(PaymentServiceRecord.tenant_id == tenant_id).all()

        confirmed = [p for p in all_payments if p.status == "CONFIRMED"]
        pending = [p for p in all_payments if p.status == "PENDING"]

        total_received = sum_money(p.amount or 0 for p in confirmed)
        total_pending = sum_money(p.amount or 0 for p in pending)

        by_method: Dict[str, Dict] = {}
        for p in confirmed:
            method = p.method_code or "UNKNOWN"
            if method not in by_method:
                by_method[method] = {"count": 0, "total": sum_money([])}
            by_method[method]["count"] += 1
            by_method[method]["total"] = sum_money([by_method[method]["total"], p.amount or 0])
        for entry in by_method.values():
            entry["total"] = money_to_json_number(entry["total"])

        return {
            "total_received": money_to_json_number(total_received),
            "total_pending": money_to_json_number(total_pending),
            "total_payments": len(all_payments),
            "confirmed_count": len(confirmed),
            "pending_count": len(pending),
            "by_method": by_method,
        }


class SQLAlchemyPaymentReportRepository:
    """Repository for payment reports (manual PIX declarations)."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, report_id: str) -> Optional[PaymentReportRecord]:
        return self.db.query(PaymentReportRecord).filter(PaymentReportRecord.id == report_id).first()

    def list_by_tenant(
        self, tenant_id: str, status: Optional[str] = None, limit: int = 50
    ) -> List[PaymentReportRecord]:
        q = self.db.query(PaymentReportRecord).filter(PaymentReportRecord.tenant_id == tenant_id)
        if status:
            q = q.filter(PaymentReportRecord.review_status == status)
        return q.order_by(PaymentReportRecord.submitted_at.desc()).limit(limit).all()

    def list_by_payment(self, payment_id: str, tenant_id: str) -> List[PaymentReportRecord]:
        return (
            self.db.query(PaymentReportRecord)
            .filter(
                PaymentReportRecord.payment_id == payment_id,
                PaymentReportRecord.tenant_id == tenant_id,
            )
            .order_by(PaymentReportRecord.submitted_at.desc())
            .all()
        )

    def create(self, commit: bool = True, **kwargs) -> PaymentReportRecord:
        import uuid as _uuid
        if "id" not in kwargs or not kwargs["id"]:
            kwargs["id"] = str(_uuid.uuid4())
        # Convert Decimal to float for legacy float columns
        if "declared_amount" in kwargs and kwargs["declared_amount"] is not None:
            kwargs["declared_amount"] = float(kwargs["declared_amount"])
        if "verified_amount" in kwargs and kwargs["verified_amount"] is not None:
            kwargs["verified_amount"] = float(kwargs["verified_amount"])
        if kwargs.get("verified_reference") in (None, ""):
            kwargs["verified_reference"] = None
        model = PaymentReportRecord(**kwargs)
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return model

    def update(self, report_id: str, commit: bool = True, **kwargs) -> Optional[PaymentReportRecord]:
        model = self.get_by_id(report_id)
        if not model:
            return None
        if "declared_amount" in kwargs and kwargs["declared_amount"] is not None:
            kwargs["declared_amount"] = float(kwargs["declared_amount"])
        if "verified_amount" in kwargs and kwargs["verified_amount"] is not None:
            kwargs["verified_amount"] = float(kwargs["verified_amount"])
        for key, value in kwargs.items():
            if hasattr(model, key):
                setattr(model, key, value)
        model.updated_at = datetime.utcnow()
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(model)
        return model

    def exists_verified_reference(self, reference: str, tenant_id: str, exclude_report_id: Optional[str] = None) -> bool:
        if not reference:
            return False
        q = self.db.query(PaymentReportRecord).filter(
            PaymentReportRecord.verified_reference == reference,
            PaymentReportRecord.tenant_id == tenant_id,
        )
        if exclude_report_id:
            q = q.filter(PaymentReportRecord.id != exclude_report_id)
        return q.first() is not None


class SQLAlchemyPixWebhookEventRepository:
    """Inbox idempotente de webhooks PIX."""

    def __init__(self, db: Session):
        self.db = db

    def exists(self, event_id: str) -> bool:
        return (
            self.db.query(PixWebhookEventRecord.id)
            .filter(PixWebhookEventRecord.event_id == event_id)
            .first()
            is not None
        )

    def insert_once(
        self,
        event_id: str,
        txid: str,
        payment_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        payload_hash: str = "",
        outcome: str = "PROCESSED",
    ) -> bool:
        """Insere o evento; retorna False se o event_id já existir."""
        from sqlalchemy.exc import IntegrityError

        record = PixWebhookEventRecord(
            event_id=event_id,
            txid=txid,
            payment_id=payment_id,
            tenant_id=tenant_id,
            payload_hash=payload_hash,
            outcome=outcome,
        )
        self.db.add(record)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            return False
        return True


class SQLAlchemyPaymentPlanRepository:
    """Repositório de planos de pagamento (domínio payment)."""

    def __init__(self, db: Session):
        self.db = db

    def _to_record(self, plan):
        from app.domain.money import quantize_money
        import uuid as _uuid

        return PaymentPlanRecord(
            id=plan.id or str(_uuid.uuid4()),
            tenant_id=plan.tenant_id,
            order_codigo=plan.order_codigo,
            pricing_plan=plan.pricing_plan,
            installment_count=int(plan.installment_count or 1),
            base_total_cents=int((quantize_money(plan.base_total_cents) * 100).to_integral_value()),
            total_due_cents=int((quantize_money(plan.total_due_cents) * 100).to_integral_value()),
            currency=plan.currency or "BRL",
            pricing_snapshot=plan.pricing_snapshot or "",
            status=plan.status.value if hasattr(plan.status, "value") else str(plan.status),
        )

    def create(self, plan, commit: bool = True):
        record = self._to_record(plan)
        self.db.add(record)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(record)
        return record

    def get_by_id(self, plan_id: str):
        return self.db.query(PaymentPlanRecord).filter(PaymentPlanRecord.id == plan_id).first()

    def get_by_order(self, order_codigo: str, tenant_id: str):
        return (
            self.db.query(PaymentPlanRecord)
            .filter(
                PaymentPlanRecord.order_codigo == order_codigo,
                PaymentPlanRecord.tenant_id == tenant_id,
            )
            .first()
        )

    def update(self, plan_id: str, commit: bool = True, **kwargs):
        record = self.get_by_id(plan_id)
        if not record:
            return None
        for key, value in kwargs.items():
            if hasattr(record, key):
                setattr(record, key, value)
        record.updated_at = datetime.utcnow()
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(record)
        return record


class SQLAlchemyPaymentAllocationRepository:
    """Repositório de alocações (componentes) de pagamento."""

    def __init__(self, db: Session):
        self.db = db

    def _to_record(self, alloc):
        from app.domain.money import quantize_money
        import uuid as _uuid

        return PaymentAllocationRecord(
            id=alloc.id or str(_uuid.uuid4()),
            tenant_id=alloc.tenant_id,
            plan_id=alloc.plan_id,
            order_codigo=alloc.order_codigo,
            method=alloc.method.value if hasattr(alloc.method, "value") else str(alloc.method),
            amount_cents=int((quantize_money(alloc.amount_cents) * 100).to_integral_value()),
            installments=int(alloc.installments or 1),
            status=alloc.status.value if hasattr(alloc.status, "value") else str(alloc.status),
            payment_id=alloc.payment_id or "",
            received_by=alloc.received_by or "",
            settlement_reference=alloc.settlement_reference or "",
        )

    def create(self, alloc, commit: bool = True):
        record = self._to_record(alloc)
        self.db.add(record)
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(record)
        return record

    def get_by_id(self, allocation_id: str, for_update: bool = False):
        q = self.db.query(PaymentAllocationRecord).filter(PaymentAllocationRecord.id == allocation_id)
        if for_update:
            q = q.with_for_update()
        return q.first()

    def list_by_plan(self, plan_id: str, tenant_id: str):
        return (
            self.db.query(PaymentAllocationRecord)
            .filter(
                PaymentAllocationRecord.plan_id == plan_id,
                PaymentAllocationRecord.tenant_id == tenant_id,
            )
            .order_by(PaymentAllocationRecord.created_at.asc())
            .all()
        )

    def list_by_order(self, order_codigo: str, tenant_id: str):
        return (
            self.db.query(PaymentAllocationRecord)
            .filter(
                PaymentAllocationRecord.order_codigo == order_codigo,
                PaymentAllocationRecord.tenant_id == tenant_id,
            )
            .order_by(PaymentAllocationRecord.created_at.asc())
            .all()
        )

    def update(self, allocation_id: str, commit: bool = True, **kwargs):
        record = self.get_by_id(allocation_id)
        if not record:
            return None
        for key, value in kwargs.items():
            if hasattr(record, key):
                setattr(record, key, value)
        record.updated_at = datetime.utcnow()
        if commit:
            self.db.commit()
        else:
            self.db.flush()
        self.db.refresh(record)
        return record
