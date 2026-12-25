import { createContext, useContext, useState, useEffect, useCallback, useRef, type ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { api, restoreSessionFromCookie } from '@/lib/api/client'
// Chaves de sessão vêm de `lib/api/session`: o client é mockado inteiro em
// testes, e constantes usadas por este provider não devem depender do mock.
import {
  ACCESS_TOKEN_KEY,
  PASSWORD_CHANGE_REQUIRED_EVENT,
  REFRESH_TOKEN_KEY,
  SESSION_COOKIE_MODE,
  SESSION_REFRESHED_EVENT,
  clearLegacySessionStorage,
  clearSessionTokens,
  getAccessToken,
  getDesktopBridge,
  isDesktopSecureSession,
  setAccessToken,
} from '@/lib/api/session'
import type { User } from '@/types'
import { PermissionDenied } from '@/components/ui/PermissionDenied'
import { ChangePasswordGate } from './ChangePasswordGate'

/**
 * P0 3.6: ponte Electron (window.gasflow do preload), quando roda no desktop.
 * O main process valida permissões de handlers IPC nativos consultando
 * /auth/me com o token da sessão — report login/logout/change-password.
 */
function electronSessionBridge() {
  return getDesktopBridge()
}

export interface AuthContextType {
  user: User | null
  token: string | null
  isAuthenticated: boolean
  /** Permissões efetivas do usuário (do backend — nunca hardcode no frontend). */
  permissions: string[]
  hasPermission: (permission: string) => boolean
  /** P0 (3.8): true pós-reset admin — o app fica bloqueado até a troca. */
  mustChangePassword: boolean
  login: (email: string, password: string) => Promise<void>
  /** Troca self-service; ao sucesso, desbloqueia o app sem novo login. */
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>
  logout: () => void
  isLoading: boolean
}

const AuthContext = createContext<AuthContextType | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  // Desktop seguro: token vem do main process/cofre (nunca localStorage).
  // Modo cookie: access nasce só na memória (restaurado via cookie no boot).
  // Legado web: como antes, do localStorage.
  const desktopSecure = isDesktopSecureSession()
  const [desktopReady, setDesktopReady] = useState(!desktopSecure)
  const [token, setToken] = useState<string | null>(
    desktopSecure
      ? null
      : SESSION_COOKIE_MODE
        ? getAccessToken()
        : localStorage.getItem(ACCESS_TOKEN_KEY),
  )
  const [permissions, setPermissions] = useState<string[]>([])
  const [mustChangePassword, setMustChangePassword] = useState(false)
  const [isLoading, setIsLoading] = useState(true)
  // Restore de cookie acontece UMA vez por montagem do provider. Sem isso:
  // restore ok -> setToken -> fetchMe falha -> setToken(null) -> restore de
  // novo -> loop refresh + /auth/me. A promise fica no ref (StrictMode
  // remonta o efeito e reaproveita a mesma chamada) e `consumed` marca que
  // o resultado já foi aplicado; depois disso, token null = sem sessão.
  const cookieRestoreRef = useRef<{
    promise: Promise<string | null>
    consumed: boolean
  } | null>(null)

  const fetchMe = useCallback(async () => {
    try {
      const res = await api.auth.me()
      const data = res.data
      setUser({
        id: data.id,
        email: data.email || data.username,
        name: data.display_name || data.username,
        role: data.role || 'OPERATOR',
      })
      setPermissions(Array.isArray(data.permissions) ? data.permissions : [])
      setMustChangePassword(Boolean(data.must_change_password))
      // Sessão restaurada → repassa o token ao gate IPC (no Desktop seguro o
      // main já é a fonte da sessão; não há nada em localStorage).
      if (!desktopSecure) {
        const stored = SESSION_COOKIE_MODE
          ? getAccessToken()
          : localStorage.getItem(ACCESS_TOKEN_KEY)
        if (stored) void electronSessionBridge()?.reportSessionToken?.(stored)
      }
    } catch {
      // Access e refresh inválidos — a sessão morreu de vez.
      clearSessionTokens()
      setToken(null)
      setUser(null)
      setPermissions([])
      setMustChangePassword(false)
      if (desktopSecure) void electronSessionBridge()?.desktopLogout?.()
    }
  }, [desktopSecure])

  // Desktop seguro: hidrata o token a partir do main process uma única vez.
  useEffect(() => {
    if (!desktopSecure) return
    let cancelled = false
    const bridge = electronSessionBridge()
    Promise.resolve(bridge?.getSessionToken?.())
      .then((stored) => {
        if (cancelled) return
        // Remove resíduos de versões anteriores que guardavam o token no
        // localStorage sem proteção — no Desktop seguro ele vive só no cofre.
        clearLegacySessionStorage()
        if (stored) {
          setAccessToken(stored)
          setToken(stored)
        } else {
          setIsLoading(false)
        }
        setDesktopReady(true)
      })
      .catch(() => {
        if (cancelled) return
        setIsLoading(false)
        setDesktopReady(true)
      })
    return () => {
      cancelled = true
    }
  }, [desktopSecure])

  useEffect(() => {
    if (!desktopReady) return
    if (token) {
      fetchMe().finally(() => setIsLoading(false))
    } else if (SESSION_COOKIE_MODE) {
      // Sem access em memória (reload): tenta o cookie httpOnly uma vez.
      // Falha = sem sessão, cai no login normalmente.
      if (!cookieRestoreRef.current) {
        cookieRestoreRef.current = {
          promise: restoreSessionFromCookie().catch(() => null),
          consumed: false,
        }
      }
      const restore = cookieRestoreRef.current
      if (restore.consumed) {
        // Restore já aplicado e a sessão caiu depois (fetchMe falhou ou
        // logout): não tentar de novo, senão vira loop refresh+/auth/me.
        setIsLoading(false)
        return
      }
      let cancelled = false
      restore.promise.then((access) => {
        if (cancelled) return
        restore.consumed = true
        if (access) setToken(access)
        else setIsLoading(false)
      })
      return () => {
        cancelled = true
      }
    } else {
      setIsLoading(false)
    }
  }, [token, fetchMe, desktopReady, desktopSecure])

  const login = async (email: string, password: string) => {
    let data
    try {
      const res = await api.auth.login(email, password)
      data = res.data
    } catch (err: unknown) {
      // Axios error from 401 response
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      throw new Error(msg || 'Credenciais inválidas', { cause: err })
    }

    if (!data?.success) {
      throw new Error(data?.error || 'Credenciais inválidas')
    }

    // B5: guarda o par. `data.token` (opaco) fica como fallback de backend
    // antigo — a leitura de rotas e o bridge de realtime esperam um token
    // válido em `gasflow_token` dos dois jeitos.
    const access = data.access_token || data.token
    setAccessToken(access)
    if (SESSION_COOKIE_MODE || desktopSecure) {
      // Refresh fica no cookie httpOnly / no main process; qualquer
      // refresh_token no corpo é descartado e chaves legadas são apagadas.
      clearLegacySessionStorage()
    } else {
      localStorage.setItem(ACCESS_TOKEN_KEY, access)
      if (data.refresh_token) localStorage.setItem(REFRESH_TOKEN_KEY, data.refresh_token)
    }
    setToken(access)
    setUser({
      id: data.user?.id || '',
      email: data.user?.email || email,
      name: data.user?.display_name || data.user?.username || email,
      role: (data.role as User['role']) || 'OPERATOR',
    })
    // P0 (3.8): reset admin seta a flag — o cliente bloqueia o app até a troca.
    setMustChangePassword(Boolean(data.user?.must_change_password))
    // P0 (3.6): token novo → gate IPC de permissões no main process.
    // No Desktop seguro o main já é dono da sessão e ignora reports do renderer.
    if (!desktopSecure) void electronSessionBridge()?.reportSessionToken?.(access)
    // Permissões chegam no próximo fetchMe — busca imediata para a sessão.
    try {
      const me = await api.auth.me()
      setPermissions(Array.isArray(me.data.permissions) ? me.data.permissions : [])
    } catch {
      setPermissions([])
    }
  }

  // B5: quando o access expira no meio do uso, o cliente o renova em silêncio.
  // O main process precisa do token novo para continuar autorizando IPC.
  useEffect(() => {
    const onRefreshed = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail
      const current =
        detail ||
        (SESSION_COOKIE_MODE || desktopSecure
          ? getAccessToken()
          : localStorage.getItem(ACCESS_TOKEN_KEY))
      if (current) setToken(current)
      if (current && !desktopSecure) void electronSessionBridge()?.reportSessionToken?.(current)
    }
    window.addEventListener(SESSION_REFRESHED_EVENT, onRefreshed)
    return () => window.removeEventListener(SESSION_REFRESHED_EVENT, onRefreshed)
  }, [desktopSecure])

  // P0 (3.8 reforçado): um 403 de "senha pendente" em pleno uso levanta o gate
  // — o backend passou a recusar rotas, então o usuário não pode ficar no escuro.
  useEffect(() => {
    const onRequired = () => setMustChangePassword(true)
    window.addEventListener(PASSWORD_CHANGE_REQUIRED_EVENT, onRequired)
    return () => window.removeEventListener(PASSWORD_CHANGE_REQUIRED_EVENT, onRequired)
  }, [])

  const logout = async () => {
    try {
      await api.auth.logout()
    } catch {
      // Ignore — local logout still happens
    }
    // B5: sai dos dois. Deixar o refresh para trás permitiria reabrir a sessão
    // depois do logout (a rotação aceitaria o refresh até ele expirar).
    clearSessionTokens()
    setToken(null)
    setUser(null)
    setPermissions([])
    setMustChangePassword(false)
    // P0 (3.6): invalida o cache de permissões do gate IPC. No Desktop seguro
    // o main limpa o cofre e volta ao login nativo (sem cair no site público).
    if (desktopSecure) {
      void electronSessionBridge()?.desktopLogout?.()
    } else {
      void electronSessionBridge()?.notifySessionChanged?.()
    }
  }

  // P0 (3.8): troca obrigatória — no sucesso o backend limpa a flag e o app desbloqueia.
  const changePassword = async (currentPassword: string, newPassword: string) => {
    try {
      await api.auth.changePassword(currentPassword, newPassword)
      setMustChangePassword(false)
      // P0 (3.6): senha trocada → refetch de permissões no gate IPC.
      void electronSessionBridge()?.notifySessionChanged?.()
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      throw new Error(msg || 'Não foi possível alterar a senha', { cause: err })
    }
  }

  // admin.* concede tudo (mesma semântica do backend TenantContext).
  const hasPermission = useCallback(
    (permission: string) => {
      if (permissions.includes('admin.*')) return true
      if (permissions.includes(permission)) return true
      // Wildcard por módulo: inventory.* cobre inventory.adjust.
      const resource = permission.split('.')[0]
      return permissions.includes(`${resource}.*`)
    },
    [permissions]
  )

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!token && !!user,
        permissions,
        hasPermission,
        mustChangePassword,
        login,
        changePassword,
        logout,
        isLoading,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading, mustChangePassword } = useAuth()

  if (isLoading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/app/login" replace />
  }

  // P0 (3.8): senha provisória (reset admin) — nenhuma rota do app é acessível
  // antes da troca. Sem logout, para não contornar via re-login.
  if (mustChangePassword) {
    return <ChangePasswordGate />
  }

  return <>{children}</>
}

/** Guard por permissão: sem nenhuma delas, renderiza o estado unificado
 *  "Sem permissão" (mesmo copy do 403 e da seção financeira) — em vez de
 *  mandar o usuário para o dashboard sem explicação. */
export function PermissionRoute({
  permissions,
  children,
}: {
  permissions: string[]
  children: ReactNode
}) {
  const { hasPermission, isLoading } = useAuth()

  if (isLoading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      </div>
    )
  }

  if (!permissions.some((p) => hasPermission(p))) {
    return <PermissionDenied />
  }

  return <>{children}</>
}
