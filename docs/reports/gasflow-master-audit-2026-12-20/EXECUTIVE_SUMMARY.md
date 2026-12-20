# GasFlow — Auditoria Master e Plano de Execução

**Data:** 2026-12-20
**Repositório:** `C:/Dev/GasFlow` — `github.com/matheusvinicius1406-cpu/GasFlow`
**Branch:** `main`
**Commit-base da auditoria:** `830b91d` (working tree inicialmente limpo, sincronizado com `origin/main`)
**Commit de correção de baixo risco aplicado durante a auditoria:** `c877fef`
**Escopo:** auditoria somente leitura do monorepo, com uma correção isolada de lint (`ruff C901`) validada e enviada em seguida. Nenhuma alteração de produção, banco, credenciais, autenticação, zrok/Docker ou dados foi executada.

## 1. Veredito executivo

O GasFlow é um produto operacional completo para **uma única empresa de gás/água**, com backend FastAPI/DDD, PostgreSQL com 40 revisões Alembic e head único, frontend React/Vite, Desktop Electron, app Android React Native, serviço WhatsApp/Node e integrações internas. O stack Docker observado está saudável (6 containers `Up/healthy`) e a automação de CI cobre backend, frontend, WhatsApp, mobile, agent, desktop, migrations e Trivy.

O que ainda impede considerar a missão master concluída:

1. **O site institucional público não existe.** As rotas públicas exigidas `/`, `/produtos`, `/pedir`, `/acompanhar` e `/atendimento` não estão implementadas no frontend; `/` hoje é o painel interno protegido. Não existem APIs públicas de catálogo, pedido ou acompanhamento de pedido de cliente.
2. **Integração e rotas internas ainda estão no desenho antigo.** O painel usa `/login`, `/` protegido e `/admin/*`; a missão pede `/app`, `/app/login` e `/admin` como superfícies internas, mantendo o site institucional na raiz.
3. **Há inconsistências de versão e documentação.** `frontend`/`desktop` estão em `1.2.1`, `mobile` está em `1.2.6` (versionCode 9) e o `README.md` ainda afirma lockstep em `1.2.1`. O `CHANGELOG.md` não documenta `1.2.2`/`1.2.6` e tem uma seção `1.3.0` fora de ordem.
4. **Há riscos de segurança/defesa em profundidade a tratar.** Em especial, `get_llm_provider()` permite caminhos diretos para `openai`/`hf` sem aplicar os bloqueios de custo zero, e a ordem real dos middlewares contradiz o comentário do código. Nenhum segredo versionado foi encontrado; os `.env` locais estão ignorados.
5. **Há um bloqueio operacional pré-existente de login administrativo:** o usuário `admin` possui memberships ambíguas em mais de um tenant; o código falha fechado com `AMBIGUOUS_MEMBERSHIP` (401). Não foi feita alteração no banco nem nova tentativa de login nesta auditoria.

## 2. Evidências confirmadas

| Área | Resultado confirmado | Relatório |
|---|---|---|
| Git | 2.044 arquivos rastreados; `main` limpa em `830b91d`; 1 worktree externo intocado; sem stash; 9 branches remotas Dependabot sem merge | `GIT_STATE.md` |
| Backend | 396 arquivos Python em `backend/app`; 94 arquivos de domínio; 47 arquivos com rotas e 447 decorators de rota; 81 tabelas; 40 migrations, head único `a9d4e2f7c1b0` | `BACKEND_INVENTORY.md` |
| Apps | 21 features no frontend; 93 arquivos de teste no frontend; 19 testes no desktop; 47 arquivos de teste no mobile; WhatsApp/agent em `1.1.7` | `FRONTEND_DESKTOP_MOBILE.md` |
| Infra | 6 containers saudáveis; `public:gasflow-server` -> `http://127.0.0.1:80`; Caddy -> `frontend:80`; observação transitória de 502 via zrok com recuperação para 200 | `INFRASTRUCTURE.md` |
| Segurança | Sem segredos versionados nos padrões verificados; `.env` locais ignorados; controles de auth/RBAC/CSP/rate limit/LGPD presentes; achados P1/P2 listados | `SECURITY_AUDIT.md` |
| Testes | `ruff check app tests` e `vulture` passam; suíte completa do backend = 1 failed / 3.252 passed / 41 skipped (falha pré-existente de contrato estático do endpoint público); `mypy app` = 3 erros pré-existentes; frontend 93 arquivos/553 testes aprovados em duas execuções; apps Node/relay passam | `TEST_BASELINE.md` |
| Dívida | Drift de versões, rotas legadas triplicadas, hotspot de arquivos grandes, `desktop/dist` versionado, `/api/public/tracking` ausente no espelho embutido | `TECHNICAL_DEBT.md` |
| Lacunas | Site institucional e APIs públicas ausentes; bloqueio de membership ambígua; homologação física pendente | `FEATURE_GAPS.md` |
| Plano | Fases pequenas, com critérios de aceite, testes e gates de autorização | `IMPLEMENTATION_ROADMAP.md` |

## 3. Prioridades

### P0 — bloqueia a entrega da missão
- Implementar o site institucional público em `/`, `/produtos`, `/pedir`, `/acompanhar`, `/atendimento` e a superfície interna em `/app`, `/app/login`, `/admin`, sem quebrar o produto single-company existente.
- Criar os contratos públicos mínimos para catálogo, pedido e acompanhamento, com validação, rate limit, idempotência e proteção de dados; integrar ao backend e ao frontend existentes.

### P1 — corrigir antes de expor publicamente
- Resolver ou documentar de forma autorizada o bloqueio `AMBIGUOUS_MEMBERSHIP` do admin (requer decisão sobre dados; não alterar produção sem autorização).
- Fechar o desvio de custo zero em `get_llm_provider()`/`get_renamer_provider()` para que `openai`/`hf` também respeitem `AI_ZERO_COST_ONLY=true` e `AI_ALLOW_PAID_MODELS=false`.
- Corrigir a montagem de `/api/public/tracking/{token}` no modo backend embutido (`FRONTEND_DIST`) e revisar o espelho manual de routers.
- Corrigir a ordem/comentário dos middlewares e validar headers de segurança também em respostas de erro/preflight.

### P2 — dívida técnica e consistência
- Alinhar versões, `README.md`, `CHANGELOG.md`, `mobile_version.json` e documentação de release.
- Atualizar documentação desatualizada (zrok vs Cloudflare Tunnel; relay Python vs "Go/Compose").
- Reduzir duplicação de superfícies (`/`, `/api/v1`, `/api/driver` legado), adicionar políticas explícitas de rate limit para rotas públicas e revisar `metrics`/tokens de integração.
- Remover dependência de `desktop/dist` como fonte principal ou documentar formalmente a migração para TypeScript fonte.

### P3 — higiene e evolução
- Criar `.dockerignore` na raiz e revisar contextos de build.
- Eliminar warning de configuração `pytest-asyncio`, ampliar testes para ordem de middleware/custo de IA, adicionar SAST/DAST e proteger a branch `main` conforme governança do repositório.

## 4. Guardrails respeitados e próximos gates

Foram respeitados: nenhum `git reset --hard`, `git clean`, force push, reescrita de histórico, remoção de branch ou worktree, alteração de reserva/share zrok, alteração de banco de produção, rotação de credenciais, tentativa repetida de login ou publicação de valores de `.env`.

**Requer autorização explícita antes de:** alterar dados de membership/auth em produção, rotacionar segredos, mudar Caddy/zrok/Docker em produção, publicar endpoints públicos com dados reais, ou fazer deploy da nova experiência pública/interna. A implementação local e os testes podem avançar por sprints pequenos com commits normais.

## 5. Índice dos relatórios

- [GIT_STATE.md](GIT_STATE.md)
- [BACKEND_INVENTORY.md](BACKEND_INVENTORY.md)
- [FRONTEND_DESKTOP_MOBILE.md](FRONTEND_DESKTOP_MOBILE.md)
- [INFRASTRUCTURE.md](INFRASTRUCTURE.md)
- [SECURITY_AUDIT.md](SECURITY_AUDIT.md)
- [TEST_BASELINE.md](TEST_BASELINE.md)
- [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)
- [FEATURE_GAPS.md](FEATURE_GAPS.md)
- [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md)
