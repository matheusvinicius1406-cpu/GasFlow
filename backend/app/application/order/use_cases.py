"""
Order Use Cases — FASE 7.1

CRITICAL CHANGE (Decisão B3(a), 14/09/2026): estoque só é debitado quando a
ENTREGA é finalizada (DELIVERED) — ver delivery_persistence_repository.
- Stock validated against Inventory.quantity (not Product.estoque) at creation
- Order CONFIRMED NÃO debita mais (o caminhão pode sair com reserva; o
  débito é o fato físico da entrega)
- Order CANCELLED não mexe no estoque (nada foi debitado); a reversão do
  débito acontece no cancelamento da ENTREGA após DELIVERED
- All inventory operations are atomic (single transaction)
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional, List

from app.domain.money import ZERO, non_negative_money, quantize_money, sum_money
from app.domain.order.entity import Order, OrderStatus, PaymentStatus, OrderSource
from app.domain.order.repository import OrderRepository
from app.domain.order_item.entity import OrderItem
from app.domain.order_item.repository import OrderItemRepository
from app.domain.client.repository import ClientRepository
from app.domain.product.repository import ProductRepository
from app.domain.inventory.repository import InventoryRepository


class CreateOrderUseCase:
    """Create a new order with multiple items.

    Stock is validated against Inventory but NOT deducted at creation.
    Deduction happens when the DELIVERY is completed (Decisão B3a).
    """

    def __init__(
        self,
        order_repo: OrderRepository,
        order_item_repo: OrderItemRepository,
        client_repo: ClientRepository,
        product_repo: ProductRepository,
        inventory_repo: Optional[InventoryRepository] = None,
        # P1 §9.4 — preço por segmento. Opcional e com interface mínima
        # (`price_for(produto, segmento) -> Decimal | None`), para que: (a) o
        # caso de uso continue testável sem banco configurado; (b) chamadores
        # antigos (importação, ferramentas de IA) não quebrem.
        pricing_repo=None,
        # Termos bloqueados para novas vendas (ex.: P45). None = resolve da
        # configuração do tenant (fallback default) para o bloqueio ser
        # reversível sem alterar código.
        blocked_product_terms: Optional[List[str]] = None,
        # Importação de integração: o pedido traz o preço unitário praticado
        # na origem. Desligado por padrão para que nenhum outro caminho
        # (público, API, WhatsApp) escolha preço; as demais regras comerciais
        # (produto ativo/bloqueado, estoque, unit_price > 0) continuam valendo.
        accept_item_price: bool = False,
    ):
        self.order_repo = order_repo
        self.order_item_repo = order_item_repo
        self.client_repo = client_repo
        self.product_repo = product_repo
        self.inventory_repo = inventory_repo
        self.pricing_repo = pricing_repo
        self.blocked_product_terms = self._resolve_blocked_terms(blocked_product_terms)
        self.accept_item_price = bool(accept_item_price)

    def _resolve_blocked_terms(self, explicit: Optional[List[str]]) -> List[str]:
        if explicit is not None:
            return list(explicit)
        db = getattr(self.product_repo, "db", None)
        tenant_id = getattr(self.product_repo, "tenant_id", None)
        if db is not None and tenant_id:
            try:
                from app.application.commerce.config import load_blocked_product_terms

                return load_blocked_product_terms(db, tenant_id)
            except Exception:  # noqa: BLE001 — config indisponível não amplia venda
                pass
        from app.application.commerce.config import DEFAULT_BLOCKED_PRODUCT_TERMS

        return list(DEFAULT_BLOCKED_PRODUCT_TERMS)

    def _unit_price(self, product, segment: Optional[str]) -> Decimal:
        """Preço unitário do produto para o segmento do cliente.

        Regra: a tabela de preço por segmento guarda **exceções**. Sem linha
        para o par (produto, segmento) vale o preço padrão do produto — não há
        herança entre segmentos, então um preço de restaurante jamais se aplica
        a uma residência. O valor resolvido é congelado em
        `order_items.unit_price`, logo alterar a tabela depois não mexe em
        pedido já registrado.
        """
        if self.pricing_repo is None or not segment:
            return non_negative_money(product.preco)
        override = self.pricing_repo.price_for(product.codigo, segment)
        # Decimal ponta a ponta: nada de float(override) no meio do cálculo.
        return non_negative_money(override) if override is not None else non_negative_money(product.preco)

    def _available_stock(self, product) -> int:
        """Estoque disponível: Inventory (FASE 7.1) com fallback a Product.estoque."""
        if self.inventory_repo:
            inv = self.inventory_repo.get_by_product(product.codigo)
            if not inv:
                return 0
            available = getattr(inv, "available_quantity", None)
            if available is not None:
                return available
            return max(0, inv.quantity - getattr(inv, "reserved_quantity", 0))
        # Backward compatibility: fallback to Product.estoque
        return product.estoque

    def _build_item(self, item_data: dict, codigo: str, segment: Optional[str] = None) -> tuple:
        """Valida e monta um OrderItem com preço congelado (backend é a autoridade)."""
        product = self.product_repo.buscar_por_codigo(item_data["product_codigo"])
        if not product:
            raise ValueError(f"Produto {item_data['product_codigo']} não encontrado")

        if not product.ativo:
            raise ValueError(f"Produto {product.nome} está desativado")

        from app.application.commerce.config import product_matches_blocked_terms

        if product_matches_blocked_terms(product, self.blocked_product_terms):
            raise ValueError(f"Produto {product.nome} está bloqueado para novas vendas")

        quantity = item_data.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError(f"Quantidade inválida para {product.nome}")

        available = self._available_stock(product)
        if available < quantity:
            raise ValueError(
                f"Estoque insuficiente para {product.nome}. Disponível: {available}, solicitado: {quantity}"
            )

        if self.accept_item_price and item_data.get("unit_price") is not None:
            # Preço praticado na origem (importação): convertido em Decimal e
            # sujeito à mesma validação comercial de preço positivo.
            try:
                unit_price = non_negative_money(item_data["unit_price"])
            except ValueError as exc:
                raise ValueError(f"Preço inválido para {product.nome}") from exc
        else:
            unit_price = self._unit_price(product, segment)
        if unit_price <= 0:
            raise ValueError(f"Preço do produto {product.nome} não configurado para venda")
        item = OrderItem(
            order_codigo=codigo,
            product_codigo=product.codigo,
            product_nome=product.nome,
            quantity=quantity,
            unit_price=unit_price,
            subtotal=quantize_money(unit_price * quantity),
        )
        return item, item.subtotal

    def _build_items(self, items_data: list, codigo: str, segment: Optional[str] = None) -> tuple:
        """Monta todos os itens do pedido e retorna (itens, subtotal)."""
        order_items = []
        for item_data in items_data:
            item, _item_subtotal = self._build_item(item_data, codigo, segment)
            order_items.append(item)
        # Soma exata em Decimal (10 itens de 0.10 == 1.00, sem drift float).
        return order_items, sum_money(item.subtotal for item in order_items)

    def validate_items(self, items_data: list) -> None:
        """Pré-valida existência/atividade/quantidade/estoque sem persistir.

        Usado por fluxos que precisam falhar antes de criar efeitos colaterais
        (ex.: cadastrar cliente público); `execute` revalida com o segmento
        real do cliente antes de gravar.
        """
        if not items_data:
            raise ValueError("Pedido deve ter pelo menos um item")
        for item_data in items_data:
            self._build_item(item_data, "000000")

    def quote_subtotal(self, items_data: list, segment: Optional[str] = None) -> Decimal:
        """Subtotal calculado sem persistir (para regras comerciais prévias)."""
        if not items_data:
            raise ValueError("Pedido deve ter pelo menos um item")
        _items, subtotal = self._build_items(items_data, "000000", segment)
        return subtotal

    def _build_address_snapshot(self, client, data: dict) -> str:
        # Snapshot explícito (ex.: pedido público com endereço informado na
        # hora) é usado como veio — não mistura complemento/referência salvos
        # no cadastro do cliente, que podem ser de outro endereço.
        explicit = data.get("address_snapshot")
        if explicit:
            return str(explicit)
        address = f"{client.rua}, {client.numero} - {client.bairro}"
        if client.complemento:
            address += f" ({client.complemento})"
        if client.referencia:
            address += f" - Ref: {client.referencia}"
        return address

    def _build_totals(self, data: dict, subtotal: Decimal) -> tuple:
        # Decimal em centavos; negativo/enorme/NaN falham limpo (antes o
        # negativo era silenciosamente zerado, escondendo erro do cliente).
        delivery_fee = non_negative_money(data.get("delivery_fee", ZERO))
        discount = non_negative_money(data.get("discount", ZERO))
        subtotal = non_negative_money(subtotal)

        if discount > subtotal:
            raise ValueError(f"Desconto (R$ {discount:.2f}) não pode exceder subtotal (R$ {subtotal:.2f})")

        total = non_negative_money(subtotal + delivery_fee - discount)
        if total < 0:
            raise ValueError(f"Total (R$ {total:.2f}) não pode ser negativo")

        return delivery_fee, discount, total

    def execute(self, data: dict, commit: bool = True) -> Order:
        # commit=False: pedido e itens participam da transação do chamador
        # (ex.: criação pública já com plano de pagamento).
        # 1. Validate client
        client = self.client_repo.buscar_por_codigo(data["client_codigo"])
        if not client:
            raise ValueError("Cliente não encontrado")
        if not client.ativo:
            raise ValueError("Cliente está desativado")

        # 2. Validate items
        items_data = data.get("items", [])
        if not items_data:
            raise ValueError("Pedido deve ter pelo menos um item")

        # 3. Generate code
        codigo = self.order_repo.proximo_codigo()

        # 4. Address snapshot
        address = self._build_address_snapshot(client, data)

        # 5. Create items with frozen price (validação de estoque + preço congelado)
        #    O segmento vem do cadastro do cliente (`tipo`), nunca do corpo da
        #    requisição: quem escolhe o preço não pode escolher o segmento.
        order_items, subtotal = self._build_items(items_data, codigo, getattr(client, "tipo", None))

        # 6. Financial calculation
        delivery_fee, discount, total = self._build_totals(data, subtotal)

        # 6b. A reserva de estoque acontece na CONFIRMAÇÃO do pedido
        # (UpdateOrderStatusUseCase), não na criação: pedido PENDING ainda não
        # compromete o saldo disponível para outras vendas.

        # 7. Create order
        order = Order(
            codigo=codigo,
            client_codigo=client.codigo,
            address_snapshot=address,
            status=OrderStatus.PENDING,
            subtotal=subtotal,
            delivery_fee=delivery_fee,
            discount=discount,
            total=total,
            payment_method=data.get("payment_method"),
            payment_status=PaymentStatus.PENDING,
            payment_timing=data.get("payment_timing"),
            installments=int(data.get("installments") or 1),
            route_distance_km=data.get("route_distance_km"),
            source=OrderSource(data.get("source", "MANUAL")),
            notes=data.get("notes"),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        order = self.order_repo.criar(order, commit=commit)

        # Save items
        for item in order_items:
            if commit:
                self.order_item_repo.criar(item)
            else:
                self.order_item_repo.criar(item, commit=False)

        return order

    def _reserve_stock(self, order_codigo: str, order_items: list) -> None:
        reserve = getattr(self.inventory_repo, "reserve_order_stock", None)
        if self.inventory_repo is None or reserve is None:
            return
        quantities: dict = {}
        for item in order_items:
            quantities[item.product_codigo] = quantities.get(item.product_codigo, 0) + int(item.quantity)
        if quantities:
            reserve(order_codigo, quantities)

    def _release_stock(self, order_codigo: str) -> None:
        release = getattr(self.inventory_repo, "release_order_reservations", None)
        if release is None:
            return
        try:
            release(order_codigo, reason=f"Falha ao criar pedido #{order_codigo}")
        except Exception:  # noqa: BLE001 — falha original prevalece
            pass


class GetOrderUseCase:
    def __init__(self, order_repo: OrderRepository, order_item_repo: OrderItemRepository):
        self.order_repo = order_repo
        self.order_item_repo = order_item_repo

    def execute(self, codigo: str) -> Optional[Order]:
        order = self.order_repo.buscar_por_codigo(codigo)
        if order:
            order.items = self.order_item_repo.listar_por_pedido(codigo)
        return order


class ListOrdersUseCase:
    def __init__(self, repository: OrderRepository):
        self.repository = repository

    def execute(self, status: Optional[str] = None) -> List[Order]:
        order_status = None
        if status:
            try:
                order_status = OrderStatus(status)
            except ValueError as exc:
                raise ValueError(f"Status inválido: {status}") from exc
        return self.repository.listar_todos(status=order_status)


class UpdateOrderStatusUseCase:
    """Update order status.

    Decisão B3(a): CONFIRMED/CANCELLED do pedido NÃO tocam estoque.
    O débito acontece na entrega DELIVERED (delivery_persistence_repository
    → deliver_stock_atomic) e a reversão no cancelamento da entrega pós-
    DELIVERED (reverse_delivery_stock_atomic).
    """

    def __init__(
        self,
        repository: OrderRepository,
        inventory_repo: Optional[InventoryRepository] = None,
        order_item_repo=None,
        receivable_repo=None,
        ledger_repo=None,
    ):
        self.repository = repository
        self.inventory_repo = inventory_repo
        self.order_item_repo = order_item_repo
        # Opcional: sem os repositórios financeiros o comportamento é o antigo
        # (só muda status) — os testes de domínio construem o use case sem eles.
        self.receivable_repo = receivable_repo
        self.ledger_repo = ledger_repo

    def execute(  # noqa: C901
        self, codigo: str, status: str, actor_id: Optional[str] = None
    ) -> Optional[Order]:
        order = self.repository.buscar_por_codigo(codigo)
        if not order:
            return None

        # Immutability check
        from app.domain.order.entity import TERMINAL_STATUSES, VALID_TRANSITIONS

        if order.status in TERMINAL_STATUSES:
            raise ValueError(f"Pedido {codigo} está em status {order.status.value} e não pode ser alterado")

        try:
            order_status = OrderStatus(status)
        except ValueError as exc:
            raise ValueError(f"Status inválido: {status}") from exc

        # Repetir o status atual é no-op bem-sucedido: consumidores reenviam o
        # PATCH em retry e já dependem de 200 idempotente (ex.: CONFIRMED).
        if order_status == order.status:
            return order

        # M2.17-D: o endpoint chamava `atualizar_status` direto e pulava
        # `_transicionar_para`, então PENDING → DELIVERED era aceito. A regra
        # de domínio (VALID_TRANSITIONS) passa a valer também neste caminho.
        transicoes_validas = VALID_TRANSITIONS.get(order.status, [])
        if order_status not in transicoes_validas:
            raise ValueError(
                f"Transição inválida: {order.status.value} → {order_status.value}. "
                f"Status permitidos: {[s.value for s in transicoes_validas]}"
            )

        # Decisão B3(a): nenhuma movimentação de estoque aqui.
        # CONFIRMED é apenas confirmação comercial; CANCELLED não devolve
        # nada porque nada foi debitado (o débito é na entrega DELIVERED).

        if order_status == OrderStatus.CANCELLED:
            # Cancelamento só é permitido antes do despacho; após a saída
            # física do depósito o fluxo é entrega/retorno/inspeção.
            has_dispatched = getattr(self.inventory_repo, "has_dispatched_stock", None)
            if callable(has_dispatched) and has_dispatched(codigo):
                raise ValueError(
                    f"Pedido {codigo} já foi despachado; cancele/reprograme pela entrega"
                )

        reserved = False
        if order_status == OrderStatus.CONFIRMED:
            reserved = self._reservar(order, actor_id)

        try:
            updated = self.repository.atualizar_status(codigo, order_status)
        except Exception:
            if reserved:
                self._liberar_reservas(order)
            raise
        if updated is None:
            if reserved:
                self._liberar_reservas(order)
            return updated

        if order_status == OrderStatus.CONFIRMED:
            self._criar_recebivel(updated)
        if order_status == OrderStatus.CANCELLED:
            self._liberar_reservas(updated)
        return updated

    def _reservar(self, order: Order, actor_id: Optional[str] = None) -> bool:
        """Reserva estoque na CONFIRMAÇÃO (não na criação). Falha → não confirma."""
        if self.inventory_repo is None or self.order_item_repo is None:
            return False
        reserve = getattr(self.inventory_repo, "reserve_order_stock", None)
        if reserve is None:
            return False
        items = self.order_item_repo.listar_por_pedido(order.codigo) or []
        if not items:
            return False
        quantities: dict = {}
        for item in items:
            quantities[item.product_codigo] = quantities.get(item.product_codigo, 0) + int(item.quantity)
        if not quantities:
            return False
        reserve(order.codigo, quantities, created_by=actor_id)
        return True

    def _liberar_reservas(self, order: Order) -> None:
        """Libera a reserva de estoque do pedido cancelado (idempotente)."""
        release = getattr(self.inventory_repo, "release_order_reservations", None)
        if release is None:
            return
        release(order.codigo, reason=f"Cancelamento do pedido #{order.codigo}")

    def _criar_recebivel(self, order: Order) -> None:
        """Cria o recebível do pedido quando ele é confirmado (FASE 8).

        O docstring do CreateReceivableUseCase diz "when order is confirmed",
        mas nada em produção o chamava: o pagamento devolvia 400 ("No
        receivable") e a seção Clientes/aging ficava sempre zerada. Idempotente
        (devolve o recebível já existente); pedido de valor zero não gera
        recebível porque a entidade exige original_amount > 0.
        """
        if self.receivable_repo is None or self.ledger_repo is None:
            return
        if order.total <= 0:
            return

        from app.application.financial.use_cases import CreateReceivableUseCase

        CreateReceivableUseCase(
            receivable_repo=self.receivable_repo,
            ledger_repo=self.ledger_repo,
        ).execute(order.codigo, order.client_codigo, quantize_money(order.total))

    def _deduct_stock(self, order: Order):
        """Deprecated (Decisão B3a): débito movido para a entrega DELIVERED.

        Mantido apenas como documentação da mudança — não é mais chamado.
        """
        raise NotImplementedError(
            "Débito de estoque agora acontece na entrega DELIVERED (deliver_stock_atomic) — Decisão B3(a)."
        )

    def _return_stock(self, order: Order):
        """Deprecated (Decisão B3a): reversão movida para o cancelamento da
        entrega (reverse_delivery_stock_atomic). Não é mais chamado.
        """
        raise NotImplementedError(
            "Reversão de estoque agora acontece no cancelamento da entrega "
            "pós-DELIVERED (reverse_delivery_stock_atomic) — Decisão B3(a)."
        )


class AssignDriverUseCase:
    def __init__(self, order_repo: OrderRepository, driver_repo=None):
        self.order_repo = order_repo
        self.driver_repo = driver_repo

    def execute(self, codigo: str, driver_codigo: str) -> Optional[Order]:
        order = self.order_repo.buscar_por_codigo(codigo)
        if not order:
            raise ValueError("Pedido não encontrado")

        from app.domain.order.entity import TERMINAL_STATUSES

        if order.status in TERMINAL_STATUSES:
            raise ValueError(f"Pedido {codigo} está em status {order.status.value} e não pode ser alterado")

        driver = self.driver_repo.buscar_por_codigo(driver_codigo)
        if not driver or not driver.ativo:
            raise ValueError("Entregador não encontrado ou inativo")

        return self.order_repo.atribuir_entregador(codigo, driver_codigo)
