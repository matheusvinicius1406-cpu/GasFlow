"""Service Credential — identidade de máquina-para-máquina fora do WhatsApp.

Por que esta tabela existe
-------------------------
O `084e0e7` passou a exigir `X-GasFlow-Account` + `X-GasFlow-Key` resolvidos em
`whatsapp_accounts`. Isso é certo para o GATEWAY (a operação é WhatsApp e o
tenant vem da conta), mas quebrou os demais consumidores internos:

- o agente de impressão do Desktop mandava só a chave e passou a receber 401;
- o relay de localização usava a chave GLOBAL e, pior, aceitava `tenant_id` no
  corpo — o cliente escolhia a empresa.

Cada serviço interno recebe, aqui, a sua própria credencial:

- **identidade individual** (`name` único: `print`, `relay`, …);
- **tenant resolvido pelo servidor** a partir do registro — o corpo da
  requisição nunca participa da decisão;
- **escopo explícito** (`scopes`): a credencial de impressão não alcança
  nada de WhatsApp e vice-versa (menor privilégio);
- **rotação e revogação** com efeito imediato (mesmo mecanismo de
  `whatsapp_accounts`: hash no banco, comparação em tempo constante).

Credenciais de serviço NÃO são roles de usuário: `SystemRole.SERVICE` não é
persistida em `auth_roles` e esta tabela não concede permissão nenhuma além
do escopo registrado.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import FrozenSet, List, Optional, Sequence


class ServiceCredentialStatus(str, Enum):
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


#: Prefixo exibido em auditoria — nunca a chave inteira.
KEY_PREFIX_LEN = 12

#: Escopos conhecidos. Escopo fora desta lista é erro de cadastro, não
#: "qualquer coisa" — é o que impede um `register(..., scopes=["*"])`.
SCOPE_PRINTER_AGENT = "printer.agent"
SCOPE_DRIVER_RELAY = "driver.relay"
#: Agente de integrações (scraping autenticado de sites de revendas). Escopo
#: mínimo que só alcança a entrega de credenciais das integrações do próprio
#: tenant e o envio do lote extraído (`sync-run`), nunca CRUD de integrações.
SCOPE_INTEGRATION_AGENT = "integration.agent"
KNOWN_SCOPES: FrozenSet[str] = frozenset(
    {SCOPE_PRINTER_AGENT, SCOPE_DRIVER_RELAY, SCOPE_INTEGRATION_AGENT}
)

#: Prefixo das credenciais de DISPOSITIVO (modo central). O nome é derivado do
#: `device_id` informado pelo administrador, então dois tenants não podem
#: registrar o mesmo dispositivo — `name` é único globalmente.
DEVICE_NAME_PREFIX = "device:"

#: `device_id` é um apelido estável escolhido pelo administrador (hostname,
#: patrimônio): sem espaços/`:` para não colidir com o prefixo do nome.
DEVICE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")


def device_credential_name(device_id: str) -> str:
    """`loja-centro-01` → `device:loja-centro-01`."""
    return f"{DEVICE_NAME_PREFIX}{device_id}"


def is_device_credential(name: str) -> bool:
    return bool(name) and name.startswith(DEVICE_NAME_PREFIX)


def validate_device_id(device_id: str) -> str:
    """Normaliza e valida o apelido do dispositivo; erro de cadastro é 422."""
    normalized = (device_id or "").strip().lower()
    if not DEVICE_ID_PATTERN.match(normalized):
        raise ValueError("device_id inválido: use 2-40 caracteres [a-z0-9._-]")
    return normalized


def generate_service_key() -> str:
    """Chave de serviço com 256 bits de entropia (base64url sem padding)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")


def hash_service_key(key: str) -> str:
    """SHA-256 hex — único formato que vai para o banco."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def key_prefix(key: str) -> str:
    """Trecho inicial da chave para auditoria (nunca a chave)."""
    return key[:KEY_PREFIX_LEN]


def verify_service_key(presented: Optional[str], stored_hash: Optional[str]) -> bool:
    """Compara hashes em tempo constante; fail-closed em qualquer lado vazio."""
    if not presented or not stored_hash:
        return False
    try:
        candidate = hash_service_key(presented)
    except Exception:
        return False
    return hmac.compare_digest(candidate, stored_hash)


def parse_scopes(raw: Optional[str]) -> FrozenSet[str]:
    """`"printer.agent,driver.relay"` → conjunto. Vazio/ausente → vazio."""
    if not raw:
        return frozenset()
    return frozenset(s.strip() for s in raw.split(",") if s.strip())


def format_scopes(scopes: Sequence[str]) -> str:
    return ",".join(sorted(scopes))


@dataclass
class ServiceCredential:
    """Identidade de serviço registrada no servidor."""

    name: str = ""
    tenant_id: str = ""
    scopes: FrozenSet[str] = field(default_factory=frozenset)
    status: ServiceCredentialStatus = ServiceCredentialStatus.ACTIVE
    key_hash: str = ""
    key_prefix: str = ""
    persisted_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    #: Fim da janela em que a chave ANTERIOR (pós-rotação) ainda autentica.
    previous_key_expires_at: Optional[datetime] = None

    @property
    def is_active(self) -> bool:
        return self.status == ServiceCredentialStatus.ACTIVE

    def allows(self, scope: str) -> bool:
        """Somente escopos explicitamente registrados (sem curinga)."""
        return bool(scope) and scope in self.scopes

    def owns(self, other_tenant_id: Optional[str]) -> bool:
        """Base do isolamento: o tenant vem do registro, nunca do cliente."""
        return bool(other_tenant_id) and self.tenant_id == other_tenant_id


def ensure_known_scopes(scopes: Sequence[str]) -> List[str]:
    """Valida o cadastro: escopo desconhecido recusa em vez de criar privilégio."""
    unknown = [s for s in scopes if s not in KNOWN_SCOPES]
    if unknown:
        raise ValueError(f"escopo de serviço desconhecido: {', '.join(sorted(unknown))}")
    if not scopes:
        raise ValueError("credencial de serviço precisa de ao menos um escopo")
    return list(scopes)
