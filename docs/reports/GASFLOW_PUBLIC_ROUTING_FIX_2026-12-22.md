# GasFlow — Correção da página inicial pública em produção

**Data:** 22/12/2026
**Commit da correção:** `56162fc` (`fix(frontend): exibe slogan oficial nas paginas publicas`)
**Base:** `66f3345` (já continha o site público da Sprint 2.2, commit `cdd1de2`)

## Causa raiz

O frontend em produção ainda executava a imagem `gasflow-home-server-frontend:latest`
construída em **19/12/2026 18:43** (`d6bd6e4d1be5`), anterior ao site público da
Sprint 2.2 (21/12/2026, `cdd1de2`). O bundle servido (`assets/index-BIUILQ0N.js`)
não tinha as rotas públicas: `/` ficava dentro do `ProtectedRoute` e o visitante
sem sessão era redirecionado para o login antigo (`/login`).

- A imagem de 19/12 era anterior aos commits `cdd1de2`/`296fedf` (21/12).
- O deploy de 22/12 09:55 atualizou apenas `backend` e `whatsapp`; o container
  `frontend` continuou com a imagem antiga (reiniciado, sem rebuild).
- Caddy, nginx, proxy reverso, fallback de SPA e Zrok estavam corretos: todas as
  rotas respondiam HTTP 200 direto no `index.html`, sem redirect. O problema era
  exclusivamente o bundle JS antigo.

## Correção

1. A implementação pública já existente (Sprint 2.2) foi reutilizada sem nova
   landing page: `/`, `/produtos`, `/pedir`, `/acompanhar` e `/atendimento` em
   `PublicLayout`, login em `/app/login`, `/app/*` e `/admin/*` protegidos.
2. Foi acrescentado o slogan oficial **“Energia que move você.”** na página
   inicial e no rodapé público (`PublicHomePage.tsx`, `PublicLayout.tsx`), com os
   tokens de marca já existentes (`#FF6B00`, `#F5B52E`, `#24262B`, `#101114`,
   `#F4F4F4`, Sora e Inter).
3. Nenhuma rota, guarda de autenticação, redirect legado, configuração de Caddy,
   banco ou segredo foi alterado.

## Validação local (frontend)

| Verificação | Resultado |
|---|---|
| `npm run lint` | exit 0 |
| `npm run build` (`tsc -b && vite build`) | exit 0 |
| Testes de rotas (`publicPages.test.tsx` + `App.routes.test.tsx`) | 23 passed |
| Suíte completa (`npm test`) | **95 arquivos / 576 testes passed**, exit 0, 0 erros de worker |

## Imagem e deploy

- Imagem reconstruída: `gasflow-home-server-frontend:latest`
- ID/digest: `sha256:d3e5e0f66b0627e1cd76d5de8b096dc71c3ab926396a362be86c6b74e62891ab`
  (`d3e5e0f66b06`, criada em 22/12/2026 13:12)
- Container `gasflow-frontend` recriado às 16:14 UTC (13:14 local) e `healthy`.
- Apenas `frontend` foi recriado (`up -d --no-deps frontend`). `postgres`,
  `redis`, `backend`, `whatsapp` e `caddy` permaneceram com o mesmo uptime.
- Sem migrations, sem alteração de banco, sem rotação de segredos.
- URL fixa do Zrok preservada: `https://gasflow-server.shares.zrok.io`.

## Evidências HTTP (público — fora da LAN)

| URL | Status | Redirects | URL final | Conteúdo renderizado (Playwright/Chromium) |
|---|---|---|---|---|
| `/` | 200 | 0 | `/` | H1 “Peça seu gás de forma simples, do pedido à entrega”, navegação pública, slogan; sem login |
| `/produtos` | 200 | 0 | `/produtos` | Catálogo público |
| `/pedir` | 200 | 0 | `/pedir` | Pedido público |
| `/acompanhar` | 200 | 0 | `/acompanhar` | Acompanhamento público |
| `/atendimento` | 200 | 0 | `/atendimento` | Atendimento público |
| `/app/login` | 200 | 0 | `/app/login` | Formulário de login interno |
| `/app` (sem sessão) | 200 | 0 | `/app/login` | Redirecionado para login pelo guard |
| `/admin/users` (sem sessão) | 200 | 0 | `/app/login` | Redirecionado para login pelo guard |
| `/health` | 200 | 0 | `/health` | `{"status":"healthy","service":"gasflow-backend",...}` |

- **Com sessão administrativa** (login real pela UI em `/app/login`):
  - `/app` abriu o dashboard interno (“Boa tarde, Administrator”);
  - `/admin/users` abriu a tela “Usuários” com permissão de administrador.
- Bundle servido agora: `assets/index-Dnl5Qk9p.js` (contém `app/login`,
  `acompanhar`, `atendimento`; chunk `PublicHomePage-CTwanZzf.js` com o slogan).
- Bundle antigo (`assets/index-BIUILQ0N.js`) não é mais referenciado.
- Paridade LAN: `https://gasflow.home/` responde 200 com o mesmo bundle
  `assets/index-Dnl5Qk9p.js` do Zrok.
- Navegador externo recebe antes a tela de aviso padrão do Zrok (interstitial);
  com o cabeçalho `skip_zrok_interstitial` o teste automatizado acessa a origem.
- Sem erros de página (`pageerror`) em nenhuma rota testada.
- Log das verificações: `C:/ProgramData/GasFlow/logs/verify-public2.log` e
  `verify-public-result.json`.
