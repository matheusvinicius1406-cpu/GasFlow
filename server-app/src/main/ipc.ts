import { ipcMain } from 'electron'
import { loadConfig, saveConfig } from './config'
import {
  adminCredentialStatus,
  loginAdmin,
  logoutAdmin,
  probeDiagnostics,
  probeOverview,
  probeStatus,
} from './probe'

/**
 * Allowlist explícita de canais. Nada de `invoke` genérico: cada canal tem
 * assinatura fixa, validação de entrada e resposta serializável.
 */
export const IPC_CHANNELS = [
  'server:status',
  'server:overview',
  'server:diagnostics',
  'server:config:get',
  'server:config:set',
  'server:auth:status',
  'server:auth:login',
  'server:auth:logout',
] as const

export type IpcChannel = (typeof IPC_CHANNELS)[number]

const MAX_USERNAME = 200
const MAX_PASSWORD = 500

/** Valida o payload de login sem jamais registrar os valores recebidos. */
function parseCredentials(
  payload: unknown,
): { username: string; password: string } | null {
  if (typeof payload !== 'object' || payload === null) return null
  const candidate = payload as Record<string, unknown>
  const username = candidate.username
  const password = candidate.password
  if (typeof username !== 'string' || typeof password !== 'string') return null

  const trimmed = username.trim()
  if (trimmed.length === 0 || trimmed.length > MAX_USERNAME) return null
  if (password.length === 0 || password.length > MAX_PASSWORD) return null

  return { username: trimmed, password }
}

export function registerIpcHandlers(): void {
  ipcMain.handle('server:status', async () => probeStatus())

  ipcMain.handle('server:overview', async () => probeOverview())

  // Diagnóstico somente leitura: /health + /ready, sem entrada do renderer.
  ipcMain.handle('server:diagnostics', async () => probeDiagnostics())

  ipcMain.handle('server:config:get', async () => loadConfig())

  ipcMain.handle('server:config:set', async (_event, payload: unknown) => {
    const config = saveConfig(payload)
    return { ok: true as const, config }
  })

  // Estado da credencial: apenas booleanos e a origem. Nunca o token.
  ipcMain.handle('server:auth:status', async () => adminCredentialStatus())

  ipcMain.handle('server:auth:login', async (_event, payload: unknown) => {
    const credentials = parseCredentials(payload)
    if (!credentials) {
      return {
        ok: false as const,
        status: null,
        error: 'Informe usuário e senha válidos.',
        credential: adminCredentialStatus(),
      }
    }
    return loginAdmin(credentials.username, credentials.password)
  })

  ipcMain.handle('server:auth:logout', async () => logoutAdmin())
}
