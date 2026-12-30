# Limpeza e governança do repositório — 2026-12-30

Relatório técnico da consolidação do GasFlow 1.4.0 na branch `main`. Base dos
números: `d397605` (versão `1.4.0`), com evidências locais e da API do GitHub.

## 1. Histórico preservado

- `2f04544` continua ancestral de `main`.
- Commits da consolidação: `b56bd6a` (artefatos de build), `f79b24a`
  (dependências de teste sem uso), `d397605` (documentação).
- Nenhum `reset --hard`, force push, rebase destrutivo ou reescrita de histórico.
- `main` é a única branch local e `origin/main` a única branch remota;
  `origin/HEAD` aponta para `origin/main`.
- 21 tags preservadas (incluindo 7 `archive/*`).

## 2. Branches e referências

- 13 branches Dependabot foram removidas no remoto (correção do número
  anterior, que dizia 12):
  - 9 ligadas aos PRs #119–#127, encerrados sem merge nesta limpeza
    (`e2e/playwright/test`, `whatsapp/tsx`, `frontend/react`,
    `frontend/vite-821614a448`, `frontend/types/node`,
    `backend/pandas`, `backend/sqlalchemy`, `backend/pytest-asyncio`,
    `backend/ruff`);
  - 4 resíduos de PRs já encerrados antes da limpeza:
    `frontend/vite-35067b3cfb` (PR #117, mergeado),
    `backend/cryptography` (PR #111, mergeado),
    `backend/protobuf` (PR #112, fechado sem merge),
    `backend/pyyaml` (PR #114, mergeado).
- Evidência da contagem: `.cleanup-backup/refs-2026-12-30.txt` registra 13
  refs `refs/remotes/origin/dependabot/*` antes da remoção.
- `refs/cleanup/*` locais: 0. `refs/agents/*` e `refs/kilo/*` pertencem à
  ferramenta externa Kilo e foram preservadas.
- Worktree externa do Kilo
  (`C:/Users/mathe/.local/share/kilo/worktree-pool/.../opposite-spinosaurus`,
  HEAD `c6b17c7`) não foi apagada; não é branch e não interfere em `main`.

## 3. PRs

Contagem por estado na API do GitHub (129 PRs no total):

| Métrica | Quantidade |
|---|---:|
| Abertos no início da limpeza | 9 (#119–#127) |
| Encerrados nesta limpeza | 9 (#119–#127) |
| Mergeados nesta limpeza | 0 |
| Abertos após a limpeza | 0 |
| Mergeados no total | 51 |
| Fechados sem merge no total | 78 |
| — fechados sem merge antes de 2026-12-30 | 69 |
| — fechados sem merge em 2026-12-30 | 9 |

Os commits dos PRs encerrados estão preservados no bundle
`.cleanup-backup/gasflow-all-2026-12-30.bundle` em `refs/cleanup/pr/1` a
`refs/cleanup/pr/129` (inclusive `#119` = `1437a67` e `#127` = `29517c1`).

## 4. Backups

| Arquivo | SHA-256 | Conteúdo |
|---|---|---|
| `gasflow-all-2026-12-30.bundle` | `a3713967cf5d9873fe5c471f3dfd1ee8b58d7ccd32b58856204dcbf61f70c7c7` | 178 refs, histórico completo, 129 `refs/cleanup/pr/*` |
| `gasflow-post-cleanup-2026-12-30.bundle` | `e22b95e9d3636eb22daedf333518d2676bebf64b107d9fba7ea3a7459e69c4c6` | 34 refs, `main` = `d397605` |

Ambos passaram em `git bundle verify` (“complete history”) e foram restaurados
em repositório temporário dentro de `.cleanup-backup/tmp-verify`: o bundle
“all” devolveu os commits dos PRs encerrados; o “post” devolveu `main` em
`d397605` e 21 tags. `.cleanup-backup/` está no `.gitignore`.

## 5. Arquivos e dependências

- `desktop/dist` (53 arquivos gerados) deixou de ser versionado; `npm run build`
  reproduz o conteúdo a partir de `desktop/src`.
- Removidos: `@vitest/coverage-v8` (frontend, sem config/script de cobertura) e
  `pytest-timeout` (backend, sem configuração/uso).
- Documentos históricos marcados como históricos; relatórios movidos para
  `docs/reports/` e `docs/gasflow-ai/`; nenhuma migration, teste ou workflow
  válido removido.

## 6. Governança

- Proteção de `main` (classic branch protection, via API do GitHub):
  proibida exclusão, proibido force push, PR obrigatório, conversas resolvidas
  e checks obrigatórios que rodam em `pull_request`:
  `Backend (ruff + vulture + pytest)`, `Frontend (typecheck + build + tests)`,
  `WhatsApp service (typecheck + build + tests)`,
  `Driver app (typecheck + tests)`, `Agent (typecheck + build + tests)`,
  `Desktop (typecheck + build + tests)`,
  `Migrations (PostgreSQL, banco zerado)`,
  `Trivy (scan de vulnerabilidades)` e `playwright` (E2E).
  `Mobile CI` não é exigido porque só roda em PRs que alteram `mobile/**`;
  exigir um check condicional bloquearia outros PRs. `enforce_admins=true`;
  aprovação de revisor = 0 para não travar o proprietário único.
- Assinatura SSH de commits configurada e testada localmente; chave pública
  cadastrada no GitHub como Signing Key. Ver
  [DEVELOPMENT.md](../architecture/DEVELOPMENT.md#assinatura-de-commits-ssh).
  A exigência de commits assinados não foi ativada na proteção.
- Workflows preservados: `ci.yml`, `e2e.yml`, `build-push.yml`, `release.yml`,
  `mobile-ci.yml`, `mobile-release.yml`; `dependabot.yml` ativo. Actions estão
  fixadas por tag maior (`@vN`), não por SHA — pendência documentada.

## 7. Homologação local e remota

- Local (este ciclo): ver resultados na seção J do relatório final da tarefa.
- Remoto em `d397605`: CI (run `52766951810`), E2E (`52766951933`) e
  Build & Push (`52766952023`) concluídos com sucesso; 8 jobs da CI verdes,
  incluindo Trivy.
- Nenhuma alteração em produção, Caddy, zrok ou Home Server.
