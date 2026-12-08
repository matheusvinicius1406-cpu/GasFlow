"""Retenção de conversas do WhatsApp + leitura do estado de backup.

Cobrem a regra que não pode falhar: conversa com valor comercial nunca é
descartada, e o que é descartado pode ser restaurado.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.application.whatsapp.retention_service import WhatsAppRetentionService
from app.domain.whatsapp.retention import (
    DISPOSABLE,
    KEEP,
    PROTECTED,
    RetentionPolicy,
    classify,
)
from app.infrastructure.database.base import Base
from app.infrastructure.repositories.whatsapp_model import (
    WhatsAppConversationModel,
    WhatsAppMessageModel,
)

TENANT = "tenant-test"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    session = Session(bind=engine)
    try:
        yield session
    finally:
        session.close()


def _conversation(db: Session, *, status="CLOSED", days_old=30, **kwargs) -> WhatsAppConversationModel:
    conv = WhatsAppConversationModel(
        tenant_id=TENANT,
        account_id=kwargs.pop("account_id", "primary"),
        phone_number=kwargs.pop("phone_number", "5511999990000"),
        status=status,
        client_codigo=kwargs.pop("client_codigo", None),
        draft_json=kwargs.pop("draft_json", None),
        last_message=kwargs.pop("last_message", "ok"),
        last_message_at=datetime.utcnow() - timedelta(days=days_old),
    )
    db.add(conv)
    db.commit()
    return conv


# ── política ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "kwargs, expected",
    [
        ({"status": "CLOSED", "has_client": True}, PROTECTED),
        ({"status": "CLOSED", "draft_json": "{}"}, PROTECTED),
        ({"status": "HUMAN_PENDING"}, PROTECTED),
        ({"status": "CLOSED", "last_message": "quero fazer uma reclamação"}, PROTECTED),
        ({"status": "CLOSED", "last_message": "me manda o comprovante do pix"}, PROTECTED),
        ({"status": "CLOSED"}, DISPOSABLE),
        ({"status": "ORDER_CREATED"}, DISPOSABLE),
        ({"status": "CLOSED", "last_message_at": datetime.utcnow()}, KEEP),
        ({"status": "CLOSED", "last_message_at": None}, KEEP),
        ({"status": "WEIRD"}, KEEP),
    ],
)
def test_classify(kwargs, expected):
    params = {
        "status": "CLOSED",
        "last_message_at": datetime.utcnow() - timedelta(days=30),
        "last_message": "oi",
        "has_client": False,
        "draft_json": None,
        "policy": RetentionPolicy(days=7),
    }
    params.update(kwargs)
    assert classify(**params).classification == expected


def test_policy_rejects_invalid_days():
    with pytest.raises(ValueError):
        RetentionPolicy(days=0)


# ── serviço ──────────────────────────────────────────────


def test_preview_does_not_write(db):
    old = _conversation(db)
    _conversation(db, phone_number="5511988887777", client_codigo="CLI-1")
    db.add(WhatsAppMessageModel(conversation_id=old.id, direction="INCOMING", sender="customer", content="oi"))
    db.commit()

    service = WhatsAppRetentionService(db, TENANT, RetentionPolicy(days=7))
    report = service.preview()

    assert report["counts"]["disposable"] == 1
    assert report["counts"]["protected"] == 1
    assert report["counts"]["messages_disposable"] == 1
    assert report["disposable"][0]["phone_masked"].startswith("****")
    assert db.query(WhatsAppMessageModel).count() == 1


def test_apply_requires_confirmation(db):
    _conversation(db)
    service = WhatsAppRetentionService(db, TENANT, RetentionPolicy(days=7))
    with pytest.raises(ValueError):
        service.apply(confirm="", actor_id="admin")


def test_apply_archives_and_restores(db):
    old = _conversation(db)
    db.add(WhatsAppMessageModel(conversation_id=old.id, direction="INCOMING", sender="customer", content="oi"))
    db.commit()

    service = WhatsAppRetentionService(db, TENANT, RetentionPolicy(days=7))
    result = service.apply(confirm="PRUNE", actor_id="admin")

    assert result["status"] == "applied"
    assert result["archived"] == 1
    assert result["deleted"] == 1
    assert db.query(WhatsAppMessageModel).count() == 0
    db.refresh(old)
    assert old.retention_purged_at is not None

    restored = service.restore(batch_id=result["batch_id"], actor_id="admin")
    assert restored["restored"] == 1
    assert db.query(WhatsAppMessageModel).count() == 1


def test_apply_ignores_protected_ids(db):
    _conversation(db, phone_number="5511977776666", client_codigo="CLI-2")
    service = WhatsAppRetentionService(db, TENANT, RetentionPolicy(days=7))
    result = service.apply(confirm="PRUNE", actor_id="admin")
    assert result["status"] == "nothing_to_do"
    assert db.query(WhatsAppConversationModel).count() == 1


# ── estado publicado pelo orquestrador ──────────────────


def test_backup_status_never_invents_state(monkeypatch, tmp_path):
    from app.presentation.api import backup_ops

    monkeypatch.setattr(backup_ops, "STATUS_DIR", tmp_path)
    payload = backup_ops.backup_status(_ctx=None)
    assert payload["available"] is False
    assert "não publicado" in payload["reason"]

    (tmp_path / "status.json").write_text(
        json.dumps({"status": "partial", "local": {"status": "ok"}}), encoding="utf-8"
    )
    payload = backup_ops.backup_status(_ctx=None)
    assert payload["available"] is True
    assert payload["status"]["status"] == "partial"


def test_backup_history_reads_jsonl(monkeypatch, tmp_path):
    from app.presentation.api import backup_ops

    monkeypatch.setattr(backup_ops, "STATUS_DIR", tmp_path)
    (tmp_path / "runs.jsonl").write_text('{"status": "complete"}\n{"status": "partial"}\n', encoding="utf-8")
    payload = backup_ops.backup_history(limit=10, _ctx=None)
    assert payload["count"] == 2
    assert payload["runs"][0]["status"] == "partial"  # mais recente primeiro
