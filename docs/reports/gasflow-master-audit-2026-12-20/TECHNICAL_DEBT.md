# Dívida Técnica — 2026-12-20

Priorização baseada em evidência estática do repositório; não há métricas inventadas de cobertura ou percentuais.

## 1. Dívidas de maior impacto

| Prioridade | Item | Evidência | Efeito |
|---|---|---|---|
| P1 | Caminhos diretos de IA sem guarda de custo zero | `backend/app/application/ai/provider_factory.py:436-511` (`openai`/`hf`/renomeador `hf`) | Pode contornar `AI_ZERO_COST_ONLY`/`AI_ALLOW_PAID_MODELS` se o ambiente mudar |
| P1 | Admin bloqueado por memberships ambíguas | `auth_service.py:1467-1504`; dados locais com `default` e tenants adicionais de laboratório | Impede login administrativo no ambiente atual; requer decisão de dados |
| P2 | `public_tracking_router` ausente no espelho `/api` do backend embutido | `backend/app/main.py:398,436-478`; `PublicTracking.tsx` chama `/api/public/tracking/{token}` | Provável 404 no modo Desktop/`FRONTEND_DIST`; não testado em runtime |
| P2 | Ordem de middlewares divergente do comentário | `main.py:277-300` + comportamento de `add_middleware` do Starlette | Headers de segurança podem faltar em respostas de CORS/rate limit |
| P2 | Drift de versões e releases | frontend/desktop `1.2.1`; mobile `1.2.6`/vc9; `config.app_version=1.2.1`; sem tag `v1.2.6`; README afirma lockstep | Confusão de release e documentação incorreta |
| P2 | Roteamento HTTP triplicado/duplicado | Raiz (`main.py`), `/api/v1` (`api/v1/router.py`), `/api/driver` legado e `/api` espelhado no modo embutido | Contratos inconsistentes, risco de divergência e manutenção duplicada |
| P2 | Rate limit padrão em memória e buckets genéricos para rotas públicas | `core/rate_limit.py`; `config.py` `RATE_LIMIT_MODE=memory`; `/public`, `/leads`, `/webhooks` no bucket `read` | Limites não compartilhados entre workers; risco de abuso |
| P2 | Token de integração em texto claro e sem limitador dedicado | `integrations.py:303-331`, `integration_model.py:42` | Exposição/abuso em caso de vazamento de banco/rota |
| P2 | `desktop/dist` versionado + fontes `@ts-nocheck` | 51 arquivos em `desktop/dist/`; `desktop/src/main` | Revisão difícil, risco de divergência entre fonte e artefato |
| P2 | Instalador Windows sem assinatura | `electron-builder.yml` sem code signing; `docs/architecture/SECURITY.md` | Confiança/SmartScreen e integridade de distribuição |
| P2 | Documentação operacional desatualizada | `HOME_SERVER.md`/`INFRASTRUCTURE.md` falam Cloudflare Tunnel; `relay/README` fala Go/Compose; `CHANGELOG` com `1.3.0` fora de ordem e sem 1.2.2/1.2.6 | Operadores podem seguir instrução errada |
| P3 | Sem `.dockerignore` na raiz | Apenas `backend/`, `frontend/`, `whatsapp/` têm arquivo | Builds a partir da raiz podem incluir `.env`/dados locais |
| P3 | `init_db()` com exceções amplas no boot SQLite | `infrastructure/database/init_db.py:1068-1078` | Drift de schema pode ser mascarado |
| P3 | Warning de `pytest-asyncio` | `PytestDeprecationWarning` em toda execução de pytest | Ruído e mudança futura de escopo de fixtures |
| P3 | Código morto/legado provável | `presentation/middleware/auth_middleware.py` sem imports; APIs de driver legadas concorrentes; `raise NotImplementedError` em `order/use_cases.py:313,321` | Complexidade e risco de manutenção |

## 2. Hotspots de tamanho (backend)

Maiores arquivos em `backend/app` (linhas):

1. `presentation/api/logistics/delivery_ops.py` — 1.856
2. `application/security/auth_service.py` — 1.675
3. `infrastructure/repositories/delivery_persistence_repository.py` — 1.342
4. `application/dispatch/center_service.py` — 1.299
5. `application/whatsapp/gateway.py` — 1.278
6. `presentation/api/logistics/driver_api.py` — 1.276
7. `presentation/api/finance/finance.py` — 1.240
8. `infrastructure/database/init_db.py` — 1.078
9. `presentation/api/core/admin.py` — 1.071
10. `application/financial/use_cases.py` — 1.056

Não foi feito refactor estrutural nesta auditoria; o único ajuste foi o C901 em `model_catalog.py` (`c877fef`).

## 3. Marcadores e complexidade

- Marcadores literais `TODO`/`FIXME`/`XXX`/`HACK`: 2 `TODO` em `backend/app`, 1 em `mobile/src`, 0 nas demais áreas verificadas.
- `raise NotImplementedError`: 2 ocorrências em `application/order/use_cases.py` (caminho legado documentado como não usado em produção).
- `except: pass`: 9 ocorrências em `backend/app`, a maioria fallbacks restritos; a exceção ampla de boot SQLite merece revisão.
- Não há `pyproject.toml` de backend; configuração de testes em `pytest.ini` minimalista.

## 4. Dívida de documentação e rastreabilidade

- Relatório de consolidação anterior (`docs/reports/consolidacao-completa-20261219-1298e33/GASFLOW-CONSOLIDACAO-COMPLETA.md`) afirma que `mobile_version.json` é local/ignorado; hoje está rastreado e em `1.2.6`.
- `README.md` mistura versões (`1.2.1` no badge/tabela, lockstep) com a realidade do mobile `1.2.6`.
- `docs/architecture/TESTING.md` cita contagens antigas de testes (~165/2.310 backend, ~528 frontend) que não correspondem ao inventário atual; este relatório usa contagens de arquivos confirmadas no checkout.
- `docs/architecture/FRONTEND.md` lista 21 features e já registra ausência de rota de marketing; continua útil, mas precisa refletir a futura área institucional e as rotas `/app`/`/admin`.

## 5. Ordem sugerida de quitação

1. Guarda de custo zero nos factories de IA + testes (baixo risco de código; requer revisão de segurança).
2. Montagem de tracking no modo embutido + teste de contrato de rota (baixo risco).
3. Middleware/headers e políticas de rate limit (requer autorização por tocar segurança).
4. Alinhamento de versões/CHANGELOG/README/docs/instalador (requer decisão de release).
5. Redução de duplicação de rotas e limpeza de legado (sprint dedicada, com testes de contrato).
6. `.dockerignore` raiz, configuração `pytest-asyncio`, SAST e demais itens P3.
