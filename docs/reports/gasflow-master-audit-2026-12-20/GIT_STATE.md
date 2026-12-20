# Estado do Git — 2026-12-20

## 1. Estado inicial da auditoria

- Repositório: `https://github.com/matheusvinicius1406-cpu/GasFlow.git` (`C:/Dev/GasFlow`).
- Branch: `main`.
- `HEAD` inicial: `830b91d` — `fix: supervise zrok share in foreground and reattach without deleting share`.
- `origin/main` inicial: `830b91d` (divergência `0` commits atrás / `0` à frente).
- Working tree inicial: limpo (`git status --short` vazio); nenhum arquivo staged; nenhum stash.
- Total de arquivos rastreados: **2.044**.
- Remoto configurado: `origin` para fetch/push HTTPS.

## 2. Branches, tags e worktrees

### Branches locais
- `main` (única branch local de desenvolvimento).

### Branches remotas observadas
- `origin/main`.
- 9 branches `origin/dependabot/...` com 1 commit exclusivo cada, não integradas:
  - `dependabot/npm_and_yarn/e2e/playwright/test-1.66.0`
  - `dependabot/npm_and_yarn/frontend/react-251cb0f3c8`
  - `dependabot/npm_and_yarn/frontend/vite-35067b3cfb`
  - `dependabot/npm_and_yarn/frontend/vitest/coverage-v8-5.1.2`
  - `dependabot/npm_and_yarn/whatsapp/eslint-10.17.0`
  - `dependabot/pip/backend/cryptography-gte-51.0.1`
  - `dependabot/pip/backend/prometheus-client-0.27.0`
  - `dependabot/pip/backend/protobuf-7.37.0`
  - `dependabot/pip/backend/pyyaml-6.0.5`

Não houve merge, fechamento ou remoção dessas branches nesta auditoria.

### Tags
- Releases observadas: `v1.1.7`, `v1.2.0`, `v1.2.1`, `v1.2.2` (mais tags anteriores).
- Tags `archive/*` preservadas: `archive/f8-home-server-ui`, `archive/driver-pro-redesign`, `archive/d2-qr-device-binding-v2`, `archive/parallel-opencode-data`, `archive/parallel-freebuff-mobile-p0`, `archive/parallel-freebuff-infra`, entre outras históricas.
- Não há tag `v1.2.6`; o app mobile está em `1.2.6` sem tag correspondente.

### Worktrees
- Principal: `C:/Dev/GasFlow` em `main`.
- Externo preservado sem alteração: `C:/Users/mathe/.local/share/kilo/worktree-pool/gasflow-97384814ed4c/opposite-spinosaurus`, detached em `634cdb0`, ancestral de `origin/main` (worktree antigo fora do escopo; não foi removido nem modificado).

## 3. Alteração local aplicada durante a auditoria

- Arquivo: `backend/app/application/ai/model_catalog.py`.
- Motivo: corrigir `ruff C901` em `ModelCatalog.refresh` extraindo `_parse_zero_price`, `_build_validated_model` e `ModelCatalog._validated_from_raw`, sem mudar a regra de custo zero/taxas.
- Validação executada:
  - `ruff check app tests` — passou.
  - `python -m vulture app --min-confidence 80` — passou.
  - `python -m pytest tests/test_ai_openrouter_core.py -q` — **55 passed** (8,75 s).
- Commit criado: `c877fef` — `refactor(ai): extract model catalog validation helpers` (1 arquivo, +87/-66).
- Push normal realizado: `830b91d..c877fef main -> main` (sem force).

## 4. Higiene de arquivos e segredos

- `.env`, `.env.production`, `backend/.env`, `deploy/home-server/.env.lab`, `deploy/home-server/.env.homeserver`, `whatsapp/.env` e `relay/.env` existem localmente e estão ignorados pelo Git (`.gitignore` / `whatsapp/.gitignore`).
- Arquivos `.env` nunca aparecem no histórico rastreado verificado (`git log --all --name-only -- .env backend/.env deploy/home-server/.env.lab` vazio).
- São rastreados apenas templates: `.env.example`, `.env.production.example`, `backend/.env.example`, `deploy/home-server/.env.lab.example`, `whatsapp/.env.example`.
- Também rastreados de forma intencional/documentada: `mobile/android/app/debug.keystore` (keystore de debug) e `mobile/android/app/src/main/res/raw/gasflow_home_ca.pem` (certificado público da CA doméstica). Os valores não foram exibidos.
- Existem localmente, ignorados e não rastreados: `mobile/android/app/gasflow-release.keystore`, `mobile/android/app/debug.keystore`, `relay/.env`, `whatsapp/.env.backups/` e bancos/dados operacionais em diretórios ignorados. Não foram adicionados, apagados ou publicados.
- Artefatos versionados relevantes: `desktop/dist/` (51 arquivos compilados) e `desktop/build/` (2 ícones); nenhum `node_modules`, `.venv`, `__pycache__` ou `dist` de frontend/server-app aparece rastreado.

## 5. Observações de estado

- O relatório desta auditoria é um novo commit de documentação na `main`; antes dele o único commit novo em relação a `830b91d` é `c877fef`.
- Não foram executadas operações destrutivas, reescrita de histórico, force push, limpeza de worktree, remoção de branches, exclusão de tags ou alteração de reservas/shares zrok.
- O relatório anterior `docs/reports/consolidacao-completa-20261219-1298e33/GASFLOW-CONSOLIDACAO-COMPLETA.md` afirma que `mobile_version.json` era local/ignorado. No estado atual ele está **rastreado** e sincronizado em `1.2.6`; a divergência documental foi registrada em `TECHNICAL_DEBT.md`.
