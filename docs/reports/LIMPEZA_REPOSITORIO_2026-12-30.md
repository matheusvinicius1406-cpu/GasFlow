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
  HEAD `c6b17c7`) foi investigada nesta fase e preservada por decisão
  fundamentada (ver seção 8); não é branch, não contém trabalho exclusivo e
  não interfere em `main`.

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
| `gasflow-final-2026-12-30.bundle` | `ef72717bcc1c1107e3cbce1d8eb99c843e3e220a91e58b0f4d6560573981357c` | 36 refs, `main` = `da4fb07`, 21 tags, histórico completo (inclui `worktrees/opposite-spinosaurus/HEAD`) |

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
  `mobile-ci.yml`, `mobile-release.yml`; `dependabot.yml` ativo. As Actions
  externas foram fixadas em SHA completo na PR #130 (merge
  `5810e50954d5bf2b58f764011b51a19384f601aa`); ver seção 9.

## 7. Homologação local e remota

- Local (este ciclo): ver resultados na seção J do relatório final da tarefa.
- Remoto em `d397605`: CI (run `52766951810`), E2E (`52766951933`) e
  Build & Push (`52766952023`) concluídos com sucesso; 8 jobs da CI verdes,
  incluindo Trivy.
- Nenhuma alteração em produção, Caddy, zrok ou Home Server.

## 8. Investigação completa da worktree Kilo

- Caminho exato: `C:/Users/mathe/.local/share/kilo/worktree-pool/gasflow-97384814ed4c/opposite-spinosaurus`.
- Tipo: linked worktree legítima do clone principal (`C:/Dev/GasFlow`).
  - `.git` da pasta aponta para `gitdir: C:/Dev/GasFlow/.git/worktrees/opposite-spinosaurus`;
  - `commondir` = `../..`; `git-common-dir` = `C:/Dev/GasFlow/.git` (mesmo repositório).
  - Registro correspondente: `C:/Dev/GasFlow/.git/worktrees/opposite-spinosaurus` (`commondir`, `gitdir`, `HEAD`, `index`, `refs`, `logs`).
- Origem: Kilo agent manager (metadados `{"pooled":true,"owner":428,"baseRef":"origin/main","baseOid":"c6b17c7ebf4dfd5972de89ad4797e0e6b2b0489b"}`), base = `origin/main` em `c6b17c7`.
- HEAD: `c6b17c7ebf4dfd5972de89ad4797e0e6b2b0489b`, detached, ancestral de `main`.
  Relação com `main`: `rev-list --left-right --count origin/main...HEAD` = `7 0`
  (7 commits da `main` à frente, 0 exclusivos da worktree); `diff --name-status origin/main...HEAD` vazio.
- Estado local: limpo. `status --porcelain=v2 --untracked-files=all` vazio;
  `status --porcelain=v2 --ignored --untracked-files=all` vazio. Sem arquivo `locked`.
- Processo/atividade: `kilo.exe` PID 18404 (Kilo Code 7.11.3, extensão VS Code),
  pai `Code.exe` PID 428 (mesmo `owner` dos metadados), iniciado em
  2026-12-30 07:57:59. `HEAD`/`index`/metadados da worktree foram tocados em
  07:59:12/13. Logs ativos do Kilo usam `C:/Dev/GasFlow`. Não há sessão nem
  workspace na `kilo.db` apontando para a pasta da worktree.
- Cobertura de backup: `c6b17c7` consta no bundle `gasflow-final-2026-12-30.bundle`
  como `worktrees/opposite-spinosaurus/HEAD`.
- Decisão: cenário D (agente ativo) — preservar. Não há trabalho local a perder
  (árvore limpa, 0 commits exclusivos). A remoção segura poderá ser feita
  depois, após encerrar o Kilo/VS Code:
  `git worktree remove "<caminho>"` (sem `--force`) + `git worktree prune`.

## 9. GitHub Actions fixadas em SHA

- PR #130, merge `5810e50954d5bf2b58f764011b51a19384f601aa`, 6 workflows e
  50 referências `uses:` alteradas. Apenas linhas `uses:` mudaram; lógica,
  triggers, permissões e secrets preservados. YAML validado com `yaml.safe_load`.
- Referências fixadas (SHA completo de 40 caracteres, com comentário de versão):

| Action | SHA imutável |
|---|---|
| `actions/checkout@v7` | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python@v7` | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| `actions/setup-node@v7` | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` |
| `aquasecurity/trivy-action@v0.36.0` | `ed142fd0673e97e23eac54620cfb913e5ce36c25` |
| `actions/cache@v6` | `55cc8345863c7cc4c66a329aec7e433d2d1c52a9` |
| `docker/metadata-action@v6` | `dc802804100637a589fabce1cb79ff13a1411302` |
| `docker/setup-qemu-action@v4` | `99012661954931238ded8c8b007157a8430204e1` |
| `docker/setup-buildx-action@v4` | `f87e5991a6d7451dcb8d9637bfbc97413f497069` |
| `docker/login-action@v4` | `8aa5831fb8d48d8f76594c7ddde61ae58019f550` |
| `docker/build-push-action@v7` | `c3c9e263c25d99ce0380d002d59b67737d91b0dc` |
| `actions/upload-artifact@v7` | `cf430e030ddbb5b0abf93d22962f4752f3646cd9` |
| `actions/setup-java@v6` | `d1374f8ac74474200d16ef8ecee22c7ae7a51880` |
| `actions/download-artifact@v4` | `d3f86a106a0bac45b974a628896c90dbdf5c8093` |
| `actions/deploy-pages@v4` | `d6db90164ac5ed86f2b6aed7e0febac5b3c0c03e` |
| `actions/configure-pages@v5` | `983d7736d9b0ae728b81ab479565c72886d7745b` |
| `actions/upload-pages-artifact@v3` | `56afc609e74202658d3ffba0e8f6dda462b719fa` |

- CI na PR e no merge: 8 jobs verdes (Backend, Frontend, WhatsApp, Driver app,
  Agent, Desktop, Migrations, Trivy). E2E (Playwright) verde em 2m54s/2m37s.
  Mobile CI verde em 4m30s/5m6s. Build & Push Images verde em 2m21s.

## 10. Dependabot e compatibilidade

- `dependabot.yml` preservado: atualizações semanais, inclusive
  `github-actions` em `/`.
- Referências fixadas com comentário de versão (`# v7`, etc.), formato que o
  Dependabot reconhece para atualizar SHA e comentário juntos.
- Auto-merge não ativado. Assinatura obrigatória de commits não ativada.
- Nenhum PR artificial criado. O próximo PR do Dependabot para GitHub Actions
  validará a atualização real do SHA.

## 11. Auditoria dos workflows de release (estática, sem publicação real)

- `release.yml` (tags `v*`): ci-gate exige os 4 jobs de teste (Backend,
  Frontend, WhatsApp, Agent); build do instalador Windows; publicação via
  electron-builder com pré-criação de release (evita duplicação); verificação
  de assets (`.exe`, `.blockmap`, `latest.yml`) e de release publicado;
  publicação de SHA-256 e estado Authenticode; `REQUIRE_CODESIGN` ativado
  apenas por `vars.REQUIRE_CODESIGN=true`. Secrets
  `WINDOWS_CODESIGN_CERTIFICATE_*` não cadastrados e variável não definida:
  instalador sai não assinado e o workflow segue.
- `mobile-release.yml` (tags `mobile-v*`): preflight exige os 4 secrets Android
  e GitHub Pages habilitado com origem GitHub Actions. Atualmente nenhum secret
  está cadastrado e o Pages retorna 404 (não habilitado); portanto o preflight
  falharia até a configuração administrativa. Inclui verificação de tag ×
  `version.json`, bloqueio de downgrade, validação de APK (assinatura,
  applicationId, versão), manifesto estável, GitHub Release e publicação no
  Pages.
- Nenhuma tag `v*` ou `mobile-v*` real foi criada/executada nesta tarefa.

## 12. Produção

Nenhuma alteração em produção, containers, Caddy, zrok ou Home Server. O
workflow `Build & Push Images` publica apenas imagens no GHCR, não faz deploy
da aplicação.

## 13. Pendências remanescentes

- Worktree Kilo preservada por decisão fundamentada (agente ativo); remoção
  segura pendente do encerramento do Kilo/VS Code.
- Atualização real de SHA pelo Dependabot ainda não observada (sem PR artificial).
- Pré-requisitos de release mobile ausentes (4 secrets + Pages habilitado).
- Secrets de codesigning Windows ausentes e `REQUIRE_CODESIGN` não definido.
- Nenhuma release real executada (por desenho, para não publicar artefatos).
