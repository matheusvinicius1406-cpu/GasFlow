"""
Tenant Filter Mixin — Adiciona filtering por tenant_id a repositories SQLAlchemy.

Usage:
    class SQLAlchemyClientRepository(TenantMixin, ClientRepository):
        def __init__(self, db: Session, tenant_id: str):
            super().__init__(db, tenant_id)

O `tenant_id` deve vir SEMPRE do contexto autenticado (`ctx.tenant_id`),
da credencial de serviço resolvida ou, em código interno da empresa
única, de `COMPANY_TENANT_ID` explícito — nunca omitido. Omitir caía
silenciosamente no tenant `default`: um esquecimento virava
leitura/escrita no contexto canônico sem nenhum erro. Agora omitir (ou
passar vazio) levanta `ValueError` na construção — falhar alto, no
chamador, antes de qualquer query. Passar `default`/`COMPANY_TENANT_ID`
de propósito continua legítimo: é o contexto da empresa.
"""

import logging
from typing import Optional, TypeVar

from sqlalchemy.orm import Session, Query

logger = logging.getLogger("gasflow.tenant")

ModelType = TypeVar("ModelType")


class TenantMixin:
    """Mixin that adds tenant_id filtering to SQLAlchemy repositories."""

    def __init__(self, db: Session, tenant_id: Optional[str] = None):
        self.db = db
        if not tenant_id or not str(tenant_id).strip():
            # Fail-closed: sem contexto explícito não há repositório.
            # O erro nomeia o repositório para o chamador ser corrigido,
            # em vez de a operação cair em silêncio no tenant canônico.
            logger.error(
                "tenant.context_missing repo=%s — tenant_id omitido/vazio; "
                "construção recusada.",
                type(self).__name__,
            )
            raise ValueError(
                f"{type(self).__name__} exige tenant_id explícito "
                "(ctx.tenant_id, credencial resolvida ou COMPANY_TENANT_ID); "
                "omissão não cai mais no tenant 'default'."
            )
        self.tenant_id = tenant_id

    def _tenant_filter(self, query: Query, model_class=None) -> Query:
        """Add tenant_id filter to a query if the model has a tenant_id column."""
        if model_class is None:
            # Try to detect model class from query
            try:
                model_class = query.column_descriptions[0]["type"]
            except (AttributeError, IndexError):
                return query

        if hasattr(model_class, "tenant_id"):
            return query.filter(model_class.tenant_id == self.tenant_id)
        return query

    def _filter_by_tenant(self, model_class) -> Query:
        """Create a base query filtered by tenant_id."""
        query = self.db.query(model_class)
        return self._tenant_filter(query, model_class)
