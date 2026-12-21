import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from '@/features/auth/AuthProvider'
import { ToastProvider } from '@/components/ui/Toast'
import { ThemeProvider } from '@/lib/theme'
import { ACCESS_TOKEN_KEY } from '@/lib/api/session'
import { App } from '../App'

const { meMock } = vi.hoisted(() => ({ meMock: vi.fn() }))

vi.mock('@/lib/api/client', () => ({
  api: {
    auth: {
      me: meMock,
      logout: vi.fn(async () => ({ data: {} })),
    },
  },
  restoreSessionFromCookie: vi.fn(async () => null),
}))

vi.mock('@/features/auth/LoginPage', () => ({
  LoginPage: () => <div data-testid="login-page">login</div>,
}))

vi.mock('@/components/layout/DashboardLayout', async () => {
  const { Outlet, useLocation } = await import('react-router-dom')
  return {
    DashboardLayout: () => {
      const location = useLocation()
      return (
        <div
          data-testid="dashboard-layout"
          data-path={location.pathname}
          data-search={location.search}
        >
          layout
          <Outlet />
        </div>
      )
    },
  }
})

vi.mock('@/features/dashboard/DashboardPage', () => ({
  DashboardPage: () => <div>pagina-dashboard</div>,
}))

vi.mock('@/features/admin/UsersPage', () => ({
  UsersPage: () => <div>pagina-usuarios-admin</div>,
}))

vi.mock('@/features/finance/CentralFinanceiraPage', () => ({
  CentralFinanceiraPage: () => <div>pagina-financeira</div>,
}))

vi.mock('@/features/orders/OrderDetailPage', async () => {
  const { useLocation } = await import('react-router-dom')
  return {
    OrderDetailPage: () => {
      const location = useLocation()
      return (
        <div data-testid="order-detail-stub">
          {location.pathname}
          {location.search}
          {location.hash}
        </div>
      )
    },
  }
})

function renderApp(route: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[route]}>
            <AuthProvider>
              <App />
            </AuthProvider>
          </MemoryRouter>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

function authenticate(permissions: string[] = []) {
  localStorage.setItem(ACCESS_TOKEN_KEY, 'token-de-teste')
  meMock.mockResolvedValue({
    data: {
      id: 'u1',
      username: 'operador',
      display_name: 'Operador',
      role: 'OPERATOR',
      permissions,
      must_change_password: false,
    },
  })
}

beforeEach(() => {
  localStorage.clear()
  meMock.mockReset()
})

afterEach(() => {
  cleanup()
  localStorage.clear()
})

describe('App — rotas públicas e internas (Sprint 2.2)', () => {
  it('a raiz / abre o site público sem menu interno nem sessão', async () => {
    renderApp('/')

    expect(
      await screen.findByRole('heading', {
        level: 1,
        name: /Peça seu gás de forma simples/,
      }),
    ).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Navegação pública' })).toBeInTheDocument()
    expect(screen.queryByTestId('dashboard-layout')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Central de Despacho' })).not.toBeInTheDocument()
    expect(meMock).not.toHaveBeenCalled()
  })

  it('/login redireciona para /app/login', async () => {
    renderApp('/login')
    expect(await screen.findByTestId('login-page')).toBeInTheDocument()
    expect(screen.queryByTestId('dashboard-layout')).not.toBeInTheDocument()
  })

  it('/app e /admin sem sessão redirecionam para /app/login', async () => {
    const first = renderApp('/app')
    expect(await screen.findByTestId('login-page')).toBeInTheDocument()
    expect(screen.queryByTestId('dashboard-layout')).not.toBeInTheDocument()
    first.unmount()

    renderApp('/admin/users')
    expect(await screen.findByTestId('login-page')).toBeInTheDocument()
    expect(screen.queryByTestId('dashboard-layout')).not.toBeInTheDocument()
  })

  it('/app autenticado abre o dashboard interno dentro do layout', async () => {
    authenticate([])
    renderApp('/app')

    expect(await screen.findByText('pagina-dashboard')).toBeInTheDocument()
    expect(screen.getByTestId('dashboard-layout')).toHaveAttribute('data-path', '/app')
    await waitFor(() => expect(meMock).toHaveBeenCalledTimes(1))
  })

  it('/admin autenticado usa a superfície administrativa protegida por permissão', async () => {
    authenticate(['user.read'])
    renderApp('/admin/users')

    expect(await screen.findByText('pagina-usuarios-admin')).toBeInTheDocument()
    expect(screen.getByTestId('dashboard-layout')).toHaveAttribute('data-path', '/admin/users')
  })

  it('/admin com permissão ausente mostra Sem permissão em vez da página', async () => {
    authenticate([])
    renderApp('/admin/users')

    expect(
      await screen.findByRole('heading', { name: 'Sem permissão' }),
    ).toBeInTheDocument()
    expect(screen.queryByText('pagina-usuarios-admin')).not.toBeInTheDocument()
  })

  it('/admin redireciona para /admin/users quando autenticado com permissão', async () => {
    authenticate(['user.read'])
    renderApp('/admin')

    expect(await screen.findByText('pagina-usuarios-admin')).toBeInTheDocument()
    expect(screen.getByTestId('dashboard-layout')).toHaveAttribute('data-path', '/admin/users')
  })

  it('/reports/heatmap redireciona para a Central Financeira com a seção preservada', async () => {
    authenticate(['finance.read'])
    renderApp('/reports/heatmap')

    expect(await screen.findByText('pagina-financeira')).toBeInTheDocument()
    const layout = screen.getByTestId('dashboard-layout')
    expect(layout).toHaveAttribute('data-path', '/app/finance')
    expect(layout).toHaveAttribute('data-search', '?secao=mapa-de-calor')
  })

  it('URL interna antiga com query/hash redireciona para /app preservando o restante', async () => {
    authenticate([])
    renderApp('/orders/ORD-1?status=PENDING#topo')

    expect(await screen.findByTestId('order-detail-stub')).toHaveTextContent(
      '/app/orders/ORD-1?status=PENDING#topo',
    )
  })
})
