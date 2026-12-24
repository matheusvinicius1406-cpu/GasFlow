# GasFlow — Auditoria do Desktop (Electron + frontend)

Data: 2026-12-24 · Branch `main` · Checkpoint de origem `bd961f9`.

## Verificações executadas

| Verificação | Comando | Resultado |
|---|---|---|
| TypeScript frontend | `npx tsc -b` | exit 0 |
| ESLint (arquivos alterados) | `npx eslint src/features/settings/CommercialSettingsPage.tsx ... src/App.tsx src/components/layout/nav.tsx` | exit 0 |
| Build Vite | `npx vite build` | exit 0 |
| Testes frontend (settings + sidebar) | `npx vitest run src/features/settings src/components/layout/MobileSidebar.test.tsx` | 35 passed (7 arquivos) |
| Testes Electron/desktop | `cd desktop && npm test` | 200 passed, 0 failed |
| Build/typecheck desktop | `cd desktop && npm run build` | exit 0 |
| API de configurações comerciais | `pytest tests/test_commercial_settings_api.py` | 9 passed |
| Conferências/devoluções (API + testes existentes) | `pytest tests/test_stock_conference_returns.py tests/test_failed_return_inspection_flow.py` | passed |

## Tela nova — Configurações comerciais

- Rota: `/app/settings/commercial` (`frontend/src/features/settings/CommercialSettingsPage.tsx`).
- Menu: seção **Configurações → Configurações comerciais** (`nav.tsx`), guard
  `settings.write`; backend exige `require_admin` (funcionário recebe 403).
- Subseções (8): Produtos e preços, Horários, Bairros, Entrega e taxas,
  Pagamentos, Política de cancelamento, Origem de roteamento,
  Status do recebimento de pedidos.
- Usa somente APIs reais:
  - `GET /settings/commercial`
  - `PUT /settings/commercial`
  - `PUT /settings/commercial/products/{codigo}`
  - `GET /settings/commercial/history`
- Comportamentos: valores atuais carregados do backend, validação antes de
  enviar, confirmação (`window.confirm`) antes de salvar, botão Cancelar
  restaurando o valor persistido, mensagens de sucesso/erro, histórico de
  alterações auditado, P45 marcado como bloqueado sem apagar histórico.
- Pendências exibidas explicitamente: coordenadas do depósito, pedido mínimo,
  distância máxima do P13, preço débito×crédito, parcelamento misto,
  funcionários autorizados, grafia de Maracuera, destinação de reprovados.
- `ordering_enabled` apenas consultado (campo rejeitado na API de escrita; não
  é alterado automaticamente).

## Rotinas operacionais (seção 12 do prompt)

Classificação honesta: a janela Electron real **não foi aberta visualmente**
neste ambiente (sem verificação visual interativa). O que foi verificado: build
Electron, 200 testes automatizados do desktop, build frontend, testes de
componente da tela nova e testes de API. Rotinas marcadas como "UI existente +
API testada" têm tela no painel e cobertura automatizada de API, mas não foram
operadas manualmente no Electron nesta rodada.

| # | Rotina | Interface | API / teste | Situação |
|---|---|---|---|---|
| 1 | Editar preço P13 | Nova tela (Produtos e preços) | `PUT /settings/commercial/products/{codigo}` + teste | UI implementada; não vista no Electron |
| 2 | Editar preço água | Nova tela | idem | UI implementada; não vista no Electron |
| 3 | Consultar estoque | `/app/inventory` (existente) | `GET /inventory/` + testes | UI existente; não operada visualmente |
| 4 | Registrar abastecimento (admin) | `/app/inventory` (existente) | `POST /inventory/{codigo}/entries` require_admin + testes | UI existente; não operada visualmente |
| 5–7 | Conferência abertura/fechamento + divergência | `/app/inventory-control` (existente) | `tests/test_stock_conference_returns.py` | UI existente; não operada visualmente |
| 8 | Consultar histórico | Nova tela (Status) + auditoria | `GET /settings/commercial/history`, `GET /admin/audit` | Implementado |
| 9–11 | Pedidos, despacho, trânsito | `/app/orders`, `/app/dispatch` (existentes) | testes de entrega/estoque | UI existente; não operada visualmente |
| 12–14 | Retorno físico, inspeção, aprovar/rejeitar | `/app/inventory-control` (existente) | `tests/test_failed_return_inspection_flow.py`, `test_stock_conference_returns.py` | API + UI existente; não operada visualmente |
| 15 | Gerenciar permissão individual | `UsersPage` (existente) | `tests/test_rbac_individual_permissions.py` | UI existente; não operada visualmente |
| 16 | Editar configurações comerciais | Nova tela | 9 testes de API + 4 de componente | Implementado; não visto no Electron |
| 17 | Consultar pendências de configuração | Nova tela (Status) | `GET /settings/commercial` (`pending_decisions`, `ordering`) | Implementado |

## Pendências desta auditoria

1. Homologação visual/interativa no Electron (abrir janela, navegar, autenticar,
   executar as 17 rotinas) não realizada.
2. E2E integral da jornada (seção 13 do prompt) não executado nesta rodada com
   PostgreSQL descartável + Electron real; as peças têm cobertura isolada
   (estoque, RBAC, catálogo, preço, conferência, devolução/inspeção).
