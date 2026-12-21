# Roadmap de Implementação — 2026-12-20

Princípios: preservar o produto single-company e a stack atual; entregar em sprints pequenos e verificáveis; após cada sprint revisar diff, rodar testes/lint/varredura de segredos, atualizar docs, commitar separadamente e fazer push normal para `main`. Alterações sensíveis exigem autorização antes de executar.

## Fase 0 — Auditoria e relatórios (concluída neste commit)

- **Entregue:** 10 relatórios em `docs/reports/gasflow-master-audit-2026-12-20/`; correção C901 isolada em `c877fef` (ruff/vulture/55 testes passando; push normal).
- **Critério de saída:** relatórios revisados, working tree limpo após commit, sem segredos ou dados sensíveis.

## Fase 1 — Correções de baixo risco e defesa em profundidade

### Sprint 1.1 — Contratos e montagem de rotas
- Adicionar `public_tracking_router` ao espelho `/api` do modo `FRONTEND_DIST` e/ou ao agregador `/api/v1`, conforme contrato desejado; criar teste de contrato que chame `/api/public/tracking/{token}` no modo embutido.
- Revisar lista manual `_root_routers` para evitar novos drift (teste comparando routers públicos/contratos).
- Ajustar `mobile_version.py` fallback/default se necessário para não anunciar versão antiga quando o arquivo canônico existir; manter precedência documentada e testes existentes.
- **Testes:** pytest dos contratos de tracking/mobile version; ruff; vulture.
- **Gate:** nenhuma mudança de dados/credenciais; deploy só com autorização.

### Sprint 1.2 — Guarda de custo zero de IA (concluída em 2026-12-20)
- **Entregue:** helper único `paid_providers_explicitly_authorized()` em `provider_factory.py` aplicado em `openai`, `hf` e renomeador `hf`; testes herméticos em `tests/test_ai_paid_provider_guard.py`; correção dos 3 erros de mypy preexistentes em `openrouter_client.py`/`openrouter_provider.py`.
- **Evidências:** 102 testes específicos e 3270 testes da suíte completa passando; ruff/mypy/vulture ok; commits `0eec88e` e `527aa8e`; relatório `SPRINT_1_2_AI_ZERO_COST_GUARD.md`.
- **Gate:** orçamento US$ 0,00 mantido; flags operacionais `AI_ZERO_COST_ONLY=true`/`AI_ALLOW_PAID_MODELS=false` inalterados; sem alteração de chaves ou provider em produção.

### Sprint 1.3 — Headers, rate limit e observabilidade (requer autorização por tocar segurança)
- Corrigir ordem/comentário dos middlewares para que headers de segurança cubram respostas de CORS/rate limit; adicionar teste de preflight/429.
- Definir políticas explícitas para `/public/*`, `/leads`, `/demo-request`, `/webhooks`; avaliar `RATE_LIMIT_MODE=redis` em produção; documentar comportamento multi-worker.
- Separar credencial de `/metrics` da chave legada; validar tamanho mínimo de segredo JWT em produção.
- **Gate:** aprovação explícita antes de alterar auth/CORS/rate limit/credenciais; validar em ambiente não produtivo primeiro.

## Fase 2 — Site institucional público e integração com o app

### Sprint 2.1 — Contratos públicos mínimos no backend (concluída em 2026-12-20)
- **Entregue:** `GET /public/catalog/products` (`public_catalog.py`); `POST /public/orders` (`public_orders.py` + `CreateOrderUseCase`), com `Idempotency-Key`/fingerprint (replay e 409), honeypot, rate limit telefone/IP, consentimento LGPD, tenant `default`, `source=WEB` e cliente resolvido por telefone normalizado; `POST /public/orders/track` e `POST /public/orders/track-by-token` com resposta mínima sem PII e token HMAC de escopo/segredo dedicados (`public_order_tracking` / `PUBLIC_ORDER_TRACKING_SECRET`); `GET /public/contact/info` e `POST /public/contact` reutilizando `site_leads` + auditoria `LGPD_PRIVACY_NOTICE_ACK` versionada, com link de WhatsApp opcional via `PUBLIC_CONTACT_WHATSAPP_URL` (só `https://`). Todos mapeados no espelho `/api` e em `/api/v1`, sem alterar middlewares globais nem expor endpoints internos.
- **Testes:** `test_public_catalog.py`, `test_public_orders.py`, `test_public_contact.py` e contrato de espelho embutido (`test_embedded_api_mirror_contracts.py`); 38 testes novos + regressão focada (162), `ruff check app tests`, `vulture app --min-confidence 80`, `mypy app` (401 arquivos). Commits `faa54a2` e `6594e2e`; push normal para `origin/main`.
- **Gate:** nenhuma migration; contratos aditivos. Exposição pública em produção permanece condicionada à Sprint 2.3/autorização explícita.

### Sprint 2.2 — Frontend institucional + reorganização de rotas (concluída em 2026-12-21)
- **Entregue:** site público em `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento` com `PublicLayout` próprio (sem sidebar/menu interno), cliente `fetch` público sem token/axios nem redirect de login (`publicApi.ts`), estados de carregamento/erro/vazio, honeypot e consentimento LGPD; pedido com `Idempotency-Key` estável por fingerprint do payload; acompanhamento por token recebido do pedido ou por código + telefone; atendimento exibe WhatsApp apenas quando o backend informa URL `https://`.
- **Rotas:** login em `/app/login` (`/login` redireciona), app interno em `/app/*` sob `ProtectedRoute` + `DashboardLayout`, `/admin/*` como superfície administrativa protegida; redirects de compatibilidade de `/reports`, `/reports/heatmap` e de todos os prefixos internos antigos para `/app/...` preservando path, query e hash; `NAV_GROUPS`, links internos, `apiClient` 401 e `PermissionDenied` atualizados.
- **Testes:** Vitest/Testing Library (95 arquivos, 576 testes, inclui `publicPages.test.tsx` e `App.routes.test.tsx`), `npm run lint` e `npm run build` (`tsc -b && vite build`) passando. Specs E2E atualizados para as rotas canônicas `/app/...` (execução Playwright depende do stack Docker e não foi executada nesta máquina). Detalhes em `SPRINT_2_1_2_2_PUBLIC_SITE.md`.
- **Gate:** alterações locais commitadas e push normal; revisão de UX/deploy em produção condicionada à Sprint 2.3.

### Sprint 2.3 — Integração ponta a ponta e publicação (requer autorização) — BLOQUEADA POR AUTORIZAÇÃO
- Validar no Docker local a URL pública via Caddy e zrok, rotas `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`, `/app`, `/app/login`, `/admin`, sem expor `/metrics`/docs.
- Verificar CSP/headers, cookies/sessão, redirects e que o compartilhamento zrok permanece inalterado.
- **Gate:** autorização explícita para deploy em produção; manter backup/rollback documentado; não alterar reserva/share zrok.

## Fase 3 — Consistência, operação e dívida técnica

### Sprint 3.1 — Versões e documentação (requer decisão de release)
- Decidir estratégia de versão (manter mobile independente ou alinhar frontend/desktop/mobile); atualizar `README.md`, `CHANGELOG.md`, `docs/README.md`, `mobile/README.md`, tags/notas de release e `app_version` conforme decisão.
- Corrigir documentação de infraestrutura (zrok vs Cloudflare), relay (Python/FastAPI) e contagens de testes.
- **Testes:** `mobile version:check`, testes de `test_mobile_version.py`; links/quebra de docs; build frontend/desktop.
- **Gate:** não criar tag/release nem alterar versão de produção sem aprovação.

### Sprint 3.2 — Bloqueio admin e dados (SOMENTE com autorização específica)
- Diagnosticar read-only as memberships do admin e propor correção mínima (ex.: consolidar na membership da empresa `default` com papel adequado), com backup e auditoria antes/depois.
- Não executar `UPDATE`/`DELETE` em produção sem aprovação e plano de reversão; não repetir tentativas de login que disparem lockout.
- **Critério:** login validado com credencial fornecida pelo operador em ambiente controlado; registrar evidência sem expor senha/token.

### Sprint 3.3 — Hardening e limpeza
- `desktop/dist`: migrar para fonte TypeScript revisável e remover artefato compilado do Git apenas após confirmar build/release; assinatura de código do instalador quando houver certificado.
- Adicionar `.dockerignore` na raiz; restringir exceções amplas de `init_db()`; remover código morto (`auth_middleware.py`/legado de driver) com testes de contrato.
- Reduzir duplicação de superfícies HTTP ou documentar formalmente depreciação; introduzir Semgrep/Bandit; configurar `asyncio_default_fixture_loop_scope` no pytest.
- Planejar atualização/mesclagem das 9 branches Dependabot com CI verde.

## Checklist de saída por sprint

- [ ] Diff revisado (sem segredos, sem dados reais, sem alteração destrutiva).
- [ ] Testes relevantes executados (backend/frontend/desktop/mobile/whatsapp/agent/conforme escopo).
- [ ] Lint/typecheck/vulture quando aplicável.
- [ ] Varredura de segredos e conferência `.gitignore`/`.dockerignore`.
- [ ] Documentação atualizada (relatórios/arquitetura/CHANGELOG se aplicável).
- [ ] Commit separado com mensagem descritiva; push normal para `origin/main`.
- [ ] Se tocar auth/banco/credenciais/infra/produção: autorização registrada antes e validação sem exposição de segredos.
