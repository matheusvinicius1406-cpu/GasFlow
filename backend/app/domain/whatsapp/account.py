"""WhatsApp Account — associação autoritativa conta → tenant (P0 multiempresa).

O gateway WhatsApp (Node) conhece sessões por `account_id`, mas não conhece
empresas. A autoridade sobre "de quem é esta conta" vive no backend, em
`whatsapp_accounts`, porque é aqui que existe o modelo de tenant.

Regra central: **o cliente nunca escolhe o tenant**. O gateway apresenta
`account_id` + credencial; o backend resolve a conta, valida a credencial e
deriva o `tenant_id` da linha. Um `tenant_id` enviado no corpo da requisição é
ignorado — não existe caminho de código que o aceite.

Credenciais
-----------
Cada conta tem a sua própria chave de serviço (32 bytes aleatórios, base64url).
O banco guarda apenas o SHA-256; a chave em claro só existe no momento da
criação/rotação e no ambiente do gateway. SHA-256 sem custo computacional é
adequado aqui (diferente de senha humana): o segredo tem 256 bits de entropia,
então não há ataque de dicionário a desacelerar — o que importa é comparação
em tempo constante e rotação barata.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional
import base64
import hashlib
import hmac
import secrets


class WhatsAppAccountStatus(str, Enum):
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


#: Prefixo do token, para o operador identificar a chave sem expô-la.
KEY_PREFIX_LEN = 12


def generate_service_key() -> str:
    """Gera uma chave de serviço com 256 bits de entropia."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")


def hash_service_key(key: str) -> str:
    """SHA-256 hex da chave. É o único formato que vai para o banco."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def key_prefix(key: str) -> str:
    """Trecho inicial da chave, para exibição e auditoria (nunca a chave)."""
    return key[:KEY_PREFIX_LEN]


def verify_service_key(presented: Optional[str], stored_hash: Optional[str]) -> bool:
    """Compara a chave apresentada com o hash guardado, em tempo constante.

    Fail-closed: qualquer lado ausente/vazio recusa. Compara o *hash* da chave
    apresentada com o hash guardado, então o comprimento das strings comparadas
    é sempre o mesmo (64) e não vaza nada sobre a chave.
    """
    if not presented or not stored_hash:
        return False
    try:
        candidate = hash_service_key(presented)
    except Exception:
        return False
    return hmac.compare_digest(candidate, stored_hash)


@dataclass
class WhatsAppAccount:
    """Conta WhatsApp pertencente a exatamente um tenant."""

    account_id: str = ""
    tenant_id: str = ""
    label: str = ""
    status: WhatsAppAccountStatus = WhatsAppAccountStatus.ACTIVE
    phone_number: Optional[str] = None
    key_hash: str = ""
    key_prefix: str = ""
    persisted_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None

    @property
    def is_active(self) -> bool:
        return self.status == WhatsAppAccountStatus.ACTIVE

    def owns(self, other_tenant_id: Optional[str]) -> bool:
        """A conta pertence ao tenant informado? Base do isolamento por rota."""
        return bool(other_tenant_id) and self.tenant_id == other_tenant_id
