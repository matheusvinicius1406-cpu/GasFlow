"""Atendimento público do site institucional (Sprint 2.1).

- ``GET /public/contact/info`` — canais públicos (link de WhatsApp
  configurável por env; vazio = não exibe botão, nunca inventa número) e
  versão do Aviso de Privacidade.
- ``POST /public/contact`` — formulário de contato com consentimento LGPD,
  honeypot, rate limit por IP/e-mail; persiste em `site_leads` (mesma tabela
  de `POST /leads`, sem migração) e registra a ciência versionada do Aviso em
  `auth_audit_log` (`action="LGPD_PRIVACY_NOTICE_ACK"`, sem PII).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.client_ip import client_ip
from app.core.config import settings
from app.core.whatsapp_limits import get_whatsapp_limit_store
from app.domain.client.entity import normalize_phone
from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.auth_model import AuthAuditModel
from app.infrastructure.repositories.lead_model import LeadModel

router = APIRouter(prefix="/public/contact", tags=["Public Contact"])

PRIVACY_NOTICE_VERSION = "1.0"
CONTACT_CHANNEL = "public_contact"
CONTACT_SOURCE = "site_atendimento"

CONTACT_EMAIL_LIMIT = 3  # mensagens por e-mail / hora
CONTACT_IP_LIMIT = 10  # mensagens por IP / hora
CONTACT_WINDOW_S = 3600

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class PublicContactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=40)
    message: str = Field(..., min_length=5, max_length=2000)
    lgpd_consent: bool = Field(..., alias="lgpdConsent")
    website: str = Field(default="", max_length=64)  # honeypot — deve ficar vazio


class PublicContactResponse(BaseModel):
    success: bool
    message: str


class PublicContactInfoResponse(BaseModel):
    whatsapp_url: Optional[str] = None
    privacy_notice_version: str


def _configured_whatsapp_url() -> Optional[str]:
    """Link https configurado por env; nunca inventa número."""
    raw = (settings.public_contact_whatsapp_url or "").strip()
    if not raw:
        return None
    if not raw.lower().startswith("https://") or len(raw) > 500:
        return None
    return raw


@router.get("/info", response_model=PublicContactInfoResponse)
def public_contact_info() -> PublicContactInfoResponse:
    return PublicContactInfoResponse(
        whatsapp_url=_configured_whatsapp_url(),
        privacy_notice_version=PRIVACY_NOTICE_VERSION,
    )


@router.post("", response_model=PublicContactResponse, status_code=201)
def create_public_contact(
    body: PublicContactRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PublicContactResponse:
    """Registra mensagem de atendimento com ciência LGPD auditável."""
    if body.website:
        raise HTTPException(status_code=400, detail="Requisição inválida.")

    if not body.lgpd_consent:
        raise HTTPException(
            status_code=422,
            detail="É necessário declarar ciência do Aviso de Privacidade.",
        )

    email = body.email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="E-mail inválido.")

    ip = client_ip(request)
    store = get_whatsapp_limit_store()
    allowed, _ = store.allow(
        f"public_contact:email:{email}",
        CONTACT_EMAIL_LIMIT,
        CONTACT_WINDOW_S,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Muitas mensagens com este e-mail. Tente novamente mais tarde.",
        )
    allowed, _ = store.allow(
        f"public_contact:ip:{ip}",
        CONTACT_IP_LIMIT,
        CONTACT_WINDOW_S,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Muitas mensagens deste endereço. Tente novamente mais tarde.",
        )

    phone_raw = (body.phone or "").strip()
    phone = normalize_phone(phone_raw) if phone_raw else None
    lead_id = str(uuid.uuid4())
    now = datetime.utcnow()

    try:
        db.add(
            LeadModel(
                id=lead_id,
                type="CONTACT",
                email=email,
                name=body.name.strip(),
                phone=phone or None,
                message=body.message.strip(),
                source=CONTACT_SOURCE,
                created_at=now,
            )
        )
        # Prova de ciência do Aviso (art. 9º LGPD), versionada e sem PII.
        db.add(
            AuthAuditModel(
                id=str(uuid.uuid4()),
                actor_id="",
                actor_type="CUSTOMER",
                tenant_id="default",
                action="LGPD_PRIVACY_NOTICE_ACK",
                resource="site_lead",
                resource_id=lead_id,
                result="SUCCESS",
                timestamp=now,
                ip_address=(ip or "")[:50],
                user_agent=(request.headers.get("user-agent") or "")[:500],
                platform="web",
                details={
                    "notice_version": PRIVACY_NOTICE_VERSION,
                    "channel": CONTACT_CHANNEL,
                },
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Não foi possível registrar a mensagem. Tente novamente.",
        ) from None

    return PublicContactResponse(
        success=True,
        message="Mensagem registrada. Em breve entraremos em contato.",
    )
