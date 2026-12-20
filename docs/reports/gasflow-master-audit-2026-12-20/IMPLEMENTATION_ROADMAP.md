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

### Sprint 2.1 — Contratos públicos mínimos no backend (single-company)
- Catálogo público: `GET /public/catalog/products` (ou equivalente) retornando apenas produtos ativos com campos públicos (nome, descrição, preço, disponibilidade), sem dados internos.
- Pedido público: `POST /public/orders` com payload validado, reutilizando regras de pedido/itens/estoque existentes, idempotência, honeypot/anti-spam, rate limit, consentimento LGPD e vínculo com tenant `default`; não expor endpoints internos.
- Acompanhamento público: contrato seguro para `/acompanhar` (token opaco/código + verificação) com resposta mínima de status do pedido, rate limit e sem vazamento de PII de terceiros.
- Atendimento: decidir entre formulário de contato (reaproveitar leads com consentimento) e redirecionamento para WhatsApp; documentar contrato.
- **Testes:** unitários/integração/negativos (PII, cross-tenant, abuso, idempotência), migrations se houver; ruff/vulture/mypy.
- **Gate:** autorização para expor dados reais e para qualquer migration; não alterar produção diretamente.

### Sprint 2.2 — Frontend institucional + reorganização de rotas
- Criar páginas públicas `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento` no SPA existente, reutilizando design tokens/componentes e sem menu interno.
- Mover/encapsular app interno em `/app` e login em `/app/login`; manter `/admin` como superfície administrativa protegida; definir redirecionamentos de compatibilidade para links antigos quando seguro.
- Integrar chamadas públicas com validação, estados de erro/carregamento, acessibilidade básica e SEO/estrutura semântica; não colocar segredos no cliente.
- **Testes:** Vitest/Testing Library para rotas públicas/privadas, guards, redirects e fluxos; build/lint/typecheck.
- **Gate:** revisão de UX/rotas e aprovação antes de deploy; validar que `/app` e `/admin` continuam exigindo autenticação/permissão.

### Sprint 2.3 — Integração ponta a ponta e publicação (requer autorização)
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
