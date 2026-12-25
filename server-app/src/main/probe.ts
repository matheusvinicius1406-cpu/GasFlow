import http from 'node:http'
import https from 'node:https'
import net from 'node:net'
import tls from 'node:tls'
import { shouldAttemptSessionRefresh } from './auth-policy'
import { loadConfig } from './config'
import {
  clearCredential,
  credentialStatus,
  readCredential,
  saveCredential,
  type CredentialStatus,
} from './credentials'
import { buildStrictTlsOptions, loadTrustedCa } from './security'
import { probeTls, type TlsProbeResult } from './tls-info'

export interface ProbeResult {
  ok: boolean
  status: number | null
  /** Corpo já parseado (JSON) ou null. */
  data: unknown
  /** Mensagem curta e segura para o renderer (nunca contém headers/tokens). */
  error: string | null
}

const TIMEOUT_MS = 6000
/** A visão consolidada agrega Prometheus + banco + health; tolera cold start. */
const OVERVIEW_TIMEOUT_MS = 12_000
const MAX_BYTES = 2 * 1024 * 1024

interface RequestOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  timeoutMs?: number
}

/**
 * Credencial administrativa opcional, somente para o endpoint de visão geral.
 *
 * Vive no processo principal e nunca atravessa a ponte IPC: o renderer não
 * recebe token, header nem credencial. A origem é, nesta ordem:
 * 1. `GASFLOW_SERVER_ADMIN_TOKEN` (homologação/CI);
 * 2. token cifrado pelo `safeStorage` do sistema operacional.
 * Quando ausente, a chamada segue sem Authorization e o servidor responde 401
 * — a UI mostra "Acesso não autorizado", nunca dados inventados.
 */
function authHeader(): Record<string, string> {
  const environmentToken = process.env.GASFLOW_SERVER_ADMIN_TOKEN?.trim()
  const token = environmentToken || readCredential()?.access_token
  return token ? { authorization: `Bearer ${token}` } : {}
}

function requestJson(
  pathname: string,
  extraHeaders: Record<string, string> = {},
  options: RequestOptions = {},
): Promise<ProbeResult> {
  const cfg = loadConfig()
  const target = new URL(`${cfg.baseUrl}${pathname}`)
  const transport = target.protocol === 'https:' ? https : http
  const caState = loadTrustedCa()
  if (caState.error) {
    return Promise.resolve({
      ok: false,
      status: null,
      data: null,
      error: `CA interna configurada não pôde ser usada: ${caState.error}`,
    })
  }
  const body =
    options.body === undefined ? null : Buffer.from(JSON.stringify(options.body), 'utf8')

  return new Promise((resolve) => {
    const req = transport.request(
      target,
      {
        method: options.method ?? 'GET',
        headers: {
          accept: 'application/json',
          ...(body
            ? {
                'content-type': 'application/json',
                'content-length': String(body.length),
              }
            : {}),
          ...extraHeaders,
        },
        timeout: options.timeoutMs ?? TIMEOUT_MS,
        // Política fixa: valida cadeia e hostname. CA interna, quando
        // configurada pelo operador, é acrescentada às raízes — nunca desliga.
        ...buildStrictTlsOptions(caState.pem),
      },
      (res) => {
        const chunks: Buffer[] = []
        let size = 0
        res.on('data', (chunk: Buffer) => {
          size += chunk.length
          if (size <= MAX_BYTES) chunks.push(chunk)
        })
        res.on('end', () => {
          const status = res.statusCode ?? null
          const body = Buffer.concat(chunks).toString('utf8')
          let data: unknown = null
          try {
            data = body ? JSON.parse(body) : null
          } catch {
            data = null
          }
          const ok = status !== null && status >= 200 && status < 300
          resolve({
            ok,
            status,
            data: ok ? data : null,
            error: ok ? null : `HTTP ${status ?? 'sem resposta'}`,
          })
        })
      },
    )
    req.on('timeout', () => {
      req.destroy()
      resolve({ ok: false, status: null, data: null, error: 'Tempo esgotado' })
    })
    req.on('error', (err: NodeJS.ErrnoException) => {
      const message =
        err.code === 'ECONNREFUSED'
          ? 'Servidor recusou a conexão'
          : err.code === 'ENOTFOUND'
            ? 'Servidor não encontrado'
            : err.code === 'DEPTH_ZERO_SELF_SIGNED_CERT'
              ? 'Falha de conexão segura: certificado autoassinado não autorizado'
              : err.code === 'SELF_SIGNED_CERT_IN_CHAIN' ||
                  err.code === 'UNABLE_TO_VERIFY_LEAF_SIGNATURE' ||
                  err.code === 'UNABLE_TO_GET_ISSUER_CERT_LOCALLY'
                ? 'Falha de conexão segura: CA interna não confiável — configure GASFLOW_SERVER_CA_PATH ou instale a CA'
                : err.code === 'ERR_TLS_CERT_ALTNAME_INVALID'
                  ? 'Falha de conexão segura: endereço fora do certificado — use o hostname coberto (ex.: gasflow.home)'
                  : err.code === 'CERT_HAS_EXPIRED'
                    ? 'Falha de conexão segura: certificado expirado'
                    : 'Falha de conexão'
      resolve({ ok: false, status: null, data: null, error: message })
    })
    if (body) req.write(body)
    req.end()
  })
}

export interface AuthResult {
  ok: boolean
  status: number | null
  /** Mensagem curta e segura; nunca inclui token, senha ou header. */
  error: string | null
  credential: CredentialStatus
}

function extractTokens(data: unknown): { access: string | null; refresh: string | null } {
  if (typeof data !== 'object' || data === null) {
    return { access: null, refresh: null }
  }
  const record = data as Record<string, unknown>
  const access =
    typeof record.access_token === 'string'
      ? record.access_token
      : typeof record.token === 'string'
        ? record.token
        : null
  const refresh = typeof record.refresh_token === 'string' ? record.refresh_token : null
  return { access, refresh }
}

/**
 * Autentica no fluxo administrativo existente do backend e guarda os tokens
 * cifrados pelo SO. A senha existe apenas nesta chamada: não é persistida,
 * não é devolvida e não é registrada em log.
 */
export async function loginAdmin(username: string, password: string): Promise<AuthResult> {
  const result = await requestJson(
    '/api/auth/login',
    {},
    { method: 'POST', body: { username, password }, timeoutMs: OVERVIEW_TIMEOUT_MS },
  )

  if (!result.ok) {
    return {
      ok: false,
      status: result.status,
      error:
        result.status === 401 || result.status === 403
          ? 'Usuário ou senha inválidos.'
          : result.error,
      credential: credentialStatus(),
    }
  }

  const tokens = extractTokens(result.data)
  if (!tokens.access) {
    return {
      ok: false,
      status: result.status,
      error: 'Resposta de login sem token de acesso.',
      credential: credentialStatus(),
    }
  }

  try {
    saveCredential({ access_token: tokens.access, refresh_token: tokens.refresh })
  } catch (error) {
    return {
      ok: false,
      status: result.status,
      error:
        error instanceof Error ? error.message : 'Não foi possível proteger a credencial.',
      credential: credentialStatus(),
    }
  }

  return { ok: true, status: result.status, error: null, credential: credentialStatus() }
}

/** Remove a credencial administrativa do cofre. */
export function logoutAdmin(): CredentialStatus {
  clearCredential()
  return credentialStatus()
}

/** Estado da credencial, sem qualquer segredo. */
export function adminCredentialStatus(): CredentialStatus {
  return credentialStatus()
}

async function refreshAccessToken(refreshToken: string): Promise<string | null> {
  const result = await requestJson(
    '/api/auth/refresh',
    {},
    {
      method: 'POST',
      body: { refresh_token: refreshToken },
      timeoutMs: OVERVIEW_TIMEOUT_MS,
    },
  )
  if (!result.ok) return null

  const tokens = extractTokens(result.data)
  if (!tokens.access) return null

  try {
    saveCredential({
      access_token: tokens.access,
      refresh_token: tokens.refresh ?? refreshToken,
    })
  } catch {
    return null
  }
  return tokens.access
}

/** Saúde do backend — tenta os caminhos realmente expostos hoje. */
export async function probeStatus(): Promise<ProbeResult> {
  const candidates = ['/health', '/api/health', '/api/v1/health']
  let last: ProbeResult = { ok: false, status: null, data: null, error: 'Sem resposta' }
  for (const path of candidates) {
    const result = await requestJson(path)
    if (result.ok) return result
    last = result
    // Só continua tentando em 404 (rota diferente), não em falha de rede/TLS.
    if (result.status !== 404) return result
  }
  return last
}

/**
 * Visão consolidada do servidor, servida pelo backend real em
 * `/admin/server/overview` (o ingress remove `/api`).
 *
 * Em 401, tenta renovar a sessão uma única vez com o refresh token cifrado e
 * repete a chamada. Falhas continuam explícitas: nenhum dado é inventado.
 */
export async function probeOverview(): Promise<ProbeResult> {
  // O token só é anexado a esta rota administrativa; /health e /ready são
  // públicas e nunca recebem credencial.
  const first = await requestJson('/api/admin/server/overview', authHeader(), {
    timeoutMs: OVERVIEW_TIMEOUT_MS,
  })
  if (first.status !== 401) return first

  const envTokenPresent = Boolean(process.env.GASFLOW_SERVER_ADMIN_TOKEN?.trim())
  const stored = readCredential()
  if (
    !shouldAttemptSessionRefresh({
      status: first.status,
      envTokenPresent,
      hasRefreshToken: Boolean(stored?.refresh_token),
    })
  ) {
    return first
  }

  const refreshed = await refreshAccessToken(stored!.refresh_token as string)
  if (!refreshed) return first

  return requestJson(
    '/api/admin/server/overview',
    { authorization: `Bearer ${refreshed}` },
    { timeoutMs: OVERVIEW_TIMEOUT_MS },
  )
}

/**
 * Readiness real do backend (`GET /ready`, também servido em
 * `/api/v1/ready`). O corpo traz `status`, `checks` (database, redis quando
 * ativo, whatsapp) e `uptime_seconds`. É a única fonte real de estado de
 * banco e de serviços hoje; nada aqui é inferido ou preenchido artificialmente.
 */
export async function probeReady(): Promise<ProbeResult> {
  const candidates = ['/ready', '/api/v1/ready']
  let last: ProbeResult = { ok: false, status: null, data: null, error: 'Sem resposta' }
  for (const path of candidates) {
    const result = await requestJson(path)
    if (result.ok) return result
    last = result
    if (result.status !== 404) return result
  }
  return last
}

/**
 * Diagnóstico consolidado usado pelo Dashboard.
 *
 * Executa as duas sondagens que o backend realmente expõe e mede o tempo de
 * ida e volta da readiness. O payload é serializável, não contém headers,
 * tokens nem credenciais — apenas o que o servidor respondeu.
 */
export interface DiagnosticsPayload {
  /** Relógio do processo principal, em ISO 8601. */
  checkedAt: string
  /** Tempo de ida e volta da readiness em ms; null quando não houve resposta. */
  latencyMs: number | null
  health: ProbeResult
  ready: ProbeResult
  /** Diagnóstico TLS estrito (subject/issuer/SAN/validade) — nunca desliga a validação. */
  tls: TlsProbeResult
}

export async function probeDiagnostics(): Promise<DiagnosticsPayload> {
  const startedAt = Date.now()
  const [health, ready, tls] = await Promise.all([
    probeStatus(),
    probeReady(),
    probeTls(loadConfig().baseUrl),
  ])
  const latencyMs = ready.ok || ready.status !== null ? Date.now() - startedAt : null
  return {
    checkedAt: new Date().toISOString(),
    latencyMs,
    health,
    ready,
    tls,
  }
}
