"""Credenciais de serviço nos testes.

O contrato novo (credential própria por serviço em `service_credentials`) não
usa mais `settings.whatsapp_service_key`: o teste precisa REGISTRAR a
credencial que o cliente vai apresentar. Este helper faz o registro de forma
idempotente — a chave é rotacionada a cada uso para que a suíte não dependa da
ordem dos módulos nem de estado deixado por outra execução.
"""

from __future__ import annotations

from typing import Sequence


def ensure_service_credential(
    name: str,
    service_key: str,
    scopes: Sequence[str],
    tenant_id: str = "default",
) -> None:
    """Garante a credencial `name` com `service_key` e escopos no banco de teste."""
    from app.infrastructure.database.init_db import SessionLocal, engine
    from app.infrastructure.repositories.service_credential_model import ServiceCredentialModel
    from app.infrastructure.repositories.service_credential_repository import (
        SQLAlchemyServiceCredentialRepository,
    )

    # Bancos criados por `create_all` antes desta revisão não têm a tabela.
    ServiceCredentialModel.__table__.create(bind=engine, checkfirst=True)

    db = SessionLocal()
    try:
        repo = SQLAlchemyServiceCredentialRepository(db)
        if repo.find_by_name(name) is None:
            repo.register(name=name, tenant_id=tenant_id, scopes=scopes, service_key=service_key)
        else:
            repo.rotate_key(name, service_key)
    finally:
        db.close()
