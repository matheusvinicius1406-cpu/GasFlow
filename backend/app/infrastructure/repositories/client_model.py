"""
Client SQLAlchemy Model — Modelo de persistência do Cliente.

Mapeia a entidade de domínio Client para tabela no banco de dados.
Estilo SQLAlchemy 2.0 tipado (`Mapped[...]`): a nullability da anotação
reproduz a do modelo legado/Alembic.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base


class ClientModel(Base):
    __tablename__ = "clients"

    tenant_id: Mapped[Optional[str]] = mapped_column(String, default="default", index=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    codigo: Mapped[Optional[str]] = mapped_column(String, index=True)
    nome: Mapped[str] = mapped_column(String, nullable=False)
    telefone: Mapped[str] = mapped_column(String, nullable=False)
    telefone_secundario: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    rua: Mapped[str] = mapped_column(String, nullable=False)
    numero: Mapped[str] = mapped_column(String, nullable=False)
    complemento: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    referencia: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    bairro: Mapped[str] = mapped_column(String, nullable=False)
    observacoes: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    ativo: Mapped[Optional[bool]] = mapped_column(Boolean, default=True)

    # CRM fields
    tipo: Mapped[Optional[str]] = mapped_column(String, nullable=True)  # CONSUMER, RESTAURANT, COMPANY, etc.
    email: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # Integração WhatsApp (sync/enriquecimento/reativação)
    has_name: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)  # nome veio do contato do WA
    is_whatsapp: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True, default=True)
    last_interaction_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # OPTED_IN, OPTED_OUT, BLOCKED (espelho do serviço)
    marketing_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # ── Geocoding do renomeador de contatos (.vcf — ADR-0001 / Fase 2 §7) ──
    cidade: Mapped[Optional[str]] = mapped_column(String, nullable=True)  # ViaCEP/geocoding exige município
    uf: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Nome bruto da importação (com o código legado) — rastreabilidade. `nome`
    # passa a ser só nome de pessoa.
    nome_importado: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    cep: Mapped[Optional[str]] = mapped_column(String(9), nullable=True)  # 00000-000
    entre_ruas: Mapped[Optional[str]] = mapped_column(String, nullable=True)  # "Rua A e Rua B" (best-effort)
    geocode_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # OK, NAO_ENCONTRADO, PENDENTE
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # P1 §9.3 — VIP como recurso de primeira classe.
    # Antes VIP existia apenas como *nome de exemplo* em textos de segmentação:
    # não havia flag, nem data, nem histórico, e nada impedia qualquer usuário
    # de "marcar" o cliente (não havia o que marcar). A flag é gravada só com
    # permissão `customer.write` (ver clients_extras.py) e toda mudança passa
    # pelo histórico (`client_vip_history`).
    is_vip: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    vip_since: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    vip_note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("tenant_id", "codigo", name="uq_client_tenant_codigo"),
        UniqueConstraint("tenant_id", "telefone", name="uq_client_tenant_telefone"),
        Index("ix_clients_telefone", "telefone"),
        Index("ix_clients_tipo", "tipo"),
        Index("ix_clients_ativo", "ativo"),
        Index("ix_clients_email", "email"),
        Index("ix_clients_last_interaction", "last_interaction_at"),
        Index("ix_clients_marketing_status", "marketing_status"),
        Index("ix_clients_geocode_status", "geocode_status"),
        Index("ix_clients_is_vip", "is_vip"),
    )


# ══ P1 §9 — extensões do CRM ═══════════════════════════════
#
# Três lacunas identificadas na auditoria, cada uma em tabela própria para não
# inchar `clients` (que já tem ~30 colunas e é a tabela mais consultada):
#   - endereços alternativos (§9.1)
#   - tags manuais (§9.2)
#   - histórico de VIP (§9.3)


class ClientAddressModel(Base):
    """Endereços do cliente — um principal e N alternativos (§9.1).

    Por que tabela e não colunas: o cadastro antigo tinha UM endereço em
    `clients` (rua/numero/bairro/...). A entrega, porém, varia — restaurante
    recebe na porta de serviço, escola no portão, casa na garagem. Guardar N
    endereços em colunas exigiria pares `rua_2`, `bairro_2`... e um teto
    arbitrário.

    Compatibilidade: a migração `c9e1f3b5d7a8` converte o endereço atual em
    uma linha `is_primary=1` sem perder dados, e as colunas antigas de
    `clients` continuam existindo (o pedido e vários relatórios leem delas).
    """

    __tablename__ = "client_addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    # `clients.id` (PK numérica) e não `codigo`: o código é editável pelo
    # operador; a FK precisa de uma chave estável.
    client_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    label: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)  # "Casa", "Portão 2"
    rua: Mapped[str] = mapped_column(String, nullable=False)
    numero: Mapped[str] = mapped_column(String, nullable=False)
    complemento: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    referencia: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    bairro: Mapped[str] = mapped_column(String, nullable=False)
    cidade: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    uf: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    cep: Mapped[Optional[str]] = mapped_column(String(9), nullable=True)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (Index("ix_client_addresses_tenant_client", "tenant_id", "client_id"),)


class ClientTagModel(Base):
    """Tag manual de cliente (§9.2).

    Tags são **manuais** e convivem com os segmentos dinâmicos por regra
    (`segmentation.py`): segmento é derivado de dados (pedidos, frequência),
    tag é decisão do operador ("cobra na entrega", "porteiro não recebe").
    Misturar os dois faria uma regra recriar/apagar uma decisão humana.

    Unicidade por `(tenant_id, nome_normalizado)`: dois operadores não podem
    criar "VIP" e "vip" na mesma empresa.
    """

    __tablename__ = "client_tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    nome: Mapped[str] = mapped_column(String(60), nullable=False)
    nome_normalizado: Mapped[str] = mapped_column(String(60), nullable=False)
    cor: Mapped[Optional[str]] = mapped_column(String(9), nullable=True)  # #RRGGBB
    arquivada: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (UniqueConstraint("tenant_id", "nome_normalizado", name="uq_client_tag_tenant_nome"),)


class ClientTagLinkModel(Base):
    """Atribuição tag ↔ cliente (N:N dentro do mesmo tenant)."""

    __tablename__ = "client_tag_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tag_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("tenant_id", "client_id", "tag_id", name="uq_client_tag_link"),)


class ClientVipHistoryModel(Base):
    """Histórico de mudanças de VIP (§9.3 — "histórico de mudança").

    Append-only: cada alteração grava quem mudou, de/para e por quê. Assim a
    pergunta "por que este cliente é VIP?" tem resposta auditável, e retirar o
    VIP não apaga a decisão anterior.
    """

    __tablename__ = "client_vip_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    de_vip: Mapped[bool] = mapped_column(Boolean, nullable=False)
    para_vip: Mapped[bool] = mapped_column(Boolean, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    actor_user_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)

    __table_args__ = (Index("ix_client_vip_history_tenant_client", "tenant_id", "client_id"),)


class ProductSegmentPriceModel(Base):
    """Preço por segmento de cliente (§9.4).

    O produto tem um preço padrão (`products.preco`). Esta tabela guarda
    **exceções** por segmento — o preço de restaurante não vale para residência,
    porque a chave de busca inclui o segmento exato.

    `segmento` usa os mesmos valores de `clients.tipo` (CONSUMER, RESTAURANT,
    SCHOOL, COMPANY, ...): uma condição comercial é decidida pelo segmento do
    cliente, não por um campo novo que o operador teria de manter em paralelo.

    A resolução é feita no backend no momento de criar o pedido e o valor é
    congelado em `order_items.unit_price` — mudar a tabela depois NÃO altera
    pedidos já registrados.
    """

    __tablename__ = "product_segment_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    product_codigo: Mapped[str] = mapped_column(String, nullable=False, index=True)
    segmento: Mapped[str] = mapped_column(String(30), nullable=False)
    preco: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (UniqueConstraint("tenant_id", "product_codigo", "segmento", name="uq_product_segment_price"),)
