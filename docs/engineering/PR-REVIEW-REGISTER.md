# PR REVIEW REGISTER — GASFLOW

**Data:** 30/12/2026 (atualizado em 31/12/2026)
**Repositório:** matheusvinicius1406-cpu/GasFlow
**Total de PRs no repositório:** 133 (55 MERGED no GitHub, 78 CLOSED, 0 OPEN após a integração do #133)

## 1. Resumo de decisões

| Categoria | Quantidade | Descrição |
|---|---:|---|
| A — Integrar diretamente | 53 | PRs históricos já mesclados na main antes desta missão (inclui dependabot mesclados) |
| B/C — Revisar, corrigir e integrar | 2 | PR #132 (correções GFS-SEC-016/017 e CVEs `ws`) e PR #133 (relatórios finais, somente docs, criado porque a proteção da `main` exige PR) |
| D — Não integrar | 78 | PRs fechados sem merge (inclui dependabot fechados e PRs paralelos substituídos) |
| **Total** | **133** | 55 MERGED, 78 CLOSED, 0 OPEN |

## 2. PRs não-Dependabot (análise detalhada)

### PR #74 — fix(security): enforce tenant isolation and platform authorization

- **Branch de origem:** `fix/sec-01-tenant-isolation`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #75 — fix(security): harden WhatsApp gateway authentication and prepare Home Server deploy

- **Branch de origem:** `sec-02-whatsapp-gateway`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #76 — feat(ops): prepare isolated Home Server lab profile and release readiness

- **Branch de origem:** `parallel/freebuff-infra`
- **Estado:** CLOSED
- **Decisão:** D — Não integrar (PR fechado sem merge; conteúdo substituído por PRs posteriores ou fora do escopo).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #77 — fix(mobile): complete driver delivery flow and Home Server URL

- **Branch de origem:** `parallel/freebuff-mobile-p0`
- **Estado:** CLOSED
- **Decisão:** D — Não integrar (PR fechado sem merge; conteúdo substituído por PRs posteriores ou fora do escopo).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #78 — feat(ops): add data migration, backup and restore tooling

- **Branch de origem:** `parallel/opencode-data`
- **Estado:** CLOSED
- **Decisão:** D — Não integrar (PR fechado sem merge; conteúdo substituído por PRs posteriores ou fora do escopo).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #79 — feat(release): consolidate FINAL MISSION 100 fixes for main

- **Branch de origem:** `release/home-server-candidate`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #80 — fix(security): bump body-parser to 2.4.0 (CVE-2026-111181)

- **Branch de origem:** `fix/security-body-parser-cve`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #104 — fix(hardening): onda 1 â€” relay, backend, CSP do painel e gitignore

- **Branch de origem:** `fix/hardening-onda-1`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #105 — fix(backend): contexto empresarial fail-closed, hash de sessÃ£o e credencial de relay (Onda B)

- **Branch de origem:** `fix/onda1-b-backend-critico`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #106 — fix(apps): OTA com SHA-256 obrigatÃ³rio, code-splitting e sessÃ£o por cookie atrÃ¡s de flag (Onda C)

- **Branch de origem:** `fix/onda1-c-aplicacoes`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #107 — fix(financeiro): Decimal na borda da API, compose dev em loopback e dependency audit (Ondas D/E)

- **Branch de origem:** `fix/onda1-d-financeiro-qualidade`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #108 — feat(mobile): assinatura do manifesto OTA + credencial assinada do relay (Onda 2 C, empilhado no #106)

- **Branch de origem:** `fix/onda2-c-ota-assinatura-relay`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #109 — fix(financeiro): Decimal no cÃ¡lculo interno, sem float intermediÃ¡rio (Onda 2 B, empilhado no #107)

- **Branch de origem:** `fix/onda2-b-financeiro-decimal-interno`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #128 — fix: catÃ¡logo P13+Ã¡gua, aposentadoria lÃ³gica do P45, fallback OR-Tools e integridade do release

- **Branch de origem:** `fix/remediacao-catalogo-p45-ci`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #129 — release: GasFlow 1.4.0 unificado (atualizaÃ§Ã£o crÃ­tica, IA custo zero, sem Cloudflare)

- **Branch de origem:** `fix/remediacao-catalogo-p45-ci`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #130 — ci(actions): pin all GitHub Actions to immutable SHAs

- **Branch de origem:** `chore/pin-github-actions-sha`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #131 — docs(repo): record Kilo worktree audit and action pinning

- **Branch de origem:** `docs/final-security-report`
- **Estado:** MERGED
- **Decisão:** A — Integrado diretamente (já presente na `main` via merge).
- **Análise técnica:** PR histórico; revisado por título, branch e estado. Nenhum PR aberto restante.
- **Riscos:** baixo para PRs mesclados; PRs fechados não introduzem código na main.
- **CI:** registrado no GitHub; não reexecutado nesta missão para PRs já fechados.
- **Arquivos afetados:** consultar o diff do PR no GitHub (não duplicado aqui).

### PR #132 — chore: consolidacao global GasFlow (seguranca, IA, voz, telefonia, docs)

- **Branch de origem:** `consolidation/global-2026-12-30`
- **Estado:** MERGED (após revisão desta consolidação)
- **Decisão:** B/C — Revisado, corrigido e integrado (GFS-SEC-016/017 corrigidos e cobertos por testes; restante do escopo preservado).
- **Análise técnica:** PR aberto e `MERGEABLE`/`CLEAN` na revisão; 5 commits iniciais (`f103cea`, `8c0fa62`, `bfe5f4e`, `ec0d76b`, `2a25332`) com CI completa verde (`Backend`, `Frontend`, `WhatsApp`, `Driver`, `Agent`, `Desktop`, `Migrations`, `playwright`, `Trivy`). Recebeu o commit de hardening do webhook WhatsApp Cloud e isolamento de testes (GFS-SEC-016/017) antes do merge.
- **Riscos:** baixos; apenas backend/testes/docs alterados; sem deploy ou mudança de infraestrutura.
- **CI:** verde no PR antes do merge; CI da `main` verificada após o push final.
- **Arquivos afetados:** backend de segurança/IA/voz/telefonia, testes correspondentes, workflows e relatórios em `docs/`.

### PR #133 — docs: finalize global consolidation report and security evidence

- **Branch de origem:** `docs/consolidation-report-20261231` (temporária, excluída após o merge)
- **Estado:** MERGED
- **Decisão:** B/C — Relatórios finais revisados e integrados (somente documentação; criado porque a proteção da `main` rejeitou push direto e exige PR + checks verdes).
- **Análise técnica:** consolida `GLOBAL-CONSOLIDATION-REPORT.md`, `BRANCH-CONSOLIDATION.md`, este registro e a atualização de evidências do `EXECUTIVE-REPORT.md`; nenhum código de produção alterado.
- **Riscos:** baixos (docs-only); sem deploy ou alteração de infraestrutura.
- **CI:** checks do PR verdes antes do merge; `main` atualizada pelo merge do PR.
- **Arquivos afetados:** `docs/engineering/*` e `docs/security-master/EXECUTIVE-REPORT.md`.

## 3. Inventário completo de PRs

| # | Título | Branch de origem | Estado | Decisão |
|---:|---|---|---|---|
| 1 | chore(deps): bump python from 3.12-slim to 3.14-slim in /backend | `dependabot/docker/backend/python-3.14-slim` | MERGED | A — Integrado |
| 2 | chore(deps): bump node from 24-slim to 26-slim in /whatsapp | `dependabot/docker/whatsapp/node-26-slim` | MERGED | A — Integrado |
| 3 | chore(deps): bump node from 20-slim to 26-slim in /frontend | `dependabot/docker/frontend/node-26-slim` | MERGED | A — Integrado |
| 4 | chore(deps): bump docker/metadata-action from 5 to 6 | `dependabot/github_actions/docker/metadata-action-6` | MERGED | A — Integrado |
| 5 | chore(deps-dev): bump @types/node from 22.20.1 to 26.5.0 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/types/node-26.4.1` | MERGED | A — Integrado |
| 6 | chore(deps): update prometheus-client requirement from >=0.20 to >=0.26.0 in /backend | `dependabot/pip/backend/prometheus-client-gte-0.26.0` | MERGED | A — Integrado |
| 7 | chore(deps): bump docker/login-action from 3 to 4 | `dependabot/github_actions/docker/login-action-4` | MERGED | A — Integrado |
| 8 | chore(deps-dev): bump tsx from 4.23.12 to 4.23.13 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/tsx-4.23.13` | MERGED | A — Integrado |
| 9 | chore(deps-dev): update pytest-asyncio requirement from >=0.24 to >=1.4.0 in /backend | `dependabot/pip/backend/pytest-asyncio-gte-1.4.0` | MERGED | A — Integrado |
| 10 | chore(deps): bump docker/build-push-action from 6 to 7 | `dependabot/github_actions/docker/build-push-action-7` | MERGED | A — Integrado |
| 11 | chore(deps-dev): update pytest-timeout requirement from >=2.3 to >=2.4.0 in /backend | `dependabot/pip/backend/pytest-timeout-gte-2.4.0` | MERGED | A — Integrado |
| 12 | chore(deps): bump docker/setup-buildx-action from 3 to 4 | `dependabot/github_actions/docker/setup-buildx-action-4` | MERGED | A — Integrado |
| 13 | chore(deps): bump express and @types/express in /whatsapp | `dependabot/npm_and_yarn/whatsapp/multi-b251156d90` | CLOSED | D — Não integrado |
| 14 | chore(deps-dev): update pytest requirement from >=8.0 to >=9.1.1 in /backend | `dependabot/pip/backend/pytest-gte-9.1.1` | MERGED | A — Integrado |
| 15 | chore(deps): bump actions/upload-artifact from 4 to 7 | `dependabot/github_actions/actions/upload-artifact-7` | MERGED | A — Integrado |
| 16 | chore(deps): bump the react group across 1 directory with 4 updates | `dependabot/npm_and_yarn/frontend/react-03f5a4b298` | MERGED | A — Integrado |
| 17 | chore(deps-dev): bump typescript from 5.9.3 to 7.0.2 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/typescript-7.0.2` | MERGED | A — Integrado |
| 18 | chore(deps-dev): update ruff requirement from >=0.6 to >=0.16.5 in /backend | `dependabot/pip/backend/ruff-gte-0.16.5` | MERGED | A — Integrado |
| 19 | chore(deps-dev): bump the vite group across 1 directory with 2 updates | `dependabot/npm_and_yarn/frontend/vite-28d1d621a4` | MERGED | A — Integrado |
| 20 | chore(deps): bump lucide-react from 1.34.0 to 1.40.0 in /frontend | `dependabot/npm_and_yarn/frontend/lucide-react-1.40.0` | MERGED | A — Integrado |
| 21 | chore(deps-dev): bump typescript from 6.0.3 to 7.0.2 in /frontend | `dependabot/npm_and_yarn/frontend/typescript-7.0.2` | MERGED | A — Integrado |
| 22 | chore(deps): bump zod from 3.25.76 to 4.5.4 in /frontend | `dependabot/npm_and_yarn/frontend/zod-4.5.4` | MERGED | A — Integrado |
| 23 | build(deps): bump actions/checkout from 4 to 7 | `dependabot/github_actions/actions/checkout-7` | CLOSED | D — Não integrado |
| 24 | chore(deps): bump @hapi/boom from 9.1.4 to 10.0.1 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/hapi/boom-10.0.1` | CLOSED | D — Não integrado |
| 25 | build(deps-dev): bump typescript from 6.0.3 to 7.0.2 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/typescript-7.0.2` | CLOSED | D — Não integrado |
| 26 | chore(deps-dev): update ruff requirement from >=0.16.5 to >=0.16.6 in /backend | `dependabot/pip/backend/ruff-gte-0.16.6` | CLOSED | D — Não integrado |
| 27 | chore(deps-dev): bump @playwright/test from 1.62.1 to 1.63.0 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.63.0` | CLOSED | D — Não integrado |
| 28 | chore(deps): update python-multipart requirement from >=0.0.31 to >=0.0.32 in /backend | `dependabot/pip/backend/python-multipart-gte-0.0.32` | CLOSED | D — Não integrado |
| 29 | chore(deps-dev): bump eslint from 8.57.1 to 10.10.0 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/eslint-10.10.0` | CLOSED | D — Não integrado |
| 30 | chore(deps): bump the react group in /frontend with 4 updates | `dependabot/npm_and_yarn/frontend/react-c3539c2691` | CLOSED | D — Não integrado |
| 31 | build(deps): bump actions/setup-node from 4 to 7 | `dependabot/github_actions/actions/setup-node-7` | CLOSED | D — Não integrado |
| 32 | chore(deps): bump dotenv from 16.6.1 to 17.4.2 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/dotenv-17.4.2` | CLOSED | D — Não integrado |
| 33 | chore(deps): bump docker/setup-qemu-action from 3 to 4 | `dependabot/github_actions/docker/setup-qemu-action-4` | CLOSED | D — Não integrado |
| 34 | build(deps): bump actions/setup-python from 5 to 7 | `dependabot/github_actions/actions/setup-python-7` | CLOSED | D — Não integrado |
| 35 | chore(deps-dev): bump vitest from 4.1.11 to 5.0.0 in /frontend in the vite group | `dependabot/npm_and_yarn/frontend/vite-4b52c90628` | CLOSED | D — Não integrado |
| 36 | build(deps-dev): bump eslint from 9.39.5 to 10.10.0 in /frontend | `dependabot/npm_and_yarn/frontend/eslint-10.10.0` | CLOSED | D — Não integrado |
| 37 | chore(deps-dev): bump @vitest/coverage-v8 from 4.1.11 to 5.0.0 in /frontend | `dependabot/npm_and_yarn/frontend/vitest/coverage-v8-5.0.0` | CLOSED | D — Não integrado |
| 38 | chore(deps): bump lucide-react from 1.40.0 to 1.45.0 in /frontend | `dependabot/npm_and_yarn/frontend/lucide-react-1.43.0` | CLOSED | D — Não integrado |
| 39 | chore(deps): bump the react group across 1 directory with 5 updates | `dependabot/npm_and_yarn/frontend/react-bb70ab9641` | CLOSED | D — Não integrado |
| 40 | chore(deps): bump pyinstaller from 6.22.2 to 6.22.3 in /backend | `dependabot/pip/backend/pyinstaller-6.22.3` | CLOSED | D — Não integrado |
| 41 | chore(deps-dev): bump @types/node from 26.5.1 to 26.6.1 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/types/node-26.6.1` | CLOSED | D — Não integrado |
| 42 | chore(deps-dev): update ruff requirement from >=0.16.5 to >=0.16.8 in /backend | `dependabot/pip/backend/ruff-gte-0.16.8` | CLOSED | D — Não integrado |
| 43 | build(deps-dev): bump the vite group across 1 directory with 2 updates | `dependabot/npm_and_yarn/frontend/vite-3860fda845` | CLOSED | D — Não integrado |
| 44 | build(deps): bump the react group across 1 directory with 6 updates | `dependabot/npm_and_yarn/frontend/react-b433a1a1ae` | CLOSED | D — Não integrado |
| 45 | build(deps-dev): bump tsx from 4.23.13 to 4.23.15 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/tsx-4.23.15` | MERGED | A — Integrado |
| 46 | build(deps-dev): bump @types/leaflet from 1.9.20 to 1.9.22 in /frontend | `dependabot/npm_and_yarn/frontend/types/leaflet-1.9.22` | MERGED | A — Integrado |
| 47 | build(deps-dev): bump typescript-eslint from 8.70.0 to 8.70.1 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/typescript-eslint-8.70.1` | CLOSED | D — Não integrado |
| 48 | build(deps): bump zod from 4.5.4 to 4.6.6 in /frontend | `dependabot/npm_and_yarn/frontend/zod-4.6.5` | MERGED | A — Integrado |
| 49 | build(deps): bump dotenv from 17.4.2 to 18.0.3 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/dotenv-18.0.3` | CLOSED | D — Não integrado |
| 50 | build(deps-dev): bump typescript from 6.0.3 to 7.0.2 in /frontend | `dependabot/npm_and_yarn/frontend/typescript-7.0.2` | CLOSED | D — Não integrado |
| 51 | build(deps): bump @tanstack/react-query from 5.102.8 to 5.104.1 in /frontend | `dependabot/npm_and_yarn/frontend/tanstack/react-query-5.103.2` | MERGED | A — Integrado |
| 52 | build(deps): bump tailwind-merge from 3.6.0 to 3.7.0 in /frontend | `dependabot/npm_and_yarn/frontend/tailwind-merge-3.7.0` | MERGED | A — Integrado |
| 53 | build(deps-dev): update ruff requirement from >=0.16.8 to >=0.16.9 in /backend | `dependabot/pip/backend/ruff-gte-0.16.9` | CLOSED | D — Não integrado |
| 54 | build(deps-dev): bump typescript-eslint from 8.70.0 to 8.71.1 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/typescript-eslint-8.71.0` | MERGED | A — Integrado |
| 55 | build(deps): bump dotenv from 17.4.2 to 18.0.7 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/dotenv-18.0.5` | MERGED | A — Integrado |
| 56 | build(deps-dev): bump @types/node from 26.6.2 to 26.6.5 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/types/node-26.6.3` | MERGED | A — Integrado |
| 57 | build(deps-dev): bump mypy from 2.3.1 to 2.4.0 in /backend | `dependabot/pip/backend/mypy-2.4.0` | MERGED | A — Integrado |
| 58 | build(deps-dev): bump @playwright/test from 1.63.0 to 1.64.0 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.64.0` | MERGED | A — Integrado |
| 59 | build(deps-dev): update ruff requirement from >=0.16.8 to >=0.17.0 in /backend | `dependabot/pip/backend/ruff-gte-0.16.10` | MERGED | A — Integrado |
| 60 | build(deps-dev): bump @playwright/test from 1.64.0 to 1.64.1 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.64.1` | CLOSED | D — Não integrado |
| 61 | build(deps-dev): update vulture requirement from >=2.14 to >=2.16 in /backend | `dependabot/pip/backend/vulture-gte-2.16` | CLOSED | D — Não integrado |
| 62 | build(deps): bump pino from 10.3.1 to 10.4.0 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/pino-10.4.0` | CLOSED | D — Não integrado |
| 63 | build(deps): bump express from 5.2.1 to 5.3.0 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/express-5.3.0` | CLOSED | D — Não integrado |
| 64 | build(deps): bump the react group across 1 directory with 3 updates | `dependabot/npm_and_yarn/frontend/react-5a38775c4a` | CLOSED | D — Não integrado |
| 65 | build(deps-dev): bump typescript-eslint from 8.71.1 to 8.71.2 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/typescript-eslint-8.71.2` | CLOSED | D — Não integrado |
| 66 | build(deps-dev): bump eslint from 10.11.0 to 10.12.0 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/eslint-10.12.0` | CLOSED | D — Não integrado |
| 67 | build(deps): bump dotenv from 18.0.7 to 18.0.8 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/dotenv-18.0.8` | CLOSED | D — Não integrado |
| 68 | chore(deps-dev): bump the vite group across 1 directory with 3 updates | `dependabot/npm_and_yarn/frontend/vite-bfaa193d92` | CLOSED | D — Não integrado |
| 69 | build(deps): bump zod from 4.6.6 to 4.6.7 in /frontend | `dependabot/npm_and_yarn/frontend/zod-4.6.7` | CLOSED | D — Não integrado |
| 70 | build(deps): bump lucide-react from 1.47.0 to 1.57.0 in /frontend | `dependabot/npm_and_yarn/frontend/lucide-react-1.57.0` | CLOSED | D — Não integrado |
| 71 | build(deps): bump @tanstack/react-query-devtools from 5.102.8 to 5.104.2 in /frontend | `dependabot/npm_and_yarn/frontend/tanstack/react-query-devtools-5.104.2` | CLOSED | D — Não integrado |
| 72 | build(deps): bump sqlalchemy from 2.1.4 to 2.1.6 in /backend | `dependabot/pip/backend/sqlalchemy-2.1.6` | CLOSED | D — Não integrado |
| 73 | build(deps-dev): update ruff requirement from >=0.17.0 to >=0.17.1 in /backend | `dependabot/pip/backend/ruff-gte-0.17.1` | CLOSED | D — Não integrado |
| 74 | fix(security): enforce tenant isolation and platform authorization | `fix/sec-01-tenant-isolation` | MERGED | A — Integrado |
| 75 | fix(security): harden WhatsApp gateway authentication and prepare Home Server deploy | `sec-02-whatsapp-gateway` | MERGED | A — Integrado |
| 76 | feat(ops): prepare isolated Home Server lab profile and release readiness | `parallel/freebuff-infra` | CLOSED | D — Não integrado |
| 77 | fix(mobile): complete driver delivery flow and Home Server URL | `parallel/freebuff-mobile-p0` | CLOSED | D — Não integrado |
| 78 | feat(ops): add data migration, backup and restore tooling | `parallel/opencode-data` | CLOSED | D — Não integrado |
| 79 | feat(release): consolidate FINAL MISSION 100 fixes for main | `release/home-server-candidate` | MERGED | A — Integrado |
| 80 | fix(security): bump body-parser to 2.4.0 (CVE-2026-111181) | `fix/security-body-parser-cve` | MERGED | A — Integrado |
| 81 | build(deps): bump python from 3.14-slim to 3.15-slim in /backend | `dependabot/docker/backend/python-3.15-slim` | CLOSED | D — Não integrado |
| 82 | build(deps-dev): update pytest-asyncio requirement from >=1.4.0 to >=1.4.1 in /backend | `dependabot/pip/backend/pytest-asyncio-gte-1.4.1` | CLOSED | D — Não integrado |
| 83 | build(deps-dev): bump mypy from 2.4.0 to 2.4.1 in /backend | `dependabot/pip/backend/mypy-2.4.1` | CLOSED | D — Não integrado |
| 84 | build(deps-dev): update ruff requirement from >=0.17.0 to >=0.17.3 in /backend | `dependabot/pip/backend/ruff-gte-0.17.3` | CLOSED | D — Não integrado |
| 85 | build(deps): bump the react group across 1 directory with 4 updates | `dependabot/npm_and_yarn/frontend/react-650e74df21` | CLOSED | D — Não integrado |
| 86 | build(deps-dev): bump @playwright/test from 1.64.0 to 1.65.0 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.65.0` | CLOSED | D — Não integrado |
| 87 | build(deps-dev): bump @playwright/test from 1.64.0 to 1.65.1 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.65.1` | CLOSED | D — Não integrado |
| 88 | build(deps): bump actions/upload-pages-artifact from 3 to 5 | `dependabot/github_actions/actions/upload-pages-artifact-5` | CLOSED | D — Não integrado |
| 89 | build(deps): bump actions/download-artifact from 4 to 8 | `dependabot/github_actions/actions/download-artifact-8` | CLOSED | D — Não integrado |
| 90 | build(deps): bump actions/deploy-pages from 4 to 5 | `dependabot/github_actions/actions/deploy-pages-5` | CLOSED | D — Não integrado |
| 91 | build(deps): bump actions/setup-java from 4 to 6 | `dependabot/github_actions/actions/setup-java-6` | CLOSED | D — Não integrado |
| 92 | build(deps): bump actions/upload-artifact from 4 to 7 | `dependabot/github_actions/actions/upload-artifact-7` | CLOSED | D — Não integrado |
| 93 | chore(deps): bump the react group across 1 directory with 6 updates | `dependabot/npm_and_yarn/frontend/react-961b83ed0b` | CLOSED | D — Não integrado |
| 94 | chore(deps-dev): bump @playwright/test from 1.64.0 to 1.65.2 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.65.2` | CLOSED | D — Não integrado |
| 95 | chore(deps): bump actions/configure-pages from 5 to 6 | `dependabot/github_actions/actions/configure-pages-6` | CLOSED | D — Não integrado |
| 96 | chore(deps): bump fastapi from 0.162.4 to 0.166.0 in /backend | `dependabot/pip/backend/fastapi-0.166.0` | CLOSED | D — Não integrado |
| 97 | chore(deps): bump whatsapp-web.js from 1.34.7 to 1.34.8 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/whatsapp-web.js-1.34.8` | CLOSED | D — Não integrado |
| 98 | chore(deps): bump annotated-doc from 0.0.6 to 0.0.7 in /backend | `dependabot/pip/backend/annotated-doc-0.0.7` | CLOSED | D — Não integrado |
| 99 | chore(deps): bump idna from 3.20 to 3.21 in /backend | `dependabot/pip/backend/idna-3.21` | CLOSED | D — Não integrado |
| 100 | chore(deps-dev): update pytest requirement from >=9.1.1 to >=9.2.0 in /backend | `dependabot/pip/backend/pytest-gte-9.2.0` | CLOSED | D — Não integrado |
| 101 | chore(deps): bump the react group in /frontend with 6 updates | `dependabot/npm_and_yarn/frontend/react-b1a682e05f` | CLOSED | D — Não integrado |
| 102 | chore(deps-dev): bump the vite group in /frontend with 3 updates | `dependabot/npm_and_yarn/frontend/vite-e02edc4f33` | CLOSED | D — Não integrado |
| 103 | chore(deps): bump lucide-react from 1.57.0 to 1.89.0 in /frontend | `dependabot/npm_and_yarn/frontend/lucide-react-1.89.0` | CLOSED | D — Não integrado |
| 104 | fix(hardening): onda 1 â€” relay, backend, CSP do painel e gitignore | `fix/hardening-onda-1` | MERGED | A — Integrado |
| 105 | fix(backend): contexto empresarial fail-closed, hash de sessÃ£o e credencial de relay (Onda B) | `fix/onda1-b-backend-critico` | MERGED | A — Integrado |
| 106 | fix(apps): OTA com SHA-256 obrigatÃ³rio, code-splitting e sessÃ£o por cookie atrÃ¡s de flag (Onda C) | `fix/onda1-c-aplicacoes` | MERGED | A — Integrado |
| 107 | fix(financeiro): Decimal na borda da API, compose dev em loopback e dependency audit (Ondas D/E) | `fix/onda1-d-financeiro-qualidade` | MERGED | A — Integrado |
| 108 | feat(mobile): assinatura do manifesto OTA + credencial assinada do relay (Onda 2 C, empilhado no #106) | `fix/onda2-c-ota-assinatura-relay` | MERGED | A — Integrado |
| 109 | fix(financeiro): Decimal no cÃ¡lculo interno, sem float intermediÃ¡rio (Onda 2 B, empilhado no #107) | `fix/onda2-b-financeiro-decimal-interno` | MERGED | A — Integrado |
| 110 | chore(deps-dev): bump @playwright/test from 1.65.2 to 1.66.0 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.66.0` | MERGED | A — Integrado |
| 111 | chore(deps): update cryptography requirement from >=42.0.0 to >=51.0.1 in /backend | `dependabot/pip/backend/cryptography-gte-51.0.1` | MERGED | A — Integrado |
| 112 | chore(deps): bump protobuf from 6.33.6 to 7.37.0 in /backend | `dependabot/pip/backend/protobuf-7.37.0` | CLOSED | D — Não integrado |
| 113 | chore(deps-dev): bump eslint from 10.12.0 to 10.17.0 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/eslint-10.17.0` | MERGED | A — Integrado |
| 114 | chore(deps): bump pyyaml from 6.0.3 to 6.0.5 in /backend | `dependabot/pip/backend/pyyaml-6.0.5` | MERGED | A — Integrado |
| 115 | chore(deps): bump prometheus-client from 0.26.0 to 0.27.0 in /backend | `dependabot/pip/backend/prometheus-client-0.27.0` | MERGED | A — Integrado |
| 116 | chore(deps): bump the react group in /frontend with 6 updates | `dependabot/npm_and_yarn/frontend/react-251cb0f3c8` | MERGED | A — Integrado |
| 117 | chore(deps-dev): bump the vite group in /frontend with 3 updates | `dependabot/npm_and_yarn/frontend/vite-35067b3cfb` | MERGED | A — Integrado |
| 118 | chore(deps-dev): bump @vitest/coverage-v8 from 5.0.1 to 5.1.2 in /frontend | `dependabot/npm_and_yarn/frontend/vitest/coverage-v8-5.1.2` | CLOSED | D — Não integrado |
| 119 | chore(deps-dev): bump tsx from 4.23.15 to 4.23.16 in /whatsapp | `dependabot/npm_and_yarn/whatsapp/tsx-4.23.16` | CLOSED | D — Não integrado |
| 120 | chore(deps): bump pandas from 3.1.1 to 3.1.2 in /backend | `dependabot/pip/backend/pandas-3.1.2` | CLOSED | D — Não integrado |
| 121 | chore(deps-dev): bump @playwright/test from 1.66.0 to 1.66.1 in /e2e | `dependabot/npm_and_yarn/e2e/playwright/test-1.66.1` | CLOSED | D — Não integrado |
| 122 | chore(deps): bump react-hook-form from 7.93.0 to 7.94.0 in /frontend in the react group | `dependabot/npm_and_yarn/frontend/react-74f38c7349` | CLOSED | D — Não integrado |
| 123 | chore(deps): bump sqlalchemy from 2.1.6 to 2.1.10 in /backend | `dependabot/pip/backend/sqlalchemy-2.1.10` | CLOSED | D — Não integrado |
| 124 | chore(deps-dev): update pytest-asyncio requirement from >=1.4.1 to >=1.5.0 in /backend | `dependabot/pip/backend/pytest-asyncio-gte-1.5.0` | CLOSED | D — Não integrado |
| 125 | chore(deps-dev): bump the vite group in /frontend with 2 updates | `dependabot/npm_and_yarn/frontend/vite-821614a448` | CLOSED | D — Não integrado |
| 126 | chore(deps-dev): update ruff requirement from >=0.17.3 to >=0.17.8 in /backend | `dependabot/pip/backend/ruff-gte-0.17.8` | CLOSED | D — Não integrado |
| 127 | chore(deps-dev): bump @types/node from 24.13.3 to 26.6.12 in /frontend | `dependabot/npm_and_yarn/frontend/types/node-26.6.12` | CLOSED | D — Não integrado |
| 128 | fix: catÃ¡logo P13+Ã¡gua, aposentadoria lÃ³gica do P45, fallback OR-Tools e integridade do release | `fix/remediacao-catalogo-p45-ci` | MERGED | A — Integrado |
| 129 | release: GasFlow 1.4.0 unificado (atualizaÃ§Ã£o crÃ­tica, IA custo zero, sem Cloudflare) | `fix/remediacao-catalogo-p45-ci` | MERGED | A — Integrado |
| 130 | ci(actions): pin all GitHub Actions to immutable SHAs | `chore/pin-github-actions-sha` | MERGED | A — Integrado |
| 131 | docs(repo): record Kilo worktree audit and action pinning | `docs/final-security-report` | MERGED | A — Integrado |
| 132 | chore: consolidacao global GasFlow (seguranca, IA, voz, telefonia, docs) | `consolidation/global-2026-12-30` | MERGED | B/C - Revisado, corrigido e integrado |
| 133 | docs: finalize global consolidation report and security evidence | `docs/consolidation-report-20261231` | MERGED | B/C - Relatórios finais integrados (docs-only) |
