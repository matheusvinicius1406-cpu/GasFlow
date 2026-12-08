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

## Rotas principais (`App.tsx`)

| Rota | Tela |
|---|---|
| `/login`, `/cadastro` | autenticação e convite |
| `/` | dashboard |
| `/orders`, `/orders/new`, `/orders/:codigo` | pedidos |
| `/customers`, `/customers/new`, `/customers/:codigo[/edit]` | clientes |
| `/products[/new|/:codigo[/edit]]` | produtos |
| `/whatsapp`, `/whatsapp/contacts[/organizer|/renomeador]` | WhatsApp e CRM |
| `/whatsapp/lists`, `/whatsapp/customers` | listas e base de envio |
| `/whatsapp/campaigns[/new|/:id]`, `/whatsapp/automations` | campanhas e automações |
| `/deliveries`, `/drivers[/new|/:codigo/edit]` | entregas e entregadores |
| `/inventory[/:productCodigo]` | estoque |
| `/finance` (seções), `/reports` → redirect | financeiro e relatórios |
| `/segments`, `/reorder`, `/promotions` | segmentos, reposição, cupons |
| `/purchase-notes` | notas de compra |
| `/settings`, `/settings/integrations`, `/settings/ai` | configurações |
| `/automation` | workflows |
| `/admin/users`, `/admin/audit` | administração |
| `/track/:token` | rastreio público |
| `/driver/login`, `/driver` | login/home do entregador (web) |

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
