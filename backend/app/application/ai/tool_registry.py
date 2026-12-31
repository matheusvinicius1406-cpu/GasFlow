"""Registro central de ferramentas do GasFlow AI.

O registro é uma allowlist explícita: se a ferramenta não está aqui, o modelo
não consegue executá-la. Não existe descoberta dinâmica por nome, não existe
execução de função arbitrária e não existe SQL livre.

Cada `ToolSpec` declara categoria, risco, permissão, papéis, schema e timeout.
O schema é validado no backend antes de qualquer chamada ao serviço.
"""

from typing import Any, Dict, List, Optional

from app.application.ai.tool_handlers import HANDLERS
from app.domain.ai.tool_policy import ToolCategory, ToolSpec

_ALL_STAFF = ("ADMIN", "MANAGER", "OPERATOR", "SYSTEM")


def _str(description: str = "") -> Dict[str, Any]:
    return {"type": "string", "description": description}


def _int(description: str = "", minimum: Optional[int] = None, maximum: Optional[int] = None) -> Dict[str, Any]:
    schema: Dict[str, Any] = {"type": "integer", "description": description}
    if minimum is not None:
        schema["minimum"] = minimum
    if maximum is not None:
        schema["maximum"] = maximum
    return schema


def _obj(properties: Dict[str, Any], required: Optional[List[str]] = None) -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


_QUERY_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "search_customers": _obj({"query": _str(), "limit": _int(minimum=1, maximum=50)}, ["query"]),
    "get_customer_profile": _obj({"customer_codigo": _str()}, ["customer_codigo"]),
    "get_customer_history": _obj(
        {"customer_codigo": _str(), "limit": _int(minimum=1, maximum=50)}, ["customer_codigo"]
    ),
    "get_customer_orders": _obj({"customer_codigo": _str(), "limit": _int(minimum=1, maximum=50)}, ["customer_codigo"]),
    "get_customer_interactions": _obj({"customer_codigo": _str()}, ["customer_codigo"]),
    "search_orders": _obj({"status": _str(), "client_codigo": _str(), "limit": _int(minimum=1, maximum=50)}),
    "get_order_status": _obj({"order_codigo": _str()}, ["order_codigo"]),
    "get_order_details": _obj({"order_codigo": _str()}, ["order_codigo"]),
    "get_delivery_status": _obj({"delivery_id": _str()}, ["delivery_id"]),
    "get_delivery_history": _obj({"status": _str(), "driver_id": _str(), "limit": _int(minimum=1, maximum=100)}),
    "get_driver_status": _obj({"driver_id": _str()}),
    "get_route_summary": _obj(
        {"route_id": _str(), "status": _str(), "driver_id": _str(), "limit": _int(minimum=1, maximum=50)}
    ),
    "get_sales_summary": _obj({"days": _int(minimum=1, maximum=365)}),
    "get_product_information": _obj({"product_codigo": _str(), "query": _str(), "limit": _int(minimum=1, maximum=50)}),
    "get_product_prices": _obj({"product_codigo": _str()}),
    "get_financial_summary": _obj({"days": _int(minimum=1, maximum=365)}),
    "get_cash_summary": _obj({}),
    "get_receivables_summary": _obj({}),
    "get_stock_summary": _obj({}),
    "get_stock_movements": _obj({"product_codigo": _str(), "limit": _int(minimum=1, maximum=100)}, ["product_codigo"]),
    "get_business_metrics": _obj({}),
    "get_delivery_rules": _obj({}),
    "get_pix_review_queue": _obj({"status": _str(), "limit": _int(minimum=1, maximum=50)}),
    "get_pix_report_analysis": _obj({"report_id": _str()}, ["report_id"]),
}

_PREP_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "draft_customer_message": _obj(
        {"purpose": _str(), "tone": _str()},
        ["purpose"],
    ),
    "draft_whatsapp_reply": _obj(
        {"intent_summary": _str(), "tone": _str()},
        ["intent_summary"],
    ),
    "prepare_customer_followup": _obj({"days_without_order": _int(minimum=1, maximum=365)}),
    "prepare_order": _obj(
        {
            "customer_codigo": _str(),
            "items": {
                "type": "array",
                "items": _obj({"product_codigo": _str(), "quantity": _int(minimum=1)}, ["product_codigo", "quantity"]),
            },
        },
        ["customer_codigo", "items"],
    ),
    "prepare_delivery_schedule": _obj({"status": _str(), "limit": _int(minimum=1, maximum=200)}),
    "prepare_route_plan": _obj({"limit": _int(minimum=1, maximum=200)}),
    "prepare_report": _obj({"days": _int(minimum=1, maximum=365)}),
    "prepare_campaign": _obj({"days_without_order": _int(minimum=1, maximum=730)}),
    "prepare_inventory_replenishment": _obj({}),
    "prepare_sales_quote": _obj(
        {
            "customer_codigo": _str(),
            "items": {
                "type": "array",
                "items": _obj({"product_codigo": _str(), "quantity": _int(minimum=1)}, ["product_codigo", "quantity"]),
            },
            "payment_method": _str(),
            "payment_timing": _str(),
            "installments": _int(minimum=1, maximum=2),
        },
        ["customer_codigo", "items"],
    ),
}

_CONTROLLED_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "create_sales_order": _obj(
        {
            "client_codigo": _str(),
            "items": {
                "type": "array",
                "items": _obj({"product_codigo": _str(), "quantity": _int(minimum=1)}, ["product_codigo", "quantity"]),
            },
            "payment_method": _str(),
            "payment_timing": _str(),
            "installments": _int(minimum=1, maximum=2),
        },
        ["client_codigo", "items"],
    ),
}

_PERMISSIONS = {
    "customer": "customer.read",
    "order": "order.read",
    "delivery": "ai.use",
    "commercial": "order.read",
    "product": "product.read",
    "financial": "finance.read",
    "stock": "inventory.read",
    "business": "ai.use",
    "delivery_rules": "order.read",
}

_GROUP_BY_TOOL = {
    "search_customers": "customer",
    "get_customer_profile": "customer",
    "get_customer_history": "customer",
    "get_customer_orders": "customer",
    "get_customer_interactions": "customer",
    "search_orders": "order",
    "get_order_status": "order",
    "get_order_details": "order",
    "get_delivery_status": "delivery",
    "get_delivery_history": "delivery",
    "get_driver_status": "delivery",
    "get_route_summary": "delivery",
    "get_sales_summary": "commercial",
    "get_product_information": "product",
    "get_product_prices": "product",
    "get_financial_summary": "financial",
    "get_cash_summary": "financial",
    "get_receivables_summary": "financial",
    "get_stock_summary": "stock",
    "get_stock_movements": "stock",
    "get_business_metrics": "business",
    "get_delivery_rules": "delivery_rules",
    "get_pix_review_queue": "financial",
    "get_pix_report_analysis": "financial",
}

_DESCRIPTIONS = {
    "search_customers": "Busca clientes ativos por nome, código, telefone, bairro ou e-mail.",
    "get_customer_profile": "Perfil do cliente com métricas de compra e pendências financeiras.",
    "get_customer_history": "Histórico do cliente: pedidos e metadados de atendimento.",
    "get_customer_orders": "Pedidos do cliente, mais recentes primeiro.",
    "get_customer_interactions": "Metadados das conversas de WhatsApp do cliente (sem conteúdo).",
    "search_orders": "Busca pedidos por status e/ou cliente.",
    "get_order_status": "Situação atual de um pedido.",
    "get_order_details": "Pedido com itens e preços.",
    "get_delivery_status": "Situação de uma entrega.",
    "get_delivery_history": "Entregas recentes por status/motorista.",
    "get_driver_status": "Motoristas e volume de entregas por status.",
    "get_route_summary": "Rotas registradas e seus status.",
    "get_sales_summary": "Resumo de vendas do período.",
    "get_product_information": "Dados cadastrais de produtos.",
    "get_product_prices": "Preços oficiais dos produtos.",
    "get_financial_summary": "Resumo financeiro do período (valores do backend).",
    "get_cash_summary": "Saldo e recebimentos do caixa.",
    "get_receivables_summary": "Contas a receber em aberto e vencidas.",
    "get_stock_summary": "Resumo de estoque e itens baixos.",
    "get_stock_movements": "Movimentações de estoque de um produto.",
    "get_business_metrics": "Indicadores gerais do negócio.",
    "draft_customer_message": "Gera rascunho de mensagem para o cliente (não envia).",
    "draft_whatsapp_reply": "Gera rascunho de resposta de WhatsApp (não envia).",
    "prepare_customer_followup": "Propõe clientes sem compra no período (não contata).",
    "prepare_order": "Monta rascunho de pedido com preços oficiais (não grava).",
    "prepare_delivery_schedule": "Propõe agenda das entregas pendentes (não altera).",
    "prepare_route_plan": "Propõe agrupamento de entregas por região (não altera rota).",
    "prepare_report": "Monta relatório com números oficiais do backend.",
    "prepare_campaign": "Propõe público de campanha (não envia; exige consentimento).",
    "prepare_inventory_replenishment": "Sugere compra de reposição (não movimenta estoque).",
    "get_delivery_rules": "Regras comerciais de entrega configuradas (taxa, pedido mínimo, bairros atendidos).",
    "prepare_sales_quote": "Monta orçamento com produtos, preços, estoque e taxa reais do backend (não grava).",
    "create_sales_order": "Cria pedido após confirmação; exige aprovação humana registrada.",
    "get_pix_review_queue": "Fila de declarações PIX para conferência humana (somente leitura).",
    "get_pix_report_analysis": "Analisa uma declaração PIX: valores esperados, saldo, referência duplicada e recomendação (somente leitura).",
}


def _build_specs() -> Dict[str, ToolSpec]:
    specs: Dict[str, ToolSpec] = {}
    for name, schema in _QUERY_SCHEMAS.items():
        group = _GROUP_BY_TOOL[name]
        specs[name] = ToolSpec(
            name=name,
            description=_DESCRIPTIONS[name],
            category=ToolCategory.QUERY,
            permission=_PERMISSIONS[group],
            allowed_roles=_ALL_STAFF,
            input_schema=schema,
            timeout_seconds=15.0,
            max_calls_per_hour=240,
        )
    for name, schema in _PREP_SCHEMAS.items():
        specs[name] = ToolSpec(
            name=name,
            description=_DESCRIPTIONS[name],
            category=ToolCategory.PREPARATION,
            permission="order.read" if name in ("prepare_sales_quote",) else "ai.use",
            allowed_roles=_ALL_STAFF,
            input_schema=schema,
            requires_confirmation=True,
            timeout_seconds=20.0,
            max_calls_per_hour=60,
        )
    for name, schema in _CONTROLLED_SCHEMAS.items():
        specs[name] = ToolSpec(
            name=name,
            description=_DESCRIPTIONS[name],
            category=ToolCategory.CONTROLLED_CHANGE,
            permission="order.create",
            allowed_roles=_ALL_STAFF,
            input_schema=schema,
            requires_confirmation=True,
            timeout_seconds=20.0,
            max_calls_per_hour=30,
        )
    return specs


class ToolRegistryError(Exception):
    def __init__(self, code: str, message: str = ""):
        self.code = code
        self.message = message or code
        super().__init__(f"{code}:{self.message}")


class AIToolRegistry:
    """Allowlist de ferramentas + validação de argumentos."""

    def __init__(
        self,
        specs: Optional[Dict[str, ToolSpec]] = None,
        handlers: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._specs = specs if specs is not None else _build_specs()
        self._handler_overrides = dict(handlers or {})

    def get(self, name: str) -> ToolSpec:
        spec = self._specs.get(name)
        if spec is None:
            raise ToolRegistryError("TOOL_NOT_FOUND", f"ferramenta desconhecida: {name}")
        return spec

    def has(self, name: str) -> bool:
        return name in self._specs

    def list_specs(self) -> List[ToolSpec]:
        return sorted(self._specs.values(), key=lambda s: (int(s.risk_level), s.name))

    def handlers(self) -> Dict[str, Any]:
        mapping = {
            name: HANDLERS[spec.handler_key] for name, spec in self._specs.items() if spec.handler_key in HANDLERS
        }
        mapping.update(self._handler_overrides)
        return mapping

    def validate_arguments(self, name: str, arguments: Dict[str, Any]) -> List[str]:
        spec = self.get(name)
        if not isinstance(arguments, dict):
            return ["arguments deve ser um objeto JSON"]
        return self._validate(arguments, spec.input_schema)

    # ── validação JSON-Schema (subconjunto usado pelo projeto) ──
    def _validate(self, value: Any, schema: Dict[str, Any], path: str = "") -> List[str]:
        expected = schema.get("type")
        if expected and not self._type_ok(value, expected):
            return [f"{path or 'valor'} deve ser {expected}"]

        if expected == "object":
            return self._validate_object(value, schema, path)
        if expected == "array":
            return self._validate_array(value, schema, path)
        if expected in ("string", "integer", "number"):
            return self._validate_scalar(value, schema, path, expected)
        return []

    def _validate_object(self, value: Dict[str, Any], schema: Dict[str, Any], path: str) -> List[str]:
        errors: List[str] = []
        prefix = f"{path}." if path else ""
        for field in schema.get("required", []):
            if field not in value:
                errors.append(f"campo obrigatório ausente: {prefix}{field}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    errors.append(f"campo não permitido: {prefix}{key}")
        for key, child in value.items():
            if key in properties:
                errors.extend(self._validate(child, properties[key], f"{prefix}{key}"))
        return errors

    def _validate_array(self, value: List[Any], schema: Dict[str, Any], path: str) -> List[str]:
        item_schema = schema.get("items")
        if not item_schema:
            return []
        errors: List[str] = []
        for index, item in enumerate(value):
            errors.extend(self._validate(item, item_schema, f"{path}[{index}]"))
        return errors

    def _validate_scalar(self, value: Any, schema: Dict[str, Any], path: str, expected: str) -> List[str]:
        errors: List[str] = []
        enum = schema.get("enum")
        if enum is not None and value not in enum:
            errors.append(f"{path} deve ser um de {enum}")
        if expected == "string":
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                errors.append(f"{path} excede {schema['maxLength']} caracteres")
            return errors
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            errors.append(f"{path} deve ser >= {minimum}")
        if maximum is not None and value > maximum:
            errors.append(f"{path} deve ser <= {maximum}")
        return errors

    @staticmethod
    def _type_ok(value: Any, expected: str) -> bool:
        if expected == "string":
            return isinstance(value, str)
        if expected == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if expected == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if expected == "boolean":
            return isinstance(value, bool)
        if expected == "array":
            return isinstance(value, list)
        if expected == "object":
            return isinstance(value, dict)
        return True


def default_registry() -> AIToolRegistry:
    return AIToolRegistry()
