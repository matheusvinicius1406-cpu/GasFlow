"""Repositórios das extensões do CRM (P1 §9).

Todos os métodos recebem/preservam `tenant_id`. Não existe consulta global aqui:
um erro de escopo nesta camada vira vazamento entre empresas, e é justamente o
que a auditoria apontou como risco no módulo de WhatsApp. O padrão adotado é o
mesmo do resto do projeto: o repositório nasce amarrado a um tenant.

`client_id` é a PK numérica de `clients` (não o `codigo`, que é editável).
Os pontos de entrada HTTP recebem `codigo` e resolvem para a PK antes de chamar
estes métodos — ver `clients_extras.py`.
"""

from datetime import datetime
from typing import List, Optional, Sequence

from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.domain.money import non_negative_money

from app.infrastructure.repositories.client_model import (
    ClientAddressModel,
    ClientModel,
    ClientTagLinkModel,
    ClientTagModel,
    ClientVipHistoryModel,
    ProductSegmentPriceModel,
)


def normalize_tag_name(nome: str) -> str:
    """Normaliza o nome da tag para a unicidade por tenant.

    Minúsculas + espaços colapsados. Assim "VIP", "vip" e "  Vip " são a mesma
    tag dentro da empresa, enquanto o nome de exibição original é preservado.
    """
    return " ".join((nome or "").strip().lower().split())


class SQLAlchemyClientAddressRepository:
    """Endereços do cliente (um principal + N alternativos)."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def list_for_client(self, client_id: int, include_inactive: bool = False) -> List[ClientAddressModel]:
        query = self.db.query(ClientAddressModel).filter(
            ClientAddressModel.tenant_id == self.tenant_id,
            ClientAddressModel.client_id == client_id,
        )
        if not include_inactive:
            query = query.filter(ClientAddressModel.ativo.is_(True))
        return query.order_by(ClientAddressModel.is_primary.desc(), ClientAddressModel.id.asc()).all()

    def find(self, address_id: int) -> Optional[ClientAddressModel]:
        return (
            self.db.query(ClientAddressModel)
            .filter(
                ClientAddressModel.id == address_id,
                ClientAddressModel.tenant_id == self.tenant_id,
            )
            .first()
        )

    def primary_for_client(self, client_id: int) -> Optional[ClientAddressModel]:
        return (
            self.db.query(ClientAddressModel)
            .filter(
                ClientAddressModel.tenant_id == self.tenant_id,
                ClientAddressModel.client_id == client_id,
                ClientAddressModel.is_primary.is_(True),
                ClientAddressModel.ativo.is_(True),
            )
            .first()
        )

    def create(self, client_id: int, data: dict, is_primary: bool = False) -> ClientAddressModel:
        # Só um principal por cliente: marcar outro rebaixa o anterior.
        if is_primary:
            self._clear_primary(client_id)
        elif not self.primary_for_client(client_id):
            # Primeiro endereço do cliente vira principal automaticamente.
            is_primary = True

        model = ClientAddressModel(
            tenant_id=self.tenant_id,
            client_id=client_id,
            label=data.get("label"),
            rua=data["rua"],
            numero=data["numero"],
            complemento=data.get("complemento"),
            referencia=data.get("referencia"),
            bairro=data["bairro"],
            cidade=data.get("cidade"),
            uf=data.get("uf"),
            cep=data.get("cep"),
            lat=data.get("lat"),
            lng=data.get("lng"),
            is_primary=is_primary,
            ativo=True,
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def update(self, address_id: int, data: dict) -> Optional[ClientAddressModel]:
        model = self.find(address_id)
        if model is None:
            return None
        for field in (
            "label",
            "rua",
            "numero",
            "complemento",
            "referencia",
            "bairro",
            "cidade",
            "uf",
            "cep",
            "lat",
            "lng",
        ):
            if field in data and data[field] is not None:
                setattr(model, field, data[field])
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return model

    def deactivate(self, address_id: int) -> bool:
        """Desativa (não apaga): pedidos antigos referenciam o endereço em snapshot."""
        model = self.find(address_id)
        if model is None:
            return False
        if model.is_primary:
            # O principal não pode simplesmente sumir: promove o próximo ativo.
            model.ativo = False
            model.is_primary = False
            self.db.flush()
            successor = (
                self.db.query(ClientAddressModel)
                .filter(
                    ClientAddressModel.tenant_id == self.tenant_id,
                    ClientAddressModel.client_id == model.client_id,
                    ClientAddressModel.ativo.is_(True),
                )
                .order_by(ClientAddressModel.id.asc())
                .first()
            )
            if successor is not None:
                successor.is_primary = True
        else:
            model.ativo = False
        model.updated_at = datetime.utcnow()
        self.db.commit()
        return True

    def set_primary(self, address_id: int) -> Optional[ClientAddressModel]:
        model = self.find(address_id)
        if model is None or not model.ativo:
            return None
        self._clear_primary(model.client_id)
        model.is_primary = True
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return model

    def _clear_primary(self, client_id: int) -> None:
        self.db.query(ClientAddressModel).filter(
            ClientAddressModel.tenant_id == self.tenant_id,
            ClientAddressModel.client_id == client_id,
            ClientAddressModel.is_primary.is_(True),
        ).update({ClientAddressModel.is_primary: False}, synchronize_session=False)


class SQLAlchemyClientTagRepository:
    """Tags manuais (N:N), isoladas por tenant."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def list_tags(self, include_archived: bool = False) -> List[ClientTagModel]:
        query = self.db.query(ClientTagModel).filter(ClientTagModel.tenant_id == self.tenant_id)
        if not include_archived:
            query = query.filter(ClientTagModel.arquivada.is_(False))
        return query.order_by(ClientTagModel.nome.asc()).all()

    def find_tag(self, tag_id: int, include_archived: bool = True) -> Optional[ClientTagModel]:
        query = self.db.query(ClientTagModel).filter(
            ClientTagModel.id == tag_id, ClientTagModel.tenant_id == self.tenant_id
        )
        if not include_archived:
            query = query.filter(ClientTagModel.arquivada.is_(False))
        return query.first()

    def find_by_name(self, nome: str) -> Optional[ClientTagModel]:
        return (
            self.db.query(ClientTagModel)
            .filter(
                ClientTagModel.tenant_id == self.tenant_id,
                ClientTagModel.nome_normalizado == normalize_tag_name(nome),
            )
            .first()
        )

    def create_tag(self, nome: str, cor: Optional[str] = None) -> ClientTagModel:
        normalized = normalize_tag_name(nome)
        if not normalized:
            raise ValueError("nome da tag é obrigatório")
        if self.find_by_name(nome) is not None:
            raise ValueError(f"já existe uma tag '{nome}' nesta empresa")
        model = ClientTagModel(tenant_id=self.tenant_id, nome=nome.strip(), nome_normalizado=normalized, cor=cor)
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def update_tag(
        self, tag_id: int, nome: Optional[str] = None, cor: Optional[str] = None
    ) -> Optional[ClientTagModel]:
        model = self.find_tag(tag_id)
        if model is None:
            return None
        if nome is not None:
            normalized = normalize_tag_name(nome)
            if not normalized:
                raise ValueError("nome da tag é obrigatório")
            clash = self.find_by_name(nome)
            if clash is not None and clash.id != tag_id:
                raise ValueError(f"já existe uma tag '{nome}' nesta empresa")
            model.nome = nome.strip()
            model.nome_normalizado = normalized
        if cor is not None:
            model.cor = cor
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return model

    def archive_tag(self, tag_id: int, archived: bool = True) -> Optional[ClientTagModel]:
        """Arquiva (soft) — não apaga, para o histórico de quem tinha a tag."""
        model = self.find_tag(tag_id)
        if model is None:
            return None
        model.arquivada = archived
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return model

    def assign(self, client_id: int, tag_id: int) -> bool:
        """Idempotente: reatribuir não duplica nem falha."""
        tag = self.find_tag(tag_id, include_archived=False)
        if tag is None:
            return False
        existing = (
            self.db.query(ClientTagLinkModel.id)
            .filter(
                ClientTagLinkModel.tenant_id == self.tenant_id,
                ClientTagLinkModel.client_id == client_id,
                ClientTagLinkModel.tag_id == tag_id,
            )
            .first()
        )
        if existing is not None:
            return True
        self.db.add(ClientTagLinkModel(tenant_id=self.tenant_id, client_id=client_id, tag_id=tag_id))
        self.db.commit()
        return True

    def unassign(self, client_id: int, tag_id: int) -> bool:
        deleted = (
            self.db.query(ClientTagLinkModel)
            .filter(
                ClientTagLinkModel.tenant_id == self.tenant_id,
                ClientTagLinkModel.client_id == client_id,
                ClientTagLinkModel.tag_id == tag_id,
            )
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return deleted > 0

    def tags_for_client(self, client_id: int) -> List[ClientTagModel]:
        return (
            self.db.query(ClientTagModel)
            .join(ClientTagLinkModel, ClientTagLinkModel.tag_id == ClientTagModel.id)
            .filter(
                ClientTagLinkModel.tenant_id == self.tenant_id,
                ClientTagLinkModel.client_id == client_id,
                ClientTagModel.tenant_id == self.tenant_id,
            )
            .order_by(ClientTagModel.nome.asc())
            .all()
        )

    def client_ids_by_tag(self, tag_id: int) -> List[int]:
        rows = (
            self.db.query(ClientTagLinkModel.client_id)
            .filter(
                ClientTagLinkModel.tenant_id == self.tenant_id,
                ClientTagLinkModel.tag_id == tag_id,
            )
            .all()
        )
        return [r[0] for r in rows]


class SQLAlchemyClientVipRepository:
    """Flag VIP + histórico append-only."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def set_vip(
        self,
        client_id: int,
        is_vip: bool,
        note: Optional[str] = None,
        actor_user_id: Optional[str] = None,
    ) -> Optional[ClientModel]:
        """Liga/desliga o VIP e registra a transição.

        Devolve `None` quando o cliente não existe no tenant. Sempre grava no
        histórico — inclusive quando o valor não muda? Não: transição idêntica
        não é mudança e só polui a auditoria. A nota, porém, é atualizada.
        """
        client = (
            self.db.query(ClientModel)
            .filter(ClientModel.id == client_id, ClientModel.tenant_id == self.tenant_id)
            .first()
        )
        if client is None:
            return None

        previous = bool(client.is_vip)
        if previous != bool(is_vip):
            self.db.add(
                ClientVipHistoryModel(
                    tenant_id=self.tenant_id,
                    client_id=client_id,
                    de_vip=previous,
                    para_vip=bool(is_vip),
                    note=note,
                    actor_user_id=actor_user_id,
                )
            )
            client.is_vip = bool(is_vip)
            client.vip_since = datetime.utcnow() if is_vip else None
        if note is not None:
            client.vip_note = note
        client.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(client)
        return client

    def history(self, client_id: int, limit: int = 50) -> Sequence[ClientVipHistoryModel]:
        return (
            self.db.query(ClientVipHistoryModel)
            .filter(
                ClientVipHistoryModel.tenant_id == self.tenant_id,
                ClientVipHistoryModel.client_id == client_id,
            )
            .order_by(ClientVipHistoryModel.created_at.desc(), ClientVipHistoryModel.id.desc())
            .limit(limit)
            .all()
        )


class SQLAlchemySegmentPriceRepository:
    """Preço por segmento — exceção explícita ao preço padrão do produto."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def normalize_segment(self, segmento: Optional[str]) -> str:
        return (segmento or "").strip().upper()

    def price_for(self, product_codigo: str, segmento: Optional[str]) -> Optional[Decimal]:
        """Preço do produto para o segmento, ou `None` (usar o padrão).

        A busca é pelo par EXATO (produto, segmento): não há herança entre
        segmentos, então um preço de restaurante nunca se aplica a residência.
        """
        normalized = self.normalize_segment(segmento)
        if not normalized:
            return None
        row = (
            self.db.query(ProductSegmentPriceModel)
            .filter(
                ProductSegmentPriceModel.tenant_id == self.tenant_id,
                ProductSegmentPriceModel.product_codigo == product_codigo,
                ProductSegmentPriceModel.segmento == normalized,
            )
            .first()
        )
        # Coluna legada pode ser Float: volta Decimal em centavos.
        return non_negative_money(row.preco) if row is not None else None

    def list_prices(self, product_codigo: Optional[str] = None) -> List[ProductSegmentPriceModel]:
        query = self.db.query(ProductSegmentPriceModel).filter(ProductSegmentPriceModel.tenant_id == self.tenant_id)
        if product_codigo:
            query = query.filter(ProductSegmentPriceModel.product_codigo == product_codigo)
        return query.order_by(
            ProductSegmentPriceModel.product_codigo.asc(),
            ProductSegmentPriceModel.segmento.asc(),
        ).all()

    def upsert(self, product_codigo: str, segmento: str, preco) -> ProductSegmentPriceModel:
        normalized = self.normalize_segment(segmento)
        if not normalized:
            raise ValueError("segmento é obrigatório")
        preco = non_negative_money(preco)
        row = (
            self.db.query(ProductSegmentPriceModel)
            .filter(
                ProductSegmentPriceModel.tenant_id == self.tenant_id,
                ProductSegmentPriceModel.product_codigo == product_codigo,
                ProductSegmentPriceModel.segmento == normalized,
            )
            .first()
        )
        if row is None:
            row = ProductSegmentPriceModel(
                tenant_id=self.tenant_id,
                product_codigo=product_codigo,
                segmento=normalized,
                preco=float(preco),  # escrita na coluna legada; leitura é Decimal
            )
            self.db.add(row)
        else:
            row.preco = float(preco)  # idem
            row.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete(self, product_codigo: str, segmento: str) -> bool:
        deleted = (
            self.db.query(ProductSegmentPriceModel)
            .filter(
                ProductSegmentPriceModel.tenant_id == self.tenant_id,
                ProductSegmentPriceModel.product_codigo == product_codigo,
                ProductSegmentPriceModel.segmento == self.normalize_segment(segmento),
            )
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return deleted > 0

    def count_by_segment(self) -> dict:
        rows = (
            self.db.query(
                ProductSegmentPriceModel.segmento,
                func.count(ProductSegmentPriceModel.id),
            )
            .filter(ProductSegmentPriceModel.tenant_id == self.tenant_id)
            .group_by(ProductSegmentPriceModel.segmento)
            .all()
        )
        return {segmento: total for segmento, total in rows}
