# Lacunas de Produto e Funcionalidades — 2026-12-20

## 1. Site institucional público — ausente

A missão exige manter a URL pública `https://gasflow-server.shares.zrok.io` e entregar as rotas públicas `/`, `/produtos`, `/pedir`, `/acompanhar` e `/atendimento`. Estado atual confirmado no frontend e backend:

| Rota exigida | Estado atual | Evidência | Lacuna |
|---|---|---|---|
| `/` | Rota protegida do painel (`ProtectedRoute` + `DashboardLayout`), redireciona para `/login` sem sessão | `frontend/src/App.tsx` | Não é página institucional pública; homepage atual é o app interno |
| `/produtos` | Inexistente no React Router | `frontend/src/App.tsx`; grep de rotas | Não há catálogo público de produtos nem API pública correspondente |
| `/pedir` | Inexistente | `frontend/src/App.tsx` | Não há fluxo/API público de pedido para cliente final |
| `/acompanhar` | Inexistente; existe apenas `/track/:token` para snapshot de localização de entregador | `PublicTracking.tsx`, `public_tracking.py` | Não há acompanhamento público de pedido do cliente por código/telefone/link seguro |
| `/atendimento` | Inexistente | `frontend/src/App.tsx` | Não há página/canal público de atendimento; existem apenas `POST /leads` e `POST /demo-request` no backend |

### APIs públicas atuais (todas as existentes)
- `GET /public/referral/invite/{token}` e `POST /public/referral/signup` (convite/indicação, tenant `default`, limites por telefone/IP, consentimento LGPD).
- `GET /public/tracking/{token}` (token HMAC de rastreio de entregador; link/revoke são protegidos).
- `POST /leads` e `POST /demo-request`.
- `GET /mobile/version`.
- Webhooks (`alerts`, PIX, WhatsApp Cloud) e health/descoberta.

**Não existem** endpoints públicos para catálogo de produtos, criação de pedido, consulta de pedido do cliente ou atendimento. As rotas internas `/products`, `/orders`, `/clients` dependem de `get_tenant_context`/permissões e não podem ser expostas diretamente.

## 2. Superfície interna exigida (`/app`, `/app/login`, `/admin`)

- O frontend atual usa `/login` para login e `/` para o dashboard; não há prefixo `/app` nem `/app/login`.
- Rotas administrativas atuais existem em `/admin/users`, `/admin/audit`, `/admin/backup` (protegidas por permissão), não em `/admin` como entrada própria.
- A reorganização precisa preservar:
  - todos os guards (`ProtectedRoute`, `PermissionRoute`, `mustChangePassword`);
  - deep links existentes e redirecionamentos de compatibilidade, se decidido;
  - integração com Desktop/Electron (que carrega o SPA servido pelo backend), mobile web (`/driver`) e links existentes;
  - ausência de login duplicado/aberto para o público institucional.
- Isso é mudança de rotas/autenticação de frontend e possivelmente de backend/SPA fallback; requer plano de migração e autorização antes de deploy em produção.

## 3. Integração app/backend — lacunas concretas

1. **Tracking público no backend embutido:** `public_tracking_router` está apenas na raiz e fora do espelho `/api` (`main.py:443-478`). O link `/api/public/tracking/{token}` funciona no Docker/nginx (rewrite) e no Vite, mas pode dar 404 quando o backend serve o SPA (`FRONTEND_DIST`, Desktop).
2. **Sem API pública de catálogo/pedido/acompanhamento:** o site institucional precisará de endpoints novos, aditivos, mantendo o fluxo interno single-company e usando os domínios existentes (`product`, `order`, `client`, `inventory`, `coupon`, `tracking`).
3. **Atendimento:** definir se `/atendimento` será formulário público (reaproveitando lead/contato), link direto de WhatsApp e/ou horários/endereço; não existe contrato público de atendimento hoje.
4. **Acompanhamento:** `/acompanhar` não pode expor dados de terceiros nem reutilizar o token de motorista sem decisão de contrato; requer token opaco por pedido ou código+verificação com rate limit e minimização de PII.
5. **Versão/OTA:** `mobile_version.json` está em 1.2.6 com `download_url` vazio e `apk_sha256: null`; o endpoint mobile lê 1.2.6, mas o app/README ainda conflitam com `1.2.1`. Não há tag `v1.2.6`.
6. **Rastreamento em segundo plano mobile:** adapter nativo `tracelet` não instalado; fallback só em primeiro plano. Homologação física no S10 pendente.

## 4. Bloqueios operacionais e riscos de entrega

- **Login admin:** memberships ambíguas em múltiplos tenants causam 401 fail-closed. O fluxo de login está correto ao recusar; os dados locais precisam de correção autorizada (não alterar produção sem aprovação).
- **Zrok:** URL pública e share preservados; houve 502 transitório com timeouts do plano de controle zrok durante a auditoria, recuperado para 200 sem intervenção. Monitorar disponibilidade externa.
- **Dados reais:** qualquer endpoint público novo que grave pedidos/leads deve considerar LGPD, consentimento, rate limit, spam/honeypot, idempotência e auditoria.
- **Produção:** não foi feito deploy; as imagens/containers atuais continuam servindo o SPA interno antigo na URL pública.

## 5. Escopo preservado (não fazer)

- Não reconstruir o produto nem transformá-lo em multi-tenant.
- Não trocar stack (FastAPI/Pydantic/SQLAlchemy/Alembic/PostgreSQL/Redis/Pytest/Ruff/Vulture; React/TS/Vite/Tailwind; Electron; React Native; Node/Baileys).
- Não reintroduzir Ollama nem qualquer modelo/fallback pago; orçamento de IA continua US$ 0,00.
- Não remover/recriar reserva ou share zrok; manter URL exata `https://gasflow-server.shares.zrok.io`, `public:gasflow-server`, target `http://127.0.0.1:80`.
