import { Routes, Route, Navigate } from 'react-router-dom'
import { DashboardLayout } from '@/components/layout/DashboardLayout'
import { UpdateScreen } from '@/components/UpdateScreen'
import { UpdateNotifier } from '@/components/UpdateNotifier'
import { ProtectedRoute } from '@/features/auth'
import { DashboardPage } from '@/features/dashboard'
import { OrdersPage, OrderDetailPage, OrderFormPage } from '@/features/orders'
import { CustomersPage, CustomerDetailPage, CustomerFormPage } from '@/features/customers'
import {
  ContactsCrmPage,
  ContactsOrganizerPage,
  ContactsRenamerPage,
  ListsPage,
  WhatsAppCustomersPage,
  CampaignWizardPage,
  CampaignResultsPage,
  CampaignHistoryPage,
  AutomationsPage,
  WhatsAppAccountsPage,
  WhatsAppModulePage,
} from '@/features/whatsapp'
import { DeliveriesPage } from '@/features/deliveries'
import { DispatchPage } from '@/features/dispatch'
import { DriversPage, DriverFormPage } from '@/features/drivers'
import { ProductsPage, ProductDetailPage, ProductFormPage } from '@/features/products'
import { InventoryPage, InventoryDetailPage } from '@/features/inventory'
import { CentralFinanceiraPage } from '@/features/finance'
import { SettingsPage, AISettingsPage, IntegrationsPage } from '@/features/settings'
import { WorkflowsPage } from '@/features/automation'
import { CouponsPage } from '@/features/promotions'
import { PurchaseNotesPage } from '@/features/purchase'
import { SegmentsPage, ReorderPage } from '@/features/segments'
import { LoginPage, PermissionRoute } from '@/features/auth'
import { InviteSignupPage } from '@/features/public-signup'
import { DriverLoginPage, DriverHomePage } from '@/features/driver'
import { UsersPage, AuditPage, BackupPage } from '@/features/admin'
import { PublicTracking } from '@/features/tracking'

export function App() {
  return (
    <>
      <Routes>
      <Route path="/login" element={<LoginPage />} />
      {/* F10.2: página pública de auto-cadastro por convite (hospedada na Vercel; token GF-INV- via query) */}
      <Route path="/cadastro" element={<InviteSignupPage />} />
      <Route path="/driver/login" element={<DriverLoginPage />} />
      <Route path="/driver" element={<DriverHomePage />} />
      {/* Fase 7.2: link público de rastreio — sem login e sem menu */}
      <Route path="/track/:token" element={<PublicTracking />} />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <DashboardLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<DashboardPage />} />

        {/* Orders */}
        <Route path="orders" element={<OrdersPage />} />
        <Route path="orders/new" element={<OrderFormPage />} />
        <Route path="orders/:codigo" element={<OrderDetailPage />} />

        {/* Customers */}
        <Route path="customers" element={<CustomersPage />} />
        <Route path="customers/new" element={<CustomerFormPage />} />
        <Route path="customers/:codigo" element={<CustomerDetailPage />} />
        <Route path="customers/:codigo/edit" element={<CustomerFormPage />} />

        {/* Products */}
        <Route path="products" element={<ProductsPage />} />
        <Route path="products/new" element={<ProductFormPage />} />
        <Route path="products/:codigo" element={<ProductDetailPage />} />
        <Route path="products/:codigo/edit" element={<ProductFormPage />} />

        {/* WhatsApp — módulo único (reorg F2): conversas na home, contatos/campanhas/automações como sub-rotas.
            WhatsApp Web vira seção de Contas & Conexão (reorg F3), sem rota própria. */}
        <Route path="whatsapp" element={<WhatsAppModulePage />} />
        <Route path="whatsapp/contacts" element={<ContactsCrmPage />} />
        <Route path="whatsapp/contacts/organizer" element={<ContactsOrganizerPage />} />
        {/* Renomeador .vcf (Fase 2 §9): prévia paginada + job + triagem + export. */}
        <Route path="whatsapp/contacts/renomeador" element={<ContactsRenamerPage />} />
        {/* Listas de disparo: membros (contatos), sync CRM e seed de teste.
            Não confundir com os segmentos comerciais em /segments (features/segments). */}
        <Route path="whatsapp/lists" element={<ListsPage />} />
        {/* Base WhatsApp: status de marketing, opt-in/out e promote para contato. */}
        <Route path="whatsapp/customers" element={<WhatsAppCustomersPage />} />
        <Route path="whatsapp/campaigns" element={<CampaignHistoryPage />} />
        <Route path="whatsapp/campaigns/new" element={<CampaignWizardPage />} />
        <Route path="whatsapp/campaigns/:id" element={<CampaignResultsPage />} />
        <Route path="whatsapp/automations" element={<AutomationsPage />} />
        <Route
          path="whatsapp/accounts"
          element={
            <PermissionRoute permissions={['whatsapp.read']}>
              <WhatsAppAccountsPage />
            </PermissionRoute>
          }
        />
        <Route path="dispatch" element={<DispatchPage />} />
        <Route path="deliveries" element={<DeliveriesPage />} />
        <Route path="drivers" element={<DriversPage />} />
        <Route path="drivers/new" element={<DriverFormPage />} />
        <Route path="drivers/:codigo/edit" element={<DriverFormPage />} />
        <Route path="inventory" element={<InventoryPage />} />
        <Route path="inventory/:productCodigo" element={<InventoryDetailPage />} />
        {/* Central Financeira — rota final /finance (P11), com guard finance.read. */}
        <Route
          path="finance"
          element={
            <PermissionRoute permissions={['finance.read']}>
              <CentralFinanceiraPage />
            </PermissionRoute>
          }
        />
        {/* URLs antigas viram redirect: relatórios e mapa de calor agora vivem na Central. */}
        <Route path="reports" element={<Navigate to="/finance" replace />} />
        <Route path="reports/heatmap" element={<Navigate to="/finance?secao=mapa-de-calor" replace />} />
        <Route path="segments" element={<SegmentsPage />} />
        <Route path="reorder" element={<ReorderPage />} />
        <Route path="promotions" element={<CouponsPage />} />

        {/* Notas de compra (Item 2) — guard por permissão efetiva do backend */}
        <Route
          path="purchase-notes"
          element={
            <PermissionRoute permissions={['purchase.read']}>
              <PurchaseNotesPage />
            </PermissionRoute>
          }
        />
        <Route path="settings" element={<SettingsPage />} />

        {/* Integrações (revendas) — guard integration.read do backend */}
        <Route
          path="settings/integrations"
          element={
            <PermissionRoute permissions={['integration.read']}>
              <IntegrationsPage />
            </PermissionRoute>
          }
        />

        {/*
          Automações (workflows internos e aprovações).
          É o motor `/automation/*`, separado das regras de WhatsApp
          (`/whatsapp/automations`, item do menu do WhatsApp). Sem guard porque
          o backend também não exige permissão nesses endpoints.
        */}
        <Route path="automation" element={<WorkflowsPage />} />

        {/* Inteligência — config da IA (Item 3) — guard ai.configure */}
        <Route
          path="settings/ai"
          element={
            <PermissionRoute permissions={['ai.configure']}>
              <AISettingsPage />
            </PermissionRoute>
          }
        />

        {/* Admin (P0) — guard por permissão efetiva do backend */}
        <Route
          path="admin/users"
          element={
            <PermissionRoute permissions={['user.read']}>
              <UsersPage />
            </PermissionRoute>
          }
        />
        <Route
          path="admin/audit"
          element={
            <PermissionRoute permissions={['audit.view']}>
              <AuditPage />
            </PermissionRoute>
          }
        />
        {/* Backup e proteção de dados — mesma superfície admin.* do backend */}
        <Route
          path="admin/backup"
          element={
            <PermissionRoute permissions={['admin.*']}>
              <BackupPage />
            </PermissionRoute>
          }
        />
        </Route>
      </Routes>

      {/*
        Auto-update (Electron) na raiz de propósito: vale em qualquer rota,
        inclusive /login e /driver, onde o DashboardLayout não existe.
        `UpdateScreen` = progresso + reiniciar; `UpdateNotifier` = verificando/erro.
      */}
      <UpdateScreen />
      <UpdateNotifier />
    </>
  )
}
