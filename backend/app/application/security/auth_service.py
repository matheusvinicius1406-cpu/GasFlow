"""
Auth Service — FASE 13

Authentication, Session Management, RBAC, Tenant Context.
Authority: IDENTITY + POLICY + DOMAIN + DATABASE.
Never trust: frontend, LLM, Agent, Workflow, WhatsApp.
"""

import hashlib
import logging
import uuid
from typing import Any, Dict, List, Optional

logger = logging.getLogger("gasflow.security")
from datetime import datetime, timedelta
import threading
import functools

from app.domain.security.models import (
    User,
    UserStatus,
    Session,
    SessionStatus,
    Tenant,
    TenantMembership,
    Role,
    SystemRole,
    AuditRecord,
    AuditAction,
    TenantContext,
    COMPANY_TENANT_ID,
    hash_password,
    hash_session_token,
    verify_password,
    generate_token,
    needs_rehash,
    ROLE_PERMISSIONS,
    RateLimiter,
)
from app.application.security import operator_token
from app.core.config import settings


def _db_synchronized(fn):
    """Serialize DB-touching operations on the shared singleton session.

    The service is instantiated once per process (get_auth_service) and holds
    a single SQLAlchemy Session. FastAPI serves requests from a threadpool
    (plus the async WebSocket loop), so concurrent requests otherwise run
    queries/commits on the same Session from different threads — SQLAlchemy
    Sessions are not thread-safe and interleaved transactions corrupt the
    internal transaction state (e.g. raises "session is in 'prepared' state",
    returning 500 for every subsequent request). Holding a lock per operation
    and rolling back on error keeps the shared session consistent.
    """

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            try:
                return fn(self, *args, **kwargs)
            except Exception:
                if self._use_db:
                    try:
                        self._db.rollback()
                    except Exception:
                        # Rollback de limpeza falhou — registra e propaga o erro original.
                        logger.debug("auth.session.rollback_failed", exc_info=True)
                raise

    return wrapper


def _is_platform_role(role: SystemRole, tenant_id: str) -> bool:
    """Escopo de plataforma a partir do papel VALIDADO da sessão.

    Desacoplado da mera associação ao tenant canônico: OPERATOR/DRIVER/
    VIEWER da empresa NÃO são plataforma. É plataforma quem tem papel
    explícito de administração — SYSTEM (global) ou ADMIN da empresa
    (contexto canônico). ADMIN de outro tenant legado não é.
    """
    if role == SystemRole.SYSTEM:
        return True
    return role == SystemRole.ADMIN and tenant_id == COMPANY_TENANT_ID


class AuthService:
    """Core authentication and authorization service.

    Supports two modes:
    - DB mode: when db session is provided, uses SQLAlchemy repositories
    - In-memory mode: fallback for tests and backward compatibility
    """

    SESSION_TTL_MINUTES = 60
    MAX_FAILED_ATTEMPTS = 5
    LOCKOUT_MINUTES = 15
    MAX_SESSIONS_PER_USER = 5
    # Marcador idempotente em system_settings: a senha bootstrap do ambiente
    # (ADMIN_PASSWORD) é aplicada UMA vez. Depois disso, a senha persistida
    # (inclusive após /auth/change-password) é a fonte da verdade — o boot não
    # pode mais sobrescrevê-la.
    BOOTSTRAP_PASSWORD_MARKER = "auth.bootstrap_admin_password_initialized"

    def __init__(self, db=None):
        self._db = db
        self._use_db = db is not None

        # In-memory fallback (always initialized for backward compat)
        self._users: Dict[str, User] = {}  # id -> User
        self._users_by_username: Dict[str, str] = {}  # username -> id
        self._sessions: Dict[str, Session] = {}  # id -> Session
        self._sessions_by_token: Dict[str, str] = {}  # token -> session_id
        self._tenants: Dict[str, Tenant] = {}
        self._memberships: List[TenantMembership] = []
        self._roles: Dict[str, Role] = {}
        self._audit_log: List[AuditRecord] = []
        self._rate_limiter = RateLimiter()
        # RLock: _db_synchronized decorates the public methods; in-memory paths
        # also take self._lock internally, so reentrancy must be allowed.
        self._lock = threading.RLock()

        # Initialize defaults
        self._init_defaults()

    def _init_defaults(self):
        """Create default tenant, roles, and admin user."""
        # Default tenant
        tenant = Tenant(id=COMPANY_TENANT_ID, name="GasFlow")
        self._tenants[COMPANY_TENANT_ID] = tenant

        # Default roles
        for sys_role in SystemRole:
            if sys_role is SystemRole.SERVICE:
                # `SERVICE` NÃO é role de usuário: é identidade interna de
                # máquina-para-máquina, criada por request em
                # `TenantContext(role=SERVICE, permissions=set())`.
                # Persisti-la viola a invariante do enum ("não é persistida
                # em `auth_roles`") e diverge do catálogo `ROLE_MATRIX`, que é
                # a fonte da verdade do seed. Ver `rbac_seed.ROLE_MATRIX`.
                continue
            role = Role(
                name=sys_role.value,
                system_role=sys_role,
                permissions=ROLE_PERMISSIONS.get(sys_role, []),
            )
            self._roles[role.id] = role

        # Default admin user (password from environment)
        admin_role = [r for r in self._roles.values() if r.system_role == SystemRole.ADMIN][0]
        admin = User(
            id="admin-001",
            username="admin",
            email="admin@gasflow.local",
            display_name="Administrator",
            password_hash=hash_password(settings.admin_password),
            status=UserStatus.ACTIVE,
        )
        self._users[admin.id] = admin
        self._users_by_username["admin"] = admin.id
        self._memberships.append(
            TenantMembership(
                user_id=admin.id,
                tenant_id=COMPANY_TENANT_ID,
                role_id=admin_role.id,
            )
        )

        # Persist to DB if available
        if self._use_db:
            self._persist_defaults_to_db()

    # ── DB Persistence Helpers ──────────────────────────

    def _persist_defaults_to_db(self):
        """Persist default tenant, roles, and admin user to DB."""
        from app.infrastructure.repositories.auth_repository import (
            SQLAlchemyRoleRepository,
            SQLAlchemyTenantRepository,
        )

        tenant_repo = SQLAlchemyTenantRepository(self._db)
        role_repo = SQLAlchemyRoleRepository(self._db)

        # Persist default tenant
        if not tenant_repo.get_by_tenant_id(COMPANY_TENANT_ID):
            tenant_repo.create(COMPANY_TENANT_ID, "GasFlow")

        self._ensure_default_roles(role_repo)
        self._ensure_bootstrap_admin(role_repo)

    def _ensure_default_roles(self, role_repo) -> None:
        # Persist default roles
        for sys_role in SystemRole:
            if sys_role is SystemRole.SERVICE:
                continue  # identidade de request, nunca em `auth_roles`
            if not role_repo.get_by_name(sys_role.value):
                role_repo.create(
                    role_id=str(uuid.uuid4()),
                    name=sys_role.value,
                    system_role=sys_role.value,
                    permissions=ROLE_PERMISSIONS.get(sys_role, []),
                )

    def _ensure_bootstrap_admin(self, role_repo) -> None:
        from app.infrastructure.repositories.auth_repository import (
            SQLAlchemyMembershipRepository,
            SQLAlchemyUserRepository,
        )

        user_repo = SQLAlchemyUserRepository(self._db)
        membership_repo = SQLAlchemyMembershipRepository(self._db)

        # Admin de bootstrap: identidade EXATA (id `admin-001` + username
        # `admin`, os dois que este método cria). Só ela é recuperada/
        # sincronizada automaticamente — um usuário comum que por acaso
        # tenha username `admin` (ou o id, com outro username) nunca é
        # promovido nem tem a senha tomada pelo boot; esse caso é
        # divergência para o inventário/regularização manual.
        admin_by_name = user_repo.get_by_username("admin")
        admin_by_id = user_repo.get_by_id("admin-001")
        admin_role = role_repo.get_by_name("ADMIN")

        if admin_by_name is None and admin_by_id is None:
            self._create_bootstrap_admin(user_repo, membership_repo, admin_role)
            return

        is_bootstrap_admin = (
            admin_by_name is not None
            and admin_by_id is not None
            and admin_by_name.id == admin_by_id.id == "admin-001"
            and admin_by_name.username == "admin"
        )
        if not is_bootstrap_admin:
            logger.warning(
                "auth.bootstrap.identity_mismatch admin_by_name=%s admin_by_id=%s "
                "— bootstrap NÃO recupera/promove; regularização manual.",
                getattr(admin_by_name, "id", None),
                getattr(admin_by_id, "username", None),
            )
            self._audit(
                "admin-001",
                COMPANY_TENANT_ID,
                AuditAction.RESOURCE_MODIFIED.value,
                result="BOOTSTRAP_REFUSED",
                resource="auth_membership",
                resource_id="admin-001",
                details={"bootstrap_recovery": "identity_mismatch"},
            )
            return

        self._reconcile_bootstrap_admin(admin_by_id, membership_repo, admin_role)

    @staticmethod
    def _enforce_initial_password_change() -> bool:
        """Em produção/desenvolvimento a senha bootstrap exige troca no 1º acesso.

        A suíte de testes (ENVIRONMENT=test) usa o admin bootstrap para dezenas
        de fixtures de rotas protegidas; o gate de troca é desligado apenas
        nesse ambiente, onde a senha é fixa de teste.
        """
        if not getattr(settings, "admin_bootstrap_require_password_change", True):
            return False
        try:
            env = (settings.environment or "").strip().lower()
        except Exception:
            env = ""
        return env not in ("test", "testing")

    def _bootstrap_password_marker_exists(self) -> bool:
        from app.infrastructure.repositories.settings_model import SystemSettingModel

        return self._db.get(SystemSettingModel, self.BOOTSTRAP_PASSWORD_MARKER) is not None

    def _mark_bootstrap_password_initialized(self) -> None:
        from app.infrastructure.repositories.settings_model import SystemSettingModel

        if self._db.get(SystemSettingModel, self.BOOTSTRAP_PASSWORD_MARKER) is None:
            self._db.add(
                SystemSettingModel(
                    id=self.BOOTSTRAP_PASSWORD_MARKER,
                    category="security",
                    value={"initialized": True},
                    description="Senha bootstrap do admin aplicada; não sobrescrever no boot.",
                    is_editable=False,
                    updated_by="system",
                )
            )

    def _create_bootstrap_admin(self, user_repo, membership_repo, admin_role) -> None:
        if not admin_role:
            return
        # Usuário + membership + audit + marcador numa transação só: boot
        # interrompido no meio não deixa admin órfão commitado.
        try:
            created = user_repo.create(
                user_id="admin-001",
                username="admin",
                email="admin@gasflow.local",
                display_name="Administrator",
                password_hash=hash_password(settings.admin_password),
                role_id=admin_role.id,
                commit=False,
            )
            if self._enforce_initial_password_change():
                created.must_change_password = True
            membership_repo.create(
                "admin-001", COMPANY_TENANT_ID, admin_role.id, commit=False
            )
            self._mark_bootstrap_password_initialized()
            self._audit(
                "admin-001",
                COMPANY_TENANT_ID,
                AuditAction.USER_CREATED.value,
                result="BOOTSTRAP",
                resource="auth_membership",
                resource_id="admin-001",
                details={"bootstrap": True},
                commit=False,
            )
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

    def _reconcile_bootstrap_admin(self, admin_user, membership_repo, admin_role) -> None:
        # ADMIN_PASSWORD é aplicada UMA vez (primeiro boot ou banco legado sem
        # marcador). Depois, troca de senha do usuário é preservada: o boot
        # nunca ressuscita a senha do ambiente. A aplicação e o marcador
        # entram na mesma transação do reconcile de membership.
        if not self._bootstrap_password_marker_exists():
            password_changed = not verify_password(
                settings.admin_password, admin_user.password_hash
            )
            if password_changed:
                admin_user.password_hash = hash_password(settings.admin_password)
            if password_changed or self._enforce_initial_password_change():
                admin_user.must_change_password = True
            self._mark_bootstrap_password_initialized()

        memberships = membership_repo.list_for_user(admin_user.id)
        if len(memberships) == 1 and memberships[0].tenant_id == COMPANY_TENANT_ID:
            # Estado correto (papel conferido abaixo): nada a recriar —
            # reexecutar o boot é no-op, sem duplicar membership/audit.
            self._audit_existing_bootstrap_membership(admin_user, memberships[0], admin_role)
            self._db.commit()
            return

        if memberships:
            self._refuse_bootstrap_memberships(admin_user, memberships)
            self._db.commit()
            return

        self._recover_bootstrap_membership(admin_user, membership_repo, admin_role)

    def _audit_existing_bootstrap_membership(self, admin_user, membership, admin_role) -> None:
        if admin_role and membership.role_id != admin_role.id:
            # Membership existe com papel não-ADMIN: NÃO promover em
            # silêncio no boot; registrar para decisão do dono.
            logger.warning(
                "auth.bootstrap.admin_membership_role role_id=%s — "
                "membership do admin sem papel ADMIN; boot não promove.",
                membership.role_id,
            )
            self._audit(
                admin_user.id,
                COMPANY_TENANT_ID,
                AuditAction.RESOURCE_MODIFIED.value,
                result="BOOTSTRAP_REFUSED",
                resource="auth_membership",
                resource_id=admin_user.id,
                details={"bootstrap_recovery": "non_admin_role"},
                commit=False,
            )

    def _refuse_bootstrap_memberships(self, admin_user, memberships) -> None:
        # Membership só em outro tenant ou múltiplas: adicionar a da
        # empresa criaria ambiguidade (login fail-closed) ou escolheria
        # contexto pelo dono. Não mexer; auditar a recusa.
        logger.warning(
            "auth.bootstrap.admin_memberships tenants=%s — boot não "
            "adiciona membership; regularização manual.",
            [m.tenant_id for m in memberships],
        )
        self._audit(
            admin_user.id,
            COMPANY_TENANT_ID,
            AuditAction.RESOURCE_MODIFIED.value,
            result="BOOTSTRAP_REFUSED",
            resource="auth_membership",
            resource_id=admin_user.id,
            details={
                "bootstrap_recovery": "existing_memberships",
                "tenant_ids": [m.tenant_id for m in memberships],
            },
            commit=False,
        )

    def _recover_bootstrap_membership(self, admin_user, membership_repo, admin_role) -> None:
        # Órfão de bootstrap (existe, zero memberships): recriar a
        # membership ADMIN da empresa de forma idempotente (o estado
        # acima torna o próximo boot no-op) e auditável, na mesma
        # transação da sincronização de senha.
        if not admin_role:
            self._db.rollback()
            logger.warning("auth.bootstrap.admin_role_missing — recuperação adiada.")
            return
        try:
            membership_repo.create(
                admin_user.id, COMPANY_TENANT_ID, admin_role.id, commit=False
            )
            if admin_user.role_id is None:
                admin_user.role_id = admin_role.id
            self._audit(
                admin_user.id,
                COMPANY_TENANT_ID,
                AuditAction.RESOURCE_MODIFIED.value,
                result="BOOTSTRAP_RECOVERY",
                resource="auth_membership",
                resource_id=admin_user.id,
                details={"bootstrap_recovery": "membership_recreated"},
                commit=False,
            )
            self._db.commit()
            logger.warning(
                "auth.bootstrap.membership_recovered user_id=%s tenant=%s",
                admin_user.id,
                COMPANY_TENANT_ID,
            )
        except Exception:
            self._db.rollback()
            raise

    def _get_user_repo(self):
        from app.infrastructure.repositories.auth_repository import SQLAlchemyUserRepository

        return SQLAlchemyUserRepository(self._db)

    def _get_session_repo(self):
        from app.infrastructure.repositories.auth_repository import SQLAlchemySessionRepository

        return SQLAlchemySessionRepository(self._db)

    def _resolve_session_id(self, token: str) -> Optional[str]:
        """Traduz o apresentado (access JWT B5 ou token opaco) em session_id.

        O token opaco NÃO é mais persistido em claro (só `sha256:<hex>`),
        então não existe "devolver o token da sessão" a partir do JWT: a
        resolução é pela LINHA da sessão (`sid` do JWT, ou busca pelo hash
        do opaco). Devolve ``None`` para JWT inválido/expirado, sessão
        inexistente/revogada ou token opaco desconhecido. Ponto único de
        tradução para `validate_token` e `logout` não divergirem.
        """
        if not token:
            return None
        if operator_token.looks_like_jwt(token):
            try:
                payload = operator_token.verify_access_token(token)
            except operator_token.TokenError:
                return None
            session_id = str(payload.get("sid") or "")
            if not session_id:
                return None
            if self._use_db:
                model = self._get_session_repo().get_by_id(session_id)
                return model.id if model and model.status == "ACTIVE" else None
            session = self._sessions.get(session_id)
            return session.id if session and session.status == SessionStatus.ACTIVE else None
        # Token opaco (legado/desktop): resolve pelo hash, com upgrade da
        # linha legada em claro dentro do repositório.
        if self._use_db:
            model = self._get_session_repo().get_by_token(token)
            return model.id if model else None
        return self._sessions_by_token.get(hash_session_token(token))

    def _get_tenant_repo(self):
        from app.infrastructure.repositories.auth_repository import SQLAlchemyTenantRepository

        return SQLAlchemyTenantRepository(self._db)

    def _get_role_repo(self):
        from app.infrastructure.repositories.auth_repository import SQLAlchemyRoleRepository

        return SQLAlchemyRoleRepository(self._db)

    def _get_membership_repo(self):
        from app.infrastructure.repositories.auth_repository import SQLAlchemyMembershipRepository

        return SQLAlchemyMembershipRepository(self._db)

    def _get_audit_repo(self):
        from app.infrastructure.repositories.auth_repository import SQLAlchemyAuditRepository

        return SQLAlchemyAuditRepository(self._db)

    def _db_user_to_domain(self, model) -> User:
        """Convert AuthUserModel to domain User.

        Status fora do enum no banco vira DISABLED (recusa limpa no
        login/validate), nunca ValueError/500 na conversão.
        """
        try:
            status = UserStatus(model.status)
        except ValueError:
            logger.warning("auth.user.invalid_status user_id=%s status=%r", model.id, model.status)
            status = UserStatus.DISABLED
        return User(
            id=model.id,
            username=model.username,
            email=model.email,
            display_name=model.display_name,
            password_hash=model.password_hash,
            status=status,
            created_at=model.created_at,
            updated_at=model.updated_at,
            failed_login_attempts=model.failed_login_attempts,
            locked_until=model.locked_until,
            must_change_password=bool(getattr(model, "must_change_password", False)),
            driver_id=getattr(model, "driver_id", None),
        )

    def _db_session_to_domain(self, model) -> Session:
        """Convert AuthSessionModel to domain Session."""
        return Session(
            id=model.id,
            user_id=model.user_id,
            tenant_id=model.tenant_id,
            token=model.token,
            status=SessionStatus(model.status),
            created_at=model.created_at,
            expires_at=model.expires_at,
            last_seen_at=model.last_seen_at,
            revoked_at=model.revoked_at,
            ip_address=model.ip_address,
            user_agent=model.user_agent,
        )

    def _db_role_to_domain(self, model) -> Optional[Role]:
        """Convert AuthRoleModel to domain Role.

        Papel fora do enum no banco (linha legada/corrompida) devolve
        None: quem chama recusa fail-closed com audit, em vez de o
        ValueError do enum virar 500 no login/validate.
        """
        try:
            system_role = SystemRole(model.system_role)
        except ValueError:
            logger.warning(
                "auth.role.invalid role_id=%s system_role=%r — papel recusado.",
                model.id, model.system_role,
            )
            return None
        return Role(
            id=model.id,
            name=model.name,
            system_role=system_role,
            permissions=model.permissions or [],
            created_at=model.created_at,
        )

    def _db_membership_to_domain(self, model) -> TenantMembership:
        """Convert AuthMembershipModel to domain TenantMembership."""
        return TenantMembership(
            id=model.id,
            user_id=model.user_id,
            tenant_id=model.tenant_id,
            role_id=model.role_id,
            created_at=model.created_at,
        )

    def _db_tenant_to_domain(self, model) -> Tenant:
        """Convert AuthTenantModel to domain Tenant."""
        return Tenant(
            id=model.tenant_id,
            name=model.name,
            status=model.status,
            created_at=model.created_at,
        )

    def _get_role(self, role_id: str) -> Optional[Role]:
        """Get role by ID from DB or in-memory."""
        if self._use_db:
            role_model = self._get_role_repo().get_by_id(role_id)
            return self._db_role_to_domain(role_model) if role_model else None
        return self._roles.get(role_id)

    @staticmethod
    def _session_system_role(role: Optional[Role]) -> Optional[SystemRole]:
        """Papel utilizável numa sessão de usuário, ou None (fail-closed).

        None cobre papel ausente/inválido no banco E `SERVICE`: SERVICE é
        identidade interna máquina-máquina (gateway WhatsApp), nunca
        sessão de login — uma linha legada em `auth_roles` com SERVICE
        não pode virar contexto autenticado.
        """
        if role is None:
            return None
        try:
            system_role = SystemRole(role.system_role)
        except ValueError:
            return None
        if system_role is SystemRole.SERVICE:
            return None
        return system_role

    # ── Authentication ───────────────────────────────────

    @_db_synchronized
    def login(
        self,
        username: str,
        password: str,
        ip_address: str = "",
        user_agent: str = "",
        platform: str = operator_token.PLATFORM_DESKTOP,
    ) -> Dict[str, Any]:
        """Authenticate user and create session.
        Generic error messages prevent user enumeration."""
        GENERIC_ERROR = "Invalid credentials."

        # Rate limit check: balde por (conta, origem), nunca por conta sozinha.
        # Chave com hash — username em texto puro não vai para o Redis — e com
        # a origem, para que um atacante de um IP não consuma o orçamento da
        # conta de quem tenta entrar legitimamente de outro lugar (CGNAT,
        # escritório, celular).
        account_key = hashlib.sha256((username or "").strip().lower().encode()).hexdigest()[:16]
        origin_key = hashlib.sha256((ip_address or "unknown").encode()).hexdigest()[:16]
        if not self._rate_limiter.check(f"login:acct:{account_key}:ip:{origin_key}", 5, 300):
            self._audit(username, COMPANY_TENANT_ID, AuditAction.AUTH_FAILURE.value, result="RATE_LIMITED", ip=ip_address)
            return {"success": False, "error": "Too many login attempts. Try again later."}

        # Find user
        user = self._resolve_login_user(username)

        if not user:
            self._audit(
                username or "unknown", COMPANY_TENANT_ID, AuditAction.AUTH_FAILURE.value, result="USER_NOT_FOUND", ip=ip_address
            )
            # Constant-time: run bcrypt to prevent timing attacks
            import bcrypt as _bcrypt

            _bcrypt.hashpw(b"dummy", _bcrypt.gensalt())
            return {"success": False, "error": GENERIC_ERROR}

        # Check status — same error message
        if user.status == UserStatus.DISABLED:
            return {"success": False, "error": GENERIC_ERROR}
        if user.is_locked:
            # Mensagem igual à de senha errada: "conta bloqueada" só aparece
            # para conta que existe, então era um oráculo de enumeração.
            self._audit(user.id, COMPANY_TENANT_ID, AuditAction.AUTH_FAILURE.value, result="LOCKED", ip=ip_address)
            return {"success": False, "error": GENERIC_ERROR}

        # Verify password
        if not verify_password(password, user.password_hash):
            return self._handle_wrong_password(user, ip_address, GENERIC_ERROR)

        # Reset failed attempts
        user.failed_login_attempts = 0
        user.locked_until = None

        # Rehash password if using legacy format
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        # Contexto empresarial: a membership válida É a autorização de
        # entrada. Sem membership (ou com papel inexistente) o login é
        # RECUSADO — falhar alto com erro claro. Antes, caía em silêncio
        # no tenant `default` como OPERATOR, e como `default` era também
        # o escopo de plataforma, um cadastro incompleto virava sessão no
        # contexto canônico/plataforma. A senha já foi verificada neste
        # ponto, então o erro pode ser específico sem virar oráculo de
        # enumeração para quem não conhece a senha.
        membership, membership_error, tenant_ids = self._resolve_company_membership(user.id)
        role = self._get_role(membership.role_id) if membership else None
        system_role = self._session_system_role(role)
        if membership is None or system_role is None:
            # Sem membership, ambígua (2+ tenants), fora da empresa,
            # papel inválido no banco ou SERVICE: recusa limpa (nunca
            # 500, nunca contexto escolhido/inventado) + audit com o
            # motivo exato. A senha já foi verificada: o erro pode ser
            # específico sem virar oráculo de enumeração.
            if membership is None:
                self._audit_membership_refusal(
                    user.id, membership_error or "NO_MEMBERSHIP", tenant_ids, ip=ip_address
                )
                errors = {
                    "AMBIGUOUS_MEMBERSHIP": (
                        "User has ambiguous memberships in multiple tenants. "
                        "Contact the administrator."
                    ),
                }
                error = errors.get(
                    membership_error or "",
                    "User has no company membership. Contact the administrator.",
                )
            else:
                logger.warning(
                    "auth.login.refused user_id=%s reason=INVALID_ROLE — "
                    "login recusado: papel inválido na empresa.",
                    user.id,
                )
                self._audit(
                    user.id,
                    COMPANY_TENANT_ID,
                    AuditAction.AUTH_FAILURE.value,
                    result="INVALID_ROLE",
                    ip=ip_address,
                )
                error = "User has no company membership. Contact the administrator."
            return {"success": False, "error": error}
        tenant_id = membership.tenant_id

        # Create session
        token = generate_token(user.id, tenant_id)
        session = Session(
            user_id=user.id,
            tenant_id=tenant_id,
            token=token,
            expires_at=datetime.utcnow() + timedelta(minutes=self.SESSION_TTL_MINUTES),
            ip_address=ip_address,
            user_agent=user_agent,
        )

        effective_platform = (
            platform if platform in operator_token.VALID_PLATFORMS else operator_token.PLATFORM_DESKTOP
        )
        self._persist_session(
            user, session, tenant_id, token, ip_address, user_agent, platform=effective_platform
        )

        # B5: emite o par access (JWT curto, preso ao `sid`) + refresh rotativo.
        # O token opaco continua sendo gravado na sessão: ele é o `sid` e segue
        # como caminho de compatibilidade de quem já tinha token.
        refresh_token = self._issue_refresh_token(session)
        access_token = operator_token.issue_access_token(
            user_id=user.id,
            tenant_id=tenant_id,
            session_id=session.id,
            role=system_role.value,
            platform=effective_platform,
        )

        self._audit(user.id, tenant_id, AuditAction.AUTH_SUCCESS.value, result="SUCCESS", ip=ip_address)

        return {
            "success": True,
            "token": token,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": operator_token.ACCESS_TTL_MINUTES * 60,
            "user": {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "display_name": user.display_name,
                # P0: cliente usa para forçar a troca de senha no próximo acesso
                "must_change_password": bool(user.must_change_password),
            },
            **self._relay_driver_credential(user, system_role, tenant_id),
            "tenant_id": tenant_id,
            "role": system_role.value,
            # `expires_at` é Optional no domínio (sessão sem TTL); sem o guard o
            # login levantava AttributeError em None.
            "expires_at": session.expires_at.isoformat() if session.expires_at else None,
        }

    def _resolve_login_user(self, username: str) -> Optional[User]:
        """Localiza o usuário para o login (DB ou memória)."""
        if self._use_db:
            user_repo = self._get_user_repo()
            user_model = user_repo.get_by_username(username)
            return self._db_user_to_domain(user_model) if user_model else None
        user_id = self._users_by_username.get(username)
        return self._users.get(user_id) if user_id else None

    def _handle_wrong_password(self, user: User, ip_address: str, error: str) -> Dict[str, Any]:
        """Conta a falha, aplica lockout quando cabível e registra o audit."""
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= self.MAX_FAILED_ATTEMPTS:
            user.status = UserStatus.LOCKED
            user.locked_until = datetime.utcnow() + timedelta(minutes=self.LOCKOUT_MINUTES)
            self._audit(user.id, COMPANY_TENANT_ID, AuditAction.AUTH_LOCKOUT.value, result="LOCKED", ip=ip_address)
        self._audit(user.id, COMPANY_TENANT_ID, AuditAction.AUTH_FAILURE.value, result="WRONG_PASSWORD", ip=ip_address)
        # Persist failed attempts to DB
        if self._use_db:
            self._get_user_repo().update(
                user.id,
                failed_login_attempts=user.failed_login_attempts,
                status=user.status.value,
                locked_until=user.locked_until,
            )
        return {"success": False, "error": error}

    def _persist_session(
        self,
        user: User,
        session: Session,
        tenant_id: str,
        token: str,
        ip_address: str,
        user_agent: str,
        platform: str = operator_token.PLATFORM_DESKTOP,
    ) -> None:
        """Grava a sessão nova (DB ou memória) e zera as tentativas falhas.

        `platform` fica na sessão porque o refresh precisa reemitir o access
        com a mesma plataforma (mobile continua mobile após a rotação).
        """
        if self._use_db:
            session_repo = self._get_session_repo()
            session_repo.enforce_max_sessions(user.id, self.MAX_SESSIONS_PER_USER)
            session_repo.create(
                session_id=session.id,
                user_id=user.id,
                tenant_id=tenant_id,
                token=token,
                expires_at=session.expires_at,
                ip_address=ip_address,
                user_agent=user_agent,
                platform=platform,
            )
            # Update user's failed attempts
            self._get_user_repo().update(
                user.id,
                failed_login_attempts=0,
                locked_until=None,
                password_hash=user.password_hash,
            )
        else:
            with self._lock:
                user_sessions = [
                    s for s in self._sessions.values() if s.user_id == user.id and s.status == SessionStatus.ACTIVE
                ]
                if len(user_sessions) >= self.MAX_SESSIONS_PER_USER:
                    oldest = user_sessions[0]
                    oldest.revoke()
                # Memória espelha o banco: só o hash do token é guardado.
                session.token = hash_session_token(token)
                self._sessions[session.id] = session
                self._sessions_by_token[session.token] = session.id

    @_db_synchronized
    def issue_session_for_driver(
        self,
        user_id: str,
        tenant_id: str,
        *,
        ip_address: str = "",
        user_agent: str = "",
        platform: str = operator_token.PLATFORM_MOBILE,
    ) -> Optional[Dict[str, Any]]:
        """Emite sessão para um entregador já provado por outro fator.

        Usado pelo fluxo de vinculação QR (D2): o desafio assinado **é** a
        prova de posse, portanto não há senha a verificar. Todas as demais
        invariantes do login continuam valendo e são revalidadas aqui, porque
        o desafio pode ter sido criado antes de o usuário ser desativado:

        * usuário existe, está ACTIVE e não está bloqueado;
        * ``auth_users.driver_id`` preenchido (vínculo com o entregador);
        * membership no **tenant exato** do desafio;
        * role persistida é ``DRIVER``.

        Qualquer falha devolve ``None`` — sem oráculo que distinga o motivo.
        """
        if not self._use_db:
            return None

        user_model = self._get_user_repo().get_by_id(user_id)
        if not user_model:
            return None
        user = self._db_user_to_domain(user_model)
        if not user.is_active or not user.driver_id:
            return None

        membership, membership_error, tenant_ids = self._resolve_company_membership(
            user.id, tenant_id
        )
        if not membership:
            # Ambiguidade/fora da empresa também recusam aqui: o QR não
            # pode emitir sessão num contexto que o login recusaria.
            self._audit_membership_refusal(
                user.id, membership_error or "NO_MEMBERSHIP", tenant_ids, ip=ip_address
            )
            return None
        role = self._get_role(membership.role_id)
        if not role or role.system_role != SystemRole.DRIVER:
            return None

        token = generate_token(user.id, tenant_id)
        session = Session(
            user_id=user.id,
            tenant_id=tenant_id,
            token=token,
            expires_at=datetime.utcnow() + timedelta(minutes=self.SESSION_TTL_MINUTES),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self._persist_session(user, session, tenant_id, token, ip_address, user_agent)
        refresh_token = self._issue_refresh_token(session)
        access_token = operator_token.issue_access_token(
            user_id=user.id,
            tenant_id=tenant_id,
            session_id=session.id,
            role=role.system_role.value,
            platform=platform if platform in operator_token.VALID_PLATFORMS else operator_token.PLATFORM_MOBILE,
        )
        self._audit(
            user.id,
            tenant_id,
            AuditAction.AUTH_SUCCESS.value,
            result="QR_BINDING",
            ip=ip_address,
        )

        return {
            "success": True,
            "token": token,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": operator_token.ACCESS_TTL_MINUTES * 60,
            "user": {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "display_name": user.display_name,
                "must_change_password": bool(user.must_change_password),
                "driver_id": user.driver_id,
            },
            **self._relay_driver_credential(user, role.system_role, tenant_id),
            "tenant_id": tenant_id,
            "role": role.system_role.value,
            "session_id": session.id,
            "expires_at": session.expires_at.isoformat() if session.expires_at else None,
        }

    def _relay_driver_credential(
        self, user: User, system_role: SystemRole, tenant_id: str
    ) -> Dict[str, Any]:
        """Credencial assinada do relay p/ entregador (aditiva na resposta).

        Só para papel DRIVER no tenant canônico da empresa — o relay
        recusa tenant fora do canônico, então emitir para outro papel/
        tenant só entregaria credencial inútil (e, pior, um OPERATOR com
        `driver_id` preenchido ganharia credencial de localização).
        Só existe com `GASFLOW_RELAY_DRIVER_SIGNING_SECRET` (>= 32 chars)
        configurado; sem isso, resposta inalterada e o mobile segue no
        caminho legado do relay durante a transição.
        """
        if system_role is not SystemRole.DRIVER or tenant_id != COMPANY_TENANT_ID:
            return {}
        driver_id = getattr(user, "driver_id", None)
        if not driver_id:
            return {}
        from app.application.security.relay_driver_token import mint_driver_relay_token

        token = mint_driver_relay_token(driver_id)
        return {"relay_driver_token": token} if token else {}

    def _issue_refresh_token(self, session: Session) -> str:
        """Gera o refresh rotativo e (em DB) grava o hash na sessão."""
        refresh_token = operator_token.generate_refresh_token()
        if self._use_db:
            self._get_session_repo().set_refresh(
                session.id,
                operator_token.hash_refresh_token(refresh_token),
                operator_token.refresh_expiry(),
            )
        return refresh_token

    @_db_synchronized
    def refresh_session(self, refresh_token: str, *, ip_address: str = "") -> Optional[Dict[str, Any]]:
        """Rotaciona o par access+refresh do operador (B5).

        Devolve ``None`` para refresh desconhecido, de sessão não ativa ou
        expirado. Reuso de um refresh já rotacionado **revoga a sessão**: um
        token trocado só reaparece se vazou, e nesse caso a família inteira
        morre — mesmo sinal que o fluxo do app do entregador já detecta.
        """
        if not refresh_token or not self._use_db:
            # Sem DB não existe família de refresh para rotacionar.
            return None
        repo = self._get_session_repo()
        presented_hash = operator_token.hash_refresh_token(refresh_token)
        session_model, is_reuse = repo.find_by_refresh_hash(presented_hash)
        if not session_model:
            return None
        if is_reuse:
            repo.revoke(session_model.id)
            logger.warning("refresh.reuse — sessão %s revogada", session_model.id)
            self._audit(
                session_model.user_id,
                session_model.tenant_id,
                AuditAction.SESSION_REVOKED.value,
                result="REFRESH_REUSE",
                ip=ip_address,
            )
            return None
        if session_model.status != "ACTIVE":
            return None
        if not session_model.expires_at or datetime.utcnow() > session_model.expires_at:
            return None
        if session_model.refresh_expires_at and datetime.utcnow() > session_model.refresh_expires_at:
            return None

        user_model = self._get_user_repo().get_by_id(session_model.user_id)
        if not user_model:
            return None
        user = self._db_user_to_domain(user_model)
        if not user.is_active:
            return None

        membership, membership_error, tenant_ids = self._resolve_company_membership(
            user.id, session_model.tenant_id
        )
        role = self._get_role(membership.role_id) if membership else None
        system_role = self._session_system_role(role)
        if membership is None or role is None or system_role is None:
            # Membership removida/ambígua/fora da empresa, papel
            # inválido ou SERVICE depois do login: refresh não
            # ressuscita nem mantém contexto — recusa + audit.
            self._audit_membership_or_role_refusal(
                user.id, membership, membership_error, tenant_ids, ip=ip_address
            )
            return None

        new_refresh = operator_token.generate_refresh_token()
        now = datetime.utcnow()
        repo.rotate_refresh(
            session_model.id,
            presented_hash,
            operator_token.hash_refresh_token(new_refresh),
            operator_token.refresh_expiry(),
            session_expires_at=now + timedelta(minutes=self.SESSION_TTL_MINUTES),
        )
        access_token = operator_token.issue_access_token(
            user_id=user.id,
            tenant_id=session_model.tenant_id,
            session_id=session_model.id,
            role=system_role.value,
            # Preserva a plataforma da sessão (mobile ⇒ mobile). Sessões
            # antigas sem o campo continuam caindo no default desktop.
            platform=session_model.platform
            if session_model.platform in operator_token.VALID_PLATFORMS
            else operator_token.PLATFORM_DESKTOP,
        )
        self._audit(
            user.id,
            session_model.tenant_id,
            AuditAction.AUTH_SUCCESS.value,
            result="REFRESH",
            ip=ip_address,
        )
        return {
            "success": True,
            "access_token": access_token,
            "refresh_token": new_refresh,
            "token_type": "Bearer",
            "expires_in": operator_token.ACCESS_TTL_MINUTES * 60,
            # Entregador renova também a credencial do relay (TTL curto):
            # sem isto ela só existia no login e expirava em uso.
            **self._relay_driver_credential(user, system_role, session_model.tenant_id),
            "tenant_id": session_model.tenant_id,
            "role": system_role.value,
        }

    @_db_synchronized
    def logout(self, token: str) -> bool:
        """Revoke a session. Aceita o access JWT ou o token opaco da sessão."""
        session_id = self._resolve_session_id(token)
        if not session_id:
            return False
        if self._use_db:
            session_repo = self._get_session_repo()
            session_model = session_repo.get_by_id(session_id)
            if not session_model:
                return False
            session_repo.revoke(session_model.id)
            self._audit(
                session_model.user_id, session_model.tenant_id, AuditAction.SESSION_REVOKED.value, result="SUCCESS"
            )
            return True
        else:
            session = self._sessions.get(session_id)
            if not session:
                return False
            session.revoke()
            self._audit(session.user_id, session.tenant_id, AuditAction.SESSION_REVOKED.value, result="SUCCESS")
            return True

    @_db_synchronized
    def validate_token(self, token: str) -> Optional[TenantContext]:
        """Validate token and return tenant context.

        Aceita o access JWT do operador (B5) **ou** o token opaco de sessão.
        Nos dois casos a linha da sessão é a fonte de verdade, então revogar
        sessão corta o acesso na hora — sem esperar o JWT expirar.
        """
        if not token:
            return None

        session_id = self._resolve_session_id(token)
        if not session_id:
            return None

        if self._use_db:
            return self._validate_session_db(session_id)
        return self._validate_session_memory(session_id)

    def _validate_session_db(self, session_id: str) -> Optional[TenantContext]:
        """Valida a sessão (já resolvida) contra o DB (fonte de verdade)."""
        session_repo = self._get_session_repo()
        session_model = session_repo.get_by_id(session_id)
        if not session_model or session_model.status != "ACTIVE":
            return None
        # Check expiry
        if session_model.expires_at and datetime.utcnow() > session_model.expires_at:
            return None

        user_repo = self._get_user_repo()
        user_model = user_repo.get_by_id(session_model.user_id)
        if not user_model:
            return None
        user = self._db_user_to_domain(user_model)
        if not user.is_active:
            return None

        # Membership válida no tenant da sessão é obrigatória: removida
        # depois do login, a sessão deixa de autorizar (401), em vez de
        # seguir como OPERATOR sem permissões no contexto canônico.
        membership, membership_error, tenant_ids = self._resolve_company_membership(
            user.id, session_model.tenant_id
        )
        role = self._get_role(membership.role_id) if membership else None
        system_role = self._session_system_role(role)
        if membership is None or system_role is None:
            # Sessão viva não contorna a regra do login: membership que
            # virou ambígua/fora da empresa mata a sessão no validate.
            if membership is None:
                self._audit_membership_refusal(
                    user.id, membership_error or "NO_MEMBERSHIP", tenant_ids
                )
            else:
                self._audit(
                    user.id,
                    COMPANY_TENANT_ID,
                    AuditAction.AUTH_FAILURE.value,
                    result="INVALID_ROLE",
                )
            return None
        # P0 3.2: permissões do DB (catálogo + matriz + overrides) com
        # fallback para o JSON/dict legado quando o DB não tem catálogo.
        # SEC-01B: sem membership no tenant da sessão não há papel — e não há
        # permissões. Nada compensa a ausência de membership (nem override);
        # a fronteira fica aqui, na fronteira de autorização compartilhada,
        # e não em uma rota. Identidades globais (SYSTEM / serviço) não passam
        # por cá sem membership: elas nascem com membership ou autenticam por
        # chave de serviço.
        try:
            from app.application.security.permission_policy_loader import get_policy_loader

            permissions = get_policy_loader().load_for_user(user.id, membership.role_id)
        except Exception:
            logger.exception("policy.loader.unavailable — usando permissões do role JSON")
            permissions = set(role.permissions) if role else set()

        # Update last seen
        session_repo.update_last_seen(session_model.id)

        return TenantContext(
            user_id=user.id,
            tenant_id=session_model.tenant_id,
            role=system_role,
            permissions=permissions,
            session_id=session_model.id,
            must_change_password=bool(getattr(user, "must_change_password", False)),
            driver_id=getattr(user_model, "driver_id", None),
            is_platform_admin=_is_platform_role(system_role, session_model.tenant_id),
        )

    def _validate_session_memory(self, session_id: str) -> Optional[TenantContext]:
        """Valida a sessão contra as sessões em memória (fallback/testes)."""
        session = self._sessions.get(session_id)
        if not session or not session.is_valid:
            return None
        user = self._users.get(session.user_id)
        if not user or not user.is_active:
            return None
        membership, membership_error, tenant_ids = self._resolve_company_membership(
            user.id, session.tenant_id
        )
        role = self._get_role(membership.role_id) if membership else None
        system_role = self._session_system_role(role)
        if membership is None or role is None or system_role is None:
            self._audit_membership_or_role_refusal(
                user.id, membership, membership_error, tenant_ids
            )
            return None
        permissions = set(role.permissions)
        session.last_seen_at = datetime.utcnow()
        return TenantContext(
            user_id=user.id,
            tenant_id=session.tenant_id,
            role=system_role,
            permissions=permissions,
            session_id=session.id,
            must_change_password=bool(getattr(user, "must_change_password", False)),
            driver_id=getattr(user, "driver_id", None),
            is_platform_admin=_is_platform_role(system_role, session.tenant_id),
        )

    # ── RBAC ─────────────────────────────────────────────

    def check_permission(self, ctx: TenantContext, permission: str) -> bool:
        """Check if context has permission."""
        if not ctx.is_authenticated:
            return False
        return ctx.has_permission(permission)

    def check_resource_access(self, ctx: TenantContext, resource_tenant_id: str) -> bool:
        """Check if context can access a tenant-scoped resource."""
        if not ctx.is_authenticated:
            return False
        return ctx.tenant_id == resource_tenant_id

    # ── User Management ──────────────────────────────────

    @_db_synchronized
    def create_user(
        self,
        username: str,
        email: str,
        password: str,
        display_name: str = "",
        role_name: str = "OPERATOR",
        tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a new user no contexto explícito informado.

        `tenant_id` é obrigatório na prática: omitir levanta ValueError
        (antes caía em silêncio no tenant canônico). Sentinel None só
        para preservar a assinatura posicional existente.

        Atômico no banco: usuário + membership + audit numa transação
        só (flush em cada passo, um commit no fim). Falha na membership
        — ou no audit — faz rollback total: nunca nasce usuário órfão
        commitado, que é exatamente quem o login fail-closed recusa.
        Tenant/papel são validados ANTES de qualquer escrita.
        """
        if not tenant_id or not str(tenant_id).strip():
            raise ValueError(
                "create_user exige tenant_id explícito (ctx.tenant_id ou "
                "COMPANY_TENANT_ID); omissão não cai mais em 'default'."
            )
        if self._use_db:
            return self._create_user_db(username, email, password, display_name, role_name, tenant_id)
        return self._create_user_memory(username, email, password, display_name, role_name, tenant_id)

    def _create_user_db(
        self,
        username: str,
        email: str,
        password: str,
        display_name: str,
        role_name: str,
        tenant_id: str,
    ) -> Dict[str, Any]:
        user_repo = self._get_user_repo()
        if user_repo.get_by_username(username):
            return {"success": False, "error": "Username already exists"}
        if not self._get_tenant_repo().get_by_tenant_id(tenant_id):
            # Sem FK no modelo, membership em tenant inexistente
            # nasceria órfã de contexto — validar antes de escrever.
            return {"success": False, "error": f"Tenant '{tenant_id}' not found"}
        role_repo = self._get_role_repo()
        role = role_repo.get_by_name(role_name)
        if not role:
            return {"success": False, "error": f"Role '{role_name}' not found"}
        if self._session_system_role(self._db_role_to_domain(role)) is None:
            # SERVICE (identidade máquina-para-máquina, invariante do
            # enum) ou system_role fora do enum numa linha legada:
            # nenhum dos dois vira atribuição por `/auth/users`.
            return {
                "success": False,
                "error": "SERVICE is an internal identity and cannot be assigned to users"
                if role.system_role == SystemRole.SERVICE.value
                else f"Role '{role_name}' is invalid",
            }
        from sqlalchemy.exc import IntegrityError

        user_id = str(uuid.uuid4())
        try:
            user_repo.create(
                user_id=user_id,
                username=username,
                email=email,
                display_name=display_name or username,
                password_hash=hash_password(password),
                # Espelho legado sincronizado desde o nascimento: o
                # inventário de órfãos usa role_id como pista do papel.
                role_id=role.id,
                commit=False,
            )
            self._get_membership_repo().create(
                user_id, tenant_id, role.id, commit=False
            )
            self._audit(
                user_id,
                tenant_id,
                AuditAction.USER_CREATED.value,
                result="SUCCESS",
                commit=False,
            )
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            # SEC-01B: corrida contra outro INSERT do mesmo username viola
            # o unique global — resposta controlada (400 na API), nunca 500.
            # O rollback desfaz também membership/audit parciais.
            if "username" in str(exc).lower():
                return {"success": False, "error": "Username already exists"}
            raise
        except Exception:
            # Qualquer falha depois do primeiro flush (membership,
            # audit, commit): nada fica commitado pela metade.
            self._db.rollback()
            raise
        return {"success": True, "user_id": user_id}

    def _create_user_memory(
        self,
        username: str,
        email: str,
        password: str,
        display_name: str,
        role_name: str,
        tenant_id: str,
    ) -> Dict[str, Any]:
        if username in self._users_by_username:
            return {"success": False, "error": "Username already exists"}
        if tenant_id not in self._tenants:
            return {"success": False, "error": f"Tenant '{tenant_id}' not found"}
        role = next((r for r in self._roles.values() if r.name == role_name), None)
        if not role:
            return {"success": False, "error": f"Role '{role_name}' not found"}
        if role.system_role is SystemRole.SERVICE:
            # Mesma invariante do caminho de banco: SERVICE nunca é papel
            # de usuário — só existe no `TenantContext` de request.
            return {
                "success": False,
                "error": "SERVICE is an internal identity and cannot be assigned to users",
            }
        user = User(
            username=username,
            email=email,
            display_name=display_name or username,
            password_hash=hash_password(password),
        )
        with self._lock:
            self._users[user.id] = user
            self._users_by_username[username] = user.id
            self._memberships.append(
                TenantMembership(
                    user_id=user.id,
                    tenant_id=tenant_id,
                    role_id=role.id,
                )
            )
        self._audit(user.id, tenant_id, AuditAction.USER_CREATED.value, result="SUCCESS")
        return {"success": True, "user_id": user.id}

    @_db_synchronized
    def change_password(
        self, user_id: str, old_password: str, new_password: str, *, clear_must_change: bool = False
    ) -> Dict[str, Any]:
        """Change user password. Rehashes to bcrypt.

        clear_must_change=True (fluxo P0 3.8): troca obrigatória pós-reset —
        limpa must_change_password para que o próximo login/`/auth/me` não
        force novamente a troca.
        """
        if self._use_db:
            user_repo = self._get_user_repo()
            user_model = user_repo.get_by_id(user_id)
            if not user_model:
                return {"success": False, "error": "User not found"}
            if not verify_password(old_password, user_model.password_hash):
                return {"success": False, "error": "Current password is incorrect"}
            user_repo.update(
                user_id,
                password_hash=hash_password(new_password),
                **({"must_change_password": False} if clear_must_change else {}),
            )
            self._audit(user_id, COMPANY_TENANT_ID, AuditAction.PASSWORD_CHANGED.value, result="SUCCESS")
            return {"success": True}
        else:
            user = self._users.get(user_id)
            if not user:
                return {"success": False, "error": "User not found"}
            if not verify_password(old_password, user.password_hash):
                return {"success": False, "error": "Current password is incorrect"}
            user.password_hash = hash_password(new_password)
            if clear_must_change:
                user.must_change_password = False
            self._audit(user_id, COMPANY_TENANT_ID, AuditAction.PASSWORD_CHANGED.value, result="SUCCESS")
            return {"success": True}

    @_db_synchronized
    def get_user_context(self, user_id: str, tenant_id: str) -> Optional[TenantContext]:
        """Contexto do usuário — mesma resolução canônica do login.

        Tenant explícito fora da empresa ou membership ambígua não
        geram contexto por esta porta lateral.
        """
        if self._use_db:
            user_model = self._get_user_repo().get_by_id(user_id)
            user = self._db_user_to_domain(user_model) if user_model else None
        else:
            user = self._users.get(user_id)
        if not user or not user.is_active:
            return None
        membership, membership_error, tenant_ids = self._resolve_company_membership(
            user_id, tenant_id
        )
        role = self._get_role(membership.role_id) if membership else None
        system_role = self._session_system_role(role)
        if membership is None or role is None or system_role is None:
            self._audit_membership_or_role_refusal(
                user_id, membership, membership_error, tenant_ids
            )
            return None
        return TenantContext(
            user_id=user.id,
            tenant_id=tenant_id,
            role=system_role,
            permissions=set(role.permissions),
            is_platform_admin=_is_platform_role(system_role, tenant_id),
        )

    # ── Audit ────────────────────────────────────────────

    def _audit(
        self,
        actor_id: str,
        tenant_id: str,
        action: str,
        result: str = "SUCCESS",
        resource: str = "",
        resource_id: str = "",
        ip: str = "",
        details: Optional[Dict] = None,
        commit: bool = True,
    ):
        if self._use_db:
            self._get_audit_repo().create(
                actor_id=actor_id,
                tenant_id=tenant_id,
                action=action,
                result=result,
                resource=resource,
                resource_id=resource_id,
                ip_address=ip,
                details=details,
                commit=commit,
            )
        else:
            record = AuditRecord(
                actor_id=actor_id,
                tenant_id=tenant_id,
                action=action,
                resource=resource,
                resource_id=resource_id,
                result=result,
                ip_address=ip,
                details=details or {},
            )
            with self._lock:
                self._audit_log.append(record)

    @_db_synchronized
    def get_audit_log(self, tenant_id: Optional[str] = None, limit: int = 50) -> List[AuditRecord]:
        if self._use_db:
            models = self._get_audit_repo().list_for_tenant(tenant_id or "", limit)
            return [
                AuditRecord(
                    id=m.id,
                    actor_id=m.actor_id,
                    tenant_id=m.tenant_id,
                    action=m.action,
                    resource=m.resource,
                    result=m.result,
                    timestamp=m.timestamp,
                    ip_address=m.ip_address,
                    details=m.details or {},
                )
                for m in models
            ]
        with self._lock:
            log = self._audit_log
            if tenant_id:
                log = [r for r in log if r.tenant_id == tenant_id]
            return log[-limit:]

    # ── Helpers ──────────────────────────────────────────

    def _list_memberships(self, user_id: str) -> List[TenantMembership]:
        """Todas as memberships do usuário (ordem determinística)."""
        if self._use_db:
            models = self._get_membership_repo().list_for_user(user_id)
            return [self._db_membership_to_domain(m) for m in models]
        mine = [m for m in self._memberships if m.user_id == user_id]
        mine.sort(key=lambda m: (m.tenant_id, str(m.created_at or ""), str(m.id or "")))
        return mine

    def _resolve_company_membership(
        self, user_id: str, explicit_tenant_id: Optional[str] = None
    ):
        """Contexto de empresa única — resolução fail-closed.

        Devolve ``(membership, error_code, tenant_ids)``. Só resolve
        quando há **exatamente uma** membership — no caso normal, a
        da empresa (``COMPANY_TENANT_ID``) — casando com o tenant
        explícito quando ele é informado (sessão/desafio QR):

        - nenhuma membership → ``NO_MEMBERSHIP``;
        - 2+ memberships (tenants distintos ou duplicadas com papéis
          possivelmente distintos) → ``AMBIGUOUS_MEMBERSHIP`` — nem a
          preferência pela empresa nem ORDER BY resolvem: escolher uma
          seria decidir o contexto do usuário por ele, e poderia
          conceder o privilégio do tenant errado;
        - tenant explícito diferente do da única membership →
          ``NO_MEMBERSHIP`` (sem membership naquele contexto).

        Membership única legada fora da empresa resolve para o seu
        único tenant (determinístico, sem ambiguidade e sem privilégio
        de plataforma — `is_platform_admin` continua exigindo ADMIN da
        empresa ou SYSTEM). Matar esse login legado é decisão de
        produto separada, com inventário; o que não pode é escolher
        entre vários contextos em silêncio.

        Quem chama audita o `error_code` (com `tenant_ids`) e recusa.
        """
        memberships = self._list_memberships(user_id)
        tenant_ids = [m.tenant_id for m in memberships]
        if not memberships:
            return None, "NO_MEMBERSHIP", tenant_ids
        if len(memberships) > 1:
            return None, "AMBIGUOUS_MEMBERSHIP", tenant_ids
        membership = memberships[0]
        if explicit_tenant_id is not None and explicit_tenant_id != membership.tenant_id:
            return None, "NO_MEMBERSHIP", tenant_ids
        return membership, None, tenant_ids

    def _audit_membership_refusal(
        self, user_id: str, error_code: str, tenant_ids, ip: str = ""
    ) -> None:
        """Recusa de membership auditável: código + tenants envolvidos.

        Sem papel, sem token, sem dado sensível — só o que o dono
        precisa para regularizar (qual usuário, quais tenants).
        """
        logger.warning(
            "auth.membership.refused user_id=%s reason=%s tenants=%s",
            user_id,
            error_code,
            tenant_ids,
        )
        self._audit(
            user_id,
            COMPANY_TENANT_ID,
            AuditAction.AUTH_FAILURE.value,
            result=error_code,
            ip=ip,
            details={"membership_resolution": error_code, "tenant_ids": list(tenant_ids)},
        )

    def _audit_membership_or_role_refusal(
        self,
        user_id: str,
        membership: Optional[TenantMembership],
        membership_error: Optional[str],
        tenant_ids,
        *,
        ip: str = "",
    ) -> None:
        """Audita recusa de contexto: membership ausente/ambígua ou papel inválido."""
        if membership is None:
            self._audit_membership_refusal(
                user_id, membership_error or "NO_MEMBERSHIP", tenant_ids, ip=ip
            )
            return
        self._audit(
            user_id,
            COMPANY_TENANT_ID,
            AuditAction.AUTH_FAILURE.value,
            result="INVALID_ROLE",
            ip=ip,
        )

    def _get_membership(self, user_id: str, tenant_id: Optional[str] = None) -> Optional[TenantMembership]:
        """Membership resolvida no contexto canônico, ou None.

        Compatibilidade para chamadores que só precisam do sim/não;
        quem autoriza sessão usa `_resolve_company_membership` para
        auditar o motivo exato da recusa.
        """
        membership, _error, _tenants = self._resolve_company_membership(user_id, tenant_id)
        return membership

    @_db_synchronized
    def get_user(self, user_id: str) -> Optional[User]:
        if self._use_db:
            user_model = self._get_user_repo().get_by_id(user_id)
            return self._db_user_to_domain(user_model) if user_model else None
        return self._users.get(user_id)

    @_db_synchronized
    def get_users(self, tenant_id: str) -> List[User]:
        if self._use_db:
            models = self._get_user_repo().list_by_tenant(tenant_id)
            return [self._db_user_to_domain(m) for m in models]
        member_ids = {m.user_id for m in self._memberships if m.tenant_id == tenant_id}
        return [u for uid, u in self._users.items() if uid in member_ids]

    @_db_synchronized
    def get_roles(self) -> List[Role]:
        if self._use_db:
            models = self._get_role_repo().list_all()
            return [r for r in (self._db_role_to_domain(m) for m in models) if r is not None]
        return list(self._roles.values())

    @_db_synchronized
    def create_tenant(self, tenant_id: str, name: str, creator_user_id: str = "") -> Dict[str, Any]:
        """Cria o tenant (legado) SEM membership automática do criador.

        Empresa única: associar o criador como ADMIN do tenant novo
        daria a ele uma segunda membership e o login/validate dele
        passaria a recusar por ambiguidade — criar tenant não pode
        envenenar a sessão de quem cria. `creator_user_id` fica só
        como ator do audit. Quem precisar de usuário naquele tenant
        provisiona explicitamente via `create_user`.
        """
        if self._use_db:
            tenant_repo = self._get_tenant_repo()
            if tenant_repo.get_by_tenant_id(tenant_id):
                return {"success": False, "error": f"Tenant '{tenant_id}' already exists"}
            try:
                tenant_repo.create(tenant_id, name, commit=False)
                self._audit(
                    creator_user_id or "system",
                    tenant_id,
                    AuditAction.TENANT_CREATED.value,
                    result="SUCCESS",
                    commit=False,
                )
                self._db.commit()
            except Exception:
                self._db.rollback()
                raise
            return {"success": True, "tenant_id": tenant_id}
        else:
            if tenant_id in self._tenants:
                return {"success": False, "error": f"Tenant '{tenant_id}' already exists"}
            self._tenants[tenant_id] = Tenant(id=tenant_id, name=name)
            self._audit(creator_user_id or "system", tenant_id, AuditAction.TENANT_CREATED.value, result="SUCCESS")
            return {"success": True, "tenant_id": tenant_id}

    @_db_synchronized
    def get_tenants(self) -> List[Tenant]:
        """List all tenants."""
        if self._use_db:
            models = self._get_tenant_repo().list_all()
            return [self._db_tenant_to_domain(m) for m in models]
        return list(self._tenants.values())

    @_db_synchronized
    def get_active_sessions(self, user_id: str) -> List[Session]:
        """Sessões ativas com o token REDIGIDO.

        O valor guardado é o hash da sessão; devolvê-lo a qualquer
        chamador (admin/UI/log) expõe material de sessão sem uso
        legítimo — quem lista sessões não precisa do token.
        """
        if self._use_db:
            models = self._get_session_repo().list_active_for_user(user_id)
            sessions = [self._db_session_to_domain(m) for m in models]
        else:
            sessions = [
                Session(
                    id=s.id, user_id=s.user_id, tenant_id=s.tenant_id,
                    status=s.status, created_at=s.created_at,
                    expires_at=s.expires_at, last_seen_at=s.last_seen_at,
                    revoked_at=s.revoked_at, ip_address=s.ip_address,
                    user_agent=s.user_agent,
                )
                for s in self._sessions.values()
                if s.user_id == user_id and s.status == SessionStatus.ACTIVE
            ]
        for session in sessions:
            session.token = ""
        return sessions

    @_db_synchronized
    def revoke_all_sessions(self, user_id: str) -> int:
        if self._use_db:
            return self._get_session_repo().revoke_all_for_user(user_id)
        count = 0
        for s in self._sessions.values():
            if s.user_id == user_id and s.status == SessionStatus.ACTIVE:
                s.revoke()
                count += 1
        return count

    @_db_synchronized
    def expire_old_sessions(self) -> int:
        if self._use_db:
            return self._get_session_repo().expire_old()
        count = 0
        for s in self._sessions.values():
            if s.status == SessionStatus.ACTIVE and s.expires_at and datetime.utcnow() > s.expires_at:
                s.status = SessionStatus.EXPIRED
                count += 1
        return count
