# Auditoria de Segurança — 2026-12-20

Escopo: revisão estática de controles, rotas públicas, configuração, higiene de segredos e riscos conhecidos. Não foram realizados testes de penetração, alteração de credenciais, alteração de dados de auth ou deploy.

## 1. Controles confirmados no código

| Controle | Evidência |
|---|---|
| Senhas com bcrypt | `backend/app/application/security/auth_service.py`; dummy bcrypt para usuário inexistente e mensagens genéricas |
| JWT de acesso + refresh rotativo | HS256 15 min; refresh opaco armazenado com hash, rotação e revogação em reuso (`operator_token.py`, `auth_service.py`) |
| Sessões e logout | `auth_sessions`, validação de sessão em refresh/validate/logout |
| RBAC e permissões | `domain/security/models.py`, `presentation/dependencies.py` (`require_permission`, `require_role`, `require_admin`) |
| Isolamento single-company/tenant | `tenant_id` em modelos, `get_tenant_context`, testes de isolamento; tenant padrão `default` |
| Credenciais de serviço | `X-GasFlow-Key`/Bearer com escopos e `hmac.compare_digest`; sem fallback JWT em rotas de serviço |
| Rate limit | `core/rate_limit.py` com políticas login 5/300s, mutation 60/min, read 120/min, admin/driver/public; Redis opcional |
| Headers de segurança | `SecurityHeadersMiddleware` + CSP/headers no nginx e Caddy; HSTS em produção/TLS |
| Segredos de webhook | PIX exige HMAC do raw body e falha fechado sem segredo; Cloud API valida `X-Hub-Signature-256`; alerts webhook falha 503 em produção sem `ALERTS_WEBHOOK_SECRET` |
| Tracking público | Token HMAC com escopo, expiração limitada (máx. 24 h), epoch de revogação e segredo dedicado |
| LGPD | purge de localização em 90 dias, consentimento/opt-out, direito ao esquecimento em `application/lgpd` |
| Cadeira de suprimentos | Dependabot aberto, Trivy no CI com exit-code 1, pre-commit, `.gitignore` de higiene |
| Container | Backend non-root, remoção de pip da imagem de runtime, bases fixadas/upgraded para Trivy |

## 2. Higiene de segredos e repositório

- Foram escaneados **1.915 arquivos de texto rastreados** por padrões de chave privada, AWS access key, GitHub token, Slack token, Google API key e chave estilo OpenAI: **0 ocorrências**.
- `git log --all --name-only -- .env backend/.env deploy/home-server/.env.lab` não retornou caminhos: nenhum desses envs aparece no histórico rastreado.
- Apenas templates `.env*.example` são rastreados, além de:
  - `mobile/android/app/debug.keystore` — keystore de debug documentada;
  - `mobile/android/app/src/main/res/raw/gasflow_home_ca.pem` — certificado público da CA doméstica.
- Existem localmente e estão ignorados (valores não exibidos): `.env`, `.env.production`, `backend/.env`, `relay/.env`, `whatsapp/.env`, `whatsapp/.env.backups/`, `deploy/home-server/.env.lab`, `deploy/home-server/.env.homeserver`, `mobile/android/app/gasflow-release.keystore`. Não foram adicionados nem publicados.
- O repositório contém `desktop/dist/` compilado e `desktop/src/main` com arquivos `@ts-nocheck`; não é segredo, mas exige revisão de proveniência antes de tratar `dist/` como fonte.

## 3. Achados e riscos

| Nível | Achado confirmado | Impacto | Recomendação / gate |
|---|---|---|---|
| P1 | `provider_factory.get_llm_provider()` retorna `OpenAIProvider`/`HuggingFaceProvider` diretamente para `AI_PROVIDER=openai|hf`; `get_renamer_provider()` também instancia HF só checando token | Se a configuração mudar para `openai`/`hf`, os flags `AI_ZERO_COST_ONLY=true`/`AI_ALLOW_PAID_MODELS=false` não bloqueiam o caminho | Aplicar guarda de custo zero em todos os factories + testes de regressão; manter env atual (`multi`, flags seguras) |
| P1 | Admin local com 2+ memberships (`default` e tenants adicionais de laboratório) | Login falha fechado 401 `AMBIGUOUS_MEMBERSHIP`; operador não entra | Requer decisão/autorização para corrigir dados; não alterar banco sem aprovação |
| P2 | Comentário em `main.py:277` diz que SecurityHeaders é outermost, mas em Starlette `add_middleware` insere no início: CORS fica outermost e SecurityHeaders innermost | Respostas curtas geradas por CORS/preflight/rate limit podem não receber todos os headers | Reordenar middlewares e adicionar teste de headers em 429/preflight; mudança de segurança requer autorização |
| P2 | `RATE_LIMIT_MODE` padrão é `memory` (por processo) e `/public`, `/leads`, `/webhooks` caem no bucket genérico `read` 120/min | Com múltiplos workers o limite efetivo multiplica; rotas públicas sensíveis sem política dedicada | Definir política pública explícita, preferir Redis em produção e testar; validar com autorização |
| P2 | `POST /integrations/import` compara token de integração em texto claro no banco (`String(64)`), sem hash/timing-safe e sem rate limit dedicado | Vazamento de token de integração ou abuso de importação | Migrar para hash/segredo rotacionável e limitar rota; requer migração/credenciais com autorização |
| P2 | `public_tracking_router` não está no espelho `/api` do backend embutido (`FRONTEND_DIST`) | Link público de rastreio pode responder 404 no Desktop/modo embutido | Incluir router no espelho/v1 e adicionar teste de contrato; corrigir roteamento antes de publicar o site |
| P2 | `desktop/dist` versionado e instalador Windows sem assinatura de código | Supply chain/revisão difícil; SmartScreen e confiança reduzida | Planejar migração para fonte TypeScript e assinatura; não alterar release sem autorização |
| P3 | `/metrics` usa `WHATSAPP_SERVICE_KEY`/`MARCOS_GAS_API_KEY` legado compartilhado | Chave de métricas compartilha segredo de outro serviço | Criar credencial/escopo dedicado; requer rotação autorizada |
| P3 | `resolve_jwt_secret` aceita segredo de ambiente de qualquer tamanho; fallback de dev `gasflow-dev-secret` fora de produção | Configuração fraca possível em produção | Validar mínimo de entropia em produção e documentar; teste |
| P3 | `require_permission` libera qualquer `ADMIN`; `GET /leads` retorna todos sem filtro de tenant | Comportamento coerente com single-company, mas amplia impacto de um admin comprometido | Revisar matriz de permissões e logs de auditoria |
| P3 | Sem SAST/DAST além de Trivy; repo público e sem proteção de branch segundo relatório anterior (não reverificado nesta rodada) | Menor detecção preventiva / governança | Adicionar Semgrep/Bandit e avaliar proteção/visibilidade no GitHub com autorização do dono |
| P3 | `init_db()` em SQLite captura exceções amplas em etapas de migração/seed e apenas loga | Drift de schema pode ser mascarado em boot local/desktop | Restringir exceções e manter teste de alinhamento no CI |

## 4. Rotas públicas — inventário de atenção

- `POST /auth/login`, `/auth/refresh`, `/auth/challenge/consume`: rate limit de login, desafio QR com TTL e uso único.
- `POST /api/v1/webhooks/alerts`: segredo obrigatório em produção; em não-produção aceita sem segredo por desenho.
- `GET /health`, `GET /ready`, `GET /.well-known/gasflow-server.json`, `GET /mobile/version`.
- `POST /integrations/import` (token de integração), `POST /leads`, `POST /demo-request`.
- `POST /api/driver/v1/auth/login`, `/auth/mobile/login|refresh|logout`, `/driver/sync`, `POST /api/v1/driver/auth/login`.
- `GET /public/referral/invite/{token}`, `POST /public/referral/signup` (limites por telefone/IP e consentimento LGPD).
- `GET /public/tracking/{token}` (snapshot de localização do entregador; não é acompanhamento de pedido do cliente).
- `GET/POST /whatsapp/cloud-api/webhook` (verify token/assinatura), `POST /payments/webhook/pix`, WebSocket `/ws` com token e autorização de canal.

**Lacuna para o site institucional:** não há endpoints públicos para catálogo, criação de pedido, consulta de status de pedido por cliente ou atendimento. Qualquer novo endpoint deverá nascer com rate limit explícito, validação Pydantic, idempotência/antiabuso, minimização de PII e testes negativos; a decisão de expor dados reais exige autorização.

## 5. Itens que exigem autorização antes de executar

1. Qualquer alteração em memberships/usuários/banco de produção para desbloquear o admin.
2. Rotação de segredos locais/produção (`ADMIN_PASSWORD`, chaves de IA, `WHATSAPP_SERVICE_KEY`, JWT, tokens de integração, zrok).
3. Mudanças de autenticação, middleware, CORS, rate limit, CSP ou credenciais em produção.
4. Alterações de infraestrutura/Caddy/zrok/Docker em produção e deploy do novo site/backend.
5. Publicação de endpoints públicos que leiam ou gravem dados reais de clientes/pedidos.
