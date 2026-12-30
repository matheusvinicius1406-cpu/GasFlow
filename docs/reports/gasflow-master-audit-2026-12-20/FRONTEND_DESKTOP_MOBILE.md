# Frontend, Desktop, Mobile e Serviços — 2026-12-20

## 1. Frontend web (`frontend/`)

- Stack: React 19, Vite 8, TypeScript 6, React Router 7, TanStack Query, Tailwind CSS 4, shadcn-style, Leaflet/Recharts/Zod, Vitest + Testing Library.
- Versão do pacote: **1.2.1** (`frontend/package.json` e lock).
- 272 arquivos em `frontend/src`: 62 `.ts` + 209 `.tsx`; 21 features em `src/features` (`admin`, `ai`, `auth`, `automation`, `customers`, `dashboard`, `deliveries`, `dispatch`, `driver`, `drivers`, `finance`, `inventory`, `orders`, `products`, `promotions`, `public-signup`, `purchase`, `segments`, `settings`, `tracking`, `whatsapp`).
- 93 arquivos de teste no frontend (9 `.test.ts` + 84 `.test.tsx`).
- `App.tsx` usa code-splitting por rota (`React.lazy` + import direto), error boundary por chunk obsoleto e `Suspense`.
- Rotas públicas existentes:
  - `/login` (login interno);
  - `/cadastro` (auto-cadastro por convite, `InviteSignupPage`);
  - `/driver/login` e `/driver` (web do entregador);
  - `/track/:token` (`PublicTracking`, sem menu).
- Rotas protegidas existentes: `/` (dashboard), `/orders`, `/customers`, `/products`, `/whatsapp/*`, `/dispatch`, `/deliveries`, `/drivers`, `/inventory`, `/finance`, `/segments`, `/reorder`, `/promotions`, `/purchase-notes`, `/settings`, `/automation`, `/admin/users`, `/admin/audit`, `/admin/backup`, entre sub-rotas.
- **Não existem** rotas públicas `/produtos`, `/pedir`, `/acompanhar`, `/atendimento`; `/` é o dashboard protegido e redireciona para `/login` sem sessão. Também não existe o prefixo interno `/app` nem `/app/login`.
- Cliente HTTP: `src/lib/api/client.ts` (`API_BASE_URL = VITE_API_URL || '/api'`), refresh single-flight em 401, redirecionamento para `/login`; sessão em localStorage por padrão, com modo opcional de cookie httpOnly (`SESSION_COOKIE_MODE`/`VITE_SESSION_COOKIE_MODE`).
- `frontend/nginx.conf`: CSP estrita com `connect-src 'self'`, headers de segurança, proxy separado para `/api/v1/`, `/api/driver/`, `/api` com rewrite, `/auth/`, `/driver/`, webhook PIX, `/ws`; `/metrics` retorna 404 na borda; fallback SPA no final.
- `PublicTracking.tsx` chama diretamente `/api/public/tracking/{token}`; no modo Docker o nginx remove `/api` e chega ao router raiz, mas no backend embutido (`FRONTEND_DIST`) o espelho `/api` não inclui `public_tracking_router` — provável 404 fora do Docker (não executado em runtime nesta auditoria).

## 2. Desktop Electron (`desktop/`)

- Stack: Electron 44.3, electron-builder 26.15 (NSIS), electron-updater 6.8.9, TypeScript 6.
- Versão: **1.2.1**.
- Processo principal em `desktop/src/main/` (25 arquivos `.ts`): janela, orquestrador, bridge do backend FastAPI/PyInstaller, bridge do WhatsApp, bridge do agent, relay, updater, `secrets-store` criptografado com `safeStorage`, IPC e permissões.
- `contextIsolation: true`, `sandbox: true`, navegação com verificação de origem; renderer legado em `src/renderer` não é o carregado principal.
- Auto-update via GitHub Releases (`electron-updater`, `autoDownload`, `autoInstallOnAppQuit`, sem downgrade).
- 19 arquivos de teste em `desktop/tests` (`node:test` via `tsx`).
- **Dívidas confirmadas:** `desktop/dist/` é versionado (51 arquivos compilados) e vários fontes do main têm `// @ts-nocheck`; instalador Windows sem assinatura de código (P1 de segurança); campos legados de `ollamaBaseUrl` ainda aparecem em configuração, sem uso de Ollama.
- Não foi migrado para Tauri nesta missão, conforme diretriz.

## 3. Mobile Driver (`mobile/`)

- Stack: React Native 0.76, React 18.3, React Navigation 7, AsyncStorage, keychain, geolocation, zustand.
- Versão canônica: **1.2.6**, `versionCode 9`, runtime `gasflow-rn076-1` (`mobile/version.json`, `mobile/src/generated/version.ts`); `npm run version:check --prefix mobile` retornou `[version] OK — 1.2.6 (9) sincronizado`.
- `mobile/src`: 91 arquivos (54 `.ts` + 37 `.tsx`); 11 telas e módulos de lógica pura/ofﬂine.
- 47 arquivos de teste em `mobile/tests` (40 `.ts` + 7 `.tsx` Jest UI).
- Fluxo: login/refresh, rota do dia, aceite/início/chegada/conclusão/falha com `idempotency_key`, comprovante, localização, fila offline persistida com isolamento por `{driverId, tenantId}`, retry exponencial e retenção de localização de 7 dias.
- Endpoints usados: `/auth/*`, `/driver/deliveries*`, `/driver/me`, `/driver/availability`, `/driver/location`, `/ai/chat`, `/api/v1/mobile/version`, `/ws?token=...`; descoberta via `/.well-known/gasflow-server.json` e pinning de `server_id`.
- Android: minSdk 24, compile/target 35/34, Hermes, new arch desligada, `arm64-v8a`; permissões de localização sem `ACCESS_BACKGROUND_LOCATION`; keystore de release fora do repo/ignorada.
- **Limitação confirmada:** o adapter nativo `tracelet` não está instalado no `package.json`; o rastreamento em segundo plano cai no fallback em primeiro plano. Homologação física no Galaxy S10 (Android 12) permanece pendente; o relatório [`M2_31_ANDROID_HOMOLOGATION_REPORT.md`](../M2_31_ANDROID_HOMOLOGATION_REPORT.md) cobre build/signin em nuvem da versão 1.2.2/vc5, não teste em dispositivo.
- Versão `1.2.6` não tem tag Git correspondente; o README ainda lista mobile em 1.2.1.

## 4. WhatsApp, Agent, Server-app e Relay

| Componente | Versão | Observações confirmadas |
|---|---:|---|
| `whatsapp/` | 1.1.7 | Node/TS, Baileys `^7.0.0-rc14`, engine wwebjs de rollback; 18+ arquivos de teste; auth por Bearer/credenciais de conta, rate limit, uploads allowlisted, dry-run por padrão (`WA_SEND_MODE=live` necessário), fila/idempotência e anti-ban; sessão/dados locais ignorados |
| `agent/` | 1.1.7 | Node/TS, polling de integrações e extração de pedidos; 4 arquivos de teste |
| `server-app/` | 0.1.0 | Electron + React read-only para administração/monitoramento do Home Server; TLS estrito, tokens em `safeStorage`; 4 testes |
| `relay/` | 0.1.0 | Python/FastAPI (não Go, apesar do README), bridge WS desktop + localização mobile, token compartilhado e token HMAC por motorista; 3 arquivos de teste |

## 5. Matriz de versões e documentação

| Fonte | Versão observada |
|---|---:|
| `frontend/package.json` | 1.2.1 |
| `desktop/package.json` | 1.2.1 |
| `mobile/version.json` + `mobile/package.json` | 1.2.6 (9) |
| `mobile_version.json` (raiz) | 1.2.6 (9), rastreado |
| `backend/app/presentation/api/mobile_version.json` | 1.2.6 (9) |
| `backend/app/core/config.py` `app_version` | 1.2.1 (fallback do endpoint mobile ainda aponta 1.2.1) |
| `whatsapp` / `agent` | 1.1.7 |
| `server-app` | 0.1.0 |

Divergências documentais confirmadas: README com badge/tabela/afirmação de lockstep em 1.2.1 e referência antiga a `versionName/versionCode` em `build.gradle` (hoje lidos de `version.json`); `CHANGELOG.md` com `1.3.0` datado de 2026-10-20 antes de `1.2.1` (2026-10-21) e sem entradas 1.2.2/1.2.6; `docs/README.md` e `mobile/README.md` desatualizados; `docs/architecture/HOME_SERVER.md` fala em Cloudflare Tunnel enquanto o Caddyfile público atual usa zrok.
