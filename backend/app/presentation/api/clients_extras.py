"""CRM completo — rotas de endereços, tags, VIP e preço por segmento (P1 §9).

Por que um prefixo próprio (`/crm`) e não `/clients/...`: o router de clientes
já registra `GET /clients/{codigo}`. Uma rota `GET /clients/tags` colidiria com
ela (o FastAPI casa na ordem de declaração) e o resultado dependeria da ordem
de import — bug silencioso e difícil de perceber. `/crm/*` elimina a ambiguidade.

Autorização
-----------
Leitura usa `customer.read`; escrita usa `customer.write`. A alteração de VIP
também exige `customer.write` — o requisito é "não permita que qualquer usuário
altere VIP sem permissão", e `customer.write` é a permissão de escrita de
cliente já existente no modelo. Criar uma permissão `customer.vip` dedicada
exigiria semear o RBAC global (roles/permissions são globais por design — ver
SEC-01B) e mudaria o quadro de permissões de TODAS as instalações para um
recurso novo; fica registrado como evolução (P3), não como omissão.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.domain.money import money_to_json_number
from app.domain.security.models import TenantContext
from app.infrastructure.database.dependencies import get_db
from app.infrastructure.repositories.client_repository import SQLAlchemyClientRepository
from app.infrastructure.repositories.crm_extras_repository import (
    SQLAlchemyClientAddressRepository,
    SQLAlchemyClientTagRepository,
    SQLAlchemyClientVipRepository,
    SQLAlchemySegmentPriceRepository,
)
from app.presentation.dependencies import require_permission
from app.presentation.schemas.money import NonNegativeMoney

router = APIRouter(prefix="/crm", tags=["CRM"])


# ── Schemas ─────────────────────────────────────────────


class AddressPayload(BaseModel):
    label: Optional[str] = Field(None, max_length=60)
    rua: str = Field(..., min_length=1)
    numero: str = Field(..., min_length=1)
    complemento: Optional[str] = None
    referencia: Optional[str] = None
    bairro: str = Field(..., min_length=1)
    cidade: Optional[str] = None
    uf: Optional[str] = Field(None, max_length=2)
    cep: Optional[str] = Field(None, max_length=9)
    lat: Optional[float] = None
    lng: Optional[float] = None
    is_primary: bool = False


class AddressUpdate(BaseModel):
    label: Optional[str] = Field(None, max_length=60)
    rua: Optional[str] = None
    numero: Optional[str] = None
    complemento: Optional[str] = None
    referencia: Optional[str] = None
    bairro: Optional[str] = None
    cidade: Optional[str] = None
    uf: Optional[str] = Field(None, max_length=2)
    cep: Optional[str] = Field(None, max_length=9)
    lat: Optional[float] = None
    lng: Optional[float] = None


class TagPayload(BaseModel):
    nome: str = Field(..., min_length=1, max_length=60)
    cor: Optional[str] = Field(None, max_length=9)


class TagUpdate(BaseModel):
    nome: Optional[str] = Field(None, min_length=1, max_length=60)
    cor: Optional[str] = Field(None, max_length=9)


class VipPayload(BaseModel):
    is_vip: bool
    note: Optional[str] = Field(None, max_length=500)


class SegmentPricePayload(BaseModel):
    product_codigo: str = Field(..., min_length=1)
    segmento: str = Field(..., min_length=1, max_length=30)
    preco: NonNegativeMoney


# ── Helpers ─────────────────────────────────────────────


def _client_pk(db: Session, ctx: TenantContext, codigo: str) -> int:
    """Resolve `codigo` (editável) para a PK numérica, dentro do tenant.

    404 quando não existe: confirmar a existência de um código de outra empresa
    com 403 vazaria a listagem de códigos entre tenants.
    """
    client = SQLAlchemyClientRepository(db, ctx.tenant_id).buscar_por_codigo(codigo)
    if client is None or client.id is None:
        raise HTTPException(status_code=404, detail="Cliente não encontrado.")
    return client.id


def _address_dict(model) -> dict:
    return {
        "id": model.id,
        "label": model.label,
        "rua": model.rua,
        "numero": model.numero,
        "complemento": model.complemento,
        "referencia": model.referencia,
        "bairro": model.bairro,
        "cidade": model.cidade,
        "uf": model.uf,
        "cep": model.cep,
        "lat": model.lat,
        "lng": model.lng,
        "is_primary": bool(model.is_primary),
        "ativo": bool(model.ativo),
    }


def _tag_dict(model) -> dict:
    return {
        "id": model.id,
        "nome": model.nome,
        "cor": model.cor,
        "arquivada": bool(model.arquivada),
    }


# ══ Endereços (§9.1) ════════════════════════════════════


@router.get("/clients/{codigo}/addresses")
def list_addresses(
    codigo: str,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.read")),
):
    client_pk = _client_pk(db, ctx, codigo)
    rows = SQLAlchemyClientAddressRepository(db, ctx.tenant_id).list_for_client(
        client_pk, include_inactive=include_inactive
    )
    return {"addresses": [_address_dict(r) for r in rows], "total": len(rows)}


@router.post("/clients/{codigo}/addresses", status_code=201)
def create_address(
    codigo: str,
    payload: AddressPayload,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    client_pk = _client_pk(db, ctx, codigo)
    repo = SQLAlchemyClientAddressRepository(db, ctx.tenant_id)
    data = payload.model_dump()
    is_primary = bool(data.pop("is_primary", False))
    model = repo.create(client_pk, data, is_primary=is_primary)
    return _address_dict(model)


@router.patch("/clients/{codigo}/addresses/{address_id}")
def update_address(
    codigo: str,
    address_id: int,
    payload: AddressUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    client_pk = _client_pk(db, ctx, codigo)
    repo = SQLAlchemyClientAddressRepository(db, ctx.tenant_id)
    existing = repo.find(address_id)
    # Confere o dono do endereço: um id válido de outro cliente do MESMO tenant
    # não pode ser editado por esta rota (evita troca de endereço entre
    # clientes por id adivinhado).
    if existing is None or existing.client_id != client_pk:
        raise HTTPException(status_code=404, detail="Endereço não encontrado.")
    model = repo.update(address_id, payload.model_dump(exclude_unset=True))
    if model is None:
        raise HTTPException(status_code=404, detail="Endereço não encontrado.")
    return _address_dict(model)


@router.delete("/clients/{codigo}/addresses/{address_id}")
def deactivate_address(
    codigo: str,
    address_id: int,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    """Desativa o endereço. Pedidos históricos mantêm o snapshot do que foi usado."""
    client_pk = _client_pk(db, ctx, codigo)
    repo = SQLAlchemyClientAddressRepository(db, ctx.tenant_id)
    existing = repo.find(address_id)
    if existing is None or existing.client_id != client_pk:
        raise HTTPException(status_code=404, detail="Endereço não encontrado.")
    repo.deactivate(address_id)
    return {"ok": True, "deactivated": address_id}


@router.post("/clients/{codigo}/addresses/{address_id}/primary")
def set_primary_address(
    codigo: str,
    address_id: int,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    client_pk = _client_pk(db, ctx, codigo)
    repo = SQLAlchemyClientAddressRepository(db, ctx.tenant_id)
    existing = repo.find(address_id)
    if existing is None or existing.client_id != client_pk:
        raise HTTPException(status_code=404, detail="Endereço não encontrado.")
    model = repo.set_primary(address_id)
    if model is None:
        raise HTTPException(status_code=400, detail="Endereço inativo não pode ser principal.")
    return _address_dict(model)


# ══ Tags (§9.2) ═════════════════════════════════════════


@router.get("/tags")
def list_tags(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.read")),
):
    rows = SQLAlchemyClientTagRepository(db, ctx.tenant_id).list_tags(include_archived)
    return {"tags": [_tag_dict(r) for r in rows], "total": len(rows)}


@router.post("/tags", status_code=201)
def create_tag(
    payload: TagPayload,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    repo = SQLAlchemyClientTagRepository(db, ctx.tenant_id)
    try:
        model = repo.create_tag(payload.nome, payload.cor)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _tag_dict(model)


@router.patch("/tags/{tag_id}")
def update_tag(
    tag_id: int,
    payload: TagUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    repo = SQLAlchemyClientTagRepository(db, ctx.tenant_id)
    try:
        model = repo.update_tag(tag_id, payload.nome, payload.cor)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if model is None:
        raise HTTPException(status_code=404, detail="Tag não encontrada.")
    return _tag_dict(model)


@router.post("/tags/{tag_id}/archive")
def archive_tag(
    tag_id: int,
    archived: bool = True,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    model = SQLAlchemyClientTagRepository(db, ctx.tenant_id).archive_tag(tag_id, archived)
    if model is None:
        raise HTTPException(status_code=404, detail="Tag não encontrada.")
    return _tag_dict(model)


@router.get("/tags/{tag_id}/clients")
def clients_by_tag(
    tag_id: int,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.read")),
):
    repo = SQLAlchemyClientTagRepository(db, ctx.tenant_id)
    tag = repo.find_tag(tag_id)
    if tag is None:
        raise HTTPException(status_code=404, detail="Tag não encontrada.")
    client_pks = repo.client_ids_by_tag(tag_id)
    if not client_pks:
        return {"tag": _tag_dict(tag), "clients": [], "total": 0}
    from app.infrastructure.repositories.client_model import ClientModel

    rows = (
        db.query(ClientModel)
        .filter(ClientModel.tenant_id == ctx.tenant_id, ClientModel.id.in_(client_pks))
        .order_by(ClientModel.nome.asc())
        .all()
    )
    return {
        "tag": _tag_dict(tag),
        "clients": [{"codigo": r.codigo, "nome": r.nome, "telefone": r.telefone} for r in rows],
        "total": len(rows),
    }


@router.get("/clients/{codigo}/tags")
def tags_of_client(
    codigo: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.read")),
):
    client_pk = _client_pk(db, ctx, codigo)
    rows = SQLAlchemyClientTagRepository(db, ctx.tenant_id).tags_for_client(client_pk)
    return {"tags": [_tag_dict(r) for r in rows], "total": len(rows)}


@router.put("/clients/{codigo}/tags/{tag_id}")
def assign_tag(
    codigo: str,
    tag_id: int,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    client_pk = _client_pk(db, ctx, codigo)
    ok = SQLAlchemyClientTagRepository(db, ctx.tenant_id).assign(client_pk, tag_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Tag não encontrada ou arquivada.")
    return {"ok": True}


@router.delete("/clients/{codigo}/tags/{tag_id}")
def unassign_tag(
    codigo: str,
    tag_id: int,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    client_pk = _client_pk(db, ctx, codigo)
    removed = SQLAlchemyClientTagRepository(db, ctx.tenant_id).unassign(client_pk, tag_id)
    if not removed:
        raise HTTPException(status_code=404, detail="O cliente não possui esta tag.")
    return {"ok": True}


# ══ VIP (§9.3) ══════════════════════════════════════════


@router.get("/clients/{codigo}/vip")
def get_vip(
    codigo: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.read")),
):
    from app.infrastructure.repositories.client_model import ClientModel

    client_pk = _client_pk(db, ctx, codigo)
    client = db.query(ClientModel).filter(ClientModel.id == client_pk, ClientModel.tenant_id == ctx.tenant_id).first()
    if client is None:
        raise HTTPException(status_code=404, detail="Cliente não encontrado.")
    history = SQLAlchemyClientVipRepository(db, ctx.tenant_id).history(client_pk)
    return {
        "codigo": codigo,
        "is_vip": bool(client.is_vip),
        "vip_since": client.vip_since.isoformat() if client.vip_since else None,
        "vip_note": client.vip_note,
        "history": [
            {
                "de_vip": bool(h.de_vip),
                "para_vip": bool(h.para_vip),
                "note": h.note,
                "actor_user_id": h.actor_user_id,
                "created_at": h.created_at.isoformat() if h.created_at else None,
            }
            for h in history
        ],
    }


@router.put("/clients/{codigo}/vip")
def set_vip(
    codigo: str,
    payload: VipPayload,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("customer.write")),
):
    client_pk = _client_pk(db, ctx, codigo)
    client = SQLAlchemyClientVipRepository(db, ctx.tenant_id).set_vip(
        client_pk, payload.is_vip, payload.note, actor_user_id=ctx.user_id
    )
    if client is None:
        raise HTTPException(status_code=404, detail="Cliente não encontrado.")
    return {
        "codigo": codigo,
        "is_vip": bool(client.is_vip),
        "vip_since": client.vip_since.isoformat() if client.vip_since else None,
        "vip_note": client.vip_note,
    }


# ══ Preço por segmento (§9.4) ═══════════════════════════


@router.get("/segment-prices")
def list_segment_prices(
    product_codigo: Optional[str] = None,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("product.read")),
):
    repo = SQLAlchemySegmentPriceRepository(db, ctx.tenant_id)
    rows = repo.list_prices(product_codigo)
    return {
        "prices": [
            {
                "product_codigo": r.product_codigo,
                "segmento": r.segmento,
                "preco": money_to_json_number(r.preco),
            }
            for r in rows
        ],
        "total": len(rows),
        "by_segment": repo.count_by_segment(),
    }


@router.put("/segment-prices")
def upsert_segment_price(
    payload: SegmentPricePayload,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("product.write")),
):
    repo = SQLAlchemySegmentPriceRepository(db, ctx.tenant_id)
    try:
        row = repo.upsert(payload.product_codigo, payload.segmento, payload.preco)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"product_codigo": row.product_codigo, "segmento": row.segmento, "preco": money_to_json_number(row.preco)}


@router.delete("/segment-prices/{product_codigo}/{segmento}")
def delete_segment_price(
    product_codigo: str,
    segmento: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_permission("product.write")),
):
    removed = SQLAlchemySegmentPriceRepository(db, ctx.tenant_id).delete(product_codigo, segmento)
    if not removed:
        raise HTTPException(status_code=404, detail="Preço por segmento não encontrado.")
    return {"ok": True}
