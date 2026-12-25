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

export interface TlsCertificateInfo {
  subject: string | null
  issuer: string | null
  san: string[]
  validFrom: string | null
  validTo: string | null
  daysRemaining: number | null
  fingerprint256: string | null
}

/** Diagnóstico TLS estrito produzido no processo principal. */
export interface TlsProbeResult {
  checkedAt: string
  url: string
  host: string
  port: number
  applicable: boolean
  authorized: boolean
  status: 'valid' | 'invalid' | 'not_applicable'
  protocol: string | null
  cipher: string | null
  caSource: 'environment' | 'none'
  certificate: TlsCertificateInfo | null
  failure: string | null
}

/** Entrada da trilha de auditoria local (já redigida no processo principal). */
export interface AuditEntry {
  timestamp: string
  action: string
  outcome: 'ok' | 'denied' | 'error'
  actor: string
  detail: string
}

/**
 * Resposta do canal `server:diagnostics`.
 *
 * Espelha `DiagnosticsPayload` do processo principal: duas sondagens HTTP
 * independentes, o tempo de ida e volta da readiness e o diagnóstico TLS.
 * Serializável e sem headers, tokens ou credenciais.
 */
export interface DiagnosticsPayload {
  checkedAt: string
  latencyMs: number | null
  health: ProbeResult
  ready: ProbeResult
  tls?: TlsProbeResult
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
  getAuditLog?: (limit?: number) => Promise<AuditEntry[]>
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
