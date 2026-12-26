"""
Auth Persistence Repository — SQLAlchemy implementation.

Replaces in-memory AuthService storage with database persistence.
Single source of truth for users, sessions, tenants, roles, and audit.

Repository pattern:
- SQLAlchemyUserRepository: user CRUD
- SQLAlchemySessionRepository: session CRUD
- SQLAlchemyTenantRepository: tenant CRUD
- SQLAlchemyRoleRepository: role CRUD
- SQLAlchemyMembershipRepository: membership CRUD
- SQLAlchemyAuditRepository: audit log
"""

from typing import Optional, List, Dict, Tuple
from datetime import datetime
from sqlalchemy.orm import Session

from app.domain.security.models import (
    hash_session_token,
    is_hashed_session_token,
    verify_session_token,
)
from app.infrastructure.repositories.auth_model import (
    AuthUserModel,
    AuthSessionModel,
    AuthTenantModel,
    AuthRoleModel,
    AuthMembershipModel,
    AuthAuditModel,
)


class SQLAlchemyUserRepository:
    """Repository for auth users — replaces in-memory _users dict."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: str) -> Optional[AuthUserModel]:
        return self.db.query(AuthUserModel).filter(AuthUserModel.id == user_id).first()

    def get_by_username(self, username: str) -> Optional[AuthUserModel]:
        return self.db.query(AuthUserModel).filter(AuthUserModel.username == username).first()

    def create(
        self,
        user_id: str,
        username: str,
        email: str = "",
        display_name: str = "",
        password_hash: str = "",
        status: str = "ACTIVE",
        role_id: Optional[str] = None,
        commit: bool = True,
    ) -> AuthUserModel:
        """Cria o usuário; `commit=False` só faz flush.

        Quem compõe uma operação atômica (usuário + membership + audit)
        passa `commit=False` em cada passo e commita uma vez no fim —
        qualquer falha depois do flush é desfeita pelo rollback do
        chamador, sem usuário órfão commitado no meio do caminho.
        """
        model = AuthUserModel(
            id=user_id,
            username=username,
            email=email,
            display_name=display_name or username,
            password_hash=password_hash,
            status=status,
            role_id=role_id,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
            self.db.refresh(model)
        else:
            self.db.flush()
        return model

    def update(self, user_id: str, **kwargs) -> Optional[AuthUserModel]:
        model = self.get_by_id(user_id)
        if not model:
            return None
        for key, value in kwargs.items():
            if hasattr(model, key):
                setattr(model, key, value)
        model.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(model)
        return model

    def list_by_tenant(self, tenant_id: str) -> List[AuthUserModel]:
        """List users belonging to a tenant via memberships."""
        from sqlalchemy import select

        membership_user_ids = select(AuthMembershipModel.user_id).where(AuthMembershipModel.tenant_id == tenant_id)
        return self.db.query(AuthUserModel).filter(AuthUserModel.id.in_(membership_user_ids)).all()

    def list_all(self) -> List[AuthUserModel]:
        return self.db.query(AuthUserModel).all()


class SQLAlchemySessionRepository:
    """Repository for auth sessions — replaces in-memory _sessions dict."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_token(self, token: str) -> Optional[AuthSessionModel]:
        """Resolve a sessão pelo token opaco apresentado.

        A coluna guarda `sha256:<hex>` do token (nunca o token em claro):
        a busca hasheia o apresentado e a conferência final é
        constant-time (`verify_session_token`). Transição: linha legada
        ainda em claro continua válida — é encontrada pela forma antiga e
        REESCRITA hasheada neste primeiro uso, sem invalidar a sessão
        viva nem exigir novo login. Depois do upgrade, o valor em claro
        não existe mais no banco.
        """
        if not token:
            return None
        model = (
            self.db.query(AuthSessionModel)
            .filter(
                AuthSessionModel.token == hash_session_token(token),
                AuthSessionModel.status == "ACTIVE",
            )
            .first()
        )
        if model is not None:
            return model if verify_session_token(token, model.token) else None
        legacy = (
            self.db.query(AuthSessionModel)
            .filter(
                AuthSessionModel.token == token,
                AuthSessionModel.status == "ACTIVE",
            )
            .populate_existing()
            .first()
        )
        if legacy is None or is_hashed_session_token(legacy.token):
            return None
        if not verify_session_token(token, legacy.token):
            return None
        legacy.token = hash_session_token(token)
        self.db.commit()
        return legacy

    def get_by_id(self, session_id: str) -> Optional[AuthSessionModel]:
        return self.db.query(AuthSessionModel).filter(AuthSessionModel.id == session_id).first()

    def create(
        self,
        session_id: str,
        user_id: str,
        tenant_id: str,
        token: str,
        expires_at: Optional[datetime] = None,
        ip_address: str = "",
        user_agent: str = "",
        platform: str = "",
    ) -> AuthSessionModel:
        model = AuthSessionModel(
            id=session_id,
            user_id=user_id,
            tenant_id=tenant_id,
            # Só o hash vai ao banco; o token em claro existe apenas na
            # resposta do login e no cliente.
            token=hash_session_token(token),
            status="ACTIVE",
            expires_at=expires_at,
            ip_address=ip_address,
            user_agent=user_agent,
            # B5/refresh: a plataforma da sessão precisa sobreviver à rotação
            # do refresh; sem isso o token renovado voltava como `desktop`.
            platform=platform or None,
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def revoke(self, session_id: str) -> bool:
        model = self.get_by_id(session_id)
        if not model:
            return False
        model.status = "REVOKED"
        model.revoked_at = datetime.utcnow()
        self.db.commit()
        return True

    def revoke_by_token(self, token: str) -> bool:
        if not token:
            return False
        model = (
            self.db.query(AuthSessionModel)
            .filter(AuthSessionModel.token == hash_session_token(token))
            .first()
        )
        if model is None:
            # Linha legada em claro (pré-hash): revogar também funciona.
            model = (
                self.db.query(AuthSessionModel)
                .filter(AuthSessionModel.token == token)
                .populate_existing()
                .first()
            )
            if model is not None and is_hashed_session_token(model.token):
                model = None
        if model is not None and not verify_session_token(token, model.token):
            return False
        if not model:
            return False
        model.status = "REVOKED"
        model.revoked_at = datetime.utcnow()
        self.db.commit()
        return True

    def revoke_all_for_user(self, user_id: str) -> int:
        count = (
            self.db.query(AuthSessionModel)
            .filter(
                AuthSessionModel.user_id == user_id,
                AuthSessionModel.status == "ACTIVE",
            )
            .update({"status": "REVOKED", "revoked_at": datetime.utcnow()})
        )
        self.db.commit()
        return count

    def list_active_for_user(self, user_id: str) -> List[AuthSessionModel]:
        return (
            self.db.query(AuthSessionModel)
            .filter(
                AuthSessionModel.user_id == user_id,
                AuthSessionModel.status == "ACTIVE",
            )
            .all()
        )

    def expire_old(self) -> int:
        now = datetime.utcnow()
        count = (
            self.db.query(AuthSessionModel)
            .filter(
                AuthSessionModel.status == "ACTIVE",
                AuthSessionModel.expires_at < now,
            )
            .update({"status": "EXPIRED"})
        )
        self.db.commit()
        return count

    def set_refresh(self, session_id: str, token_hash: str, expires_at: datetime) -> bool:
        """Grava o hash do refresh emitido no login (B5).

        Só o sha256 vai ao banco — o token em claro nunca é persistido, então um
        dump do banco não entrega sessão utilizável.
        """
        model = self.get_by_id(session_id)
        if not model:
            return False
        model.refresh_token_hash = token_hash
        model.refresh_prev_hash = None
        model.refresh_expires_at = expires_at
        model.refresh_rotated_at = datetime.utcnow()
        self.db.commit()
        return True

    def find_by_refresh_hash(self, token_hash: str) -> Tuple[Optional[AuthSessionModel], bool]:
        """Busca a sessão pelo hash do refresh apresentado.

        Devolve ``(sessão, é_reuso)``. ``é_reuso=True`` quando o hash casa com o
        refresh **anterior**, isto é, alguém apresentou um token que já foi
        rotacionado — sinal de vazamento, e quem chamar deve revogar a sessão.
        """
        current = self.db.query(AuthSessionModel).filter(AuthSessionModel.refresh_token_hash == token_hash).first()
        if current:
            return current, False
        stale = self.db.query(AuthSessionModel).filter(AuthSessionModel.refresh_prev_hash == token_hash).first()
        return stale, stale is not None

    def rotate_refresh(
        self,
        session_id: str,
        prev_hash: str,
        new_hash: str,
        new_expires_at: datetime,
        session_expires_at: Optional[datetime] = None,
    ) -> bool:
        """Troca o refresh mantendo o anterior em ``refresh_prev_hash``.

        Guardar o anterior é o que permite detectar reuso depois da rotação.
        ``session_expires_at`` desliza a validade da sessão a cada renovação:
        sem isso a sessão morria no TTL fixo do login mesmo com refresh válido.
        """
        model = self.get_by_id(session_id)
        if not model:
            return False
        model.refresh_prev_hash = prev_hash
        model.refresh_token_hash = new_hash
        model.refresh_expires_at = new_expires_at
        if session_expires_at is not None:
            model.expires_at = session_expires_at
        model.refresh_rotated_at = datetime.utcnow()
        self.db.commit()
        return True

    def update_last_seen(self, session_id: str):
        model = self.get_by_id(session_id)
        if model:
            model.last_seen_at = datetime.utcnow()
            self.db.commit()

    def enforce_max_sessions(self, user_id: str, max_sessions: int = 5) -> int:
        """Revoke oldest sessions if user exceeds max."""
        active = self.list_active_for_user(user_id)
        revoked = 0
        if len(active) >= max_sessions:
            # Revoke oldest
            oldest = sorted(active, key=lambda s: s.created_at or datetime.min)
            for s in oldest[: len(active) - max_sessions + 1]:
                s.status = "REVOKED"
                s.revoked_at = datetime.utcnow()
                revoked += 1
            self.db.commit()
        return revoked


class SQLAlchemyTenantRepository:
    """Repository for auth tenants — replaces in-memory _tenants dict."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_tenant_id(self, tenant_id: str) -> Optional[AuthTenantModel]:
        return self.db.query(AuthTenantModel).filter(AuthTenantModel.tenant_id == tenant_id).first()

    def create(self, tenant_id: str, name: str, commit: bool = True) -> AuthTenantModel:
        model = AuthTenantModel(
            id=tenant_id,
            tenant_id=tenant_id,
            name=name,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
            self.db.refresh(model)
        else:
            self.db.flush()
        return model

    def list_all(self) -> List[AuthTenantModel]:
        return self.db.query(AuthTenantModel).all()


class SQLAlchemyRoleRepository:
    """Repository for auth roles — replaces in-memory _roles dict."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, role_id: str) -> Optional[AuthRoleModel]:
        return self.db.query(AuthRoleModel).filter(AuthRoleModel.id == role_id).first()

    def get_by_name(self, name: str) -> Optional[AuthRoleModel]:
        return self.db.query(AuthRoleModel).filter(AuthRoleModel.name == name).first()

    def create(
        self, role_id: str, name: str, system_role: str, permissions: Optional[List[str]] = None
    ) -> AuthRoleModel:
        model = AuthRoleModel(
            id=role_id,
            name=name,
            system_role=system_role,
            permissions=permissions or [],
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def list_all(self) -> List[AuthRoleModel]:
        return self.db.query(AuthRoleModel).all()


class SQLAlchemyMembershipRepository:
    """Repository for auth memberships — replaces in-memory _memberships list."""

    def __init__(self, db: Session):
        self.db = db

    def get(self, user_id: str, tenant_id: str) -> Optional[AuthMembershipModel]:
        return (
            self.db.query(AuthMembershipModel)
            .filter(
                AuthMembershipModel.user_id == user_id,
                AuthMembershipModel.tenant_id == tenant_id,
            )
            .first()
        )

    def get_first_for_user(self, user_id: str) -> Optional[AuthMembershipModel]:
        """Primeira membership em ordem DETERMINÍSTICA.

        Sem ORDER BY, o "primeiro" é o que o banco devolver — o login
        podia cair em tenant/papel diferentes entre execuções. A
        preferência pela empresa é do AuthService; aqui só a ordem é
        estável: (tenant_id, created_at, id).

        NÃO usar para autorizar sessão: com memberships em tenants
        distintos, "a primeira" continua sendo uma escolha arbitrária
        de contexto — o AuthService resolve via `list_for_user` e
        recusa ambiguidade (fail-closed, empresa única).
        """
        return (
            self.db.query(AuthMembershipModel)
            .filter(
                AuthMembershipModel.user_id == user_id,
            )
            .order_by(
                AuthMembershipModel.tenant_id,
                AuthMembershipModel.created_at,
                AuthMembershipModel.id,
            )
            .first()
        )

    def list_for_user(self, user_id: str) -> List[AuthMembershipModel]:
        """Todas as memberships do usuário, em ordem determinística.

        É a entrada do resolvedor de contexto canônico: ele precisa ver
        TODAS para recusar ambiguidade (2+ tenants), em vez de escolher
        uma — `get_first_for_user` não serve para autorizar sessão.
        """
        return (
            self.db.query(AuthMembershipModel)
            .filter(AuthMembershipModel.user_id == user_id)
            .order_by(
                AuthMembershipModel.tenant_id,
                AuthMembershipModel.created_at,
                AuthMembershipModel.id,
            )
            .all()
        )

    def create(
        self, user_id: str, tenant_id: str, role_id: str, commit: bool = True
    ) -> AuthMembershipModel:
        import uuid as _uuid

        model = AuthMembershipModel(
            id=str(_uuid.uuid4()),
            user_id=user_id,
            tenant_id=tenant_id,
            role_id=role_id,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
            self.db.refresh(model)
        else:
            self.db.flush()
        return model

    def list_for_tenant(self, tenant_id: str) -> List[AuthMembershipModel]:
        return self.db.query(AuthMembershipModel).filter(AuthMembershipModel.tenant_id == tenant_id).all()


class SQLAlchemyAuditRepository:
    """Repository for auth audit log — replaces in-memory _audit_log list."""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        actor_id: str,
        tenant_id: str,
        action: str,
        result: str = "SUCCESS",
        resource: str = "",
        resource_id: str = "",
        ip_address: str = "",
        user_agent: str = "",
        correlation_id: Optional[str] = None,
        details: Optional[Dict] = None,
        before_json: Optional[Dict] = None,
        after_json: Optional[Dict] = None,
        platform: str = "",
        commit: bool = True,
    ) -> AuthAuditModel:
        import uuid

        model = AuthAuditModel(
            id=str(uuid.uuid4()),
            actor_id=actor_id,
            tenant_id=tenant_id,
            action=action,
            result=result,
            resource=resource,
            resource_id=resource_id,
            ip_address=ip_address,
            user_agent=user_agent,
            correlation_id=correlation_id,
            details=details or {},
            before_json=before_json,
            after_json=after_json,
            platform=platform,
        )
        self.db.add(model)
        if commit:
            self.db.commit()
        else:
            # Audit na mesma transação da mutação que ele registra:
            # ou os dois persistem, ou nenhum.
            self.db.flush()
        return model

    def list_for_tenant(self, tenant_id: str, limit: int = 50) -> List[AuthAuditModel]:
        return (
            self.db.query(AuthAuditModel)
            .filter(AuthAuditModel.tenant_id == tenant_id)
            .order_by(AuthAuditModel.timestamp.desc())
            .limit(limit)
            .all()
        )

    def list_filtered(
        self,
        tenant_id: Optional[str] = None,
        actor_id: Optional[str] = None,
        action: Optional[str] = None,
        resource: Optional[str] = None,
        from_ts: Optional[datetime] = None,
        to_ts: Optional[datetime] = None,
        offset: int = 0,
        limit: int = 50,
    ) -> List[AuthAuditModel]:
        """Filtros da tela de auditoria (P0 3.3/3.5)."""
        query = self.db.query(AuthAuditModel)
        if tenant_id:
            query = query.filter(AuthAuditModel.tenant_id == tenant_id)
        if actor_id:
            query = query.filter(AuthAuditModel.actor_id == actor_id)
        if action:
            query = query.filter(AuthAuditModel.action == action)
        if resource:
            query = query.filter(AuthAuditModel.resource == resource)
        if from_ts:
            query = query.filter(AuthAuditModel.timestamp >= from_ts)
        if to_ts:
            query = query.filter(AuthAuditModel.timestamp <= to_ts)
        return query.order_by(AuthAuditModel.timestamp.desc()).offset(offset).limit(limit).all()
