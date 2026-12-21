# Arquitetura do Frontend

**Stack:** React 19, Vite 8, TypeScript 6, React Router 7, TanStack Query 5,
Tailwind CSS 4, shadcn-style UI (CVA + clsx + tailwind-merge), Leaflet,
Recharts, Zod, react-hook-form, Vitest + Testing Library.

## Estrutura

```
frontend/src/
├── App.tsx               # rotas e guards
├── main.tsx              # bootstrap
├── index.css             # design tokens (Tailwind 4 / CSS vars)
├── features/             # 21 features de domínio
├── components/           # layout, ui, map, realtime, copilot, brand
├── lib/
│   ├── api/              # clientes HTTP por domínio
│   ├── boot/             # inicialização
│   ├── hooks/            # hooks compartilhados
│   ├── status/           # máquina de estados de pedido/entrega
│   ├── theme/            # tokens
│   ├── update/           # verificador de versão do desktop
│   ├── realtime.ts       # WebSocket
│   └── utils.ts, exportPdf.ts, tracking.ts
├── types/
└── test/
```

## Features (evidência: `frontend/src/features`)

`admin, ai, auth, automation, customers, dashboard, deliveries, driver, drivers,
finance, inventory, orders, products, promotions, public-signup, purchase,
segments, settings, tracking, whatsapp`.

## Rotas principais (`App.tsx` — reorganizadas na Sprint 2.2)

| Rota | Tela |
|---|---|
| `/`, `/produtos` | site público: início e catálogo |
| `/pedir` | pedido público (LGPD, honeypot, idempotência) |
| `/acompanhar` | acompanhamento público por token ou código + telefone |
| `/atendimento` | contato público + link WhatsApp configurável |
| `/app/login` (`/login` redireciona) | login do painel interno |
| `/app` | dashboard interno (guard `ProtectedRoute`) |
| `/app/orders[/new|/:codigo]` | pedidos |
| `/app/customers[/new|/:codigo[/edit]]` | clientes |
| `/app/products[/new|/:codigo[/edit]]` | produtos |
| `/app/whatsapp`, `/app/whatsapp/contacts[/organizer|/renomeador]` | WhatsApp e CRM |
| `/app/whatsapp/lists`, `/app/whatsapp/customers` | listas e base de envio |
| `/app/whatsapp/campaigns[/new|/:id]`, `/app/whatsapp/automations` | campanhas e automações |
| `/app/whatsapp/accounts` | contas e conexão |
| `/app/deliveries`, `/app/drivers[/new|/:codigo/edit]` | entregas e entregadores |
| `/app/inventory[/:productCodigo]` | estoque |
| `/app/finance`, `/app/finance?secao=...` | Central Financeira |
| `/reports`, `/reports/heatmap` | redirect para `/app/finance` (mapa de calor via query) |
| `/app/segments`, `/app/reorder`, `/app/promotions` | segmentos, reposição, cupons |
| `/app/purchase-notes` | notas de compra |
| `/app/settings`, `/app/settings/integrations`, `/app/settings/ai` | configurações |
| `/app/automation` | workflows |
| `/app/dispatch` | Central de Despacho |
| `/admin`, `/admin/users`, `/admin/audit`, `/admin/backup` | superfície administrativa protegida |
| `/cadastro` | convite público |
| `/track/:token` | rastreio público de entrega |
| `/driver/login`, `/driver` | login/home do entregador (web) |

Prefixos internos antigos (ex.: `/orders/...`, `/finance`, `/settings/...`)
redirecionam para `/app/...` preservando path, query e hash.

Rotas administrativas são protegidas por guard de permissão (ver
[AUTH_AND_PERMISSIONS.md](AUTH_AND_PERMISSIONS.md)).

## Design system

- Tokens semânticos em `index.css` (`--color-background`, `--primary`,
  `--success`, `--warning`, `--radius-*`), consumidos pelo tema Tailwind 4.
- Componentes em `components/ui` (padrão shadcn, sem dependência de runtime).
- Tema escuro do Driver PRO espelha os mesmos tokens
  (`mobile/src/theme`).
- Identidade visual dos ícones gerada por `scripts/generate_brand_icons.py`.

**Implicação para o módulo Marketing:** a nova UI deve reutilizar esses tokens
e componentes, entrando como novas features no mesmo SPA — **não** como um
segundo aplicativo.

## Camada de dados

- `lib/api/*` encapsula chamadas; componentes não chamam `axios` direto.
- Exceção intencional: o site público usa `features/public/publicApi.ts` com
  `fetch` cru (`/api/public/*`), sem token/axios nem redirect de login em 401.
- TanStack Query para cache/invalidação; chaves por recurso.
- WebSocket em `lib/realtime.ts` para atualizações de pedidos/entregas.
- Erros de API normalizados em mensagens de UI.

## Qualidade

| Item | Evidência |
|---|---|
| Typecheck | `npm run build` roda `tsc -b` |
| Testes | Vitest (`npm test`), ~500+ testes citados em `docs/STATUS_E_PLANO.md` |
| Lint | ESLint 10 configurado |
| E2E | Playwright em `e2e/` |

## Débitos (P2/P3)

- Componentes muito grandes: `finance/sections/VisaoGeralSection.tsx` (~38 KB),
  `CampaignWizardPage.tsx` (~33 KB), `DashboardPage.tsx` (~27 KB).
- Duplicação potencial entre `features/driver` (web) e `features/drivers`
  (gestão) — nomes próximos exigem atenção.
- Sem rota dedicada de marketing (a ser criada no M2).
