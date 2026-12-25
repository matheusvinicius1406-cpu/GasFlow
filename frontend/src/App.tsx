import { Component, Suspense, lazy, type ComponentType, type ReactElement, type ReactNode } from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { DashboardLayout } from '@/components/layout/DashboardLayout'
import { UpdateScreen } from '@/components/UpdateScreen'
import { UpdateNotifier } from '@/components/UpdateNotifier'
import { LoginPage } from '@/features/auth/LoginPage'
import { PermissionRoute, ProtectedRoute } from '@/features/auth/AuthProvider'
import { LegacyAppRedirect } from '@/features/public/LegacyAppRedirect'

/**
 * Code-splitting por rota (Onda 1, frente C).
 *
 * Antes: ~40 páginas importadas estaticamente aqui (barrels de feature),
 * então o chunk inicial do painel carregava WhatsApp inteiro (11 páginas),
 * Central Financeira (+ Recharts), Dispatch, Driver (+ mapas), Admin etc.
 * mesmo para quem só abre o login/dashboard.
 *
 * Agora: cada página de rota é `React.lazy` com import DIRETO do arquivo
 * (não do barrel `index.ts`, que puxaria as páginas irmãs). O Vite/Rollup
 * emite um chunk por página; dependências pesadas usadas só numa rota
 * (ex.: Recharts na Central Financeira) saem do chunk inicial.
 * Eager de propósito: LoginPage (primeira tela), guards, DashboardLayout
 * e os componentes de auto-update do Electron.
 *
 * Sem biblioteca nova: só `React.lazy`/`Suspense` + dynamic import do Vite.
 * O fallback usa o mesmo spinner dos guards; o Suspense fica DENTRO do
 * elemento da rota, então o DashboardLayout (sidebar/header) não some
 * durante o carregamento do chunk — sem regressão visual de layout.
 */
function lazyPage<K extends string>(
  loader: () => Promise<Record<K, ComponentType>>,
  name: K,
) {
  return lazy(async () => ({ default: (await loader())[name] }))
}

const routeFallback = (
  <div className="flex min-h-[60vh] items-center justify-center">
    <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
  </div>
)

const CHUNK_RELOAD_KEY = 'gf-chunk-reload'

/**
 * Error boundary por rota: chunk velho após deploy novo (o HTML em cache
 * pede um chunk que não existe mais) não pode virar tela branca.
 * Primeiro erro na sessão: reload único automático (busca HTML/chunks
 * novos). Se já houve esse reload, mostra botão manual em vez de entrar
 * em loop de reload — a flag em sessionStorage é o anti-loop.
 */
class RouteErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  componentDidCatch() {
    try {
      if (!sessionStorage.getItem(CHUNK_RELOAD_KEY)) {
        sessionStorage.setItem(CHUNK_RELOAD_KEY, '1')
        window.location.reload()
      }
    } catch {
      // sessionStorage indisponível: sem reload automático, fica o botão.
    }
  }

  private handleReload = () => {
    try {
      sessionStorage.removeItem(CHUNK_RELOAD_KEY)
    } catch {
      // idem: recarregar manualmente continua possível.
    }
    window.location.reload()
  }

  render() {
    if (!this.state.hasError) return this.props.children
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4">
        <p className="text-sm text-muted-foreground">
          Não foi possível carregar esta página.
        </p>
        <button
          type="button"
          onClick={this.handleReload}
          className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
        >
          Recarregar
        </button>
      </div>
    )
  }
}

function RouteShell({ Page }: { Page: ComponentType }): ReactElement {
  // key por pathname: sem isso o estado de erro de uma rota vazaria para a
  // próxima ao navegar pela sidebar (mesma posição na árvore).
  const { pathname } = useLocation()
  return (
    <RouteErrorBoundary key={pathname}>
      <Suspense fallback={routeFallback}>{<Page />}</Suspense>
    </RouteErrorBoundary>
  )
}

function route(Page: ComponentType): ReactElement {
  return <RouteShell Page={Page} />
}

const DashboardPage = lazyPage(() => import('@/features/dashboard/DashboardPage'), 'DashboardPage')
const OrdersPage = lazyPage(() => import('@/features/orders/OrdersPage'), 'OrdersPage')
const OrderDetailPage = lazyPage(() => import('@/features/orders/OrderDetailPage'), 'OrderDetailPage')
const OrderFormPage = lazyPage(() => import('@/features/orders/OrderFormPage'), 'OrderFormPage')
const CustomersPage = lazyPage(() => import('@/features/customers/CustomersPage'), 'CustomersPage')
const CustomerDetailPage = lazyPage(() => import('@/features/customers/CustomerDetailPage'), 'CustomerDetailPage')
const CustomerFormPage = lazyPage(() => import('@/features/customers/CustomerFormPage'), 'CustomerFormPage')
const ContactsCrmPage = lazyPage(() => import('@/features/whatsapp/ContactsCrmPage'), 'ContactsCrmPage')
const ContactsOrganizerPage = lazyPage(() => import('@/features/whatsapp/ContactsOrganizerPage'), 'ContactsOrganizerPage')
const ContactsRenamerPage = lazyPage(() => import('@/features/whatsapp/ContactsRenamerPage'), 'ContactsRenamerPage')
const ListsPage = lazyPage(() => import('@/features/whatsapp/ListsPage'), 'ListsPage')
const WhatsAppCustomersPage = lazyPage(() => import('@/features/whatsapp/WhatsAppCustomersPage'), 'WhatsAppCustomersPage')
const CampaignWizardPage = lazyPage(() => import('@/features/whatsapp/CampaignWizardPage'), 'CampaignWizardPage')
const CampaignResultsPage = lazyPage(() => import('@/features/whatsapp/CampaignResultsPage'), 'CampaignResultsPage')
const CampaignHistoryPage = lazyPage(() => import('@/features/whatsapp/CampaignHistoryPage'), 'CampaignHistoryPage')
const AutomationsPage = lazyPage(() => import('@/features/whatsapp/AutomationsPage'), 'AutomationsPage')
const WhatsAppAccountsPage = lazyPage(() => import('@/features/whatsapp/WhatsAppPage'), 'WhatsAppAccountsPage')
const WhatsAppModulePage = lazyPage(() => import('@/features/whatsapp/WhatsAppPage'), 'WhatsAppModulePage')
const DeliveriesPage = lazyPage(() => import('@/features/deliveries/DeliveriesPage'), 'DeliveriesPage')
const DispatchPage = lazyPage(() => import('@/features/dispatch/DispatchPage'), 'DispatchPage')
const DriversPage = lazyPage(() => import('@/features/drivers/DriversPage'), 'DriversPage')
const DriverFormPage = lazyPage(() => import('@/features/drivers/DriverFormPage'), 'DriverFormPage')
const ProductsPage = lazyPage(() => import('@/features/products/ProductsPage'), 'ProductsPage')
const ProductDetailPage = lazyPage(() => import('@/features/products/ProductDetailPage'), 'ProductDetailPage')
const ProductFormPage = lazyPage(() => import('@/features/products/ProductFormPage'), 'ProductFormPage')
const InventoryPage = lazyPage(() => import('@/features/inventory/InventoryPage'), 'InventoryPage')
const InventoryDetailPage = lazyPage(() => import('@/features/inventory/InventoryDetailPage'), 'InventoryDetailPage')
const StockControlPage = lazyPage(() => import('@/features/inventory/StockControlPage'), 'StockControlPage')
const CentralFinanceiraPage = lazyPage(() => import('@/features/finance/CentralFinanceiraPage'), 'CentralFinanceiraPage')
const SettingsPage = lazyPage(() => import('@/features/settings/SettingsPage'), 'SettingsPage')
const AISettingsPage = lazyPage(() => import('@/features/settings/AISettings'), 'AISettingsPage')
const IntegrationsPage = lazyPage(() => import('@/features/settings/IntegrationsPage'), 'IntegrationsPage')
const SiteIntegrationPage = lazyPage(
  () => import('@/features/settings/SiteIntegrationPage'),
  'SiteIntegrationPage',
)
const SiteSalesPage = lazyPage(() => import('@/features/site/SiteSalesPage'), 'SiteSalesPage')
const CommercialSettingsPage = lazyPage(
  () => import('@/features/settings/CommercialSettingsPage'),
  'CommercialSettingsPage',
)
const WorkflowsPage = lazyPage(() => import('@/features/automation/WorkflowsPage'), 'WorkflowsPage')
const CouponsPage = lazyPage(() => import('@/features/promotions/CouponsPage'), 'CouponsPage')
const PurchaseNotesPage = lazyPage(() => import('@/features/purchase/PurchaseNotesPage'), 'PurchaseNotesPage')
const SegmentsPage = lazyPage(() => import('@/features/segments/SegmentsPage'), 'SegmentsPage')
const ReorderPage = lazyPage(() => import('@/features/segments/ReorderPage'), 'ReorderPage')
const InviteSignupPage = lazyPage(() => import('@/features/public-signup/InviteSignupPage'), 'InviteSignupPage')
const DriverLoginPage = lazyPage(() => import('@/features/driver/DriverLoginPage'), 'DriverLoginPage')
const DriverHomePage = lazyPage(() => import('@/features/driver/DriverHomePage'), 'DriverHomePage')
const UsersPage = lazyPage(() => import('@/features/admin/UsersPage'), 'UsersPage')
const AuditPage = lazyPage(() => import('@/features/admin/AuditPage'), 'AuditPage')
const BackupPage = lazyPage(() => import('@/features/admin/BackupPage'), 'BackupPage')
const PublicTracking = lazyPage(() => import('@/features/tracking/PublicTracking'), 'PublicTracking')
const PublicHomePage = lazyPage(() => import('@/features/public/PublicHomePage'), 'PublicHomePage')
const PublicCatalogPage = lazyPage(() => import('@/features/public/PublicCatalogPage'), 'PublicCatalogPage')
const PublicOrderPage = lazyPage(() => import('@/features/public/PublicOrderPage'), 'PublicOrderPage')
const PublicTrackPage = lazyPage(() => import('@/features/public/PublicTrackPage'), 'PublicTrackPage')
const PublicContactPage = lazyPage(() => import('@/features/public/PublicContactPage'), 'PublicContactPage')
const PublicLayout = lazy(async () => ({
  default: (await import('@/features/public/PublicLayout')).PublicLayout,
}))

const LEGACY_APP_PREFIXES = [
  'orders',
  'customers',
  'products',
  'whatsapp',
  'dispatch',
  'deliveries',
  'drivers',
  'inventory',
  'finance',
  'segments',
  'reorder',
  'promotions',
  'purchase-notes',
  'settings',
  'automation',
] as const

export function App() {
  return (
    <>
      <Routes>
      {/* Site institucional público (Sprint 2.2): sem menu/sessão interna. */}
      <Route element={<Suspense fallback={routeFallback}><PublicLayout /></Suspense>}>
        <Route path="/" element={route(PublicHomePage)} />
        <Route path="/produtos" element={route(PublicCatalogPage)} />
        <Route path="/pedir" element={route(PublicOrderPage)} />
        <Route path="/acompanhar" element={route(PublicTrackPage)} />
        <Route path="/atendimento" element={route(PublicContactPage)} />
      </Route>

      {/* Login do painel interno sob /app/login; /login mantém compatibilidade. */}
      <Route path="/app/login" element={<LoginPage />} />
      <Route path="/login" element={<Navigate to="/app/login" replace />} />
      {/* F10.2: página pública de auto-cadastro por convite (hospedada na Vercel; token GF-INV- via query) */}
      <Route path="/cadastro" element={route(InviteSignupPage)} />
      <Route path="/driver/login" element={route(DriverLoginPage)} />
      <Route path="/driver" element={route(DriverHomePage)} />
      {/* Fase 7.2: link público de rastreio — sem login e sem menu */}
      <Route path="/track/:token" element={route(PublicTracking)} />
      <Route
        path="/app"
        element={
          <ProtectedRoute>
            <DashboardLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={route(DashboardPage)} />

        {/* Orders */}
        <Route path="orders" element={route(OrdersPage)} />
        <Route path="orders/new" element={route(OrderFormPage)} />
        <Route path="orders/:codigo" element={route(OrderDetailPage)} />

        {/* Customers */}
        <Route path="customers" element={route(CustomersPage)} />
        <Route path="customers/new" element={route(CustomerFormPage)} />
        <Route path="customers/:codigo" element={route(CustomerDetailPage)} />
        <Route path="customers/:codigo/edit" element={route(CustomerFormPage)} />

        {/* Products */}
        <Route path="products" element={route(ProductsPage)} />
        <Route path="products/new" element={route(ProductFormPage)} />
        <Route path="products/:codigo" element={route(ProductDetailPage)} />
        <Route path="products/:codigo/edit" element={route(ProductFormPage)} />

        {/* WhatsApp — módulo único (reorg F2): conversas na home, contatos/campanhas/automações como sub-rotas.
            WhatsApp Web vira seção de Contas & Conexão (reorg F3), sem rota própria. */}
        <Route path="whatsapp" element={route(WhatsAppModulePage)} />
        <Route path="whatsapp/contacts" element={route(ContactsCrmPage)} />
        <Route path="whatsapp/contacts/organizer" element={route(ContactsOrganizerPage)} />
        {/* Renomeador .vcf (Fase 2 §9): prévia paginada + job + triagem + export. */}
        <Route path="whatsapp/contacts/renomeador" element={route(ContactsRenamerPage)} />
        {/* Listas de disparo: membros (contatos), sync CRM e seed de teste.
            Não confundir com os segmentos comerciais em /app/segments (features/segments). */}
        <Route path="whatsapp/lists" element={route(ListsPage)} />
        {/* Base WhatsApp: status de marketing, opt-in/out e promote para contato. */}
        <Route path="whatsapp/customers" element={route(WhatsAppCustomersPage)} />
        <Route path="whatsapp/campaigns" element={route(CampaignHistoryPage)} />
        <Route path="whatsapp/campaigns/new" element={route(CampaignWizardPage)} />
        <Route path="whatsapp/campaigns/:id" element={route(CampaignResultsPage)} />
        <Route path="whatsapp/automations" element={route(AutomationsPage)} />
        <Route
          path="whatsapp/accounts"
          element={
            <PermissionRoute permissions={['whatsapp.read']}>
              {route(WhatsAppAccountsPage)}
            </PermissionRoute>
          }
        />
        <Route path="dispatch" element={route(DispatchPage)} />
        <Route path="deliveries" element={route(DeliveriesPage)} />
        <Route path="drivers" element={route(DriversPage)} />
        <Route path="drivers/new" element={route(DriverFormPage)} />
        <Route path="drivers/:codigo/edit" element={route(DriverFormPage)} />
        <Route path="inventory" element={route(InventoryPage)} />
        <Route path="inventory/:productCodigo" element={route(InventoryDetailPage)} />
        <Route path="inventory-control" element={route(StockControlPage)} />
        {/* Central Financeira — rota final /app/finance (P11), com guard finance.read. */}
        <Route
          path="finance"
          element={
            <PermissionRoute permissions={['finance.read']}>
              {route(CentralFinanceiraPage)}
            </PermissionRoute>
          }
        />
        {/* URLs antigas viram redirect: relatórios e mapa de calor agora vivem na Central. */}
        <Route path="reports" element={<Navigate to="/app/finance" replace />} />
        <Route path="reports/heatmap" element={<Navigate to="/app/finance?secao=mapa-de-calor" replace />} />
        <Route path="segments" element={route(SegmentsPage)} />
        <Route path="reorder" element={route(ReorderPage)} />
        <Route path="promotions" element={route(CouponsPage)} />

        {/* Notas de compra (Item 2) — guard por permissão efetiva do backend */}
        <Route
          path="purchase-notes"
          element={
            <PermissionRoute permissions={['purchase.read']}>
              {route(PurchaseNotesPage)}
            </PermissionRoute>
          }
        />
        <Route path="settings" element={route(SettingsPage)} />

        {/* Configurações comerciais — somente administrador (guard settings.write + backend require_admin) */}
        <Route
          path="settings/commercial"
          element={
            <PermissionRoute permissions={['settings.write']}>
              {route(CommercialSettingsPage)}
            </PermissionRoute>
          }
        />

        {/* Integrações (revendas) — guard integration.read do backend */}
        <Route
          path="settings/integrations"
          element={
            <PermissionRoute permissions={['integration.read']}>
              {route(IntegrationsPage)}
            </PermissionRoute>
          }
        />

        {/* Integração técnica do Site GasFlow — backend exige admin */}
        <Route
          path="settings/integrations/site"
          element={
            <PermissionRoute permissions={['settings.write']}>
              {route(SiteIntegrationPage)}
            </PermissionRoute>
          }
        />

        {/* Módulo operacional Site e Vendas Online — backend exige admin */}
        <Route
          path="site"
          element={
            <PermissionRoute permissions={['settings.write']}>
              {route(SiteSalesPage)}
            </PermissionRoute>
          }
        />

        {/*
          Automações (workflows internos e aprovações).
          É o motor `/automation/*`, separado das regras de WhatsApp
          (`/app/whatsapp/automations`, item do menu do WhatsApp). Sem guard porque
          o backend também não exige permissão nesses endpoints.
        */}
        <Route path="automation" element={route(WorkflowsPage)} />

        {/* Inteligência — config da IA (Item 3) — guard ai.configure */}
        <Route
          path="settings/ai"
          element={
            <PermissionRoute permissions={['ai.configure']}>
              {route(AISettingsPage)}
            </PermissionRoute>
          }
        />
      </Route>

      {/* Superfície administrativa protegida (/admin) — guard por permissão efetiva do backend */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute>
            <DashboardLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="/admin/users" replace />} />
        <Route
          path="users"
          element={
            <PermissionRoute permissions={['user.read']}>
              {route(UsersPage)}
            </PermissionRoute>
          }
        />
        <Route
          path="audit"
          element={
            <PermissionRoute permissions={['audit.view']}>
              {route(AuditPage)}
            </PermissionRoute>
          }
        />
        {/* Backup e proteção de dados — mesma superfície admin.* do backend */}
        <Route
          path="backup"
          element={
            <PermissionRoute permissions={['admin.*']}>
              {route(BackupPage)}
            </PermissionRoute>
          }
        />
      </Route>

      {/* Compatibilidade: URLs internas antigas → /app/... (preserva path, query e hash). */}
      <Route path="/reports" element={<Navigate to="/app/finance" replace />} />
      <Route path="/reports/heatmap" element={<Navigate to="/app/finance?secao=mapa-de-calor" replace />} />
      {LEGACY_APP_PREFIXES.map((prefix) => (
        <Route key={prefix} path={`/${prefix}/*`} element={<LegacyAppRedirect />} />
      ))}
      </Routes>

      {/*
        Auto-update (Electron) na raiz de propósito: vale em qualquer rota,
        inclusive /app/login e /driver, onde o DashboardLayout não existe.
        `UpdateScreen` = progresso + reiniciar; `UpdateNotifier` = verificando/erro.
      */}
      <UpdateScreen />
      <UpdateNotifier />
    </>
  )
}
