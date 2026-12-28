"""Códigos de produtos retirados do catálogo comercial.

O P45 (código legado ``000003``) saiu do catálogo ativo e sua linha histórica
é preservada (produto, estoque, movimentos, pedidos). O código não pode ser
reutilizado por um produto novo, mesmo em instalações onde a linha do P45 não
exista.
"""

from __future__ import annotations

import re
import unicodedata

RETIRED_PRODUCT_CODES: tuple[str, ...] = ("000003",)
MANDATORY_BLOCKED_PRODUCT_TERMS: tuple[str, ...] = ("P45",)

_TERM_SPLIT_RE = re.compile(r"[^A-Z0-9]+")


def _norm_text(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.upper().strip()


def _tokenize(value: object) -> list[str]:
    return [tok for tok in _TERM_SPLIT_RE.split(_norm_text(value)) if tok]


def is_retired_product_code(codigo: object) -> bool:
    """True quando o código pertence a um produto retirado/histórico."""
    text = str(codigo or "").strip()
    return any(text == retired for retired in RETIRED_PRODUCT_CODES)


def matches_product_term(codigo: object, nome: object, tipo: object, term: str) -> bool:
    """Compara termo por igualdade exata ou token exato (P45 != P450)."""
    haystacks = [_norm_text(codigo), _norm_text(nome), _norm_text(tipo)]
    term_norm = _norm_text(term)
    if not term_norm:
        return False
    tokens: set[str] = set()
    for value in haystacks:
        tokens.update(_tokenize(value))
    term_tokens = _tokenize(term_norm)
    if term_norm in haystacks:
        return True
    if len(term_tokens) == 1:
        return term_tokens[0] in tokens
    return bool(term_tokens) and all(tok in tokens for tok in term_tokens)


def matches_p45_term(codigo: object, nome: object, tipo: object) -> bool:
    """True quando o produto casa com o termo comercial obrigatório P45."""
    return any(
        matches_product_term(codigo, nome, tipo, term)
        for term in MANDATORY_BLOCKED_PRODUCT_TERMS
    )
