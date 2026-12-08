"""Política de retenção de conversas do WhatsApp (P0 — proteção de dados).

Regra central: **conversa só é descartável quando está encerrada, processada
e sem valor comercial/legal**. Tudo o que pode virar pedido, disputa,
comprovante ou obrigação de guarda fica protegido — mesmo que esteja antigo.

A política é pura (sem banco, sem relógio global) para ser testável e para
que a decisão não dependa do endpoint que a chama.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

# Status em que a conversa ainda está em andamento ou depende de humano.
PROTECTED_STATUSES = frozenset(
    {
        "HUMAN_PENDING",
        "HUMAN_ACTIVE",
        "AWAITING_CONFIRMATION",
        "BUILDING_ORDER",
        "BROWSING",
    }
)

# Status elegíveis a descarte (desde que as demais regras permitam).
DISPOSABLE_STATUSES = frozenset({"CLOSED", "ORDER_CREATED", "IDLE"})

# Palavras que transformam a conversa em evidência potencial. Comparadas
# sem acento e em minúsculas.
PROTECTED_KEYWORDS = (
    "reclama",
    "defeito",
    "estorno",
    "devolu",
    "processo",
    "advogado",
    "procon",
    "juizado",
    "nota fiscal",
    "comprovante",
    "pix",
    "pagamento",
    "troca",
    "garantia",
    "disputa",
    "cobranca",
)

PROTECTED = "PROTECTED"
DISPOSABLE = "DISPOSABLE"
KEEP = "KEEP"


@dataclass(frozen=True)
class RetentionPolicy:
    days: int = 7

    def __post_init__(self) -> None:
        if self.days < 1:
            raise ValueError("retention days must be >= 1")

    @property
    def cutoff(self) -> datetime:
        return datetime.utcnow() - timedelta(days=self.days)


@dataclass(frozen=True)
class Decision:
    classification: str
    reason: str


def _normalize(text: str) -> str:
    return (
        text.lower()
        .replace("á", "a")
        .replace("à", "a")
        .replace("â", "a")
        .replace("ã", "a")
        .replace("é", "e")
        .replace("ê", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ô", "o")
        .replace("õ", "o")
        .replace("ú", "u")
        .replace("ç", "c")
    )


def contains_protected_keyword(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    normalized = _normalize(text)
    for keyword in PROTECTED_KEYWORDS:
        if keyword in normalized:
            return keyword
    return None


def classify(
    *,
    status: Optional[str],
    last_message_at: Optional[datetime],
    last_message: Optional[str],
    has_client: bool,
    draft_json: Optional[str],
    policy: RetentionPolicy,
    now: Optional[datetime] = None,
) -> Decision:
    """Classifica UMA conversa. Nunca apaga; apenas decide."""
    now = now or datetime.utcnow()
    state = (status or "").upper()

    if draft_json:
        return Decision(PROTECTED, "rascunho de pedido em andamento")
    if has_client:
        return Decision(PROTECTED, "conversa vinculada a cliente cadastrado")
    if state in PROTECTED_STATUSES:
        return Decision(PROTECTED, f"status {state} exige atendimento/acompanhamento")
    keyword = contains_protected_keyword(last_message)
    if keyword:
        return Decision(PROTECTED, f"conteúdo sensível/comercial ('{keyword}')")
    if state not in DISPOSABLE_STATUSES:
        return Decision(KEEP, f"status {state or 'desconhecido'} não é elegível a descarte")
    if last_message_at is None:
        return Decision(KEEP, "sem data de última mensagem — não é possível provar antiguidade")
    if last_message_at >= now - timedelta(days=policy.days):
        return Decision(KEEP, f"última mensagem há menos de {policy.days} dias")
    return Decision(DISPOSABLE, f"{state} encerrada e sem movimento há {policy.days}+ dias")
