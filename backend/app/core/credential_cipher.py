"""Criptografia autenticada em repouso das credenciais de integração.

`integrations.auth_config` guarda usuário/senha/token/cookie que o backend (e
o agente) precisam reutilizar para acessar o site da revenda. Redaction na API
não cifra o banco: aqui as credenciais são seladas com AES-256-GCM antes de
serem persistidas.

Formato versionado (string JSON na coluna `auth_config`):

    enc:v1:<key_id>:<base64url(nonce|chipertext|tag)>

- `v1` identifica o formato (permite evolução sem ambiguidade);
- `key_id` = 8 primeiros hex de SHA-256 da chave (identifica qual chave
  decifra o valor; não revela a chave);
- nonce de 12 bytes aleatório por operação;
- AAD = `enc:v1:<key_id>` (liga o ciphertext ao formato/chave);
- a chave é lida do ambiente (`INTEGRATION_AUTH_CONFIG_KEY`, base64 de 32
  bytes) e nunca é armazenada junto dos dados nem no Git;
- rotação: a chave anterior pode ficar em
  `INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS` (lista separada por vírgula) para
  decifrar registros antigos; novas escritas usam sempre a chave atual.

Compatibilidade: valores em texto claro (dict legado) são aceitos na leitura
apenas para permitir a migração/backfill; a escrita sempre cifra.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any, Dict, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ENC_PREFIX = "enc:v1:"
KEY_ENV = "INTEGRATION_AUTH_CONFIG_KEY"
PREVIOUS_KEYS_ENV = "INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS"
_NONCE_BYTES = 12


class CredentialCipherError(RuntimeError):
    """Falha de cifra/decifra (sem incluir o material secreto na mensagem)."""


class CredentialKeyMissingError(CredentialCipherError):
    """Chave de criptografia não configurada no ambiente."""


def _decode_key(raw: str) -> bytes:
    try:
        key = base64.b64decode(raw.strip(), validate=True)
    except Exception as exc:  # noqa: BLE001
        raise CredentialCipherError("Chave de credenciais inválida (base64).") from exc
    if len(key) != 32:
        raise CredentialCipherError("Chave de credenciais deve decodificar 32 bytes.")
    return key


def key_id_for_key(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:8]


def _primary_key() -> tuple[str, bytes]:
    raw = os.getenv(KEY_ENV, "").strip()
    if not raw:
        raise CredentialKeyMissingError(
            f"{KEY_ENV} não configurada; credenciais de integração não podem ser cifradas."
        )
    key = _decode_key(raw)
    return key_id_for_key(key), key


def _keyring() -> Dict[str, bytes]:
    keys: Dict[str, bytes] = {}
    previous = os.getenv(PREVIOUS_KEYS_ENV, "")
    for raw in previous.split(",") + [os.getenv(KEY_ENV, "")]:
        raw = raw.strip()
        if not raw:
            continue
        key = _decode_key(raw)
        keys[key_id_for_key(key)] = key
    return keys


def is_encrypted_auth_config(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(ENC_PREFIX)


def encrypt_auth_config(config: Optional[Dict[str, str]]) -> Optional[str]:
    """Cifra o dicionário de credenciais; `None`/vazio continua `None`."""
    if not config:
        return None
    if not isinstance(config, dict):
        raise CredentialCipherError("auth_config deve ser um objeto.")
    key_id, key = _primary_key()
    nonce = os.urandom(_NONCE_BYTES)
    aad = f"{ENC_PREFIX}{key_id}".encode("utf-8")
    plaintext = json.dumps(
        {str(k): str(v) for k, v in config.items()},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    sealed = AESGCM(key).encrypt(nonce, plaintext, aad)
    token = base64.urlsafe_b64encode(nonce + sealed).decode("ascii").rstrip("=")
    return f"{ENC_PREFIX}{key_id}:{token}"


def _split_sealed(value: str) -> tuple[str, str]:
    if not is_encrypted_auth_config(value):
        raise CredentialCipherError("Formato de credencial desconhecido.")
    body = value[len(ENC_PREFIX) :]
    parts = body.split(":", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise CredentialCipherError("Carga cifrada malformada.")
    return parts[0], parts[1]


def _b64_decode(payload: str) -> bytes:
    padding = "=" * (-len(payload) % 4)
    try:
        raw = base64.urlsafe_b64decode(payload + padding)
    except Exception as exc:  # noqa: BLE001
        raise CredentialCipherError("Carga cifrada malformada.") from exc
    if len(raw) <= _NONCE_BYTES:
        raise CredentialCipherError("Carga cifrada malformada.")
    return raw


def _parse_plaintext(plaintext: bytes) -> Dict[str, str]:
    try:
        data = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise CredentialCipherError("Conteúdo da credencial inválido.") from exc
    if not isinstance(data, dict):
        raise CredentialCipherError("Conteúdo da credencial inválido.")
    return {str(k): str(v) for k, v in data.items()}


def decrypt_auth_config(value: Any) -> Optional[Dict[str, str]]:
    """Decifra o valor persistido; aceita dict legado em texto claro."""
    if value is None:
        return None
    if isinstance(value, dict):
        # Compatibilidade com registros anteriores ao backfill.
        return {str(k): str(v) for k, v in value.items()}
    key_id, payload = _split_sealed(value)
    key = _keyring().get(key_id)
    if key is None:
        raise CredentialCipherError(
            f"Chave {key_id} indisponível para decifrar credenciais."
        )
    raw = _b64_decode(payload)
    nonce, sealed = raw[:_NONCE_BYTES], raw[_NONCE_BYTES:]
    aad = f"{ENC_PREFIX}{key_id}".encode("utf-8")
    try:
        plaintext = AESGCM(key).decrypt(nonce, sealed, aad)
    except InvalidTag as exc:
        raise CredentialCipherError("Integridade da credencial inválida.") from exc
    return _parse_plaintext(plaintext)
