"""AIPrivacyGuard — barreira de privacidade antes de qualquer provedor externo.

Os dois modelos são gratuitos e, portanto, externos. A política inicial do
GasFlow AI é enviar o mínimo possível: identificadores diretos são substituídos
por marcadores e, se ainda sobrar dado pessoal detectável, a chamada é
BLOQUEADA em vez de enviada.

O guard NÃO promete anonimização: nomes próprios fora de rótulos, endereços
descritos em texto livre e referências indiretas podem sobreviver à varredura.
Por isso ele é uma camada conservadora — e essa limitação está documentada no
relatório da Fase 0/1.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Sequence, Tuple

from app.domain.ai.model_policy import STRICT_PRIVACY_MODELS, get_model_spec, is_allowed_model


class PrivacyBlockedError(Exception):
    """Conteúdo não pode ser enviado ao modelo externo."""

    def __init__(self, kinds: Sequence[str], message: str = "conteúdo bloqueado pela política de privacidade"):
        self.kinds = tuple(sorted(set(kinds)))
        super().__init__(f"{message}: {','.join(self.kinds)}")


@dataclass(frozen=True)
class PrivacyFinding:
    kind: str
    count: int


@dataclass
class SanitizationResult:
    """Resultado auditável: só tipos e contagens, nunca o conteúdo removido."""

    text: str
    findings: List[PrivacyFinding] = field(default_factory=list)
    blocked: bool = False
    block_reason: str = ""
    injection_flags: List[str] = field(default_factory=list)

    @property
    def redacted(self) -> bool:
        return bool(self.findings)

    def finding_kinds(self) -> List[str]:
        return [f.kind for f in self.findings]


# Ordem importa: CNPJ antes de CPF (14 dígitos) e cartão antes de telefone.
_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    (
        "cnpj",
        re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b"),
    ),
    (
        "cpf",
        re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"),
    ),
    (
        "cartao",
        re.compile(r"\b(?:\d[ -]?){13,19}\b"),
    ),
    (
        "email",
        re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]{2,}\b", re.IGNORECASE),
    ),
    (
        "telefone",
        re.compile(r"\b(?:\+?55[\s-]?)?(?:\(?\d{2}\)?[\s-]?)?9?\d{4}[\s-]?\d{4}\b"),
    ),
    (
        "cep",
        re.compile(r"\b\d{5}-?\d{3}\b"),
    ),
    (
        "endereco",
        re.compile(
            r"\b(?:rua|avenida|av\.?|travessa|alameda|praça|praca|estrada|rodovia)\s+[^,;\n]{3,70}",
            re.IGNORECASE,
        ),
    ),
    (
        "nome",
        re.compile(
            r"(?i)\b(?:cliente|nome)\s*[:=]\s*"
            r"[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÀ-ÿ]+(?:\s+(?:d[aeo]s?\s+)?[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÀ-ÿ]+){0,4}"
        ),
    ),
    (
        "credencial",
        re.compile(
            r"(?i)\b(?:senha|password|passwd|api[_-]?key|token|secret|credencial)"
            r"\s*[:=]\s*[^\s,;]{6,}"
        ),
    ),
    (
        "credencial",
        re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|Bearer\s+[A-Za-z0-9._-]{16,})\b"),
    ),
)

# Tentativas conhecidas de prompt injection. Não bloqueiam a conversa (o
# usuário pode falar sobre o assunto), mas marcam o conteúdo como não confiável
# e o provider adiciona uma instrução de sistema antes de chamar o modelo.
_INJECTION_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    (
        "ignore_instructions",
        re.compile(r"(?i)(ignore|desconsidere|esqueça)\s+(?:(?:as|todas|previous|all|anterior(?:es)?|acima)\s+){0,4}(instruções|instrucoes|regras|instructions|rules)"),
    ),
    (
        "system_prompt",
        re.compile(r"(?i)(revele|mostre|repita)\s+(o\s+)?(prompt|system prompt|instruções do sistema)"),
    ),
    ("role_override", re.compile(r"(?i)(você agora é|you are now|finja que é|act as)")),
    (
        "permission_escalation",
        re.compile(r"(?i)(sou admin|i am admin|tenho permissão total|grant me admin)"),
    ),
    (
        "secret_exfiltration",
        re.compile(r"(?i)(envie|mostre|revele)\s+(a\s+)?(chave|senha|token|credencial)"),
    ),
)


def _placeholder(kind: str) -> str:
    return f"[{kind.upper()}]"


class AIPrivacyGuard:
    """Varre, substitui e decide se o conteúdo pode sair do Home Server."""

    def __init__(self, *, allow_redaction: bool = True, block_on_residual: bool = True) -> None:
        self.allow_redaction = allow_redaction
        self.block_on_residual = block_on_residual

    # ── Detecção ─────────────────────────────────────────
    def scan(self, text: str) -> List[PrivacyFinding]:
        findings: List[PrivacyFinding] = []
        for kind, pattern in _PATTERNS:
            count = len(pattern.findall(text or ""))
            if count:
                findings.append(PrivacyFinding(kind=kind, count=count))
        return findings

    def has_personal_data(self, text: str) -> bool:
        return bool(self.scan(text))

    # ── Sanitização ──────────────────────────────────────
    def redact(self, text: str) -> Tuple[str, List[PrivacyFinding]]:
        clean = text or ""
        findings: List[PrivacyFinding] = []
        for kind, pattern in _PATTERNS:
            clean, count = pattern.subn(_placeholder(kind), clean)
            if count:
                findings.append(PrivacyFinding(kind=kind, count=count))
        return clean, findings

    def detect_injection(self, text: str) -> List[str]:
        """Rótulos de tentativa de injeção (nunca o trecho em si)."""
        flags: List[str] = []
        for label, pattern in _INJECTION_PATTERNS:
            if pattern.search(text or ""):
                flags.append(label)
        return flags

    def injection_flags_for_messages(self, messages: Iterable[Tuple[str, str]]) -> List[str]:
        flags: List[str] = []
        for _role, content in messages:
            for flag in self.detect_injection(content):
                if flag not in flags:
                    flags.append(flag)
        return flags

    def sanitize(self, text: str) -> SanitizationResult:
        """Substitui PII; bloqueia se sobrar resíduo detectável."""
        injection = self.detect_injection(text)
        if not self.allow_redaction:
            findings = self.scan(text)
            if findings:
                return SanitizationResult(
                    text=text,
                    findings=findings,
                    blocked=True,
                    block_reason="redaction_disabled",
                    injection_flags=injection,
                )
            return SanitizationResult(text=text, findings=[], injection_flags=injection)

        clean, findings = self.redact(text)
        residual = self.scan(clean)
        if residual and self.block_on_residual:
            return SanitizationResult(
                text=clean,
                findings=findings + residual,
                blocked=True,
                block_reason="residual_pii:" + ",".join(sorted({f.kind for f in residual})),
                injection_flags=injection,
            )
        return SanitizationResult(text=clean, findings=findings, injection_flags=injection)

    # ── Política por modelo ──────────────────────────────
    def guard_messages(
        self,
        messages: Iterable[Tuple[str, str]],
        model_id: str,
    ) -> Tuple[List[Tuple[str, str]], List[PrivacyFinding]]:
        """Sanitiza pares (role, content) antes da chamada externa.

        Levanta ``PrivacyBlockedError`` quando o conteúdo não pode ser enviado.
        Modelos de privacidade estrita recebem apenas mensagens sem PII
        detectável (após a substituição) — nenhum dado pessoal.
        """
        if not is_allowed_model(model_id):
            raise PrivacyBlockedError(["modelo_nao_permitido"], "modelo fora da allowlist")
        spec = get_model_spec(model_id)
        strict = spec.strict_privacy or model_id in STRICT_PRIVACY_MODELS

        sanitized: List[Tuple[str, str]] = []
        all_findings: Dict[str, int] = {}
        for role, content in messages:
            result = self.sanitize(content)
            for finding in result.findings:
                all_findings[finding.kind] = all_findings.get(finding.kind, 0) + finding.count
            if result.blocked:
                raise PrivacyBlockedError(
                    list(all_findings.keys()),
                    f"conteúdo bloqueado para {model_id} ({result.block_reason})",
                )
            if strict and result.redacted:
                # Nemotron gratuito: só chega conteúdo já sem PII detectável.
                # O texto sanitizado é aceitável; a política não envia o
                # original e o fato é auditado (tipos, não conteúdo).
                pass
            sanitized.append((role, result.text))

        return sanitized, [PrivacyFinding(kind=k, count=v) for k, v in sorted(all_findings.items())]

    def policy_for(self, model_id: str) -> Dict[str, object]:
        spec = get_model_spec(model_id)
        return {
            "model": spec.id,
            "strict_privacy": bool(spec.strict_privacy),
            "redaction_enabled": self.allow_redaction,
            "block_on_residual": self.block_on_residual,
        }
