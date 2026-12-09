# Consolidação 2026-12-09 — uma linha oficial de desenvolvimento

Registro das decisões executadas na consolidação do repositório. Complementa
`00-INVENTARIO-ECOSSISTEMA.md` e `01-MAPA-DE-INTEGRACAO.md` (diagnóstico) com o
que foi **feito**.

## Estado final

- Branch oficial: `main` (única branch remota).
- Pull Requests abertos: 0.
- Baselina anterior: `e9e32d0` (46 branches, 25 PRs abertos com CI vermelha).

## Integrações na `main`

| Origem | Conteúdo integrado | Commit na `main` |
| --- | --- | --- |
| `fix/mypy-mobile-version` | `MobileVersionResponse.model_validate` destrava mypy strict | `73e1f4f` |
| `feat/f8-home-server-ui` (`4ffd134`) | núcleo de IA (quota, health, tool handlers, providers) | `ac8ff6a` |
| `feat/f8-home-server-ui` (`b617611`) | contrato do assistente no app do entregador | `31c4e23` |
| `feat/f8-home-server-ui` (`4f05dab`) | `core/server_overview` + restrições + conftest | `a439dfd` |
| `feat/f8-home-server-ui` (`096fd6c`) | gate de GPS do entregador no nginx | `3932ac1` |
| `feat/f8-home-server-ui` (`6a10119`) | backup lab, verificação, keepalive do WhatsApp, preparo do SSD | `d52c175` |
| `feat/f8-home-server-ui` (`f9c8b00`) | `server-app/` (app Electron de administração do Home Server) | `537f5cf` |
| dependências | bumps compatíveis do Dependabot (backend, whatsapp, frontend, e2e, actions) | `c943960` |
| consolidação | heads do Alembic unificados, IP privado fora do build mobile, IA no lab | `2488beb`, este commit |

A F8 foi integrada **por commit e por arquivo**, nunca por merge da branch
inteira: `lib/backup-common.sh`, `lib/external-disk.sh`,
`verify-backup-integrity.sh`, `whatsapp-retention.sh` e `tests/test-backup-p0.sh`
da `main` foram preservados (`--ours` em `backup-lab.sh`, `.env.lab.example`,
`docker-compose.homeserver.lab.yml`).

## Trabalho arquivado por tag (não integrado)

As branches foram excluídas depois de preservadas como tags — o conteúdo segue
recuperável com `git switch -c <branch> <tag>`:

- `archive/f8-home-server-ui`
- `archive/driver-pro-redesign`
- `archive/d2-qr-device-binding-v2`
- `archive/parallel-freebuff-infra`
- `archive/parallel-freebuff-mobile-p0`
- `archive/parallel-opencode-data`

Motivos:

- **driver-pro-redesign**: 15 arquivos em conflito; a `main` já tem o design
  system premium (fundo `#06070b`, marca `#f97316`, GlassCard/MetricCard/
  PressableScale). Integrar reintroduziria telas concorrentes.
- **d2-qr-device-binding-v2**: superada — `challenge_service.py` da `main` tem
  399 linhas contra 175 da branch.
- **parallel/***: patch-equivalente (`git cherry main <sha>` = `-`) ou já
  contida; a infra paralela de "freebuff"/opencode não faz parte da arquitetura.

## Pull Requests

- Fechados como superseded: #76, #77, #78 (conteúdo representado por #79 e
  commits posteriores).
- Dependabot: 22 PRs avaliados um a um. Os compatíveis entraram direto na
  `main` (`c943960`) porque as branches nasceram antes da correção do mypy e a
  CI delas era vermelha por esse motivo. Ficaram fora, com justificativa
  registrada no PR:
  - #68 grupo `vite` (major com breaking changes no pipeline de build);
  - #81 `python:3.15-slim` (imagem base fixada por digest; troca exige Trivy);
  - #88/#90 `upload-pages-artifact` 5 / `deploy-pages` 5 (publicação);
  - #89 `download-artifact` 8 (publicação);
  - #93 grupo `react` (React 19.3 + `@types/react`).

## Correções de CI desta rodada

- `backend/constraints.txt`: `SQLAlchemy==2.1.4` → `2.1.6`, alinhado a
  `requirements.txt`. O conflito `ResolutionImpossible` derrubava o build da
  imagem do backend e, junto, os workflows **Build & Push Images** e **E2E**.
- `deploy/home-server/.env.lab.example` e `docker-compose.homeserver.lab.yml`:
  `AI_PROVIDER=multi` com `AI_ZERO_COST_ONLY=true` e sem Ollama, coerente com o
  perfil Home Server e com `tests/test_ops01b_homeserver_profile.py`.
