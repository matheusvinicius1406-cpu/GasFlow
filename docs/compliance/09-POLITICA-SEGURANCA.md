# 09 — Política de Segurança da Informação (controles e lacunas)

**Data:** 2026-12-17
**Método:** leitura de código e configuração. **Não foi executado teste de
penetração nem varredura em produção nesta sessão.**

## 1. Controles existentes (com evidência)

| Área | Controle | Evidência |
|---|---|---|
| Senhas de operador | bcrypt (com prefixo `bcrypt:`) + migração de hash legado SHA-256 | `app/domain/security/models.py` (`hash_password`/`verify_password`/`needs_rehash`) |
| Senhas de entregador | bcrypt | `presentation/api/logistics/driver_mobile_auth.py` |
| Sessão de operador | JWT curto + refresh opaco com rotação/revogação; `SESSION_TTL_MINUTES`; limite de sessões por usuário | `auth_service.py`, `operator_jwt_refresh_tokens`, `test_operator_jwt.py`, `test_auth_refresh_platform.py` |
| Sessão de entregador | JWT escopo `mobile` 15 min + refresh 7 dias com detecção de reuso; QR pairing | `driver_mobile_auth.py`, migração `a4c8e2f6b1d3`, `test_qr_challenge*` |
| Bloqueio de força bruta | Conta bloqueia após `MAX_FAILED_ATTEMPTS`; rate limit de login 5/5min por IP+conta, fail-closed | `auth_service.py`, `core/rate_limit.py` (`FAIL_CLOSED_POLICIES`) |
| RBAC | Permissões granulares, roles ADMIN/MANAGER/OPERATOR/DRIVER, overrides por usuário | `domain/security/models.py`, `rbac_seed.py`, `test_roles_catalog_consistency.py` |
| Tenant | `tenant_id` obrigatório nas consultas; testes de isolamento cross-tenant | `test_cross_tenant_isolation.py`, `test_tenant_isolation.py` |
| Serviço-a-serviço | Chave `X-GasFlow-Key` sem fallback JWT; credenciais nomeadas com rotação e escopo | `service_credentials`, `docs/security/SERVICE_CREDENTIALS.md` |
| Headers | `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, CSP, HSTS em produção | `core/security_headers.py` |
| CORS | Restrito por `CORS_ORIGINS` e `PUBLIC_SIGNUP_ORIGINS` | `core/config.py`, `main.py` |
| Rate limit geral | middleware por rota (login, mutation, read, admin, driver, public) com backend memory/Redis | `core/rate_limit.py` |
| Logs sem segredo | Redação de `token=`, `password=`, `key=`, `Authorization` etc.; sanitização de token em path; filtro em uvicorn/websockets; **PII em texto livre** (CPF, telefone, e-mail, coordenadas rotuladas) também é redigida, inclusive exceções | `core/logging.py`, `test_log_redaction.py` (15 testes) |
| Bases SQLite locais | ACL restrita (usuário atual/SYSTEM/Administrators), Git ignore verificado; script reversível | `scripts/security/protect-local-data.ps1`, evidência `internal/evidencias/02-protecao-bases-locais-2026-12-17.md` |
| SQL | SQLAlchemy ORM; sem concatenação de entrada em consultas identificada | repositórios |
| Upload de comprovante | Valida com Pillow, re-codifica (remove EXIF/GPS de terceiros), limite de tamanho/dimensão, nome aleatório, path confinado, SHA-256 | `application/delivery/proof_storage.py` |
| Rastreio público | Token opaco assinado com `tenant`/`driver`/`exp`/`epoch`; sem PII; revogável (410) | `public_tracking.py`, `test_public_tracking.py` |
| WebSocket | Autenticação e canal por tenant/driver | `infrastructure/realtime/websocket.py`, `test_websocket_tenant_channel.py` |
| Uploads WhatsApp | Allowlist de diretório `WA_UPLOADS_DIR` (caminho fora → 400) | `whatsapp/src/routes.ts` |
| IA | `AIPrivacyGuard` redige PII e bloqueia resíduo em modelos estritos; limite de custo diário/RPM; allowlist de modelos grátis; sem Ollama | `application/ai/privacy_guard.py`, `docs/gasflow-ai` |
| Segredos | Fora do renderer no Desktop (`secrets-store`); arquivos `.env` ignorados; JWT secrets por arquivo no Home Server | `desktop/src/main/config.ts`, `.gitignore`, `docker-compose.homeserver.yml` |
| Mobile | `allowBackup=false`; tokens em Keystore/storage seguro; sem `ACCESS_BACKGROUND_LOCATION`; serviço de localização em primeiro plano com notificação | `AndroidManifest.xml`, `logic/session.ts` |
| Desktop | Backup SQLite antes de migration; `secrets-store` | `init_db.py`, `desktop` |
| CI/Supply chain | Trivy + `.trivyignore`, pre-commit, testes de integração | `.github/workflows`, `.pre-commit-config.yaml` |

## 2. Lacunas e riscos (registrar e tratar)

| # | Nível | Achado | Impacto | Recomendação |
|---|---|---|---|---|
| S1 | P2 | Tokens de sessão/refresh em `localStorage` no painel | XSS pode exfiltrar sessão | Migrar para cookie `HttpOnly; Secure; SameSite` ou armazenamento em memória + refresh protegido |
| S2 | P2 | `android:usesCleartextTraffic="true"` no app release | Tráfego em LAN sem TLS pode ser interceptado | **Corrigido no código (2026-12-17):** release com `usesCleartextTraffic="false"` + `network_security_config` negando cleartext e confiando só nas CAs do sistema; debug isolado em `src/debug`. Falta empacotar a CA interna do Home Server e testar no S10. |
| S3 | P2 | Usuário do Postgres da aplicação é superusuário no compose | Comprometimento da app vira comprometimento total do banco | Script `deploy/home-server/postgres-roles.sql` criado (app/migração, menor privilégio) e procedimento em `internal/procedimentos/roles-postgresql.md`; **não executado em produção**. |
| S4 | P2 | MFA administrativo ausente | Credencial vazada dá acesso admin | Implementar MFA/TOTP para ADMIN (avaliar no Desktop/Web) |
| S5 | P2 | `auth_audit_log` guarda `before_json`/`after_json` | Pode copiar PII desnecessária | Higienizar campos sensíveis no detalhe da auditoria |
| S6 | P2 | Sem SAST/DAST além de Trivy | Vulnerabilidades de código passam | Adicionar Semgrep/Bandit no CI |
| S7 | P2 | `mobile/android/app/debug.keystore` versionado | Keystore de debug no repo (não assina release) | Remover do git e gerar localmente |
| S8 | P3 | Google Fonts e tiles OSM carregados do navegador | Exposição de IP a terceiros e dependência externa | Auto-hospedar fontes; avaliar tiles própria |
| S9 | P3 | Sem criptografia em repouso do SQLite do Desktop/WhatsApp | Acesso ao disco lê dados | Avaliar SQLCipher/criptografia de volume/disco |
| S10 | P3 | Backup GPG era condicional (`GASFLOW_BACKUP_GPG_RECIPIENT`) | Sem chave, backup fica em texto claro | **Corrigido no código (2026-12-17):** `backup-ssd.sh` agora aborta (exit 3, nada escrito) sem chave pública GPG, exceto no sandbox explícito de testes. Falta confirmar a chave/identidade no Home Server e testar restauração completa. |
| S11 | P3 | CORS default de desenvolvimento inclui vários `localhost` | Se `CORS_ORIGINS` não for definido em prod, fica permissivo em localhost | Garantir `CORS_ORIGINS` explícito em produção (validar) |
| S12 | P3 | `/docs` e `/metrics` dependem de env | Má configuração expõe superfície | Manter defaults fechados e teste de config de prod |

## 3. Verificação de segredos

- Somente `.env.example` deve ser versionado (regra em `.gitignore` e
  `docs/security/repository-hygiene.md`).
- **Atenção local:** `backend/gasflow.db` e `whatsapp/data/app.db` contêm dados
  reais (8.585 e 8.590 contatos) e estão na máquina de desenvolvimento. Não
  foram apagados (preservação). Confirmar que estão ignorados pelo Git e
  considerar removê-los para um armazenamento controlado. Não usar como base
  de teste/E2E.
- Nenhum segredo foi impresso nos logs desta missão.

## 4. Criptografia — estado real

| Item | Em trânsito | Em repouso |
|---|---|---|
| Painel/API (LAN) | HTTPS via Caddy (CA interna) | — |
| Painel/API (público) | HTTPS via zrok/túnel | — |
| Driver PRO | HTTPS (nuvem); HTTP em LAN (S2) | Tokens no Keystore; demais dados sem criptografia explícita |
| PostgreSQL | rede Docker interna + TLS configurável no host | Disco do host (verificar criptografia de disco) |
| SQLite WhatsApp/Desktop | — | Texto claro no disco (S9) |
| Backups | — | GPG quando configurado (S10) |
| Comprovantes | HTTPS no envio | Arquivo em disco; conteúdo sem EXIF (não é cifrado em repouso) |

**Não foi inventada criptografia que não existe no código.**
