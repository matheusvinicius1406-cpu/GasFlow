"""IntentRouter — identifica intenção e extrai entidades em português do Brasil.

Determinístico (sem custo de provedor). A extração é conservadora: só reconhece
o que está escrito na mensagem e nunca completa dados faltantes. O backend
(resolução de produto, preço, estoque e regras de entrega) é a fonte da verdade.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.application.ai.privacy_guard import AIPrivacyGuard

INTENT_SALES_QUOTE = "sales.quote"
INTENT_SALES_CONFIRM = "sales.confirm"
INTENT_SALES_CANCEL = "sales.cancel"
INTENT_GENERAL = "general"

_PRODUCT_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("p45", re.compile(r"\bp\s*45\b")),
    ("p13", re.compile(r"\bp\s*13\b")),
    ("p13", re.compile(r"\b(?:gas|glp|botijao|botijoes|botijoes)\b")),
    ("water", re.compile(r"\b(?:agua|aguas|galao|galoes)\b|\b20\s*l\b|\b20\s*litros\b")),
)

_WORD_NUMBERS = {
    "um": 1,
    "uma": 1,
    "dois": 2,
    "duas": 2,
    "tres": 3,
    "quatro": 4,
    "cinco": 5,
    "seis": 6,
    "sete": 7,
    "oito": 8,
    "nove": 9,
    "dez": 10,
}

_QTY_PATTERNS: Tuple[re.Pattern, ...] = (
    re.compile(r"\b(\d{1,2})\s*x\b"),
    re.compile(r"\bx\s*(\d{1,2})\b"),
    re.compile(r"\b(\d{1,2})\s*(?:unidades?|unid|un|botijoes|botijoes|botijao|galao|galoes|caixas?)\b"),
    re.compile(r"\b(?:quero|preciso|manda|mande|separa|separe|reserva|reserve)\s+(?:de\s+)?(\d{1,2})\b"),
    re.compile(r"\b(\d{1,2})\s+(?:p\s*13|p\s*45|agua|aguas|gas|galao|galoes)\b"),
    re.compile(r"\b(?:quero|preciso|manda|mande|separa|separe|reserva|reserve)\s+(?:de\s+)?(um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez)\b"),
)

_ADDRESS_STREET_RE = re.compile(
    r"\b((?:rua|avenida|av\.?|travessa|alameda|praca|estrada)\s+[a-z0-9\.\s]+?)(?=\s*(?:,|\bn[uºo]?\.?\s*\d|\bnumero\b|\s\d|$))"
)
_ADDRESS_NUMBER_RE = re.compile(r"\b(?:numero|n[uoºo]?\.?)\s*([0-9]{1,6}[a-z]?)\b")
_ADDRESS_NUMBER_COMMA_RE = re.compile(r",\s*([0-9]{1,6}[a-z]?)\b")
_ADDRESS_NEIGHBORHOOD_RE = re.compile(r"\bbairro\s+([a-z0-9\s]+?)(?=\s*(?:,|;|$))")
_PHONE_RE = re.compile(r"(?:\+?55[\s-]?)?(?:\(?\d{2}\)?[\s-]?)?9?\d{4}[\s-]?\d{4}")

_CONFIRM_WORDS = (
    "confirmo",
    "confirmar",
    "confirmado",
    "pode confirmar",
    "pode criar",
    "pode fazer",
    "pode fechar",
    "fechar pedido",
    "faz o pedido",
    "faz sim",
    "autorizo",
    "prosseguir",
    "sim",
    "ok",
)
_CANCEL_WORDS = ("cancelar", "cancela", "nao quero", "desisti", "esquece", "deixa pra la")
_REMOVE_RE = re.compile(
    r"\b(?:remova|remover|remove|tira|tirar|retire|retirar|exclua|excluir|sem)"
    r"(?:\s+(?:o|a|os|as|um|uma|de|do|da))?\s*$"
)
_QUOTE_HINTS = ("pedido", "orcamento", "comprar", "quero", "preciso", "manda", "mande", "entrega")


def normalize(text: str) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", raw.lower()).strip()


@dataclass
class RouteDecision:
    intent: str
    confidence: float
    entities: Dict[str, object] = field(default_factory=dict)
    flags: List[str] = field(default_factory=list)
    agent: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "intent": self.intent,
            "confidence": self.confidence,
            "entities": self.entities,
            "flags": list(self.flags),
            "agent": self.agent,
        }


class IntentRouter:
    def __init__(self, privacy_guard: Optional[AIPrivacyGuard] = None) -> None:
        self._privacy = privacy_guard or AIPrivacyGuard()

    def route(self, message: str, session: Optional[Dict] = None) -> RouteDecision:  # noqa: C901
        session = session or {}
        norm = normalize(message)
        flags = self._privacy.detect_injection(message)
        entities: Dict[str, object] = {}

        items = extract_items(norm)
        address = extract_address(norm)
        phone = extract_phone(message)
        if items:
            entities["items"] = items
        removals = extract_removals(norm)
        if removals:
            entities["remove_items"] = removals
        if address:
            entities["address"] = address
        if phone:
            entities["phone"] = phone
        entities.update(extract_payment(norm))

        if _is_cancel(norm):
            return RouteDecision(INTENT_SALES_CANCEL, 0.9, entities, flags)

        pending = bool(session.get("pending_confirmation") or session.get("quote"))
        if _is_confirm(norm) and (pending or len(norm) <= 30):
            return RouteDecision(INTENT_SALES_CONFIRM, 0.9, entities, flags)

        # Resposta curta a uma pergunta de quantidade pendente (ex.: "2").
        if not items:
            bare_qty = _bare_quantity(norm)
            state_items = session.get("items") or {}
            missing_qty = [key for key, qty in state_items.items() if int(qty or 0) <= 0]
            if bare_qty and len(missing_qty) == 1:
                entities["items"] = [{"product_key": missing_qty[0], "quantity": bare_qty}]
                return RouteDecision(INTENT_SALES_QUOTE, 0.85, entities, flags)

        # Intenção PIX de conferência tem prioridade: "conferir pix do pedido"
        # não pode ser roteado como orçamento comercial.
        pix_intent = _domain_intent(norm)
        if pix_intent and pix_intent.startswith("pix."):
            return RouteDecision(pix_intent, 0.8, entities, flags)

        if items or _has_quote_hint(norm) or address:
            return RouteDecision(INTENT_SALES_QUOTE, 0.85 if items else 0.6, entities, flags)

        domain_intent = pix_intent or _domain_intent(norm)
        if domain_intent:
            return RouteDecision(domain_intent, 0.7, entities, flags)

        return RouteDecision(INTENT_GENERAL, 0.3, entities, flags)


_DOMAIN_INTENTS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("pix.review", re.compile(r"\b(?:pix|comprovante|declaracao\s+de\s+pagamento|conferencia\s+pix|conferir\s+pix)\b")),
    ("pix.reconciliation", re.compile(r"\b(?:conciliacao\s+pix|divergencia\s+pix|referencia\s+duplicada)\b")),
    ("inventory.low_stock", re.compile(r"\b(?:estoque\s+baixo|falta\s+de\s+estoque|sem\s+estoque|produtos?\s+em\s+falta)\b")),
    ("inventory.query", re.compile(r"\b(?:estoque|inventario|saldo\s+de\s+produto)\b")),
    ("inventory.replenish", re.compile(r"\b(?:reposicao|repor\s+estoque|abastecimento)\b")),
    ("finance.summary", re.compile(r"\b(?:financeiro|faturamento|recebimentos?|a\s+receber|contas\s+a\s+receber|caixa)\b")),
    ("finance.report", re.compile(r"\b(?:relatorio\s+financeiro|fechamento)\b")),
    ("logistics.routes", re.compile(r"\b(?:rota|rotas|rota\s+otimizada|planejar\s+entregas?)\b")),
    ("logistics.deliveries", re.compile(r"\b(?:entregas?\s+pendentes?|agenda\s+de\s+entregas?|logistica)\b")),
    ("drivers.deliveries", re.compile(r"\b(?:minhas\s+entregas?|entregas?\s+atribuidas?|sou\s+entregador)\b")),
    ("drivers.status", re.compile(r"\b(?:status\s+do\s+entregador|entregadores?\s+online)\b")),
    ("manager.metrics", re.compile(r"\b(?:indicadores?|metricas?|desempenho|gargalo|tendencias?|como\s+estao\s+as\s+vendas)\b")),
    ("manager.report", re.compile(r"\b(?:relatorio\s+gerencial|resumo\s+gerencial|resumo\s+do\s+dia)\b")),
    ("procurement.replenish", re.compile(r"\b(?:sugestao\s+de\s+compra|sugerir\s+compra|o\s+que\s+comprar|lista\s+de\s+compras)\b")),
    ("orders.status", re.compile(r"\b(?:status\s+do\s+pedido|situacao\s+do\s+pedido|acompanhar\s+pedido|onde\s+esta\s+meu\s+pedido)\b")),
    ("orders.query", re.compile(r"\b(?:consultar\s+pedidos?|buscar\s+pedidos?|ultimos\s+pedidos?)\b")),
    ("support.complaint", re.compile(r"\b(?:reclamacao|reclamar|problema\s+com\s+o\s+pedido|atendente\s+humano|falar\s+com\s+uma\s+pessoa)\b")),
    ("support.followup", re.compile(r"\b(?:acompanhar\s+solicitacao|meu\s+atendimento|historico\s+do\s+cliente)\b")),
)


def _domain_intent(norm: str) -> Optional[str]:
    for intent, pattern in _DOMAIN_INTENTS:
        if pattern.search(norm):
            return intent
    return None


def _bare_quantity(norm: str) -> Optional[int]:
    if re.fullmatch(r"\d{1,2}", norm):
        value = int(norm)
        return value if value > 0 else None
    return _WORD_NUMBERS.get(norm)


def _has_quote_hint(norm: str) -> bool:
    return any(re.search(rf"\b{re.escape(term)}\b", norm) for term in _QUOTE_HINTS)


def _is_confirm(norm: str) -> bool:
    if len(norm) > 80:
        return False
    return any(re.search(rf"\b{re.escape(term)}\b", norm) for term in _CONFIRM_WORDS)


def _is_cancel(norm: str) -> bool:
    return any(re.search(rf"\b{re.escape(term)}\b", norm) for term in _CANCEL_WORDS)


def extract_payment(norm: str) -> Dict[str, object]:
    """Forma de pagamento, momento e parcelas citados explicitamente."""
    method: Optional[str] = None
    for candidate, pattern in (
        ("DEBITO", re.compile(r"\b(?:debito|cartao\s+de\s+debito)\b")),
        ("CREDITO", re.compile(r"\b(?:credito|cartao)\b")),
        ("PIX", re.compile(r"\bpix\b")),
        ("DINHEIRO", re.compile(r"\b(?:dinheiro|cash|em\s+especie)\b")),
    ):
        if pattern.search(norm):
            method = candidate
            break
    if method is None:
        return {}
    result: Dict[str, object] = {"payment_method": method}
    if re.search(r"\b(?:antecipad[oa]|prepago|pre-pago|prepaid|pago\s+antecipadamente)\b", norm):
        result["payment_timing"] = "PREPAID"
    installments: Optional[int] = None
    match = re.search(r"\b(?:em\s+)?([12])\s*(?:x|vezes)\b", norm)
    if match:
        installments = int(match.group(1))
    elif re.search(r"\b(?:duas?|dois)\s+vezes\b", norm):
        installments = 2
    elif re.search(r"\bparcelad[oa]\s+em\s+2\b", norm):
        installments = 2
    if installments is not None:
        result["installments"] = installments
    return result


def extract_removals(norm: str) -> List[str]:
    """Produtos que o usuário pediu explicitamente para remover do pedido."""
    removals: List[str] = []
    for key, pattern in _PRODUCT_PATTERNS:
        for match in pattern.finditer(norm):
            prefix = norm[max(0, match.start() - 25) : match.start()]
            if _REMOVE_RE.search(prefix) and key not in removals:
                removals.append(key)
    return removals


def extract_items(norm: str) -> List[Dict[str, object]]:  # noqa: C901
    """Detecta produtos (p13, water, p45) e quantidades explícitas."""
    mentions: List[Tuple[int, str]] = []
    for key, pattern in _PRODUCT_PATTERNS:
        for match in pattern.finditer(norm):
            mentions.append((match.start(), key))
    if not mentions:
        return []
    mentions.sort()

    # Remove menção redundante de "gás p45"/"gas p13": p45 vence no mesmo trecho.
    if any(key == "p45" for _, key in mentions):
        mentions = [(pos, key) for pos, key in mentions if key == "p45"]

    quantities: List[Tuple[int, int]] = []
    for pattern in _QTY_PATTERNS:
        for match in pattern.finditer(norm):
            token = match.group(1)
            qty = int(token) if token.isdigit() else _WORD_NUMBERS.get(token)
            if qty and qty > 0:
                quantities.append((match.start(), qty))

    # Quantidade escrita por extenso perto de um produto ("dois p13").
    for match in re.finditer(r"\b(um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez)\b", norm):
        qty = _WORD_NUMBERS[match.group(1)]
        if any(abs(match.start() - pos) <= 25 for pos, _ in mentions):
            quantities.append((match.start(), qty))

    merged: Dict[str, int] = {}
    assigned: Dict[str, bool] = {}
    for pos, key in mentions:
        if key in assigned:
            continue
        nearest: Optional[Tuple[int, int]] = None
        for qpos, qty in quantities:
            distance = abs(qpos - pos)
            if nearest is None or distance < nearest[0]:
                nearest = (distance, qty)
        if nearest is not None and (len(mentions) == 1 or nearest[0] <= 40):
            merged[key] = merged.get(key, 0) + nearest[1]
        else:
            merged.setdefault(key, 0)
        assigned[key] = True

    return [{"product_key": key, "quantity": merged[key]} for key in merged]


def extract_address(norm: str) -> Dict[str, str]:
    address: Dict[str, str] = {}
    street = _ADDRESS_STREET_RE.search(norm)
    if street:
        value = street.group(1).strip(" ,.;")
        if value:
            address["rua"] = value.upper()
    number = _ADDRESS_NUMBER_RE.search(norm)
    if not number:
        number = _ADDRESS_NUMBER_COMMA_RE.search(norm)
    if number:
        address["numero"] = number.group(1)
    neighborhood = _ADDRESS_NEIGHBORHOOD_RE.search(norm)
    if neighborhood:
        value = neighborhood.group(1).strip(" ,.;")
        if value:
            address["bairro"] = value.upper()
    return address


def extract_phone(raw_message: str) -> Optional[str]:
    match = _PHONE_RE.search(raw_message or "")
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(0))
    if len(digits) < 10 or len(digits) > 13:
        return None
    return digits
