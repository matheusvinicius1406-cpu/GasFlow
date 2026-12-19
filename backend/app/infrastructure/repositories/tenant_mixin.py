"""
Tenant Filter Mixin — Adiciona filtering por tenant_id a repositories SQLAlchemy.

Usage:
    class SQLAlchemyClientRepository(TenantMixin, ClientRepository):
        def __init__(self, db: Session, tenant_id: str):
            super().__init__(db, tenant_id)

O `tenant_id` deve vir SEMPRE do contexto autenticado (`ctx.tenant_id`) ou
da credencial de serviço resolvida — nunca omitido. Omitir caía
silenciosamente no tenant `default`, que é também o escopo de plataforma
(`is_platform_admin`): um esquecimento virava leitura/escrita no contexto
errado sem nenhum erro. Nesta onda o comportamento compatível é mantido
(omissão -> `default`), mas agora com warning alto e distinguível de um
`default` explícito (que é o contexto canônico legítimo da empresa).
A onda seguinte propaga o sentinel `None` aos construtores das subclasses
e, com os warnings zerados, remove o default (falhar alto).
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
        if tenant_id is None:
            # Sentinel: distingue "omiti o tenant" (bug do chamador) de
            # "passei 'default' de propósito" (contexto canônico).
            logger.warning(
                "tenant.default_fallback repo=%s — tenant_id omitido; "
                "operando no tenant 'default' por compatibilidade. "
                "Passe ctx.tenant_id explicitamente.",
                type(self).__name__,
            )
            tenant_id = "default"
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
