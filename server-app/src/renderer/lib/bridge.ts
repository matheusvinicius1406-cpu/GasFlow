export interface ProbeResult {
  ok: boolean
  status: number | null
  data: unknown
  error: string | null
}

export interface ServerConfig {
  baseUrl: string
}

/** Estado da credencial administrativa — nunca inclui o segredo. */
export interface CredentialStatus {
  available: boolean
  configured: boolean
  source: 'environment' | 'safeStorage' | 'none'
}

export interface AuthResult {
  ok: boolean
  status: number | null
  error: string | null
  credential: CredentialStatus
}

/**
 * Resposta do canal `server:diagnostics`.
 *
 * Espelha `DiagnosticsPayload` do processo principal: duas sondagens HTTP
 * independentes e o tempo de ida e volta da readiness. Serializável e sem
 * headers, tokens ou credenciais.
 */
export interface DiagnosticsPayload {
  checkedAt: string
  latencyMs: number | null
  health: ProbeResult
  ready: ProbeResult
}

export interface GasFlowServerBridge {
  getStatus: () => Promise<ProbeResult>
  getOverview: () => Promise<ProbeResult>
  getDiagnostics: () => Promise<DiagnosticsPayload>
  getConfig: () => Promise<ServerConfig>
  setConfig: (config: ServerConfig) => Promise<{ ok: true; config: ServerConfig }>
  getAuthStatus: () => Promise<CredentialStatus>
  login: (credentials: { username: string; password: string }) => Promise<AuthResult>
  logout: () => Promise<CredentialStatus>
}

declare global {
  interface Window {
    gasflowServer?: GasFlowServerBridge
  }
}

/** Ponte ausente = renderer aberto fora do Electron (ex.: vite no navegador). */
export function bridge(): GasFlowServerBridge | null {
  return window.gasflowServer ?? null
}
