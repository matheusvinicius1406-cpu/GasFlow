"""Criptografia em repouso das credenciais de integração (auth_config).

Prova: round-trip AES-GCM, formato versionado sem segredo em claro, falha em
chave errada/adulteração, rotação de chave, compatibilidade com legado em
texto claro e backfill/downgrade da migration.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import types
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.core.credential_cipher import (
    CredentialCipherError,
    CredentialKeyMissingError,
    decrypt_auth_config,
    encrypt_auth_config,
    is_encrypted_auth_config,
    key_id_for_key,
)
from app.application.integrations.import_service import (
    IntegrationError,
    IntegrationImportService,
)
from app.infrastructure.repositories.integration_model import IntegrationModel


def _b64key(fill: bytes) -> str:
    return base64.b64encode(fill * 32).decode()


KEY_A = _b64key(b"a")
KEY_B = _b64key(b"b")


@pytest.fixture
def key_a(monkeypatch):
    monkeypatch.setenv("INTEGRATION_AUTH_CONFIG_KEY", KEY_A)
    monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS", raising=False)
    return KEY_A


class TestCipher:
    def test_round_trip_nao_expoe_segredo(self, key_a):
        creds = {"username": "revenda", "password": "senha-super-secreta-123"}
        sealed = encrypt_auth_config(creds)
        assert sealed is not None
        assert sealed.startswith("enc:v1:")
        assert "senha-super-secreta-123" not in sealed
        assert "revenda" not in sealed
        assert is_encrypted_auth_config(sealed)
        assert decrypt_auth_config(sealed) == creds

    def test_nonce_diferente_em_cada_cifra(self, key_a):
        creds = {"token": "abc"}
        assert encrypt_auth_config(creds) != encrypt_auth_config(creds)

    def test_none_e_vazio_viram_none(self, key_a):
        assert encrypt_auth_config(None) is None
        assert encrypt_auth_config({}) is None
        assert decrypt_auth_config(None) is None

    def test_legado_em_texto_claro_e_aceito_na_leitura(self, key_a):
        # Compatibilidade durante o backfill: dict antigo continua legível.
        assert decrypt_auth_config({"username": "u", "password": "p"}) == {
            "username": "u",
            "password": "p",
        }

    def test_sem_chave_falha_alto_ao_cifrar(self, monkeypatch):
        monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_KEY", raising=False)
        monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS", raising=False)
        with pytest.raises(CredentialKeyMissingError):
            encrypt_auth_config({"password": "x"})

    def test_chave_invalida_falha(self, monkeypatch):
        monkeypatch.setenv("INTEGRATION_AUTH_CONFIG_KEY", "não-é-base64-32-bytes")
        with pytest.raises(CredentialCipherError):
            encrypt_auth_config({"password": "x"})
        monkeypatch.setenv("INTEGRATION_AUTH_CONFIG_KEY", base64.b64encode(b"curta").decode())
        with pytest.raises(CredentialCipherError):
            encrypt_auth_config({"password": "x"})

    def test_chave_errada_nao_decifra(self, key_a, monkeypatch):
        sealed = encrypt_auth_config({"token": "segredo"})
        monkeypatch.setenv("INTEGRATION_AUTH_CONFIG_KEY", KEY_B)
        with pytest.raises(CredentialCipherError):
            decrypt_auth_config(sealed)

    def test_adulteracao_do_ciphertext_falha(self, key_a):
        sealed = encrypt_auth_config({"token": "segredo"})
        prefix, payload = sealed.rsplit(":", 1)
        padding = "=" * (-len(payload) % 4)
        raw = bytearray(base64.urlsafe_b64decode(payload + padding))
        raw[-1] ^= 0x01  # adultera o tag de autenticação
        tampered = prefix + ":" + base64.urlsafe_b64encode(bytes(raw)).decode().rstrip("=")
        with pytest.raises(CredentialCipherError):
            decrypt_auth_config(tampered)

    def test_rotacao_de_chave(self, key_a, monkeypatch):
        # 1) cifra com a chave A (atual)
        sealed_a = encrypt_auth_config({"password": "antiga"})
        assert key_id_for_key(base64.b64decode(KEY_A)) in sealed_a

        # 2) promove B a atual e mantém A como anterior: A ainda decifra
        monkeypatch.setenv("INTEGRATION_AUTH_CONFIG_KEY", KEY_B)
        monkeypatch.setenv("INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS", KEY_A)
        assert decrypt_auth_config(sealed_a) == {"password": "antiga"}
        # nova escrita usa B
        sealed_b = encrypt_auth_config({"password": "antiga"})
        assert key_id_for_key(base64.b64decode(KEY_B)) in sealed_b

        # 3) remove A do keyring: registro antigo deixa de decifrar
        monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS")
        assert decrypt_auth_config(sealed_b) == {"password": "antiga"}
        with pytest.raises(CredentialCipherError):
            decrypt_auth_config(sealed_a)


class TestAuthFor:
    def test_auth_for_usa_credencial_cifrada(self, key_a):
        sealed = encrypt_auth_config({"username": "u", "password": "p"})
        model = IntegrationModel(
            id="i1",
            tenant_id="default",
            name="x",
            base_url="https://x",
            auth_type="basic",
            auth_config=sealed,
        )
        auth, headers = IntegrationImportService._auth_for(model)
        assert auth == ("u", "p")
        assert headers == {}

    def test_auth_for_token_cifrado(self, key_a):
        sealed = encrypt_auth_config({"token": "tok-123"})
        model = IntegrationModel(
            id="i2",
            tenant_id="default",
            name="x",
            base_url="https://x",
            auth_type="token",
            auth_config=sealed,
        )
        auth, headers = IntegrationImportService._auth_for(model)
        assert auth is None
        assert headers["Authorization"] == "Bearer tok-123"

    def test_auth_for_aceita_legado_em_claro(self, key_a):
        model = IntegrationModel(
            id="i3",
            tenant_id="default",
            name="x",
            base_url="https://x",
            auth_type="cookie",
            auth_config={"cookie": "sid=abc"},
        )
        _, headers = IntegrationImportService._auth_for(model)
        assert headers["Cookie"] == "sid=abc"

    def test_auth_for_falha_fechado_sem_chave(self, monkeypatch):
        monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_KEY", raising=False)
        sealed = "enc:v1:deadbeef:AAAA"
        model = IntegrationModel(
            id="i4",
            tenant_id="default",
            name="x",
            base_url="https://x",
            auth_type="token",
            auth_config=sealed,
        )
        with pytest.raises(IntegrationError) as exc:
            IntegrationImportService._auth_for(model)
        assert exc.value.status_code == 503


class TestMigrationBackfill:
    """Upgrade cifra auth_config legado; downgrade devolve dict."""

    def _load_migration(self):
        path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / "c4f9a2b7d1e6_encrypt_integration_auth_config.py"
        )
        spec = importlib.util.spec_from_file_location("enc_migration", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module

    def test_upgrade_e_downgrade(self, key_a):
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE integrations (id VARCHAR PRIMARY KEY, auth_config JSON)"))
            conn.execute(
                text("INSERT INTO integrations (id, auth_config) VALUES (:i, :c)"),
                {"i": "legado", "c": json.dumps({"username": "u", "password": "p"})},
            )
            conn.execute(
                text("INSERT INTO integrations (id, auth_config) VALUES (:i, NULL)"),
                {"i": "sem-credencial"},
            )

        mod = self._load_migration()
        with engine.begin() as conn:
            mod.op = types.SimpleNamespace(get_bind=lambda: conn)
            mod.upgrade()
            stored = conn.execute(
                text("SELECT auth_config FROM integrations WHERE id = 'legado'")
            ).scalar_one()
            # SQLAlchemy JSON no SQLite devolve string JSON; no Postgres, string.
            if isinstance(stored, str):
                try:
                    stored = json.loads(stored)
                except json.JSONDecodeError:
                    pass
            assert isinstance(stored, str)
            assert stored.startswith("enc:v1:")
            assert "senha" not in stored and '"p"' not in stored
            assert decrypt_auth_config(stored) == {"username": "u", "password": "p"}
            # idempotente: rodar de novo não re-cifra
            mod.upgrade()
            again = conn.execute(
                text("SELECT auth_config FROM integrations WHERE id = 'legado'")
            ).scalar_one()
            if isinstance(again, str):
                try:
                    again = json.loads(again)
                except json.JSONDecodeError:
                    pass
            assert again == stored

            mod.downgrade()
            restored = conn.execute(
                text("SELECT auth_config FROM integrations WHERE id = 'legado'")
            ).scalar_one()
            if isinstance(restored, str):
                try:
                    restored = json.loads(restored)
                except json.JSONDecodeError:
                    pass
            assert restored == {"username": "u", "password": "p"}

    def test_upgrade_sem_chave_aborta_sem_perder_dado(self, monkeypatch):
        monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_KEY", raising=False)
        monkeypatch.delenv("INTEGRATION_AUTH_CONFIG_PREVIOUS_KEYS", raising=False)
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE integrations (id VARCHAR PRIMARY KEY, auth_config JSON)"))
            conn.execute(
                text("INSERT INTO integrations (id, auth_config) VALUES (:i, :c)"),
                {"i": "legado", "c": json.dumps({"password": "p"})},
            )
        mod = self._load_migration()
        with engine.begin() as conn:
            mod.op = types.SimpleNamespace(get_bind=lambda: conn)
            with pytest.raises(RuntimeError):
                mod.upgrade()
            stored = conn.execute(
                text("SELECT auth_config FROM integrations WHERE id = 'legado'")
            ).scalar_one()
            if isinstance(stored, str):
                try:
                    stored = json.loads(stored)
                except json.JSONDecodeError:
                    pass
            assert stored == {"password": "p"}
