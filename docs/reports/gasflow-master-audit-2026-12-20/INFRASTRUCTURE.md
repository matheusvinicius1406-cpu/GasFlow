# Infraestrutura e Operação — 2026-12-20

## 1. Stack Docker observada

Containers ativos no momento da auditoria (todos `Up` e `healthy`):

| Container | Estado |
|---|---|
| `gasflow-caddy` | Up 2 hours (healthy) |
| `gasflow-backend` | Up 4 hours (healthy) |
| `gasflow-frontend` | Up 4 hours (healthy) |
| `gasflow-whatsapp` | Up 4 hours (healthy) |
| `gasflow-postgres` | Up 4 hours (healthy) |
| `gasflow-redis` | Up 4 hours (healthy) |

Topologia local: Caddy (portas 80/443) -> `frontend:80` (nginx) -> `backend:8000`; backend -> PostgreSQL/Redis/WhatsApp. O nginx re-resolve o upstream dinamicamente via DNS do Docker.

Arquivos Compose encontrados na raiz: **13** (`docker-compose.yml`, `.prod`, `.home-server`, `.homeserver`, variantes LAN/lab/túnel/quicktunnel, `.e2e`, `.osrm`, `.f341-homolog`). O stack de produção combina `docker-compose.prod.yml` + overlays do Home Server; a quantidade de variantes é dívida de padronização (P2/P3), não foi alterada.

## 2. URL pública, Caddy e zrok

- URL pública exigida e preservada: **`https://gasflow-server.shares.zrok.io`**.
- Reserva: `public:gasflow-server`; target do share: `http://127.0.0.1:80`; token da share existente preservado e não reproduzido neste relatório.
- Task agendada `GasFlow Official Zrok Share`: estado `Running`; um processo zrok filho ativo; lock em `C:\ProgramData\GasFlow\zrok-share.lock`; log em `C:\ProgramData\GasFlow\logs\zrok-share.log`.
- `deploy/home-server/Caddyfile` tem bloco `http://gasflow-server.shares.zrok.io` com headers de segurança (HSTS, nosniff, X-Frame-Options SAMEORIGIN, Referrer-Policy) e `reverse_proxy frontend:80`, passando `X-GasFlow-Client-IP` e `X-Forwarded-Proto: https`, removendo `X-Forwarded-For`. O log filtra tokens/credenciais.
- O Caddyfile é válido (`caddy validate`: `Valid configuration`) e o host público responde localmente 200 via Caddy. O frontend nginx e o backend `/health` respondem 200 localmente.

### Observação transitória durante a auditoria
Em uma rodada de checagem por volta de 14:36 UTC de 2026-12-20, requisições à URL pública retornaram **502** e uma chegou a expirar. O log do zrok registrou timeouts de refresh de `apiSession`, probes de latência e timeout de conexão com `127.0.0.1:80` em horários anteriores/próximos. Uma nova checagem de `GET /health` às ~14:45 UTC retornou **200** em ~1,2 s, e o alvo local continuava saudável. Conclusão factual: houve instabilidade transitória do caminho/plano de controle zrok ou do túnel, com recuperação sem intervenção; não foi alterada reserva, share, token, Caddy ou compose. O evento deve ser monitorado como risco operacional externo.

## 3. Roteamento atual do site

- O Caddy encaminha todo o host público para `frontend:80` (SPA React + nginx).
- O nginx serve o SPA e faz proxy de `/api`, `/api/v1`, `/api/driver`, `/auth`, `/driver`, `/ws`, webhook PIX, health/docs; o fallback final devolve `index.html`.
- Portanto, a integração do site institucional pode ser feita no SPA existente sem mudar o zrok, desde que as novas rotas públicas e as rotas internas `/app`, `/app/login`, `/admin` sejam servidas pelo fallback SPA e não colidam com prefixos de API. Qualquer mudança de infraestrutura/Caddy em produção exige autorização.

## 4. Banco, migrations e observabilidade

- PostgreSQL em produção/container; 40 revisões Alembic, head único `a9d4e2f7c1b0`; `alembic current` no container em `a9d4e2f7c1b0 (head)` e `alembic heads` único.
- CI `migrations` sobe PostgreSQL limpo e executa `alembic upgrade head` duas vezes (idempotência).
- Stack de observabilidade em `docker-compose.prod.yml`/homeserver: `prometheus`, `alertmanager`, `grafana`; `/metrics` do backend é protegido por `METRICS_PUBLIC` ou chave de serviço (ponto de atenção: usa chave legada compartilhada).
- Backups: scripts e documentação em `deploy/home-server` e `docs/architecture/BACKUP_RECOVERY.md` / `docs/home-server`; não foram executados backups nem restaurações nesta auditoria.

## 5. CI/CD e workflows

Workflows em `.github/workflows`:

| Workflow | Conteúdo observado |
|---|---|
| `ci.yml` | Jobs `backend` (ruff, mypy strict, vulture, pytest), `frontend` (build, lint, vitest), `whatsapp` (typecheck, build, lint, testes), `mobile` (typecheck, testes), `agent`, `desktop` (typecheck, build, testes), `migrations` (PostgreSQL limpo, upgrade head 2x), `trivy` (scan CRITICAL/HIGH com exit-code 1) |
| `build-push.yml` | build/push de imagens GHCR |
| `e2e.yml` | Playwright sobre stack Docker |
| `mobile-ci.yml` | build/test do app mobile |
| `mobile-release.yml` | APK/manifesto mobile |
| `release.yml` | instalador desktop + release |

Não foram executados builds Docker, deploy ou pipelines nesta auditoria; a evidência de CI acima é configuração do repositório e o relatório anterior registra CI verde em `1298e33`.

## 6. Higiene de container e lacunas

- `backend/.dockerignore`, `frontend/.dockerignore` e `whatsapp/.dockerignore` existem e excluem caches, testes, envs e artefatos.
- **Não existe `.dockerignore` na raiz**; os builds atuais usam contextos por serviço, mas um build de raiz/script futuro pode carregar `.env`/dados locais. Recomendação P3: criar `.dockerignore` raiz espelhando as exclusões sensíveis.
- `backend/Dockerfile` fixa base Python 3.14 por digest, roda non-root (`gasflow`), remove `pip` da imagem de runtime e tem healthcheck; Dockerfiles de frontend/whatsapp aplicam `apk/apt upgrade` para o gate Trivy.
- `docs/architecture/INFRASTRUCTURE.md` cita 10 composes e topologia com Cloudflare; `docs/architecture/HOME_SERVER.md` também menciona Cloudflare Tunnel, enquanto a configuração pública atual usa zrok. Atualizar documentação após decidir o padrão operacional.
