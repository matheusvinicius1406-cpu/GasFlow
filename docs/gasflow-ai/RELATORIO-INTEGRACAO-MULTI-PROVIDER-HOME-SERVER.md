# RELATÓRIO — Integração Multi-Provider com o Home Server GasFlow

Data: 2026-12-03
Escopo: preparar a integração dos sete provedores de IA na arquitetura ativa do
Home Server, de forma isolada, testada e reversível — **sem deploy**.

---

## 1. Resumo executivo

| Item | Resultado |
|---|---|
| Código multi-provedor portado para a arquitetura ativa | **Sim**, em cópia isolada `/srv/gasflow-integration` |
| Sete provedores reconhecidos | **Sim** (7 perfis, incl. Z.AI) |
| Provedores habilitados | **Nenhum** (`enabled=false`, `eligible=0`) |
| Testes do subsistema AI | **201 passed**, 1 warning, 21,99 s |
| Ruff (camada AI + config) | **All checks passed** |
| `GET /ai/providers` | **Presente** (17 rotas AI no app) |
| Compose encaminha variáveis AI | **Sim** (50 variáveis no serviço backend) |
| `.env.lab.example` completo | **Sim** (todos desabilitados, placeholders) |
| Produção alterada | **Não** (`PRODUCAO_INTACTA=sim`, 57 alterações preservadas) |
| Chamadas reais a provedores | **Nenhuma** |
| Commit / push / deploy / restart | **Nenhum** |

---

## 2. Fase 1 — Auditoria e preservação

### 2.1 Ambientes

| Ambiente | Caminho | Branch | HEAD | Estado |
|---|---|---|---|---|
| Desenvolvimento | `GasFlow-f8` (worktree do clone Windows) | `feat/f8-home-server-ui` | `0c69834` | 68 entradas não commitadas, 0 staged |
| Home Server ativo | `/srv/gasflow-native` (clone WSL independente) | `release/monorepo-home-server-cloudflare` | `856b471` | **57 alterações locais, 0 staged** |

O clone WSL tem `origin` apontando para o `.git` do repositório Windows, mas o
commit `856b471` **não existe** no repositório principal (`git cat-file` falha).
Conclusão: as duas linhas **divergiram**; não há merge/cherry-pick seguro. A
integração foi feita por transplante controlado do subsistema AI.

### 2.2 As 57 alterações locais (preservadas)

Nenhuma foi modificada, descartada ou commitada. Composição:

- **Backend (4 rastreados + 2 novos):** `Dockerfile`, `app/main.py`,
  `tests/conftest.py`, `tests/test_nginx_routing.py`,
  `presentation/api/core/server_overview.py`, `tests/test_server_overview.py`,
  `constraints.txt`.
- **Deploy/infra:** `deploy/home-server/*` (Caddyfile, README, backups,
  keepalive/network-status, scripts zrok/SSD, unidades systemd), overlays
  Compose `homeserver.lab.yml`/`homeserver.lan.yml`/`f341-homolog.yml`/
  `quicktunnel.yml`.
- **Frontend:** layout/Header/Sidebar/nav, componentes UI, LoginPage,
  DashboardPage, `index.css`, `vitest.config.ts`, `package.json/lock`,
  `nginx.conf` e novos `components/motion`, `components/three`, hooks.
- **Docs:** `DESIGN.md`, `docs/home-server/*`, `docs/DESIGN-AUDIT-2026-12-02.md`.

Prova de integridade: hashes SHA-256 dos 57 arquivos capturados antes e depois
de todas as operações → `PRESERVACAO_OK=sim` e `PRODUCAO_INTACTA=sim`;
`git status` segue com 57 entradas e 0 staged.

---

## 3. Fase 2 — Integração isolada

**Local:** `/srv/gasflow-integration` (cópia do estado ativo, incluindo as 57
alterações; exclui `.git`, `.venv`, `node_modules`, `dist`).

**Estratégia:** a arquitetura ativa já possui `app/domain/ai`,
`app/application/ai` e `app/infrastructure/ai` — porém em versão anterior, sem
multi-provedor. O subsistema AI evoluído do `f8` foi transplantado como unidade
coerente, e o restante do backend ativo permaneceu intacto.

### 3.1 Arquivos portados (52)

- `backend/app/domain/ai/` — 9 arquivos, incluindo **novos**
  `provider_policy.py` e `model_policy.py`, e `tool_policy.py`.
- `backend/app/application/ai/` — 22 arquivos, incluindo **novos**
  `cost_guard.py`, `model_catalog.py`, `model_router.py`, `multi_provider.py`,
  `privacy_guard.py`, `provider_health.py`, `provider_router.py`,
  `quota_service.py`, `request_context.py`, `action_service.py`,
  `context_builder.py`, `tool_executor/handlers/registry/runtime.py`;
  substituídos `provider_factory.py`, `engine.py`, `tools_impl.py`, `context.py`,
  `prompts.py`.
- `backend/app/infrastructure/ai/` — 14 arquivos, incluindo **novos**
  `cloudflare_provider.py`, `gemini_provider.py`, `http_transport.py`,
  `openai_compatible_provider.py`, `openrouter_client.py`,
  `openrouter_provider.py`.
- `backend/app/presentation/api/ai.py` — inclui `GET /ai/providers`.
- `backend/app/core/config.py` — bloco AI do `f8` **inserido** após
  `ai_temperature` (openrouter → cohere), sem remover nenhuma config existente.
- `backend/tests/test_ai*.py` — 7 arquivos de teste.

### 3.2 Patch de integração

Gerado para revisão e aplicação:

```
/srv/gasflow-integration/INTEGRATION-CHANGES.patch
17.843 linhas · 42 arquivos
```

O script `scripts/configure-ai-credentials.py` é arquivo **novo** (instalado
separadamente, ver §8).

---

## 4. Fase 3/4 — Sete provedores e garantia de custo zero

| # | Provedor | Classe | Adapter | Visão | Limite local |
|---|---|---|---|---|---|
| 1 | OpenRouter | `recurring_free` | `OpenRouterProvider` | por modelo | quarentena/circuit |
| 2 | Google Gemini | `capped_free` | `GeminiProvider` | sim | 20/dia |
| 3 | Cloudflare Workers AI | `capped_free` | `CloudflareAIProvider` | não | 20/dia |
| 4 | SambaNova | `capped_free` | `OpenAICompatibleProvider` | não | 20/dia |
| 5 | GroqCloud | `capped_free` | `OpenAICompatibleProvider` | não | 20/dia, 5 rpm |
| 6 | Z.AI (GLM) | `capped_free` | `OpenAICompatibleProvider` | `glm-4.6v-flash` | 20/dia |
| 7 | Cohere | `trial` | `OpenAICompatibleProvider` | não | 10/dia + validade |

Regras efetivas (domínio `provider_policy.py` + `cost_guard.py`):

- bloqueio por `paid`, `free_only`, gratuidade não verificada, modelo ausente,
  trial expirado/desconhecido, cota, limite diário e circuit aberto;
- `AI_ZERO_COST_ONLY=true` e `AI_ALLOW_PAID_MODELS=false` por default;
- falha de leitura de uso no banco → **fail-closed**;
- fallback apenas entre provedores elegíveis;
- HTTP 402 marca o provedor como bloqueado no processo; HTTP 429 não é
  re-tentado (mapeado como erro controlado);
- Z.AI aceita **somente** `glm-4.7-flash`, `glm-4.6v-flash`, `glm-4.5-flash`;
  modelo GLM pago → `PROVIDER_NO_MODEL` (provedor permanece visível no painel).

Cenários exigidos cobertos por teste nominal (`tests/test_ai_multi_provider.py`):

| Cenário | Teste |
|---|---|
| Sem chaves | `test_no_eligible_provider_never_calls_anything` + verificação manual (§6) |
| Provedor desabilitado | `test_router_returns_empty_when_nothing_is_eligible` |
| Gratuito não verificado | `test_router_respects_priority_and_skips_unverified`, `test_zai_unverified_is_blocked_even_with_free_model` |
| Provedor pago | `test_profile_blocks_unsafe_billing` |
| Limite diário | `test_cost_guard_blocks_when_daily_limit_reached` |
| Banco indisponível | `test_cost_guard_fails_closed_when_usage_unreadable` |
| HTTP 402 | `test_payment_required_blocks_provider_for_the_process` |
| HTTP 429 | `test_openai_compatible_maps_rate_limit_without_retry` |
| Provedor indisponível | `test_all_failing_providers_return_last_error`, `test_provider_circuit_opens_after_failures` |
| Todos bloqueados | `test_no_eligible_provider_never_calls_anything` |
| Trial expirado | `test_expired_trial_is_blocked_and_valid_trial_is_not` |
| Segredos no painel | `test_provider_status_never_exposes_secrets` |

---

## 5. Fase 5 — Configuração e Compose

### Compose (`docker-compose.prod.yml` da cópia isolada)

- 50 variáveis AI repassadas ao serviço `backend` via `${VAR:-}` (vazio quando
  ausente; nada é habilitado por presença de valor).
- Validação real com os quatro overlays ativos:
  `docker compose ... config -q` → **COMPOSE_VALIDO=sim**.
- `docker compose config --format json`: **50 chaves AI no backend**, 17 vazias
  no exemplo (chaves/modelos).

### `.env.lab.example`

Bloco AI completo anexado: placeholders vazios, `*_ENABLED=false`,
`*_FREE_VERIFIED=false`, limites e prioridades seguros, comentários por
provedor, allowlist da Z.AI e aviso de que chave ≠ habilitação.
**Nenhum segredo real; nenhuma ativação automática.**

---

## 6. Fase 6/7 — Testes e endpoint

Comando executado na cópia isolada (Python 3.12 do venv de produção):

```
pytest tests/test_ai.py tests/test_ai_multi_provider.py \
  tests/test_ai_openrouter_core.py tests/test_ai_provider.py \
  tests/test_ai_providers.py tests/test_ai_referral_tools.py \
  tests/test_ai_tools_phase2.py -q
→ 201 passed, 1 warning in 21.99s
```

- `ruff check app/domain/ai app/application/ai app/infrastructure/ai
  app/presentation/api/ai.py app/core/config.py` → **All checks passed**.
- Importação real do app (`ENVIRONMENT=test`, SQLite isolado):
  **17 rotas `/ai`**, incluindo **`/ai/providers`**.
- `build_provider_profiles()` → **7 perfis**; `get_multi_provider_status()` →
  **7 linhas**, `eligible=0`, `block_reason=PROVIDER_DISABLED`.
- Payload usa `ProviderProfile.safe_dict()` — sem chaves, tokens ou URLs com
  credenciais.

Estado observado (sem nenhuma variável configurada):

```
openrouter  recurring_free  enabled=False  eligible=False  models=2
gemini      capped_free     enabled=False  eligible=False  models=0
cloudflare  capped_free     enabled=False  eligible=False  models=0
sambanova   capped_free     enabled=False  eligible=False  models=0
groq        capped_free     enabled=False  eligible=False  models=0
zai         capped_free     enabled=False  eligible=False  models=0
cohere      trial           enabled=False  eligible=False  models=0
```

Observação: a inicialização do app na cópia criou SQLite local
(`backend/gasflow.db`), removido ao final. **Não há Postgres exposto no host**
(`ss` sem 5432); o banco de produção não foi acessado.

---

## 7. Fase 8 — Procedimento de implantação (NÃO EXECUTADO)

> Requer autorização explícita. Nada abaixo foi rodado.

### 7.1 Arquivos que serão atualizados

```
backend/app/domain/ai/            (novos + substituídos)
backend/app/application/ai/       (novos + substituídos)
backend/app/infrastructure/ai/    (novos + substituídos)
backend/app/presentation/api/ai.py
backend/app/core/config.py        (bloco AI inserido)
docker-compose.prod.yml           (50 variáveis AI)
deploy/home-server/.env.lab.example
scripts/configure-ai-credentials.py  (novo)
```

### 7.2 Backup

```bash
BK=/var/backups/gasflow-lab/integration-$(date +%Y%m%d_%H%M%S)
mkdir -p "$BK"
cd /srv/gasflow-native
tar -czf "$BK/files.tgz" \
  backend/app/domain/ai backend/app/application/ai \
  backend/app/infrastructure/ai backend/app/presentation/api/ai.py \
  backend/app/core/config.py docker-compose.prod.yml \
  deploy/home-server/.env.lab.example
install -m 600 deploy/home-server/.env.lab "$BK/env.lab.bak"
```

### 7.3 Validação e aplicação

```bash
cd /srv/gasflow-native
patch -p1 --dry-run < /srv/gasflow-integration/INTEGRATION-CHANGES.patch
patch -p1          < /srv/gasflow-integration/INTEGRATION-CHANGES.patch
install -m 755 /srv/gasflow-integration/scripts/configure-ai-credentials.py \
  scripts/configure-ai-credentials.py

docker compose -f docker-compose.prod.yml -f docker-compose.homeserver.yml \
  -f docker-compose.homeserver.lab.yml -f docker-compose.homeserver.lan.yml \
  --env-file deploy/home-server/.env.lab config -q
```

### 7.4 Implantação

```bash
docker compose ... build backend
docker compose ... up -d backend     # recria só o backend
systemctl status gasflow-lab-stack.service --no-pager
```

> Não executar `alembic upgrade head`: o repositório tem heads múltiplos
> preexistentes. A tabela `ai_usage_events` é criada no boot por
> `Base.metadata.create_all()` (comportamento já existente).

### 7.5 Verificação pós-deploy

```bash
docker exec gasflow-hs-lab-backend curl -sf http://localhost:8000/health
# /ai/providers exige permissão ai.use (JWT de admin):
curl -s -H "Authorization: Bearer <token>" http://127.0.0.1:8000/ai/providers
```

Esperado: 7 provedores, todos `enabled=false`, `eligible=false`,
`block_reason=PROVIDER_DISABLED`.

### 7.6 Configuração posterior das chaves

```bash
cd /srv/gasflow-native
python3 scripts/configure-ai-credentials.py --check
python3 scripts/configure-ai-credentials.py --env-file deploy/home-server/.env.lab
```

Depois, por provedor: conferir documentação/conta → `<P>_FREE_VERIFIED=true` →
`<P>_ENABLED=true` + modelo → uma chamada mínima e conferir o consumo real.
Nunca marcar verificado sem comprovação.

### 7.7 Rollback

```bash
cd /srv/gasflow-native
tar -xzf "$BK/files.tgz"           # restaura arquivos originais
install -m 600 "$BK/env.lab.bak" deploy/home-server/.env.lab
docker compose ... build backend && docker compose ... up -d backend
```

A tabela `ai_usage_events`, se criada, pode permanecer: não é lida pelo código
anterior. Nenhum dado de negócio é migrado ou apagado.

---

## 8. Riscos e limitações

1. **Suíte completa não executada.** Rodou-se o subsistema AI (201 testes) +
   import do app. Testes dependentes de PostgreSQL e a suíte integral do
   backend não foram executados.
2. **Sem chamada real.** Adaptadores validados apenas com transporte falso;
   preços/allowlist do OpenRouter e limites reais dos provedores não foram
   confirmados em rede.
3. **Persistência de cota em Postgres não exercitada.** Fail-closed está
   testado com sessão indisponível, mas não contra o banco real.
4. **Roteamento do chat.** O default passou a ser `AI_PROVIDER=multi` e o
   Ollama foi removido; ver `RELATORIO-FINAL-CONCLUSAO.md`. O painel continua
   somente leitura e não ativa nada.
5. **Heads Alembic múltiplos** preexistentes — não rodar `upgrade head`.
6. **Cópia isolada, não branch.** `/srv/gasflow-integration` é uma cópia de
   trabalho; não houve commit. O patch é a fonte de verdade para aplicação.
7. **Cohere é trial.** Permanece bloqueado enquanto `COHERE_TRIAL_EXPIRATION`
   estiver vazio.

---

## 9. Matriz de status

| Aspecto | Status |
|---|---|
| Implementado no código isolado | **Sim** (7 provedores, política, custo, health, router, endpoint) |
| Testado automaticamente | **Sim** (201 testes AI + Ruff) |
| Validado por documentação | **Parcial** (allowlist Z.AI e classes de cobrança documentadas no código) |
| Configurado no ambiente | **Não** (nenhuma chave; nenhum `*_ENABLED=true`) |
| Testado com chamada real | **Não** |
| Pendente | Deploy autorizado; coleta de chaves; homologação por provedor |
| Bloqueado por autorização | Deploy, restart, migração, consumo de trial |

---

## 10. Confirmações finais

- Produção não foi alterada: `PRODUCAO_INTACTA=sim`, 57 alterações, 0 staged.
- Nenhum `git reset --hard`, `git clean`, force push, stash ou commit.
- Nenhum deploy, restart de container ou migração.
- Nenhuma chave solicitada, coletada, impressa ou versionada.
- Nenhuma chamada a provedor de IA; orçamento permanece **US$ 0,00**.
