import path from 'node:path'
import { app, ipcMain } from 'electron'
import { LocalAuditLog, type AuditOutcome } from './audit-log'
import { loadConfig, saveConfig } from './config'
import { MutationGuard, withTimeout } from './mutation-guard'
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
  'server:audit:list',
] as const

export type IpcChannel = (typeof IPC_CHANNELS)[number]

const MAX_USERNAME = 200
const MAX_PASSWORD = 500
const CONFIG_COOLDOWN_MS = 1500
const AUTH_COOLDOWN_MS = 1000
const IPC_READ_TIMEOUT_MS = 40_000
const IPC_DIAGNOSTICS_TIMEOUT_MS = 20_000
const IPC_CONFIG_TIMEOUT_MS = 3000
const IPC_AUTH_TIMEOUT_MS = 30_000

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

function parseAuditLimit(payload: unknown): number {
  if (typeof payload === 'number' && Number.isFinite(payload)) return Math.trunc(payload)
  if (typeof payload === 'object' && payload !== null) {
    const limit = (payload as Record<string, unknown>).limit
    if (typeof limit === 'number' && Number.isFinite(limit)) return Math.trunc(limit)
  }
  return 50
}

export function registerIpcHandlers(): void {
  // Trilha local append-only. O caminho fica em userData, fora do renderer.
  const auditLog = new LocalAuditLog(path.join(app.getPath('userData'), 'audit-log.jsonl'))
  const guard = new MutationGuard(CONFIG_COOLDOWN_MS)
  const record = (action: string, outcome: AuditOutcome, detail: unknown, actor?: string) => {
    auditLog.append({ action, outcome, detail, actor })
  }

  ipcMain.handle('server:status', async () =>
    withTimeout(probeStatus(), IPC_DIAGNOSTICS_TIMEOUT_MS),
  )

  ipcMain.handle('server:overview', async () =>
    withTimeout(probeOverview(), IPC_READ_TIMEOUT_MS),
  )

  // Diagnóstico somente leitura: /health + /ready + TLS, sem entrada do renderer.
  ipcMain.handle('server:diagnostics', async () =>
    withTimeout(probeDiagnostics(), IPC_DIAGNOSTICS_TIMEOUT_MS),
  )

  ipcMain.handle('server:config:get', async () => loadConfig())

  ipcMain.handle('server:config:set', async (_event, payload: unknown) => {
    const result = await guard.run('config:set', () =>
      withTimeout(
        Promise.resolve().then(() => saveConfig(payload)),
        IPC_CONFIG_TIMEOUT_MS,
        'Tempo esgotado ao gravar a configuração.',
      ),
    )
    if (!result.ok) {
      record('config.set', 'denied', result.error)
      throw new Error(result.error)
    }
    try {
      record('config.set', 'ok', { baseUrl: result.value.baseUrl })
    } catch {
      // Auditoria nunca bloqueia uma gravação já concluída.
    }
    return { ok: true as const, config: result.value }
  })

  // Estado da credencial: apenas booleanos e a origem. Nunca o token.
  ipcMain.handle('server:auth:status', async () => adminCredentialStatus())

  ipcMain.handle('server:auth:login', async (_event, payload: unknown) => {
    const credentials = parseCredentials(payload)
    if (!credentials) {
      record('auth.login', 'denied', 'payload de login inválido')
      return {
        ok: false as const,
        status: null,
        error: 'Informe usuário e senha válidos.',
        credential: adminCredentialStatus(),
      }
    }
    const result = await guard.run('auth:login', () =>
      withTimeout(
        loginAdmin(credentials.username, credentials.password),
        IPC_AUTH_TIMEOUT_MS,
        'Tempo esgotado ao autenticar.',
      ),
    )
    if (!result.ok) {
      record('auth.login', 'denied', result.error, credentials.username)
      return {
        ok: false as const,
        status: null,
        error: result.error,
        credential: adminCredentialStatus(),
      }
    }
    // Nunca registra a senha; apenas o desfecho e o usuário informado.
    record(
      'auth.login',
      result.value.ok ? 'ok' : 'error',
      result.value.ok ? 'login administrativo' : `falha ${result.value.status ?? 'rede'}`,
      credentials.username,
    )
    return result.value
  })

  ipcMain.handle('server:auth:logout', async () => {
    const result = await guard.run('auth.logout', () =>
      withTimeout(Promise.resolve(logoutAdmin()), IPC_CONFIG_TIMEOUT_MS),
    )
    if (!result.ok) {
      record('auth.logout', 'denied', result.error)
      return adminCredentialStatus()
    }
    record('auth.logout', 'ok', 'credencial administrativa removida do cofre')
    return result.value
  })

  // Leitura da trilha local, limitada e sem qualquer segredo (já redigida).
  ipcMain.handle('server:audit:list', async (_event, payload: unknown) => {
    return auditLog.tail(parseAuditLimit(payload))
  })
}
