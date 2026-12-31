"""Agente de Atendimento Comercial — primeiro fluxo completo do orquestrador.

Reconhece P13 e água 20L, identifica quantidade, pede dados ausentes, consulta
produtos/preços/estoque/regras reais via ferramentas autorizadas, monta o
orçamento no backend e pede confirmação. A criação do pedido é uma ação de
risco 2: vira proposta pendente de aprovação humana (nunca grava direto).
"""

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from typing import Any, Dict, List, Optional

from app.application.ai.orchestrator.tool_executor import AgentToolExecutor
from app.application.ai.tool_runtime import ToolIdentity

MAX_ITEMS_PER_ORDER = 20


@dataclass
class SalesOutcome:
    status: str
    intent: str
    template: str
    facts: Dict[str, Any] = field(default_factory=dict)
    requires_confirmation: bool = False
    approval_id: Optional[str] = None
    tool_used: Optional[str] = None
    tools_used: List[str] = field(default_factory=list)
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    missing_fields: List[str] = field(default_factory=list)
    use_llm: bool = False
    flags: List[str] = field(default_factory=list)


def _brl(value: Any) -> str:
    try:
        amount = Decimal(str(value))
    except Exception:
        return "R$ 0,00"
    return "R$ " + f"{amount:.2f}".replace(".", ",")


def _norm(value: Any) -> str:
    import unicodedata

    raw = unicodedata.normalize("NFKD", str(value or ""))
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return raw.lower()


def _product_matches(key: str, item: Dict[str, Any]) -> bool:
    haystack = _norm(f"{item.get('codigo', '')} {item.get('nome', '')}")
    if key == "p13":
        return "p13" in haystack.replace(" ", "")
    if key == "water":
        return "agua" in haystack or "water" in haystack or "20l" in haystack.replace(" ", "")
    if key == "p45":
        return "p45" in haystack.replace(" ", "")
    return False


_PRODUCT_LABEL = {"p13": "gás P13", "water": "água 20L", "p45": "gás P45"}
_PRODUCT_QUERY = {"p13": "P13", "water": "água", "p45": "P45"}


class SalesAgent:
    def __init__(
        self,
        tools: AgentToolExecutor,
        agent_spec,
    ) -> None:
        self._tools = tools
        self._spec = agent_spec

    # ── entrada ────────────────────────────────────────────
    def handle(
        self,
        identity: ToolIdentity,
        session: Dict[str, Any],
        decision,
        *,
        conversation_id: Optional[str] = None,
        approval_id: Optional[str] = None,
        user_message: Optional[str] = None,  # noqa: ARG002
    ) -> SalesOutcome:
        tools_used: List[str] = []
        if decision.intent == "sales.cancel":
            return self._cancel(session)
        if decision.intent == "sales.confirm":
            return self._confirm(identity, session, tools_used, conversation_id, approval_id)
        return self._quote_flow(identity, session, decision, tools_used, conversation_id)

    # ── helpers de ferramenta ──────────────────────────────
    def _call(self, identity, tool_name, args, tools_used, conversation_id):
        result = self._tools.execute(
            identity,
            self._spec,
            tool_name,
            args,
            conversation_id=conversation_id,
        )
        tools_used.append(tool_name)
        return result

    # ── fluxo de orçamento ─────────────────────────────────
    def _quote_flow(self, identity, session, decision, tools_used, conversation_id) -> SalesOutcome:  # noqa: C901
        entities = decision.entities or {}
        if entities.get("phone"):
            session["phone"] = entities["phone"]
        if entities.get("address"):
            session.setdefault("address", {}).update(entities["address"])
        for field_name in ("payment_method", "payment_timing", "installments"):
            if entities.get(field_name) is not None:
                session[field_name] = entities[field_name]

        # Um novo orçamento invalida a confirmação anterior. O usuário precisa
        # ver e confirmar o orçamento atualizado.
        session["pending_confirmation"] = False
        session["quote"] = None

        items_state: Dict[str, int] = session.setdefault("items", {})
        for item in entities.get("items") or []:
            key = item.get("product_key")
            qty = int(item.get("quantity") or 0)
            if key in _PRODUCT_LABEL:
                items_state[key] = qty if qty > 0 else items_state.get(key, 0)
        for key in entities.get("remove_items") or []:
            if key in _PRODUCT_LABEL:
                items_state.pop(key, None)

        # 1. Cliente (telefone/código) — nunca vem do modelo.
        customer_codigo = session.get("customer_codigo")
        profile: Optional[Dict[str, Any]] = session.get("customer_profile")
        if not customer_codigo:
            phone = session.get("phone")
            if not phone:
                return SalesOutcome(
                    status="awaiting_customer_info",
                    intent=decision.intent,
                    template=(
                        "Para preparar o orçamento, informe seu telefone cadastrado "
                        "ou o código do cliente."
                    ),
                    missing_fields=["customer"],
                    tools_used=tools_used,
                    use_llm=True,
                    facts={"etapa": "identificar_cliente"},
                )
            res = self._call(identity, "search_customers", {"query": phone, "limit": 5}, tools_used, conversation_id)
            if not res.success:
                return self._tool_error(decision.intent, res, tools_used)
            found = (res.data or {}).get("items") or []
            if len(found) == 0:
                return SalesOutcome(
                    status="awaiting_customer_info",
                    intent=decision.intent,
                    template=(
                        "Não encontrei cadastro com esse telefone. Informe o código do "
                        "cliente ou confirme o telefone cadastrado."
                    ),
                    missing_fields=["customer"],
                    tools_used=tools_used,
                    use_llm=True,
                    facts={"etapa": "cliente_nao_encontrado"},
                )
            if len(found) > 1:
                return SalesOutcome(
                    status="awaiting_customer_info",
                    intent=decision.intent,
                    template="Encontrei mais de um cadastro. Informe o código do cliente.",
                    missing_fields=["customer"],
                    tools_used=tools_used,
                    use_llm=True,
                    facts={"etapa": "cliente_ambiguo", "opcoes": [c.get("codigo") for c in found]},
                )
            customer_codigo = found[0]["codigo"]
            session["customer_codigo"] = customer_codigo

        if not profile:
            res = self._call(
                identity,
                "get_customer_profile",
                {"customer_codigo": customer_codigo},
                tools_used,
                conversation_id,
            )
            if not res.success:
                session.pop("customer_codigo", None)
                if res.error == "CUSTOMER_NOT_FOUND":
                    return SalesOutcome(
                        status="awaiting_customer_info",
                        intent=decision.intent,
                        template="Cliente não encontrado. Informe o telefone ou código correto.",
                        missing_fields=["customer"],
                        tools_used=tools_used,
                    )
                return self._tool_error(decision.intent, res, tools_used)
            profile = res.data or {}
            session["customer_profile"] = profile

        customer_data = (profile or {}).get("customer") or {}
        customer_name = customer_data.get("nome") or ""
        missing_address = [
            field
            for field in ("rua", "numero", "bairro")
            if not str(customer_data.get(field) or "").strip()
        ]

        # 2. Produtos e quantidades.
        if not items_state:
            return SalesOutcome(
                status="awaiting_product",
                intent=decision.intent,
                template=(
                    "Qual produto você quer? Trabalhamos com gás P13 e água 20L. "
                    "Informe também a quantidade."
                ),
                missing_fields=["product"],
                tools_used=tools_used,
                use_llm=True,
                facts={"etapa": "escolher_produto", "produtos": ["gás P13", "água 20L"]},
            )

        resolved_items: List[Dict[str, Any]] = []
        for key, qty in items_state.items():
            info = self._call(
                identity,
                "get_product_information",
                {"query": _PRODUCT_QUERY.get(key, key), "limit": 10},
                tools_used,
                conversation_id,
            )
            if not info.success:
                return self._tool_error(decision.intent, info, tools_used)
            candidates = [
                p
                for p in ((info.data or {}).get("items") or [])
                if p.get("ativo", True) and _product_matches(key, p)
            ]
            if not candidates:
                label = _PRODUCT_LABEL.get(key, key)
                return SalesOutcome(
                    status="product_unavailable",
                    intent=decision.intent,
                    template=(
                        f"O produto {label} não está disponível no momento. "
                        "Posso ajudar com outro produto?"
                    ),
                    error="PRODUCT_UNAVAILABLE",
                    missing_fields=["product"],
                    tools_used=tools_used,
                    use_llm=True,
                    facts={"etapa": "produto_indisponivel", "produto": _PRODUCT_LABEL.get(key, key)},
                )
            if len(candidates) > 1:
                exact = [
                    p
                    for p in candidates
                    if _norm(p.get("codigo")) == _norm(key)
                    or _norm(p.get("nome")) == _norm(_PRODUCT_LABEL.get(key))
                ]
                if len(exact) == 1:
                    candidates = exact
                else:
                    options = [f"{p['nome']} ({p['codigo']})" for p in candidates[:5]]
                    return SalesOutcome(
                        status="awaiting_product",
                        intent=decision.intent,
                        template="Há mais de um produto possível: " + ", ".join(options) + ". Qual você quer?",
                        missing_fields=["product"],
                        tools_used=tools_used,
                        use_llm=True,
                        facts={"etapa": "produto_ambiguo", "opcoes": options},
                    )
            product = candidates[0]
            if qty <= 0:
                return SalesOutcome(
                    status="awaiting_quantity",
                    intent=decision.intent,
                    template=f"Quantas unidades de {product['nome']} você quer?",
                    missing_fields=["quantity"],
                    tools_used=tools_used,
                    use_llm=True,
                    facts={"etapa": "escolher_quantidade", "produto": product["nome"]},
                )
            if qty > MAX_ITEMS_PER_ORDER:
                return SalesOutcome(
                    status="rejected",
                    intent=decision.intent,
                    template=f"Quantidade máxima por pedido é {MAX_ITEMS_PER_ORDER} unidades por item.",
                    error="QUANTITY_TOO_LARGE",
                    tools_used=tools_used,
                )
            resolved_items.append({"product_codigo": product["codigo"], "quantity": qty})

        if missing_address:
            nomes = {"rua": "rua", "numero": "número", "bairro": "bairro"}
            missing = ", ".join(nomes[f] for f in missing_address)
            return SalesOutcome(
                status="awaiting_address",
                intent=decision.intent,
                template=(
                    f"O cadastro do cliente está sem endereço completo (falta: {missing}). "
                    "Informe o endereço completo para calcular a entrega."
                ),
                missing_fields=missing_address,
                tools_used=tools_used,
                use_llm=True,
                facts={"etapa": "endereco_incompleto", "campos_faltantes": missing_address},
            )

        # 3. Regras de entrega (fonte: configuração do tenant).
        rules_res = self._call(identity, "get_delivery_rules", {}, tools_used, conversation_id)
        if not rules_res.success:
            return self._tool_error(decision.intent, rules_res, tools_used)
        rules = rules_res.data or {}
        if not rules.get("ordering_enabled"):
            return SalesOutcome(
                status="rejected",
                intent=decision.intent,
                template=str(rules.get("block_reason") or "Os pedidos estão indisponíveis no momento."),
                error="ORDERING_UNAVAILABLE",
                tools_used=tools_used,
            )

        # 4. Orçamento calculado pelo backend (preço/pagamento/entrega).
        quote_args: Dict[str, Any] = {"customer_codigo": customer_codigo, "items": resolved_items}
        if session.get("payment_method"):
            quote_args["payment_method"] = session["payment_method"]
            if session.get("payment_timing"):
                quote_args["payment_timing"] = session["payment_timing"]
            if session.get("installments") is not None:
                quote_args["installments"] = session["installments"]
        quote_res = self._call(
            identity,
            "prepare_sales_quote",
            quote_args,
            tools_used,
            conversation_id,
        )
        if not quote_res.success:
            if quote_res.error in {
                "PRODUCT_UNAVAILABLE",
                "PRODUCT_BLOCKED",
                "OUT_OF_STOCK",
                "NEIGHBORHOOD_NOT_SERVED",
                "BELOW_MINIMUM_ORDER",
                "ADDRESS_INCOMPLETE",
                "ORDERING_UNAVAILABLE",
                "PAYMENT_RULE_VIOLATION",
                "WATER_DISTANCE_BLOCKED",
                "LOCATION_REQUIRED",
                "ROUTE_UNAVAILABLE",
                "INVALID_LOCATION",
            }:
                return SalesOutcome(
                    status="rejected",
                    intent=decision.intent,
                    template=quote_res.message or "Não foi possível montar o orçamento.",
                    error=quote_res.error,
                    tools_used=tools_used,
                    use_llm=False,
                )
            return self._tool_error(decision.intent, quote_res, tools_used)

        quote = quote_res.data or {}
        signature = _quote_signature(quote)
        if session.get("quote_signature") == signature and session.get("pending_idempotency_key"):
            # Mesmo orçamento repetido: preserva a chave e a proposta pendente
            # para não gerar aprovações duplicadas.
            idempotency_key = session["pending_idempotency_key"]
        else:
            idempotency_key = _idempotency_key(
                identity.tenant_id, conversation_id, quote, uuid.uuid4().hex
            )
            session["pending_approval_id"] = None
        session["quote"] = quote
        session["quote_signature"] = signature
        session["pending_confirmation"] = True
        session["pending_idempotency_key"] = idempotency_key

        facts = {
            "cliente": customer_name,
            "endereco": quote.get("address"),
            "itens": quote.get("items"),
            "subtotal": quote.get("subtotal"),
            "taxa_entrega": quote.get("delivery_fee"),
            "total": quote.get("total"),
            "formas_pagamento": quote.get("payment_methods"),
            "pagamento": {
                "metodo": quote.get("payment_method"),
                "momento": quote.get("payment_timing"),
                "parcelas": quote.get("installments"),
            },
            "regras": {
                "pedido_minimo": rules.get("minimum_order"),
                "bairros_atendidos": rules.get("delivery_neighborhoods"),
            },
            "status": "orcamento_aguardando_confirmacao",
        }
        template = self._format_quote(quote, customer_name)
        return SalesOutcome(
            status="awaiting_confirmation",
            intent=decision.intent,
            template=template,
            facts=facts,
            requires_confirmation=True,
            tool_used="prepare_sales_quote",
            tools_used=tools_used,
            data=quote,
            use_llm=True,
        )

    def _format_quote(self, quote: Dict[str, Any], customer_name: str) -> str:
        lines = []
        for item in quote.get("items") or []:
            lines.append(
                f"- {item['quantity']}x {item['product_name']}: "
                f"{_brl(item['unit_price'])} cada ({_brl(item['line_total'])})"
            )
        address = quote.get("address") or {}
        addr = f"{address.get('rua', '')}, {address.get('numero', '')} - {address.get('bairro', '')}".strip(", -")
        header = f"Orçamento{(' para ' + customer_name) if customer_name else ''}:"
        return (
            f"{header}\n"
            + "\n".join(lines)
            + f"\nSubtotal: {_brl(quote.get('subtotal'))}"
            + f"\nTaxa de entrega: {_brl(quote.get('delivery_fee'))}"
            + f"\nTotal: {_brl(quote.get('total'))}"
            + (
                f"\nPagamento: {quote.get('payment_method')}"
                + (
                    f" em {quote.get('installments')}x de {_brl(quote.get('installments_amount'))}"
                    if int(quote.get("installments") or 1) > 1
                    else ""
                )
                if quote.get("payment_method")
                else ""
            )
            + f"\nEndereço: {addr}"
            + "\nConfirma o pedido? (responda 'confirmo' ou 'cancelar')"
        )

    # ── confirmação ─────────────────────────────────────────
    def _confirm(self, identity, session, tools_used, conversation_id, approval_id) -> SalesOutcome:  # noqa: C901
        quote = session.get("quote")
        if not session.get("pending_confirmation") or not quote:
            return SalesOutcome(
                status="awaiting_confirmation",
                intent="sales.confirm",
                template=(
                    "Não há orçamento aguardando confirmação. Informe os produtos "
                    "e a quantidade para eu montar o orçamento."
                ),
                requires_confirmation=False,
                tools_used=tools_used,
            )

        pending_id = session.get("pending_approval_id")
        if pending_id and not approval_id:
            return SalesOutcome(
                status="awaiting_approval",
                intent="sales.confirm",
                template=(
                    "Este pedido já está aguardando aprovação humana "
                    f"(protocolo {pending_id}). Assim que aprovado, o pedido será registrado."
                ),
                requires_confirmation=True,
                approval_id=pending_id,
                tool_used="create_sales_order",
                tools_used=tools_used,
                data=quote,
                use_llm=False,
            )

        customer_codigo = session.get("customer_codigo") or quote.get("customer_codigo")
        if not customer_codigo:
            return SalesOutcome(
                status="awaiting_customer_info",
                intent="sales.confirm",
                template="Preciso identificar o cliente antes de criar o pedido.",
                missing_fields=["customer"],
                tools_used=tools_used,
            )
        items = [
            {"product_codigo": item["product_codigo"], "quantity": int(item["quantity"])}
            for item in (quote.get("items") or [])
            if item.get("product_codigo") and int(item.get("quantity") or 0) > 0
        ]
        if not items:
            return SalesOutcome(
                status="rejected",
                intent="sales.confirm",
                template="Não há itens no orçamento para confirmar.",
                error="EMPTY_QUOTE",
                tools_used=tools_used,
            )

        idempotency_key = session.get("pending_idempotency_key") or _idempotency_key(
            identity.tenant_id, conversation_id, quote, "legacy"
        )
        session["pending_idempotency_key"] = idempotency_key
        order_args: Dict[str, Any] = {"client_codigo": customer_codigo, "items": items}
        if quote.get("payment_method"):
            order_args["payment_method"] = quote.get("payment_method")
            if quote.get("payment_timing"):
                order_args["payment_timing"] = quote.get("payment_timing")
            order_args["installments"] = int(quote.get("installments") or 1)
        result = self._tools.execute(
            identity,
            self._spec,
            "create_sales_order",
            order_args,
            conversation_id=conversation_id,
            approval_id=approval_id,
            idempotency_key=idempotency_key,
        )
        tools_used.append("create_sales_order")

        if result.status == "pending_approval":
            session["pending_approval_id"] = result.approval_id
            return SalesOutcome(
                status="awaiting_approval",
                intent="sales.confirm",
                template=(
                    "Orçamento confirmado. A criação do pedido depende de aprovação humana "
                    f"(protocolo {result.approval_id}). Depois da aprovação o pedido será registrado."
                ),
                facts={
                    "status": "aguardando_aprovacao_humana",
                    "protocolo": result.approval_id,
                    "total": quote.get("total"),
                    "itens": quote.get("items"),
                },
                requires_confirmation=True,
                approval_id=result.approval_id,
                tool_used="create_sales_order",
                tools_used=tools_used,
                data=quote,
                use_llm=False,
            )
        if result.duplicate:
            self._reset_order(session)
            return SalesOutcome(
                status="duplicate",
                intent="sales.confirm",
                template="Este pedido já foi registrado. Nenhum pedido novo foi criado.",
                tool_used="create_sales_order",
                tools_used=tools_used,
                data={"execution_id": result.execution_id, "duplicate": True},
                requires_confirmation=False,
            )
        if result.success:
            data = result.data or {}
            self._reset_order(session)
            return SalesOutcome(
                status="created",
                intent="sales.confirm",
                template=(
                    f"Pedido {data.get('order_codigo', '')} criado com sucesso. "
                    f"Total: {_brl(data.get('total'))}."
                ),
                tool_used="create_sales_order",
                tools_used=tools_used,
                data=data,
                requires_confirmation=False,
                use_llm=False,
            )

        if result.error in {"ACTION_NOT_APPROVED", "ACTION_EXPIRED", "ACTION_ARGUMENTS_CHANGED", "ACTION_OWNER_MISMATCH"}:
            if result.error == "ACTION_NOT_APPROVED" and pending_id:
                return SalesOutcome(
                    status="awaiting_approval",
                    intent="sales.confirm",
                    template="O pedido ainda aguarda aprovação humana.",
                    requires_confirmation=True,
                    approval_id=pending_id,
                    error=result.error,
                    tool_used="create_sales_order",
                    tools_used=tools_used,
                    data=quote,
                    use_llm=False,
                )
            return SalesOutcome(
                status="rejected",
                intent="sales.confirm",
                template=result.message or "Não foi possível confirmar a operação.",
                error=result.error,
                requires_confirmation=False,
                tool_used="create_sales_order",
                tools_used=tools_used,
                use_llm=False,
            )
        if result.error in {"AI_PERMISSION_DENIED", "AI_ROLE_NOT_ALLOWED", "AI_TOOL_NOT_ALLOWED", "TOOL_NOT_FOUND"}:
            return SalesOutcome(
                status="denied",
                intent="sales.confirm",
                template="Você não tem permissão para criar este pedido.",
                error=result.error,
                requires_confirmation=False,
                tool_used="create_sales_order",
                tools_used=tools_used,
                use_llm=False,
            )
        return SalesOutcome(
            status="error",
            intent="sales.confirm",
            template="Não foi possível criar o pedido agora. Tente novamente.",
            error=result.error or "AI_EXECUTION_FAILED",
            requires_confirmation=False,
            tool_used="create_sales_order",
            tools_used=tools_used,
            data={"detail": result.message},
            use_llm=False,
        )

    def _cancel(self, session) -> SalesOutcome:
        self._reset_order(session)
        return SalesOutcome(
            status="cancelled",
            intent="sales.cancel",
            template="Pedido cancelado. Se quiser, posso montar um novo orçamento.",
            requires_confirmation=False,
        )

    @staticmethod
    def _clear_pending(session) -> None:
        session["quote"] = None
        session["pending_confirmation"] = False
        session["pending_approval_id"] = None
        session["pending_idempotency_key"] = None
        session["quote_signature"] = None

    @classmethod
    def _reset_order(cls, session) -> None:
        """Encerra o pedido atual: nada de itens antigos no próximo pedido."""
        cls._clear_pending(session)
        session["items"] = {}
        session["address"] = {}
        session["payment_method"] = None
        session["payment_timing"] = None
        session["installments"] = None

    @staticmethod
    def _tool_error(intent, result, tools_used) -> SalesOutcome:
        if result.error in {"AI_PERMISSION_DENIED", "AI_ROLE_NOT_ALLOWED", "AI_TOOL_NOT_ALLOWED", "TOOL_NOT_FOUND"}:
            return SalesOutcome(
                status="denied",
                intent=intent,
                template="Você não tem permissão para esta operação.",
                error=result.error,
                tools_used=tools_used,
            )
        return SalesOutcome(
            status="error",
            intent=intent,
            template="Não foi possível consultar os dados agora. Tente novamente.",
            error=result.error or "AI_EXECUTION_FAILED",
            tools_used=tools_used,
        )


def _quote_signature(quote: Dict[str, Any]) -> str:
    payload = "|".join(
        [
            str(quote.get("customer_codigo") or ""),
            ",".join(
                f"{i.get('product_codigo')}:{i.get('quantity')}" for i in (quote.get("items") or [])
            ),
            str(quote.get("total") or ""),
            str(quote.get("payment_method") or ""),
            str(quote.get("payment_timing") or ""),
            str(quote.get("installments") or 1),
        ]
    )
    return sha256(payload.encode("utf-8")).hexdigest()[:32]


def _idempotency_key(tenant_id: str, conversation_id: Optional[str], quote: Dict[str, Any], nonce: str) -> str:
    payload = "|".join(
        [
            str(tenant_id or ""),
            str(conversation_id or ""),
            str(quote.get("customer_codigo") or ""),
            ",".join(
                f"{i.get('product_codigo')}:{i.get('quantity')}" for i in (quote.get("items") or [])
            ),
            str(quote.get("total") or ""),
            str(nonce),
        ]
    )
    return "sales:" + sha256(payload.encode("utf-8")).hexdigest()[:48]
