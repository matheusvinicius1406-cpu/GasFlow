/**
 * Fluxo de sessão segura do Desktop (Onda 3): o token vive no main/cofre,
 * nunca no localStorage; logout devolve para o login nativo via IPC.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider, ProtectedRoute, useAuth } from './AuthProvider'
import { getAccessToken } from '@/lib/api/session'

const { mockMe, mockLogoutApi } = vi.hoisted(() => ({
  mockMe: vi.fn<() => Promise<{ data: unknown }>>(),
  mockLogoutApi: vi.fn<() => Promise<{ data: unknown }>>(),
}))

vi.mock('@/lib/api/client', () => ({
  restoreSessionFromCookie: vi.fn(),
  api: {
    auth: {
      login: vi.fn(),
      logout: mockLogoutApi,
      me: mockMe,
      changePassword: vi.fn(),
    },
  },
}))

const ME = {
  id: 'u1',
  username: 'admin',
  email: 'admin@gasflow.local',
  display_name: 'Admin',
  role: 'ADMIN',
  permissions: ['admin.*'],
  must_change_password: false,
}

interface BridgeMock {
  desktopSession: boolean
  getSessionToken: ReturnType<typeof vi.fn>
  desktopRefreshSession: ReturnType<typeof vi.fn>
  desktopLogout: ReturnType<typeof vi.fn>
  reportSessionToken: ReturnType<typeof vi.fn>
}

function installDesktopBridge(stored: string | null): BridgeMock {
  const bridge: BridgeMock = {
    desktopSession: true,
    getSessionToken: vi.fn().mockResolvedValue(stored),
    desktopRefreshSession: vi.fn().mockResolvedValue({ ok: true, token: 'tok-renovado' }),
    desktopLogout: vi.fn().mockResolvedValue({ ok: true }),
    reportSessionToken: vi.fn().mockResolvedValue({ ok: true }),
  }
  ;(window as unknown as { gasflow?: unknown }).gasflow = bridge
  return bridge
}

function SessionProbe() {
  const auth = useAuth()
  return (
    <div>
      <span data-testid="user">{auth.user?.email ?? 'anon'}</span>
      <button type="button" onClick={() => void auth.logout()}>
        sair
      </button>
    </div>
  )
}

function renderApp() {
  return render(
    <MemoryRouter initialEntries={['/app']}>
      <AuthProvider>
        <Routes>
          <Route
            path="/app"
            element={
              <ProtectedRoute>
                <SessionProbe />
              </ProtectedRoute>
            }
          />
          <Route path="/app/login" element={<div>LOGIN</div>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('Desktop sessão segura (Onda 3)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    delete (window as unknown as { gasflow?: unknown }).gasflow
    mockMe.mockResolvedValue({ data: ME })
    mockLogoutApi.mockResolvedValue({ data: { success: true } })
  })

  it('hidrata o token do main/cofre, limpa resíduos do localStorage e autentica', async () => {
    localStorage.setItem('gasflow_token', 'residuo-legado')
    localStorage.setItem('gasflow_refresh', 'residuo-refresh')
    const bridge = installDesktopBridge('tok-main')
    renderApp()

    expect(await screen.findByTestId('user')).toHaveTextContent('admin@gasflow.local')
    expect(bridge.getSessionToken).toHaveBeenCalledTimes(1)
    expect(getAccessToken()).toBe('tok-main')
    expect(mockMe).toHaveBeenCalled()
    expect(localStorage.getItem('gasflow_token')).toBeNull()
    expect(localStorage.getItem('gasflow_refresh')).toBeNull()
    expect(bridge.reportSessionToken).not.toHaveBeenCalled()
  })

  it('sem token no main mantém o usuário fora do app sem cair em storage inseguro', async () => {
    localStorage.setItem('gasflow_token', 'residuo-legado')
    installDesktopBridge(null)
    renderApp()

    expect(await screen.findByText('LOGIN')).toBeInTheDocument()
    expect(mockMe).not.toHaveBeenCalled()
    expect(localStorage.getItem('gasflow_token')).toBeNull()
  })

  it('logout limpa a sessão e chama desktopLogout (main volta ao login nativo)', async () => {
    const bridge = installDesktopBridge('tok-main')
    renderApp()
    await screen.findByTestId('user')

    fireEvent.click(screen.getByRole('button', { name: 'sair' }))

    await waitFor(() => {
      expect(mockLogoutApi).toHaveBeenCalledTimes(1)
      expect(bridge.desktopLogout).toHaveBeenCalledTimes(1)
    })
    expect(getAccessToken()).toBeNull()
    expect(bridge.reportSessionToken).not.toHaveBeenCalled()
  })
})
